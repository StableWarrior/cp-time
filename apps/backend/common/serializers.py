from rest_framework import serializers


class StrictSerializer(serializers.Serializer):
    """Reject unknown input instead of silently accepting privilege/ownership fields."""

    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = set(data) - set(self.fields)
            if unknown:
                raise serializers.ValidationError({key: ["Неизвестное поле."] for key in unknown})
        return super().to_internal_value(data)
