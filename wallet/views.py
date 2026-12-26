from django.db import transaction
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework.authtoken.models import Token
from rest_framework.authtoken.serializers import AuthTokenSerializer

from .constants import CURRENCY
from .parsers import UniqueJSONParser
from .models import Operation, Wallet, LedgerEntry
from .services import post_entry, verify_wallet_ledger
from .serializers import read_amount, EntrySerializer, HistoryQuery, RegisterSerializer


class WalletView(APIView):
    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        return response


class PublicAuthView(WalletView):
    authentication_classes = []
    permission_classes = [AllowAny]
    parser_classes = [UniqueJSONParser]


class RegisterView(PublicAuthView):
    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            user = serializer.save()
            token = Token.objects.create(user=user)

        return Response(
            {
                "username": user.username,
                "token": token.key,
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(PublicAuthView):
    def post(self, request):
        serializer = AuthTokenSerializer(
            data=request.data,
            context={
                "request": request,
            },
        )

        serializer.is_valid(raise_exception=True)

        user = serializer.validated_data["user"]

        token, _ = Token.objects.get_or_create(user=user)

        return Response(
            {
                "token": token.key,
            },
            status=status.HTTP_200_OK,
        )


class LogoutView(WalletView):
    def post(self, request):
        request.auth.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)


class BalanceView(WalletView):
    def get(self, request):
        wallet = Wallet.objects.get(user_id=request.user.pk)
        data = {
            "balance": wallet.balance,
            "currency": CURRENCY,
            "version": wallet.version,
        }
        return Response(data)


class PostEntryView(WalletView):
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


class HistoryView(WalletView):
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


class VerifyLedgerView(WalletView):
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
