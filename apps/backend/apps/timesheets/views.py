from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import filters, mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.accounts.roles import Role, roles_for
from apps.accounts.serializers import RevisionSerializer
from common.errors import ErrorSerializer
from common.permissions import BusinessUser

from . import workflow
from .filters import TimesheetFilter
from .management import approver_options, period_readiness
from .models import ReportingPeriod
from .review import sheet_review
from .review_serializers import (
    ApprovalQueueSerializer,
    ReviewQuerySerializer,
    SheetReviewSerializer,
)
from .selectors import visible_timesheets
from .serializers import (
    ApproverOptionSerializer,
    AssignApproverSerializer,
    BulkApprovalSerializer,
    DecisionSerializer,
    PeriodCreateSerializer,
    PeriodReadinessSerializer,
    PeriodSerializer,
    SnapshotSerializer,
    TimesheetSerializer,
    TransitionSerializer,
)
from .services import create_period

ERRORS = dict.fromkeys([400, 403, 404, 409, 428], ErrorSerializer)


class PeriodViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [BusinessUser]
    lookup_value_regex = r"\d+"
    queryset = ReportingPeriod.objects.all()
    serializer_class = PeriodSerializer
    filterset_fields = ["month", "status"]

    @extend_schema(responses={200: PeriodReadinessSerializer, **ERRORS}, filters=False)
    @action(detail=True, methods=["get"])
    def readiness(self, request, pk=None):
        return Response(PeriodReadinessSerializer(period_readiness(actor=request.user, pk=pk)).data)

    @extend_schema(
        request=PeriodCreateSerializer,
        responses={201: PeriodSerializer, 400: ErrorSerializer, 403: ErrorSerializer},
    )
    def create(self, request):
        serializer = PeriodCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        period = create_period(
            actor=request.user, correlation_id=request.correlation_id, **serializer.validated_data
        )
        return Response(PeriodSerializer(period).data, status=201)

    def period_action(self, request, operation, pk):
        serializer = RevisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        period = operation(
            actor=request.user,
            pk=pk,
            correlation_id=request.correlation_id,
            **serializer.validated_data,
        )
        return Response(PeriodSerializer(period).data)

    @extend_schema(request=RevisionSerializer, responses={200: PeriodSerializer, **ERRORS})
    @action(detail=True, methods=["post"])
    def prepare(self, request, pk=None):
        return self.period_action(request, workflow.prepare_period, pk)

    @extend_schema(request=RevisionSerializer, responses={200: PeriodSerializer, **ERRORS})
    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        return self.period_action(request, workflow.close_period, pk)

    @extend_schema(request=RevisionSerializer, responses={200: PeriodSerializer, **ERRORS})
    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        return self.period_action(request, workflow.reopen_period, pk)


class TimesheetViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [BusinessUser]
    lookup_value_regex = r"\d+"
    serializer_class = TimesheetSerializer
    filterset_class = TimesheetFilter
    filter_backends = [*viewsets.GenericViewSet.filter_backends, filters.SearchFilter]
    search_fields = [
        "employee__person__last_name",
        "employee__person__first_name",
        "employee__person__middle_name",
        "employee__personnel_number",
    ]

    def get_queryset(self):
        return visible_timesheets(self.request.user)

    @extend_schema(
        parameters=[OpenApiParameter("search", type=str)],
        responses=ApproverOptionSerializer(many=True),
        filters=False,
    )
    @action(detail=True, methods=["get"])
    def approvers(self, request, pk=None):
        options = approver_options(
            actor=request.user, pk=pk, search=request.query_params.get("search", "")[:150]
        )
        return self.get_paginated_response(
            ApproverOptionSerializer(self.paginate_queryset(options), many=True).data
        )

    @extend_schema(responses=ApprovalQueueSerializer(many=True))
    @action(
        detail=False,
        methods=["get"],
        url_path="approval-queue",
        serializer_class=ApprovalQueueSerializer,
    )
    def approval_queue(self, request):
        if not roles_for(request.user) & {Role.MANAGER, Role.ADMIN}:
            raise PermissionDenied()
        rows = self.filter_queryset(self.get_queryset()).order_by(
            "period__month", "submitted_at", "id"
        )
        return self.get_paginated_response(
            self.get_serializer(self.paginate_queryset(rows), many=True).data
        )

    @extend_schema(
        parameters=[ReviewQuerySerializer],
        responses={200: SheetReviewSerializer, **ERRORS},
        filters=False,
    )
    @action(detail=True, methods=["get"])
    def review(self, request, pk=None):
        query = ReviewQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        result = sheet_review(actor=request.user, pk=pk, **query.validated_data)
        return Response(SheetReviewSerializer(result).data)

    def sheet_action(self, request, pk, decision, serializer_class):
        serializer = serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        sheets = workflow.transition(
            actor=request.user,
            requests=[{"id": int(pk), "expected_revision": data.pop("expected_revision")}],
            action=decision,
            correlation_id=request.correlation_id,
            **data,
        )
        return Response(TimesheetSerializer(sheets[0]).data)

    @extend_schema(request=AssignApproverSerializer, responses={200: TimesheetSerializer, **ERRORS})
    @action(detail=True, methods=["post"], url_path="set-approver")
    def set_approver(self, request, pk=None):
        return self.sheet_action(request, pk, "ASSIGNED", AssignApproverSerializer)

    @extend_schema(request=TransitionSerializer, responses={200: TimesheetSerializer, **ERRORS})
    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        return self.sheet_action(request, pk, "SUBMITTED", TransitionSerializer)

    @extend_schema(request=TransitionSerializer, responses={200: TimesheetSerializer, **ERRORS})
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self.sheet_action(request, pk, "APPROVED", TransitionSerializer)

    @extend_schema(request=RevisionSerializer, responses={200: TimesheetSerializer, **ERRORS})
    @action(detail=True, methods=["post"], url_path="return")
    def return_sheet(self, request, pk=None):
        return self.sheet_action(request, pk, "RETURNED", RevisionSerializer)

    @extend_schema(
        request=BulkApprovalSerializer, responses={200: TimesheetSerializer(many=True), **ERRORS}
    )
    @action(detail=False, methods=["post"], url_path="bulk-approve")
    def bulk_approve(self, request):
        serializer = BulkApprovalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        sheets = workflow.transition(
            actor=request.user,
            requests=data["items"],
            action="APPROVED",
            reason=data["reason"],
            correlation_id=request.correlation_id,
        )
        return Response(TimesheetSerializer(sheets, many=True).data)

    @extend_schema(responses=DecisionSerializer(many=True))
    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        rows = self.get_object().decisions.all()
        return self.get_paginated_response(
            DecisionSerializer(self.paginate_queryset(rows), many=True).data
        )


class SnapshotViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [BusinessUser]
    lookup_value_regex = r"\d+"
    serializer_class = SnapshotSerializer
    filterset_fields = ["timesheet_id", "closure_id"]

    def get_queryset(self):
        from .selectors import visible_snapshots

        return visible_snapshots(self.request.user)
