import logging

from django.db import OperationalError
from rest_framework import exceptions
from rest_framework.response import Response
from rest_framework.views import exception_handler

from .domain import WalletError
from .services import ReconciliationError

logger = logging.getLogger(__name__)

STATUS_BY_CODE = {
    "insufficient_funds": 409,
    "balance_limit": 409,
    "key_conflict": 409,
    "credit_forbidden": 403,
    "wallet_not_found": 404,
    "ledger_mismatch": 409,
}


def api_exception_handler(exc, context):
    if isinstance(exc, ReconciliationError):
        logger.error("Ledger verification failed: %s", exc)

        exc = WalletError(
            "ledger_mismatch",
            "Wallet and ledger do not match.",
        )

    if isinstance(exc, WalletError):
        return Response(
            {
                "error": {
                    "code": exc.code,
                    "message": str(exc),
                },
            },
            status=STATUS_BY_CODE.get(
                exc.code,
                400,
            ),
        )

    response = exception_handler(exc, context)
    if response is not None:
        if isinstance(exc, exceptions.ValidationError):
            code, message = getattr(
                context.get("view"),
                "validation_error",
                ("invalid_input", "Invalid request data."),
            )

            error = {
                "code": code,
                "message": message,
                "fields": response.data,
            }

        else:
            if isinstance(response.data, dict):
                detail = response.data.get("detail", "Request failed.")

            else:
                detail = "Request failed."

            error = {
                "code": getattr(detail, "code", "request_error"),
                "message": str(detail),
            }

        response.data = {"error": error}
        return response

    logger.exception("Wallet API failed")
    if isinstance(exc, OperationalError):
        return Response(
            {
                "error": {
                    "code": "database_unavailable",
                    "message": "Retry later. For wallet updates, reuse the same Idempotency-Key.",
                }
            },
            status=503,
        )

    return Response(
        {
            "error": {
                "code": "internal_error",
                "message": "Unexpected server error.",
            },
        },
        status=500,
    )
