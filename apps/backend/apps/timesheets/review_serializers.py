from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.calculations.serializers import PreviewSerializer
from apps.time_entries.serializers import DaySerializer, EntrySerializer

from .review import department_names, review_access
from .serializers import TimesheetSerializer


class ReviewAccessSerializer(serializers.Serializer):
    can_approve = serializers.BooleanField()
    can_return = serializers.BooleanField()
    reason = serializers.CharField(allow_blank=True)


class ApprovalQueueSerializer(TimesheetSerializer):
    access = serializers.SerializerMethodField()
    department_names = serializers.SerializerMethodField()

    @extend_schema_field(ReviewAccessSerializer)
    def get_access(self, sheet):
        return review_access(self.context["request"].user, sheet)

    def get_department_names(self, sheet) -> list[str]:
        return department_names(sheet)

    class Meta(TimesheetSerializer.Meta):
        fields = [*TimesheetSerializer.Meta.fields, "access", "department_names"]


class ReviewEntriesSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    page = serializers.IntegerField()
    page_size = serializers.IntegerField()
    results = EntrySerializer(many=True)


class SheetReviewSerializer(serializers.Serializer):
    timesheet = TimesheetSerializer()
    access = ReviewAccessSerializer()
    department_names = serializers.ListField(child=serializers.CharField())
    calculation = PreviewSerializer()
    days = DaySerializer(many=True)
    entries = ReviewEntriesSerializer()


class ReviewQuerySerializer(serializers.Serializer):
    page = serializers.IntegerField(min_value=1, default=1)
