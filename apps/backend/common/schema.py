from drf_spectacular.openapi import AutoSchema


class RevisionedAutoSchema(AutoSchema):
    """Our DELETE mutations explicitly require a JSON revision, like PATCH does."""

    def _get_request_body(self, direction="request"):
        if self.method != "DELETE":
            return super()._get_request_body(direction)
        serializer = self.get_request_serializer()
        schema, required = self._get_request_for_media_type(serializer, direction)
        if not schema:
            return None
        return {
            "content": {"application/json": {"schema": schema}},
            "required": required,
        }
