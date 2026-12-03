from rest_framework import serializers

from apps.calculations.serializers import RuleMetadataSerializer
from apps.time_entries.serializers import EntrySerializer
from apps.timesheets.models import Timesheet
from common.serializers import StrictSerializer


class MonthlyReportQuerySerializer(StrictSerializer):
    month = serializers.DateField()
    employee_id = serializers.IntegerField(min_value=1, required=False)
    department_id = serializers.IntegerField(min_value=1, required=False)
    status = serializers.ChoiceField(choices=Timesheet.Status.choices, required=False)
    search = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    rate_type_id = serializers.IntegerField(min_value=1, required=False)
    service_id = serializers.IntegerField(
        min_value=0, required=False, help_text="0 — не распределено"
    )
    concessionaire_id = serializers.IntegerField(
        min_value=0, required=False, help_text="0 — не распределено"
    )
    work_type_id = serializers.IntegerField(min_value=1, required=False)
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=20, default=10)

    def validate_month(self, value):
        if value.day != 1:
            raise serializers.ValidationError("Укажите первое число отчётного месяца.")
        return value


class ReportMeasureSerializer(serializers.Serializer):
    minutes = serializers.IntegerField()
    hours = serializers.CharField(
        help_text="Точное представление фактического времени ч:мм, без округления."
    )


class ReportCellSerializer(ReportMeasureSerializer):
    entry_ids = serializers.ListField(child=serializers.IntegerField())


class ReportDaySerializer(serializers.Serializer):
    date = serializers.DateField()
    day = serializers.IntegerField()
    weekday = serializers.IntegerField()
    is_weekend = serializers.BooleanField(
        help_text="Только календарные суббота/воскресенье; не производственный календарь."
    )


class ReportRowSerializer(serializers.Serializer):
    id = serializers.CharField()
    rate_type_id = serializers.IntegerField()
    service_id = serializers.IntegerField(allow_null=True)
    concessionaire_id = serializers.IntegerField(allow_null=True)
    work_type_id = serializers.IntegerField()
    rate_type_name = serializers.CharField()
    service_name = serializers.CharField()
    concessionaire_name = serializers.CharField()
    work_type_name = serializers.CharField()
    rate_code = serializers.CharField(allow_blank=True)
    cells = serializers.ListField(child=ReportCellSerializer(allow_null=True))
    total = ReportMeasureSerializer()


class ReportGroupSerializer(serializers.Serializer):
    id = serializers.CharField()
    employee_id = serializers.IntegerField()
    employee_name = serializers.CharField()
    personnel_number = serializers.CharField()
    timesheet_id = serializers.IntegerField()
    status = serializers.ChoiceField(choices=Timesheet.Status.choices)
    revision = serializers.IntegerField()
    assignment_id = serializers.IntegerField()
    department_id = serializers.IntegerField()
    department_name = serializers.CharField()
    position_name = serializers.CharField()
    cells = serializers.ListField(child=ReportCellSerializer(allow_null=True))
    total = ReportMeasureSerializer()
    rows = ReportRowSerializer(many=True)


class ReportDepartmentTotalSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    total = ReportMeasureSerializer()


class ReportEntrySerializer(EntrySerializer):
    # Sources are already captured API-shaped dictionaries, including immutable snapshots.
    employee_id = serializers.IntegerField()
    work_date = serializers.DateField()


class ReportEmployeeTotalSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    personnel_number = serializers.CharField()
    total = ReportMeasureSerializer()


class MonthlyReportSerializer(serializers.Serializer):
    format_version = serializers.CharField()
    title = serializers.CharField()
    month = serializers.DateField()
    period_id = serializers.IntegerField(allow_null=True)
    period_status = serializers.CharField(allow_null=True)
    closure_id = serializers.IntegerField(allow_null=True)
    source = serializers.ChoiceField(choices=["live", "snapshot"])
    preview = serializers.BooleanField()
    generated_at = serializers.DateTimeField()
    input_hash = serializers.CharField()
    days = ReportDaySerializer(many=True)
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    total = ReportMeasureSerializer()
    daily_totals = ReportMeasureSerializer(many=True)
    department_totals = ReportDepartmentTotalSerializer(many=True)
    employee_totals = ReportEmployeeTotalSerializer(many=True)
    page_total = ReportMeasureSerializer()
    groups = ReportGroupSerializer(many=True)
    entries = ReportEntrySerializer(many=True)


