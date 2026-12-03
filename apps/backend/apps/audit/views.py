from rest_framework.generics import ListAPIView

from apps.accounts.permissions import IsBusinessAdmin

from .models import AuditLog
from .serializers import AuditLogSerializer


class AuditListView(ListAPIView):
    permission_classes = [IsBusinessAdmin]
    serializer_class = AuditLogSerializer
    queryset = AuditLog.objects.all()
