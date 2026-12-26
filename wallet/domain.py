from .constants import (
    CURRENCY,
    IDEMPOTENCY_KEY_FORMAT,
    MAX_BALANCE,
    MIN_TRANSACTION_AMOUNT,
)


class WalletError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def validate_amount(amount):
    if type(amount) is not int or not MIN_TRANSACTION_AMOUNT <= amount <= MAX_BALANCE:
        raise WalletError(
            "invalid_amount",
            f"amount must be an integer from {MIN_TRANSACTION_AMOUNT} to {MAX_BALANCE} {CURRENCY}.",
        )


def validate_idempotency_key(idempotency_key):
    if not isinstance(idempotency_key, str) or not IDEMPOTENCY_KEY_FORMAT.fullmatch(
        idempotency_key
    ):
        raise WalletError(
            "invalid_key",
            "Idempotency-Key must be a string of 1 to 64 characters, containing only letters, digits, '.', '_', or '-'.",
        )
