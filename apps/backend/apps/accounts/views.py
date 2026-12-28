from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import extend_schema
from rest_framework import filters, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from common.errors import ErrorSerializer

from . import selectors, services
from .filters import AccountFilter
from .permissions import IsBusinessAdmin
from .serializers import (
    AccountAccessSerializer,
    ChangeActiveSerializer,
    ChangePasswordSerializer,
    ChangeProfileSerializer,
    ChangeReopenPermissionSerializer,
    ChangeRolesSerializer,
    ChangeScopesSerializer,
    CreateAccountSerializer,
    CSRFSerializer,
    LoginResponseSerializer,
    LoginSerializer,
    UserSerializer,
)

MUTATION_RESPONSES = {
    200: UserSerializer,
    **dict.fromkeys([400, 403, 404, 409, 413, 428], ErrorSerializer),
}


class CSRFView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=CSRFSerializer, auth=[])
    def get(self, request):
        return Response({"csrf_token": get_token(request)})


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        request=LoginSerializer,
        responses={
            200: LoginResponseSerializer,
            400: ErrorSerializer,
            403: ErrorSerializer,
            413: ErrorSerializer,
            429: ErrorSerializer,
        },
        auth=[],
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user, token = services.sign_in(request, **serializer.validated_data)
        return Response({"user": UserSerializer(user).data, "csrf_token": token})


@method_decorator(csrf_protect, name="dispatch")
class LogoutView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=None, responses={204: None, 403: ErrorSerializer})
    def post(self, request):
        services.sign_out(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    @extend_schema(responses={200: UserSerializer, 403: ErrorSerializer})
    def get(self, request):
        return Response(UserSerializer(request.user).data)


class UserViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    lookup_value_regex = r"\d+"
    permission_classes = [IsBusinessAdmin]
    serializer_class = UserSerializer
    queryset = selectors.accounts()
    filterset_class = AccountFilter
    filter_backends = [*viewsets.GenericViewSet.filter_backends, filters.SearchFilter]
    search_fields = ["username", "email", "first_name", "last_name"]

    @extend_schema(responses=AccountAccessSerializer)
    @action(detail=True, methods=["get"])
    def access(self, request, pk=None):
        return Response(AccountAccessSerializer(selectors.account_access(self.get_object())).data)

    @extend_schema(
        request=CreateAccountSerializer,
        responses={201: UserSerializer, **dict.fromkeys([400, 403, 409, 413], ErrorSerializer)},
    )
    def create(self, request):
        serializer = CreateAccountSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.create_account(
            actor=request.user, correlation_id=request.correlation_id, **serializer.validated_data
        )
        return Response(UserSerializer(user).data, status=201)

    def mutate(self, request, serializer_class, kind, key):
        serializer = serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        user = services.change_account(
            actor=request.user,
            account_id=self.kwargs["pk"],
            kind=kind,
            value=data.pop(key),
            correlation_id=request.correlation_id,
            **data,
        )
        return Response(UserSerializer(user).data)

    @extend_schema(request=ChangeRolesSerializer, responses=MUTATION_RESPONSES)
    @action(detail=True, methods=["post"], url_path="set-roles")
    def set_roles(self, request, pk=None):
        return self.mutate(request, ChangeRolesSerializer, "roles", "roles")

    @extend_schema(request=ChangeActiveSerializer, responses=MUTATION_RESPONSES)
    @action(detail=True, methods=["post"], url_path="set-active")
    def set_active(self, request, pk=None):
        return self.mutate(request, ChangeActiveSerializer, "active", "is_active")

    @extend_schema(request=ChangePasswordSerializer, responses=MUTATION_RESPONSES)
    @action(detail=True, methods=["post"], url_path="set-password")
    def set_password(self, request, pk=None):
        return self.mutate(request, ChangePasswordSerializer, "password", "password")

    @extend_schema(request=ChangeProfileSerializer, responses=MUTATION_RESPONSES)
    @action(detail=True, methods=["post"], url_path="set-profile")
    def set_profile(self, request, pk=None):
        serializer = ChangeProfileSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.change_profile(
            actor=request.user,
            account_id=pk,
            correlation_id=request.correlation_id,
            **serializer.validated_data,
        )
        return Response(UserSerializer(user).data)

    @extend_schema(request=ChangeReopenPermissionSerializer, responses=MUTATION_RESPONSES)
    @action(detail=True, methods=["post"], url_path="set-period-reopen")
    def set_period_reopen(self, request, pk=None):
        return self.mutate(
            request, ChangeReopenPermissionSerializer, "reopen_permission", "allowed"
        )

    @extend_schema(request=ChangeScopesSerializer, responses=MUTATION_RESPONSES)
    @action(detail=True, methods=["post"], url_path="set-scopes")
    def set_scopes(self, request, pk=None):
        serializer = ChangeScopesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.change_scopes(
            actor=request.user,
            account_id=pk,
            correlation_id=request.correlation_id,
            **serializer.validated_data,
        )
        return Response(UserSerializer(user).data)
