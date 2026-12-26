from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .domain import WalletError
from .models import LedgerEntry

User = get_user_model()


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    class Meta:
        model = User
        fields = ("username", "password")

    def validate(self, attrs):
        user = User(username=attrs["username"])

        try:
            validate_password(attrs["password"], user=user)

        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages}) from exc

        return attrs

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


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
