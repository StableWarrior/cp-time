from django_filters import rest_framework as filters

from .models import Timesheet


class TimesheetFilter(filters.FilterSet):
    month = filters.DateFilter(field_name="period__month")
    assigned_to_me = filters.BooleanFilter(method="filter_assigned")

    def filter_assigned(self, queryset, name, value):
        return queryset.filter(approver=self.request.user) if value else queryset

    class Meta:
        model = Timesheet
        fields = ["employee_id", "period_id", "status", "month", "assigned_to_me"]
