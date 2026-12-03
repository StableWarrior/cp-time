from django_filters import rest_framework as filters

from .models import User
from .roles import Role


class AccountFilter(filters.FilterSet):
    role = filters.ChoiceFilter(field_name="groups__name", choices=Role.choices)
    unlinked = filters.BooleanFilter(field_name="employee", lookup_expr="isnull")

    class Meta:
        model = User
        fields = ["is_active", "role", "unlinked"]
