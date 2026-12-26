from django.contrib.auth import get_user_model
from django.db import transaction, IntegrityError

from rest_framework import status
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import ValidationError
from rest_framework.authtoken.serializers import AuthTokenSerializer

from common.views import BaseAPIView
from common.parsers import UniqueJSONParser

from .serializers import RegisterSerializer

User = get_user_model()


class PublicAuthView(BaseAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    parser_classes = [UniqueJSONParser]

    def get_credentials(self, request):
        data = request.data

        if isinstance(data, dict) and isinstance(data.get("username"), str):
            return {
                **data,
                "username": User.normalize_username(data["username"]),
            }

        return data


class RegisterView(PublicAuthView):
    def post(self, request):
        serializer = RegisterSerializer(data=self.get_credentials(request))
        serializer.is_valid(raise_exception=True)

        try:
            with transaction.atomic():
                user = serializer.save()
                token = Token.objects.create(user=user)

        except IntegrityError as exc:
            username = serializer.validated_data["username"]

            if User.objects.filter(username=username).exists():
                raise ValidationError(
                    {
                        "username": [
                            "A user with that username already exists.",
                        ],
                    }
                ) from exc

            raise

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
            data=self.get_credentials(request),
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


class LogoutView(BaseAPIView):
    def post(self, request):
        request.auth.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)
