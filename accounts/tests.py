from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from wallet.models import Wallet

User = get_user_model()


class AccountTests(APITestCase):
    def setUp(self):
        self.data = {"username": "account_test", "password": "Example-Only-726!"}

    def test_registration_creates_a_wallet_and_an_ordinary_account(self):
        response = self.client.post("/api/auth/register/", self.data, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(response.data["username"], self.data["username"])
        self.assertNotIn("password", response.data)

        user = User.objects.get(username=self.data["username"])

        self.assertTrue(user.check_password(self.data["password"]))
        self.assertFalse(user.has_perm("wallet.can_credit"))
        self.assertEqual(Wallet.objects.get(user=user).balance, 0)
        self.assertEqual(Token.objects.get(user=user).key, response.data["token"])

    def test_weak_password_leaves_no_account_wallet_or_token(self):
        self.data["password"] = "12345678"
        response = self.client.post("/api/auth/register/", self.data, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"]["code"], "invalid_input")
        self.assertIn("password", response.data["error"]["fields"])
        self.assertFalse(User.objects.exists())
        self.assertFalse(Wallet.objects.exists())
        self.assertFalse(Token.objects.exists())

    def test_username_normalization_is_consistent_across_signup_and_login(self):
        self.data["username"] = "امیررضا１２"
        reg = self.client.post("/api/auth/register/", self.data, format="json")

        self.assertEqual(reg.status_code, 201)
        self.assertEqual(reg.data["username"], "امیررضا12")

        login = self.client.post("/api/auth/login/", self.data, format="json")

        self.assertEqual(login.status_code, 200)
        self.assertEqual(login.data["token"], reg.data["token"])

        duplicate = self.client.post("/api/auth/register/", self.data, format="json")

        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("username", duplicate.data["error"]["fields"])
        self.assertEqual(Wallet.objects.count(), 1)

    def test_login_requires_password(self):
        response = self.client.post(
            "/api/auth/login/", {"username": self.data["username"]}, format="json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"]["code"], "invalid_input")
        self.assertIn("password", response.data["error"]["fields"])

    def test_logout_invalidates_token_and_login_can_issue_another(self):
        User.objects.create_user(**self.data)
        login = self.client.post("/api/auth/login/", self.data, format="json")

        self.assertEqual(login.status_code, 200)

        self.client.credentials(HTTP_AUTHORIZATION="Token " + login.data["token"])

        self.assertEqual(self.client.get("/api/wallet/").status_code, 200)
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 204)
        self.assertEqual(self.client.get("/api/wallet/").status_code, 401)

        again = self.client.post("/api/auth/login/", self.data, format="json")

        self.assertEqual(again.status_code, 200)
        self.assertNotEqual(again.data["token"], login.data["token"])
