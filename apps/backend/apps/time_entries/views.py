from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import filters, mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from common.errors import ErrorSerializer
from common.permissions import BusinessReadAdminWrite

from .filters import EntryFilter
from .models import TimeEntryPolicy
from .selectors import visible_entries
from .serializers import (
    BulkSerializer,
    CopyDaySerializer,
    DaySerializer,
    EntryCreateSerializer,
    EntryDeleteSerializer,
    EntrySerializer,
    EntryUpdateSerializer,
    MutationResultSerializer,
    PolicySerializer,
    PolicyUpdateSerializer,
)
from .services import mutate_time, update_policy

KEY = OpenApiParameter(
    "Idempotency-Key",
    str,
    location=OpenApiParameter.HEADER,
    required=True,
    description="UUID запроса. Повтор с тем же телом не создаёт изменений.",
)
ERRORS = dict.fromkeys([400, 403, 404, 409, 413, 428], ErrorSerializer)


class TimeEntryViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    lookup_value_regex = r"\d+"
    serializer_class = EntrySerializer
    # Owner/MANAGER/ADMIN checks live in services; ACCOUNTANT may write only their own time.
    filterset_class = EntryFilter
    filter_backends = [*viewsets.GenericViewSet.filter_backends, filters.OrderingFilter]
    ordering_fields = ["id", "day__work_date", "duration_minutes"]

    def get_queryset(self):
        return visible_entries(self.request.user)

    def result(self, request, *, route, payload, employee_id=None, copy_day=False, status=200):
        result = mutate_time(
            actor=request.user,
            route=route,
            key=request.headers.get("Idempotency-Key"),
            payload=payload,
            employee_id=employee_id,
            copy_day=copy_day,
            correlation_id=request.correlation_id,
        )
        return Response(result, status=status)

    def create_for(self, request, employee_id=None):
        serializer = EntryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        reason = data.pop("reason")
        return self.result(
            request,
            route="employee:create" if employee_id else "self:create",
            payload={"create": [data], "reason": reason},
            employee_id=employee_id,
            status=201,
        )

    @extend_schema(
        request=EntryCreateSerializer,
        parameters=[KEY],
        responses={201: MutationResultSerializer, **ERRORS},
    )
    def create(self, request):
        return self.create_for(request)

    @extend_schema(
        request=EntryCreateSerializer,
        parameters=[KEY],
        responses={201: MutationResultSerializer, **ERRORS},
    )
    def create_for_employee(self, request, employee_id=None):
        return self.create_for(request, employee_id)

    @extend_schema(
        request=EntryUpdateSerializer,
        parameters=[KEY],
        responses={200: MutationResultSerializer, **ERRORS},
    )
    def partial_update(self, request, pk=None):
        from django.shortcuts import get_object_or_404

        entry = get_object_or_404(visible_entries(request.user, include_deleted=True), pk=pk)
        serializer = EntryUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        reason = data.pop("reason")
        return self.result(
            request,
            route="entry:update",
            payload={"update": [{"id": entry.pk, **data}], "reason": reason},
            employee_id=entry.day.employee_id,
        )

    @extend_schema(
        request=EntryDeleteSerializer,
        parameters=[KEY],
        responses={200: MutationResultSerializer, **ERRORS},
    )
    def destroy(self, request, pk=None):
        # A retry after deletion needs the idempotency response, so use the immutable owner.
        from django.shortcuts import get_object_or_404

        entry = get_object_or_404(visible_entries(request.user, include_deleted=True), pk=pk)
        serializer = EntryDeleteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        reason = data.pop("reason")
        return self.result(
            request,
            route="entry:delete",
            payload={"delete": [{"id": entry.pk, **data}], "reason": reason},
            employee_id=entry.day.employee_id,
        )

    def bulk_for(self, request, employee_id=None):
        serializer = BulkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self.result(
            request,
            route="employee:bulk" if employee_id else "self:bulk",
            payload=serializer.validated_data,
            employee_id=employee_id,
        )

    @extend_schema(
        request=BulkSerializer,
        parameters=[KEY],
        responses={200: MutationResultSerializer, **ERRORS},
    )
    @action(detail=False, methods=["post"])
    def bulk(self, request):
        return self.bulk_for(request)

    @extend_schema(
        request=BulkSerializer,
        parameters=[KEY],
        responses={200: MutationResultSerializer, **ERRORS},
    )
    def bulk_for_employee(self, request, employee_id=None):
        return self.bulk_for(request, employee_id)

    def copy_for(self, request, employee_id=None):
        serializer = CopyDaySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self.result(
            request,
            route="employee:copy" if employee_id else "self:copy",
            payload=serializer.validated_data,
            employee_id=employee_id,
            copy_day=True,
        )

    @extend_schema(
        request=CopyDaySerializer,
        parameters=[KEY],
        responses={200: MutationResultSerializer, **ERRORS},
    )
    @action(detail=False, methods=["post"], url_path="copy-day")
    def copy_day(self, request):
        return self.copy_for(request)

    @extend_schema(
        request=CopyDaySerializer,
        parameters=[KEY],
        responses={200: MutationResultSerializer, **ERRORS},
    )
    def copy_for_employee(self, request, employee_id=None):
        return self.copy_for(request, employee_id)

    @extend_schema(
        parameters=[
            OpenApiParameter("work_date", type={"type": "string", "format": "date"}, required=True),
            OpenApiParameter("employee_id", int),
        ],
        responses={200: DaySerializer, **ERRORS},
        filters=False,
    )
    @action(detail=False, methods=["get"])
    def day(self, request):
        from apps.calculations.selectors import read_day

        work_date = serializers.DateField().run_validation(request.query_params.get("work_date"))
        employee_id = request.query_params.get("employee_id")
        if employee_id is not None:
            employee_id = serializers.IntegerField(min_value=1).run_validation(employee_id)
        return Response(read_day(actor=request.user, employee_id=employee_id, work_date=work_date))

    @extend_schema(responses=EntrySerializer(many=True))
    @action(detail=False, methods=["get"])
    def me(self, request):
        queryset = self.filter_queryset(
            self.get_queryset().filter(day__employee__user=request.user)
        )
        return self.get_paginated_response(
            EntrySerializer(self.paginate_queryset(queryset), many=True).data
        )


class TimeEntryPolicyView(APIView):
    permission_classes = [BusinessReadAdminWrite]

    @extend_schema(responses=PolicySerializer)
    def get(self, request):
        return Response(PolicySerializer(TimeEntryPolicy.objects.get(pk=1)).data)

    @extend_schema(request=PolicyUpdateSerializer, responses={200: PolicySerializer, **ERRORS})
    def patch(self, request):
        serializer = PolicyUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        policy = update_policy(
            actor=request.user,
            expected_revision=data.pop("expected_revision"),
            reason=data.pop("reason"),
            values=data,
            correlation_id=request.correlation_id,
        )
        return Response(PolicySerializer(policy).data)
