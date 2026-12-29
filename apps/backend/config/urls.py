from django.urls import include, path
from rest_framework.routers import SimpleRouter

from apps.accounts.views import UserViewSet
from apps.audit.views import AuditListView
from apps.calculations.views import PreviewView, RuleViewSet
from apps.departments.models import Department
from apps.directories.models import Concessionaire, Position, RateType, Service, WorkType
from apps.directories.views import catalog_viewset
from apps.employees.models import NaturalPerson, WorkSchedule
from apps.employees.views import EmployeeViewSet
from apps.reports.views import ExportXlsxView, MonthlyReportView, SummaryView
from apps.time_entries.views import TimeEntryPolicyView, TimeEntryViewSet
from apps.timesheets.views import PeriodViewSet, SnapshotViewSet, TimesheetViewSet
from common.views import CalendarView, LivenessView, ReadinessView

router = SimpleRouter()
router.register("users", UserViewSet, basename="user")
router.register("employees", EmployeeViewSet, basename="employee")
router.register("time-entries", TimeEntryViewSet, basename="time-entry")
router.register("periods", PeriodViewSet, basename="period")
router.register("timesheets", TimesheetViewSet, basename="timesheet")
router.register("calculation-snapshots", SnapshotViewSet, basename="calculation-snapshot")
router.register("calculation-rules", RuleViewSet, basename="calculation-rule")
for route, model in [
    ("people", NaturalPerson),
    ("departments", Department),
    ("positions", Position),
    ("work-schedules", WorkSchedule),
    ("directories/services", Service),
    ("directories/concessionaires", Concessionaire),
    ("directories/work-types", WorkType),
    ("directories/rate-types", RateType),
]:
    router.register(route, catalog_viewset(model), basename=model._meta.model_name)

handler404 = "common.errors.not_found"
handler500 = "common.errors.server_error"

urlpatterns = [
    path("api/v1/reports/export-xlsx/", ExportXlsxView.as_view()),
    path("api/v1/calendar/", CalendarView.as_view()),
    path("api/v1/reports/monthly/", MonthlyReportView.as_view()),
    path("api/v1/reports/summary/", SummaryView.as_view()),
    path("api/v1/calculations/preview/", PreviewView.as_view()),
    path(
        "api/v1/employees/<int:employee_id>/time-entries/",
        TimeEntryViewSet.as_view({"post": "create_for_employee"}),
    ),
    path(
        "api/v1/employees/<int:employee_id>/time-entries/bulk/",
        TimeEntryViewSet.as_view({"post": "bulk_for_employee"}),
    ),
    path(
        "api/v1/employees/<int:employee_id>/time-entries/copy-day/",
        TimeEntryViewSet.as_view({"post": "copy_for_employee"}),
    ),
    path("api/v1/time-entry-settings/", TimeEntryPolicyView.as_view()),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/", include(router.urls)),
    path("api/v1/audit/", AuditListView.as_view()),
    path("api/v1/health/live/", LivenessView.as_view(), name="health-live"),
    path("api/v1/health/ready/", ReadinessView.as_view(), name="health-ready"),
]
