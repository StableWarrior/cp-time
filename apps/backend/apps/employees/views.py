from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import filters, mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.serializers import RevisionSerializer
from common.errors import ErrorSerializer
from common.permissions import BusinessReadAdminWrite

from .filters import EmployeeFilter
from .selectors import visible_assignments, visible_employees
from .serializers import (
    AssignmentHistorySerializer,
    EmployeeCreateSerializer,
    EmployeeOnboardSerializer,
    EmployeeSerializer,
    EmployeeUpdateSerializer,
    LinkUserSerializer,
    TransferSerializer,
)
from .services import change_employee, create_employee, onboard_employee

RESPONSES = {
    200: EmployeeSerializer,
    **dict.fromkeys([400, 403, 404, 409, 413, 428], ErrorSerializer),
}


@extend_schema(parameters=[OpenApiParameter("as_of", type={"type": "string", "format": "date"})])
class EmployeeViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    lookup_value_regex = r"\d+"
    serializer_class = EmployeeSerializer
    permission_classes = [BusinessReadAdminWrite]
    filterset_class = EmployeeFilter
    filter_backends = [
        *viewsets.ReadOnlyModelViewSet.filter_backends,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]
    search_fields = ["person__last_name", "person__first_name", "personnel_number"]
    ordering_fields = ["personnel_number", "id"]

    def get_queryset(self):
        value = self.request.query_params.get("as_of")
        date = serializers.DateField().run_validation(value) if value is not None else None
        return visible_employees(self.request.user, as_of=date)

    def response_for(self, request, employee, status=200):
        # Read responses use today's assignment, regardless of write query parameters.
        obj = visible_employees(request.user).get(pk=employee.pk)
        return Response(EmployeeSerializer(obj).data, status=status)

    @extend_schema(
        request=EmployeeCreateSerializer,
        responses={
            201: EmployeeSerializer,
            **{key: value for key, value in RESPONSES.items() if key != 200},
        },
    )
    def create(self, request):
        serializer = EmployeeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        employee = create_employee(
            actor=request.user,
            values=data,
            reason=data.pop("reason"),
            correlation_id=request.correlation_id,
        )
        return self.response_for(request, employee, status=201)

    @extend_schema(
        request=EmployeeOnboardSerializer,
        responses={
            201: EmployeeSerializer,
            400: ErrorSerializer,
            403: ErrorSerializer,
            409: ErrorSerializer,
        },
    )
    @action(detail=False, methods=["post"])
    def onboard(self, request):
        serializer = EmployeeOnboardSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        employee = onboard_employee(
            actor=request.user,
            values=data,
            reason=data.pop("reason"),
            correlation_id=request.correlation_id,
        )
        return self.response_for(request, employee, status=201)

    def mutate(self, request, pk, serializer_class, action_name):
        serializer = serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        employee = change_employee(
            actor=request.user,
            pk=pk,
            values=data,
            action=action_name,
            reason=data.pop("reason"),
            expected_revision=data.pop("expected_revision"),
            correlation_id=request.correlation_id,
        )
        return self.response_for(request, employee)

    @extend_schema(request=EmployeeUpdateSerializer, responses=RESPONSES)
    def partial_update(self, request, pk=None):
        return self.mutate(request, pk, EmployeeUpdateSerializer, "updated")

    @extend_schema(request=TransferSerializer, responses=RESPONSES)
    @action(detail=True, methods=["post"])
    def transfer(self, request, pk=None):
        return self.mutate(request, pk, TransferSerializer, "transferred")

    @extend_schema(request=LinkUserSerializer, responses=RESPONSES)
    @action(detail=True, methods=["post"], url_path="set-user")
    def set_user(self, request, pk=None):
        return self.mutate(request, pk, LinkUserSerializer, "user_changed")

    @extend_schema(request=RevisionSerializer, responses=RESPONSES)
    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        return self.mutate(request, pk, RevisionSerializer, "archived")

    @extend_schema(request=RevisionSerializer, responses=RESPONSES)
    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        return self.mutate(request, pk, RevisionSerializer, "restored")

    @extend_schema(responses=AssignmentHistorySerializer(many=True))
    @action(detail=True, methods=["get"])
    def assignments(self, request, pk=None):
        employee = self.get_object()
        page = self.paginate_queryset(visible_assignments(request.user, employee))
        return self.get_paginated_response(AssignmentHistorySerializer(page, many=True).data)
