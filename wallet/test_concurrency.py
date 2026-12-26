from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import connections
from django.test import TransactionTestCase, skipUnlessDBFeature
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import Operation
from .services import post_entry, verify_wallet_ledger


@skipUnlessDBFeature("has_select_for_update")
class ConcurrentPostingTests(TransactionTestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="concurrent")
        self.user.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="wallet",
                content_type__model="wallet",
                codename="can_credit",
            )
        )
        self.token = Token.objects.create(user=self.user).key

    def send_pair(self, operation, amount, keys):
        ready = Barrier(2, timeout=10)

        def send(key):
            try:
                client = APIClient()
                client.credentials(HTTP_AUTHORIZATION="Token " + self.token)
                ready.wait()
                result = client.post(
                    f"/api/wallet/{operation}/",
                    {"amount": amount},
                    format="json",
                    HTTP_IDEMPOTENCY_KEY=key,
                )

                return result.status_code, result.json()

            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            return sorted(pool.map(send, keys), key=lambda item: item[0])

    def test_same_credit_key_creates_one_entry(self):
        replay, first = self.send_pair("credit", 50000, ["in-1", "in-1"])

        self.assertEqual((replay[0], first[0]), (200, 201))
        self.assertEqual(replay[1], first[1])
        self.assertEqual(verify_wallet_ledger(user=self.user), (1, 50000))

    def test_only_one_of_two_overlapping_debits_can_succeed(self):
        post_entry(
            user=self.user,
            operation=Operation.CREDIT,
            amount=50000,
            idempotency_key="in-1",
        )

        accepted, rejected = self.send_pair("debit", 30000, ["out-1", "out-2"])

        self.assertEqual((accepted[0], rejected[0]), (201, 409))
        self.assertEqual(rejected[1]["error"]["code"], "insufficient_funds")
        self.assertEqual(verify_wallet_ledger(user=self.user), (2, 20000))
