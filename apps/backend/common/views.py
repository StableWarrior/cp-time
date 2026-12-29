from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from common.calendar import load_calendar
from common.selectors import database_is_ready


class CalendarSerializer(serializers.Serializer):
    years = serializers.ListField(
        child=serializers.IntegerField(), help_text="Годы, для которых есть файлы."
    )
    days_off = serializers.ListField(child=serializers.DateField(), help_text="Нерабочие дни.")
    working_days = serializers.ListField(
        child=serializers.DateField(), help_text="Рабочие дни на месте выходных (переносы)."
    )


class HealthSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["ok", "unavailable"])


class LivenessView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses={200: HealthSerializer}, auth=[], tags=["health"])
    def get(self, request):
        return Response({"status": "ok"})


class ReadinessView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        responses={200: HealthSerializer, 503: HealthSerializer}, auth=[], tags=["health"]
    )
    def get(self, request):
        ready = database_is_ready()
        return Response({"status": "ok" if ready else "unavailable"}, status=200 if ready else 503)


class CalendarView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses={200: CalendarSerializer}, tags=["calendar"])
    def get(self, request):
        return Response(load_calendar())
