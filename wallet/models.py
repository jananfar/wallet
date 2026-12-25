from django.conf import settings
from django.db import models

from .constants import MAX_BALANCE, MIN_TRANSACTION_AMOUNT


class Operation(models.TextChoices):
    CREDIT = "credit", "Credit"
    DEBIT = "debit", "Debit"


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


class LedgerEntry(models.Model):
    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT, related_name="entries")
    sequence = models.PositiveBigIntegerField()
    operation = models.CharField(max_length=6, choices=Operation.choices)
    amount = models.BigIntegerField()
    balance_before = models.BigIntegerField()
    balance_after = models.BigIntegerField()
    idempotency_key = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["wallet", "sequence"], name="ledger_sequence"
            ),
            models.UniqueConstraint(
                fields=["wallet", "idempotency_key"], name="ledger_request"
            ),
            models.CheckConstraint(
                condition=models.Q(amount__range=(MIN_TRANSACTION_AMOUNT, MAX_BALANCE))
                & models.Q(balance_before__range=(0, MAX_BALANCE))
                & models.Q(balance_after__range=(0, MAX_BALANCE)),
                name="ledger_ranges",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    operation=Operation.CREDIT,
                    balance_after=models.F("balance_before") + models.F("amount"),
                )
                | models.Q(
                    operation=Operation.DEBIT,
                    balance_after=models.F("balance_before") - models.F("amount"),
                ),
                name="ledger_arithmetic",
            ),
            models.CheckConstraint(
                condition=models.Q(sequence__gte=1),
                name="ledger_sequence_positive",
            ),
        ]
