from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.db import IntegrityError
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .constants import MAX_BALANCE
from .models import LedgerEntry, Operation, Wallet
from .services import post_entry


class LedgerTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="ledger_demo")
        permission = Permission.objects.get(
            content_type__app_label="wallet",
            content_type__model="wallet",
            codename="can_credit",
        )
        self.user.user_permissions.add(permission)
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION="Token " + token.key)

    def send(self, operation, amount, key):
        return self.client.post(
            f"/api/wallet/{operation}/",
            {"amount": amount},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )

    def assert_state(self, balance, version):
        wallet = Wallet.objects.get(user=self.user)

        self.assertEqual(wallet.balance, balance)
        self.assertEqual(wallet.version, version)
        self.assertEqual(wallet.entries.count(), version)

    def test_history_uses_its_own_validation_error(self):
        response = self.client.get("/api/wallet/history/?limit=0")

        self.assertEqual(response.status_code, 400)

        error = response.json()["error"]

        self.assertEqual(error["code"], "invalid_query")
        self.assertEqual(error["message"], "Invalid history parameters.")
        self.assertIn("limit", error["fields"])

    def test_multiple_credits_and_debits(self):
        steps = [
            ("credit", 50000, 50000),
            ("debit", 10000, 40000),
            ("credit", 30000, 70000),
            ("debit", 20000, 50000),
        ]

        for number, (operation, amount, expected) in enumerate(steps, start=1):
            response = self.send(operation, amount, f"step-{number}")

            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.data["balance_after"], expected)
            self.assert_state(expected, number)

        response = self.client.get("/api/wallet/verify/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"verified": True, "entries_count": 4, "balance": 50000, "currency": "IRR"},
        )

    def test_debit_cannot_make_balance_negative(self):
        self.assertEqual(self.send("credit", 20000, "in-1").status_code, 201)
        response = self.send("debit", 30000, "out-1")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["error"]["code"], "insufficient_funds")
        self.assert_state(20000, 1)
        self.assertEqual(self.send("debit", 20000, "out-2").status_code, 201)
        self.assert_state(0, 2)

    def test_complete_history_across_two_pages(self):
        self.assertEqual(self.send("credit", 50000, "in-1").status_code, 201)
        self.assertEqual(self.send("debit", 10000, "out-1").status_code, 201)
        self.assertEqual(self.send("credit", 20000, "in-2").status_code, 201)

        path = "/api/wallet/history/"
        first = self.client.get(path, {"limit": 2}).json()

        self.assertEqual(first["next_before"], 2)

        second = self.client.get(
            path, {"limit": 2, "before": first["next_before"]}
        ).json()

        self.assertIsNone(second["next_before"])

        actual = [
            (
                row["sequence"],
                row["operation"],
                row["amount"],
                row["balance_before"],
                row["balance_after"],
            )
            for row in first["results"] + second["results"]
        ]

        self.assertEqual(
            actual,
            [
                (3, "credit", 20000, 40000, 60000),
                (2, "debit", 10000, 50000, 40000),
                (1, "credit", 50000, 0, 50000),
            ],
        )

    def test_rollback_when_entry_creation_fails(self):
        self.assertEqual(self.send("credit", 50000, "in-1").status_code, 201)

        def fail_after_wallet_save(**kwargs):
            pending = Wallet.objects.get(user=self.user)
            self.assertEqual((pending.balance, pending.version), (40000, 2))
            raise IntegrityError("Simulated failure while inserting the entry")

        with (
            patch.object(
                LedgerEntry.objects, "create", side_effect=fail_after_wallet_save
            ),
            self.assertRaises(IntegrityError),
        ):
            post_entry(
                user=self.user,
                operation=Operation.DEBIT,
                amount=10000,
                idempotency_key="out-1",
            )

        self.assert_state(50000, 1)
        self.assertEqual(self.send("debit", 10000, "out-1").status_code, 201)
        self.assert_state(40000, 2)

    def test_retry_replays_the_same_entry_and_detects_conflicts(self):
        first = self.send("credit", 50000, "same-key")
        replay = self.send("credit", 50000, "same-key")

        self.assertEqual(first.status_code, 201)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay["Idempotency-Replayed"], "true")
        self.assertEqual(first.json(), replay.json())
        self.assert_state(50000, 1)

        for operation, amount in (("credit", 30000), ("debit", 50000)):
            conflict = self.send(operation, amount, "same-key")
            self.assertEqual(conflict.status_code, 409)
            self.assertEqual(conflict.data["error"]["code"], "key_conflict")

        self.assert_state(50000, 1)

    def test_retry_after_a_debit_returns_the_original_credit(self):
        credit = self.send("credit", 50000, "in-1")
        self.assertEqual(credit.status_code, 201)
        self.assertEqual(credit["Idempotency-Replayed"], "false")
        self.assertEqual(self.send("debit", 10000, "out-1").status_code, 201)

        replay = self.send("credit", 50000, "in-1")

        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay["Idempotency-Replayed"], "true")
        self.assertEqual(replay.json(), credit.json())
        self.assertEqual(replay.data["balance_after"], 50000)
        self.assertEqual(self.client.get("/api/wallet/").data["balance"], 40000)
        self.assert_state(40000, 2)

    def test_declined_debit_can_be_retried_after_a_deposit(self):
        denied = self.send("debit", 10000, "out-1")
        self.assertEqual(denied.status_code, 409)
        self.assertEqual(denied.data["error"]["code"], "insufficient_funds")
        self.assert_state(0, 0)

        self.assertEqual(self.send("credit", 20000, "in-1").status_code, 201)
        accepted = self.send("debit", 10000, "out-1")

        self.assertEqual(accepted.status_code, 201)
        self.assertEqual(accepted["Idempotency-Replayed"], "false")
        self.assert_state(10000, 2)

    def test_verify_detects_a_missing_earlier_entry(self):
        self.assertEqual(self.send("credit", 50000, "in-1").status_code, 201)
        self.assertEqual(self.send("debit", 10000, "out-1").status_code, 201)

        LedgerEntry.objects.filter(wallet__user=self.user, sequence=1).delete()

        with self.assertLogs("wallet.errors", level="ERROR"):
            response = self.client.get("/api/wallet/verify/")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["error"]["code"], "ledger_mismatch")

    def test_wallet_endpoints_need_authentication(self):
        self.client.credentials()

        for path in ("/api/wallet/", "/api/wallet/history/", "/api/wallet/verify/"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 401)

        for path in ("/api/wallet/credit/", "/api/wallet/debit/", "/api/auth/logout/"):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path).status_code, 401)

    def test_other_wallet_is_isolated_and_can_reuse_a_key(self):
        self.assertEqual(self.send("credit", 20000, "in-1").status_code, 201)
        other = get_user_model().objects.create_user(username="other")
        other_token = Token.objects.create(user=other)
        self.client.credentials(HTTP_AUTHORIZATION="Token " + other_token.key)

        self.assertEqual(self.client.get("/api/wallet/").data["balance"], 0)
        self.assertEqual(self.client.get("/api/wallet/history/").data["results"], [])
        self.assertEqual(
            self.client.get("/api/wallet/verify/").data["entries_count"], 0
        )

        call_command("credit_access", "grant", other.username, stdout=StringIO())

        self.assertEqual(self.send("credit", 30000, "in-1").status_code, 201)
        self.assertEqual(self.client.get("/api/wallet/").data["balance"], 30000)
        self.assert_state(20000, 1)

    def test_credit_permission_changes_without_admin_or_new_token(self):
        def set_access(action):
            call_command("credit_access", action, self.user.username, stdout=StringIO())

        set_access("revoke")
        denied = self.send("credit", 10000, "in-1")

        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.data["error"]["code"], "credit_forbidden")
        self.assert_state(0, 0)

        set_access("grant")
        set_access("grant")

        self.user.refresh_from_db()
        self.assertFalse(self.user.is_staff)
        self.assertFalse(self.user.is_superuser)
        self.assert_state(0, 0)
        self.assertEqual(self.send("credit", 10000, "in-1").status_code, 201)

        set_access("revoke")

        self.assertEqual(self.send("credit", 10000, "in-2").status_code, 403)
        self.assertEqual(self.send("debit", 10000, "out-1").status_code, 201)

        self.assert_state(0, 2)

    def test_invalid_input_never_creates_entries(self):
        for amount in (True, 1, -1, 9999, "10000", 10000.0, MAX_BALANCE + 1):
            with self.subTest(amount=amount):
                response = self.send("credit", amount, "in-1")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data["error"]["code"], "invalid_amount")

        for key in ("", "space key", "x" * 65):
            self.assertEqual(self.send("credit", 10000, key).status_code, 400)

        missing = self.client.post(
            "/api/wallet/credit/", {"amount": 10000}, format="json"
        )

        self.assertEqual(missing.data["error"]["code"], "invalid_key")

        for body in (
            '{"amount":10000,"amount":20000}',
            '{"amount":10000,"extra":1}',
            "[]",
        ):
            response = self.client.post(
                "/api/wallet/credit/",
                body,
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY="in-1",
            )

            self.assertEqual(response.status_code, 400)

        self.assert_state(0, 0)

    def test_balance_limit_is_inclusive(self):
        self.assertEqual(self.send("credit", MAX_BALANCE, "in-1").status_code, 201)
        result = self.send("credit", 10000, "in-2")

        self.assertEqual(result.status_code, 409)
        self.assertEqual(result.data["error"]["code"], "balance_limit")
        self.assert_state(MAX_BALANCE, 1)

    def test_latest_balance_mismatch_blocks_new_writes(self):
        self.assertEqual(self.send("credit", 30000, "in-1").status_code, 201)

        Wallet.objects.filter(user=self.user).update(balance=20000)

        with self.assertLogs("wallet.errors", level="ERROR"):
            result = self.send("debit", 10000, "out-1")

        self.assertEqual(result.status_code, 409)
        self.assertEqual(result.data["error"]["code"], "ledger_mismatch")
        self.assert_state(20000, 1)

    def test_missing_wallet_is_not_silently_recreated(self):
        Wallet.objects.get(user=self.user).delete()

        for path in ("/api/wallet/", "/api/wallet/history/", "/api/wallet/verify/"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.data["error"]["code"], "wallet_not_found")

        for operation in ("credit", "debit"):
            self.assertEqual(self.send(operation, 10000, "k-1").status_code, 404)

        self.assertFalse(Wallet.objects.filter(user=self.user).exists())
