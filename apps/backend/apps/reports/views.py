from django.http import HttpResponse
from django.utils.http import content_disposition_header
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from common.errors import ErrorSerializer
from common.permissions import BusinessUser

from .selectors import monthly_report
from .serializers import (
    ExportQuerySerializer,
    MonthlyReportQuerySerializer,
    MonthlyReportSerializer,
    SummaryQuerySerializer,
    SummarySerializer,
)
from .services import export_xlsx
from .summary import summary_report


class MonthlyReportView(APIView):
    permission_classes = [BusinessUser]

    @extend_schema(
        parameters=[MonthlyReportQuerySerializer],
        responses={
            200: MonthlyReportSerializer,
            **dict.fromkeys([400, 403, 404, 409], ErrorSerializer),
        },
    )
    def get(self, request):
        query = MonthlyReportQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        result = monthly_report(actor=request.user, **query.validated_data)
        response = Response(MonthlyReportSerializer(result).data)
        response["Cache-Control"] = "private, no-store"
        return response


class SummaryView(APIView):
    permission_classes = [BusinessUser]

    @extend_schema(
        parameters=[SummaryQuerySerializer],
        responses={200: SummarySerializer, **dict.fromkeys([400, 403, 404, 409], ErrorSerializer)},
    )
    def get(self, request):
        query = SummaryQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        return Response(
            SummarySerializer(summary_report(actor=request.user, **query.validated_data)).data
        )


class ExportXlsxView(APIView):
    permission_classes = [BusinessUser]

    @extend_schema(
        request=ExportQuerySerializer,
        responses={
            (
                200,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ): OpenApiTypes.BINARY,
            **dict.fromkeys([400, 403, 404, 409], ErrorSerializer),
        },
    )
    def post(self, request):
        query = ExportQuerySerializer(data=request.data)
        query.is_valid(raise_exception=True)
        data, filename, export_id, digest, file_hash = export_xlsx(
            actor=request.user,
            correlation_id=request.correlation_id,
            **query.validated_data,
        )
        response = HttpResponse(
            data,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = content_disposition_header(True, filename)
        response["X-Export-ID"] = export_id
        response["X-Report-Hash"] = digest
        response["X-File-SHA256"] = file_hash
        return response
