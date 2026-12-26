from rest_framework import serializers

from .domain import WalletError
from .models import LedgerEntry


def read_amount(data):
    if not isinstance(data, dict) or set(data) != {"amount"}:
        raise WalletError(
            "invalid_body", "Send one JSON object with a single 'amount' field."
        )
    return data["amount"]


class EntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = LedgerEntry
        fields = (
            "sequence",
            "operation",
            "amount",
            "balance_before",
            "balance_after",
            "created_at",
        )
        read_only_fields = fields


class HistoryQuery(serializers.Serializer):
    limit = serializers.IntegerField(min_value=1, max_value=100, default=20)
    before = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)

    def to_internal_value(self, data):
        if set(data) - set(self.fields) or any(
            len(data.getlist(name)) != 1
            or not data[name].isascii()
            or not data[name].isdigit()
            for name in data
        ):
            raise serializers.ValidationError(
                {
                    "query": [
                        "Use only single integer values for 'limit' and 'before' query parameters."
                    ]
                }
            )

        return super().to_internal_value(data)
