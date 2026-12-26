from django.urls import path

from .views import BalanceView, CreditView, DebitView, HistoryView, VerifyLedgerView

app_name = "wallet"
urlpatterns = [
    path("", BalanceView.as_view(), name="balance"),
    path("credit/", CreditView.as_view(), name="credit"),
    path("debit/", DebitView.as_view(), name="debit"),
    path("history/", HistoryView.as_view(), name="history"),
    path("verify/", VerifyLedgerView.as_view(), name="verify"),
]