class SummaryQuerySerializer(StrictSerializer):
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    search = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    employee_id = serializers.IntegerField(min_value=1, required=False)
    department_id = serializers.IntegerField(min_value=1, required=False)
    service_id = serializers.IntegerField(min_value=0, required=False)
    concessionaire_id = serializers.IntegerField(min_value=0, required=False)
    work_type_id = serializers.IntegerField(min_value=1, required=False)
    rate_type_id = serializers.IntegerField(min_value=1, required=False)
    grouping = serializers.ChoiceField(choices=["base", "extended"], default="base")
    page = serializers.IntegerField(min_value=1, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=20, default=10)

    def validate(self, data):
        if not 0 <= (data["date_to"] - data["date_from"]).days <= 365:
            raise serializers.ValidationError("Допустим период от 1 до 366 дней.")
        return data


class SummaryAmountsSerializer(serializers.Serializer):
    actual_minutes = serializers.IntegerField()
    actual_hours = serializers.CharField(help_text="Фактическое время ч:мм.")
    weighted_units = serializers.IntegerField(help_text="Целые миллионные доли приведённой минуты.")
    weighted_minutes = serializers.CharField()
    weighted_hours = serializers.CharField(
        help_text="Приведённые десятичные часы, 6 знаков для отображения."
    )


class SummaryRowSerializer(SummaryAmountsSerializer):
    id = serializers.CharField()
    assignment_id = serializers.IntegerField()
    department_id = serializers.IntegerField()
    department_name = serializers.CharField()
    position_name = serializers.CharField()
    service_id = serializers.IntegerField(allow_null=True)
    service_name = serializers.CharField()
    concessionaire_id = serializers.IntegerField(allow_null=True)
    concessionaire_name = serializers.CharField()
    work_type_id = serializers.IntegerField(allow_null=True)
    work_type_name = serializers.CharField(allow_blank=True)
    percent = serializers.CharField()
    entry_ids = serializers.ListField(child=serializers.IntegerField())


class SummaryEmployeeSerializer(serializers.Serializer):
    employee_id = serializers.IntegerField()
    employee_name = serializers.CharField()
    personnel_number = serializers.CharField()
    denominator = SummaryAmountsSerializer()
    selected = SummaryAmountsSerializer()
    selected_percent = serializers.CharField()
    rows = SummaryRowSerializer(many=True)


class SummaryBreakdownSerializer(SummaryAmountsSerializer):
    id = serializers.IntegerField(allow_null=True)
    name = serializers.CharField()
    percent = serializers.CharField()


class SummaryPeriodSerializer(serializers.Serializer):
    month = serializers.DateField()
    period_id = serializers.IntegerField(allow_null=True)
    status = serializers.CharField(allow_null=True)
    closure_id = serializers.IntegerField(allow_null=True)
    input_hash = serializers.CharField()


class SummarySerializer(serializers.Serializer):
    format_version = serializers.CharField()
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    grouping = serializers.ChoiceField(choices=["base", "extended"])
    source = serializers.ChoiceField(choices=["live", "snapshot", "mixed"])
    preview = serializers.BooleanField()
    provisional = serializers.BooleanField()
    rules = RuleMetadataSerializer(many=True)
    periods = SummaryPeriodSerializer(many=True)
    generated_at = serializers.DateTimeField()
    input_hash = serializers.CharField()
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    totals = SummaryAmountsSerializer()
    denominator = SummaryAmountsSerializer()
    breakdowns = serializers.DictField(child=SummaryBreakdownSerializer(many=True))
    employees = SummaryEmployeeSerializer(many=True)


class ExportQuerySerializer(StrictSerializer):
    kind = serializers.ChoiceField(
        choices=["monthly", "summary", "bundle", "one_c"], default="bundle"
    )
    month = serializers.DateField(required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    search = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    employee_id = serializers.IntegerField(min_value=1, required=False)
    department_id = serializers.IntegerField(min_value=1, required=False)
    service_id = serializers.IntegerField(min_value=0, required=False)
    concessionaire_id = serializers.IntegerField(min_value=0, required=False)
    work_type_id = serializers.IntegerField(min_value=1, required=False)
    rate_type_id = serializers.IntegerField(min_value=1, required=False)
    status = serializers.ChoiceField(choices=Timesheet.Status.choices, required=False)
    final = serializers.BooleanField(default=False)

    def validate(self, data):
        if data["kind"] in {"monthly", "bundle", "one_c"}:
            if "month" not in data or data["month"].day != 1:
                raise serializers.ValidationError({"month": "Укажите первое число месяца."})
            if "date_from" in data or "date_to" in data:
                raise serializers.ValidationError("Для табеля укажите только месяц.")
        else:
            if "month" in data or "status" in data:
                raise serializers.ValidationError(
                    "Для свода укажите диапазон дат без статуса табеля."
                )
            if "date_from" not in data or "date_to" not in data:
                raise serializers.ValidationError("Укажите начало и конец периода.")
            if not 0 <= (data["date_to"] - data["date_from"]).days <= 365:
                raise serializers.ValidationError("Допустим период от 1 до 366 дней.")
        return data
