from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from common.errors import ErrorSerializer
from common.permissions import BusinessReadAdminWrite

from .examples import rule_examples
from .models import CalculationRuleVersion
from .selectors import preview
from .serializers import (
    PreviewQuerySerializer,
    PreviewSerializer,
    RuleApprovalSerializer,
    RuleCreateSerializer,
    RuleExampleSerializer,
    RuleSerializer,
)
from .services import approve_rule, create_rule


class RuleViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [BusinessReadAdminWrite]
    lookup_value_regex = r"\d+"
    queryset = CalculationRuleVersion.objects.all()
    serializer_class = RuleSerializer

    @extend_schema(responses=RuleExampleSerializer(many=True), filters=False)
    @action(detail=True, methods=["get"], pagination_class=None)
    def examples(self, request, pk=None):
        return Response(RuleExampleSerializer(rule_examples(self.get_object()), many=True).data)

    @extend_schema(
        request=RuleCreateSerializer,
        responses={201: RuleSerializer, 400: ErrorSerializer, 403: ErrorSerializer},
    )
    def create(self, request):
        serializer = RuleCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rule = create_rule(
            actor=request.user, correlation_id=request.correlation_id, **serializer.validated_data
        )
        return Response(RuleSerializer(rule).data, status=201)

    @extend_schema(
        request=RuleApprovalSerializer,
        responses={
            200: RuleSerializer,
            400: ErrorSerializer,
            403: ErrorSerializer,
            404: ErrorSerializer,
            409: ErrorSerializer,
        },
    )
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        serializer = RuleApprovalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rule = approve_rule(
            actor=request.user,
            pk=pk,
            correlation_id=request.correlation_id,
            **serializer.validated_data,
        )
        return Response(RuleSerializer(rule).data)


class PreviewView(APIView):
    permission_classes = [BusinessReadAdminWrite]

    @extend_schema(
        parameters=[PreviewQuerySerializer],
        responses={
            200: PreviewSerializer,
            400: ErrorSerializer,
            403: ErrorSerializer,
            404: ErrorSerializer,
            409: ErrorSerializer,
        },
    )
    def get(self, request):
        serializer = PreviewQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return Response(preview(actor=request.user, **serializer.validated_data))
