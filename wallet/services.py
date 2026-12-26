from dataclasses import dataclass

from django.db import transaction

from .constants import MAX_BALANCE, MIN_TRANSACTION_AMOUNT
from .domain import WalletError, validate_amount, validate_idempotency_key
from .models import LedgerEntry, Operation, Wallet


@dataclass(frozen=True)
class Posting:
    entry: LedgerEntry
    replayed: bool


class ReconciliationError(Exception):
    pass


def get_wallet(*, user, lock=False):
    wallets = Wallet.objects.select_for_update() if lock else Wallet.objects.all()

    try:
        return wallets.get(user_id=user.pk)

    except Wallet.DoesNotExist as exc:
        raise WalletError("wallet_not_found", "Wallet not found.") from exc


def post_entry(*, user, operation, amount, idempotency_key):
    validate_amount(amount)
    validate_idempotency_key(idempotency_key)

    if operation not in Operation.values:
        raise WalletError(
            "invalid_operation", "operation must be either 'credit' or 'debit'."
        )

    if operation == Operation.CREDIT and not user.has_perm("wallet.can_credit"):
        raise WalletError(
            "credit_forbidden", "user does not have permission to credit wallets."
        )

    with transaction.atomic():
        wallet = get_wallet(user=user, lock=True)
        previous = wallet.entries.filter(idempotency_key=idempotency_key).first()

        if previous is not None:
            if previous.operation != operation or previous.amount != amount:
                raise WalletError(
                    "key_conflict",
                    "a previous request with the same idempotency key has different parameters.",
                )
            return Posting(entry=previous, replayed=True)

        tail = (
            wallet.entries.order_by("-sequence")
            .values_list("sequence", "balance_after")
            .first()
        )

        if (wallet.version, wallet.balance) != (tail or (0, 0)):
            raise ReconciliationError("wallet state has changed since the last read.")

        before = wallet.balance
        after = before + amount if operation == Operation.CREDIT else before - amount

        if after < 0:
            raise WalletError(
                "insufficient_funds",
                "wallet has insufficient funds.",
            )

        if after > MAX_BALANCE:
            raise WalletError(
                "balance_limit",
                "wallet balance cannot exceed the maximum limit.",
            )

        wallet.balance = after
        wallet.version += 1
        wallet.save(update_fields=["balance", "version"])

        entry = LedgerEntry.objects.create(
            wallet=wallet,
            sequence=wallet.version,
            operation=operation,
            amount=amount,
            balance_before=before,
            balance_after=after,
            idempotency_key=idempotency_key,
        )

        return Posting(entry=entry, replayed=False)


@transaction.atomic
def verify_wallet_ledger(*, user):
    wallet = get_wallet(user=user, lock=True)
    running = count = 0

    for entry in wallet.entries.order_by("sequence").iterator(chunk_size=500):
        count += 1

        if entry.sequence != count or entry.balance_before != running:
            raise ReconciliationError(f"Broken chain at sequence {count}.")

        if (
            entry.operation not in Operation.values
            or not MIN_TRANSACTION_AMOUNT <= entry.amount <= MAX_BALANCE
        ):
            raise ReconciliationError(
                f"Invalid operation or amount at sequence {count}."
            )

        running += (
            entry.amount if entry.operation == Operation.CREDIT else -entry.amount
        )

        if running != entry.balance_after or not 0 <= running <= MAX_BALANCE:
            raise ReconciliationError(f"Invalid balance at sequence {count}.")

    if (count, running) != (wallet.version, wallet.balance):
        raise ReconciliationError(
            f"ledger count={count} balance={running}, wallet version={wallet.version} balance={wallet.balance}."
        )

    return count, running
