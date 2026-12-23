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
from .models import ReportingPeriod, Timesheet
from .review import sheet_review
from .review_serializers import (
    ApprovalQueueSerializer,
    ReviewQuerySerializer,
    SheetReviewSerializer,
)
from .selectors import visible_timesheets
from .serializers import (
    ApproverOptionSerializer,
    AssignAndSubmitSerializer,
    AssignApproverSerializer,
    BulkApprovalSerializer,
    BulkApproverAssignSerializer,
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

    @action(detail=False, methods=["get"], url_path="by-department")
    def by_department(self, request):
        from datetime import datetime

        from django.db.models import Q
        from django.shortcuts import get_object_or_404
        from rest_framework.exceptions import ValidationError

        month_str = request.query_params.get("month")
        if not month_str:
            raise ValidationError("Укажите месяц")
        try:
            month_date = datetime.fromisoformat(month_str).replace(day=1)
        except ValueError:
            raise ValidationError("Неверный формат месяца") from None

        period = get_object_or_404(ReportingPeriod.objects.all(), month=month_date)

        timesheets = (
            Timesheet.objects.filter(period=period)
            .select_related(
                "employee__person",
            )
            .prefetch_related("employee__assignments__department")
        )

        dept_map = {}
        for ts in timesheets:
            assignments = (
                ts.employee.assignments.filter(valid_from__lte=period.end_date)
                .filter(Q(valid_to__isnull=True) | Q(valid_to__gt=period.month))
                .order_by("-valid_from")
            )

            dept_name = "Не назначен"
            dept_id = None
            if assignments.exists():
                latest = assignments.first()
                dept_name = latest.department_name_snapshot or latest.department.name
                dept_id = latest.department_id

            if dept_id not in dept_map:
                dept_map[dept_id] = {
                    "id": dept_id,
                    "name": dept_name,
                    "timesheets": [],
                }
            dept_map[dept_id]["timesheets"].append(
                {
                    "id": ts.id,
                    "employee_id": ts.employee_id,
                    "employee_name": ts.employee.person.full_name,
                    "personnel_number": ts.employee.personnel_number,
                    "month": str(ts.period.month),
                    "status": ts.status,
                    "revision": ts.revision,
                    "approver_id": ts.approver_id,
                }
            )

        return Response({"departments": list(dept_map.values())})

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

    @extend_schema(
        request=AssignAndSubmitSerializer, responses={200: TimesheetSerializer, **ERRORS}
    )
    @action(detail=True, methods=["post"], url_path="assign-and-submit")
    def assign_and_submit(self, request, pk=None):
        return self.sheet_action(request, pk, "ASSIGN_AND_SUBMIT", AssignAndSubmitSerializer)

    @extend_schema(request=TransitionSerializer, responses={200: TimesheetSerializer, **ERRORS})
    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        return self.sheet_action(request, pk, "SUBMITTED", TransitionSerializer)

    @extend_schema(request=TransitionSerializer, responses={200: TimesheetSerializer, **ERRORS})
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self.sheet_action(request, pk, "APPROVED", TransitionSerializer)

    @extend_schema(request=TransitionSerializer, responses={200: TimesheetSerializer, **ERRORS})
    @action(detail=True, methods=["post"], url_path="approve-direct")
    def approve_direct(self, request, pk=None):
        return self.sheet_action(request, pk, "APPROVED_DIRECT", TransitionSerializer)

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

    @extend_schema(
        request=BulkApprovalSerializer, responses={200: TimesheetSerializer(many=True), **ERRORS}
    )
    @action(detail=False, methods=["post"], url_path="bulk-approve-direct")
    def bulk_approve_direct(self, request):
        serializer = BulkApprovalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        sheets = workflow.transition(
            actor=request.user,
            requests=data["items"],
            action="APPROVED_DIRECT",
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

    @extend_schema(
        request=BulkApproverAssignSerializer,
        responses={200: TimesheetSerializer(many=True), 400: ErrorSerializer},
    )
    @action(detail=False, methods=["post"], url_path="bulk-set-approver")
    def bulk_set_approver(self, request):
        from django.db.models import Q
        from django.shortcuts import get_object_or_404

        from apps.employees.models import EmployeeAssignmentHistory

        serializer = BulkApproverAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        month_date = data["month"]
        period = get_object_or_404(ReportingPeriod.objects.all(), month=month_date)

        dept_id = data["department_id"]
        approver_id = data["approver_id"]
        reason = data["reason"]
        correlation_id = request.correlation_id

        employee_ids = (
            EmployeeAssignmentHistory.objects.filter(
                department_id=dept_id,
                valid_from__lte=period.end_date,
            )
            .filter(Q(valid_to__isnull=True) | Q(valid_to__gt=period.month))
            .values_list("employee_id", flat=True)
        )

        sheets = Timesheet.objects.filter(
            period=period,
            employee_id__in=employee_ids,
        ).select_related("employee__person")

        results = []
        for sheet in sheets:
            try:
                sheets_updated = workflow.transition(
                    actor=request.user,
                    requests=[{"id": sheet.id, "expected_revision": sheet.revision}],
                    action="ASSIGNED",
                    approver_id=approver_id,
                    reason=reason,
                    correlation_id=correlation_id,
                )
                if sheets_updated:
                    results.append(TimesheetSerializer(sheets_updated[0]).data)
            except Exception:
                continue

        return Response(TimesheetSerializer(results, many=True).data)

    @extend_schema(
        request=BulkApproverAssignSerializer,
        responses={200: TimesheetSerializer(many=True), 400: ErrorSerializer},
    )
    @action(detail=False, methods=["post"], url_path="bulk-assign-and-submit")
    def bulk_assign_and_submit(self, request):
        from django.db.models import Q
        from django.shortcuts import get_object_or_404

        from apps.employees.models import EmployeeAssignmentHistory

        serializer = BulkApproverAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        month_date = data["month"]
        period = get_object_or_404(ReportingPeriod.objects.all(), month=month_date)

        dept_id = data["department_id"]
        approver_id = data["approver_id"]
        reason = data["reason"]
        correlation_id = request.correlation_id

        employee_ids = (
            EmployeeAssignmentHistory.objects.filter(
                department_id=dept_id,
                valid_from__lte=period.end_date,
            )
            .filter(Q(valid_to__isnull=True) | Q(valid_to__gt=period.month))
            .values_list("employee_id", flat=True)
        )

        sheets = Timesheet.objects.filter(
            period=period,
            employee_id__in=employee_ids,
        ).select_related("employee__person")

        results = []
        for sheet in sheets:
            try:
                sheets_updated = workflow.transition(
                    actor=request.user,
                    requests=[{"id": sheet.id, "expected_revision": sheet.revision}],
                    action="ASSIGN_AND_SUBMIT",
                    approver_id=approver_id,
                    reason=reason,
                    correlation_id=correlation_id,
                )
                if sheets_updated:
                    results.append(TimesheetSerializer(sheets_updated[0]).data)
            except Exception:
                continue

        return Response(TimesheetSerializer(results, many=True).data)


class SnapshotViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [BusinessUser]
    lookup_value_regex = r"\d+"
    serializer_class = SnapshotSerializer
    filterset_fields = ["timesheet_id", "closure_id"]

    def get_queryset(self):
        from .selectors import visible_snapshots

        return visible_snapshots(self.request.user)
