from io import BytesIO

from django.conf import settings
from rest_framework.parsers import JSONParser


class BoundedJSONParser(JSONParser):
    def parse(self, stream, media_type=None, parser_context=None):
        limit = settings.DATA_UPLOAD_MAX_MEMORY_SIZE
        payload = stream.read(limit + 1)
        if len(payload) > limit:
            # The shared handler imports DRF views, which load parser settings at startup.
            from .errors import RequestTooLarge

            raise RequestTooLarge()
        return super().parse(BytesIO(payload), media_type=media_type, parser_context=parser_context)
