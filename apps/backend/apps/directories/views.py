from drf_spectacular.utils import extend_schema
from rest_framework import filters, mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.serializers import RevisionSerializer
from common.errors import ErrorSerializer
from common.permissions import BusinessReadAdminWrite

from .selectors import visible_catalog
from .serializers import serializers_for
from .services import change_catalog


class CatalogViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    lookup_value_regex = r"\d+"
    permission_classes = [BusinessReadAdminWrite]
    filter_backends = [
        *viewsets.GenericViewSet.filter_backends,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]
    filterset_fields = ["is_active"]
    ordering_fields = ["id", "updated_at"]

    def get_queryset(self):
        return visible_catalog(self.model, self.request.user)

    def get_serializer_class(self):
        return {
            "create": self.create_serializer,
            "partial_update": self.update_serializer,
            "archive": RevisionSerializer,
            "restore": RevisionSerializer,
        }.get(self.action, self.serializer_class)

    def mutate(self, request, action_name, pk=None):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = dict(serializer.validated_data)
        reason = values.pop("reason")
        revision = values.pop("expected_revision", None)
        obj = change_catalog(
            actor=request.user,
            model=self.model,
            values=values,
            reason=reason,
            pk=pk,
            expected_revision=revision,
            action=action_name,
            correlation_id=request.correlation_id,
        )
        return Response(self.serializer_class(obj).data, status=201 if pk is None else 200)

    def create(self, request):
        return self.mutate(request, "created")

    def partial_update(self, request, pk=None):
        return self.mutate(request, "updated", pk)

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        return self.mutate(request, "archived", pk)

    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        return self.mutate(request, "restored", pk)


def wrap_catalog_method(cls, method_name):
    def wrapped(self, *args, **kwargs):
        return getattr(super(cls, self), method_name)(*args, **kwargs)

    return wrapped


def catalog_viewset(model):
    output, create_input, update_input = serializers_for(model)
    cls = type(
        f"{model.__name__}ViewSet",
        (CatalogViewSet,),
        {
            "model": model,
            "queryset": model.objects.none(),
            "serializer_class": output,
            "create_serializer": create_input,
            "update_serializer": update_input,
            "search_fields": ["last_name", "first_name", "middle_name"]
            if model._meta.model_name == "naturalperson"
            else ["code", "name"],
        },
    )
    # Decorate copies, so concrete schema annotations never leak into sibling resources.
    for method, request in [
        ("create", create_input),
        ("partial_update", update_input),
        ("archive", RevisionSerializer),
        ("restore", RevisionSerializer),
    ]:
        handler = wrap_catalog_method(cls, method)
        original = getattr(CatalogViewSet, method)
        handler.__name__ = method
        handler.__dict__.update(original.__dict__)
        handler.kwargs = dict(getattr(original, "kwargs", {}))
        responses = {
            201 if method == "create" else 200: output,
            **dict.fromkeys([400, 403, 404, 409, 413, 428], ErrorSerializer),
        }
        setattr(cls, method, extend_schema(request=request, responses=responses)(handler))
    return cls
