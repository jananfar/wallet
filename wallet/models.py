from django.conf import settings
from django.db import models

MAX_BALANCE = 10**15


class Wallet(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="wallet",
    )
    balance = models.BigIntegerField(default=0)
    version = models.PositiveIntegerField(default=0)

    class Meta:
        permissions = [
            ("can_credit", "Can add funds to a wallet"),
        ]

        constraints = [
            models.CheckConstraint(
                condition=models.Q(balance__range=(0, MAX_BALANCE)),
                name="wallet_balance_range",
            )
        ]
