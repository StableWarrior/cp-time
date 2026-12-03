from uuid import uuid4


class CorrelationMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Generate server-side: do not trust an arbitrary client-controlled log identifier.
        request.correlation_id = str(uuid4())
        response = self.get_response(request)
        response["X-Correlation-ID"] = request.correlation_id
        response["Cache-Control"] = "no-store"
        return response
