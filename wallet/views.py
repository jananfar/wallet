from rest_framework import status
from rest_framework.response import Response

from common.views import BaseAPIView
from common.parsers import UniqueJSONParser

from .constants import CURRENCY
from .models import Operation, Wallet, LedgerEntry
from .services import post_entry, verify_wallet_ledger
from .serializers import read_amount, EntrySerializer, HistoryQuery


class BalanceView(BaseAPIView):
    def get(self, request):
        wallet = Wallet.objects.get(user_id=request.user.pk)
        data = {
            "balance": wallet.balance,
            "currency": CURRENCY,
            "version": wallet.version,
        }
        return Response(data)


class PostEntryView(BaseAPIView):
    parser_classes = [UniqueJSONParser]
    operation = None

    def post(self, request):
        result = post_entry(
            user=request.user,
            operation=self.operation,
            amount=read_amount(request.data),
            idempotency_key=request.headers.get("Idempotency-Key"),
        )

        return Response(
            EntrySerializer(result.entry).data,
            status=200 if result.replayed else 201,
            headers={
                "Idempotency-Replayed": "true" if result.replayed else "false",
            },
        )


class CreditView(PostEntryView):
    operation = Operation.CREDIT


class DebitView(PostEntryView):
    operation = Operation.DEBIT


class HistoryView(BaseAPIView):
    validation_error = (
        "invalid_query",
        "Invalid history parameters.",
    )

    def get(self, request):
        params = HistoryQuery(data=request.query_params)
        params.is_valid(raise_exception=True)
        limit = params.validated_data["limit"]
        before = params.validated_data.get("before")
        query = LedgerEntry.objects.filter(wallet__user_id=request.user.pk)

        if before is not None:
            query = query.filter(sequence__lt=before)

        rows = list(query.order_by("-sequence")[: limit + 1])
        page = rows[:limit]

        return Response(
            {
                "results": EntrySerializer(page, many=True).data,
                "next_before": page[-1].sequence if len(rows) > limit else None,
            }
        )


class VerifyLedgerView(BaseAPIView):
    def get(self, request):
        count, balance = verify_wallet_ledger(user=request.user)

        return Response(
            {
                "verified": True,
                "entries_count": count,
                "balance": balance,
                "currency": CURRENCY,
            },
            status=status.HTTP_200_OK,
        )
