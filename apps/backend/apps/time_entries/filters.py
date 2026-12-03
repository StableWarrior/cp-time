from django_filters import rest_framework as filters

from .models import TimeEntry


class EntryFilter(filters.FilterSet):
    employee_id = filters.NumberFilter(field_name="day__employee_id")
    work_date = filters.DateFilter(field_name="day__work_date")
    date_from = filters.DateFilter(field_name="day__work_date", lookup_expr="gte")
    date_to = filters.DateFilter(field_name="day__work_date", lookup_expr="lte")

    class Meta:
        model = TimeEntry
        fields = [
            "employee_id",
            "work_date",
            "date_from",
            "date_to",
            "timesheet_id",
            "service_id",
            "concessionaire_id",
            "work_type_id",
            "rate_type_id",
        ]
