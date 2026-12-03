import ipaddress
import math
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import Throttled

from .models import LoginBucket


def client_ip(request):
    value = request.META.get("REMOTE_ADDR", "")
    if settings.AUTH_TRUST_PROXY_IP:
        value = request.META.get("HTTP_X_REAL_IP", value)
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return "unknown"


def reserve_attempt(username, ip):
    """Atomic fixed windows shared by all workers. Successful attempts also count."""
    now = timezone.now()
    seconds = settings.AUTH_LOGIN_WINDOW_SECONDS
    dimensions = [
        ("ip", ip, settings.AUTH_LOGIN_IP_LIMIT),
        ("account", username.casefold(), settings.AUTH_LOGIN_ACCOUNT_LIMIT),
    ]
    wait = 0
    with transaction.atomic():
        # Always IP before account. Refused IPs cannot create unbounded account buckets.
        for dimension, value, limit in dimensions:
            key = salted_hmac(
                "cp_time.login_limit", f"{dimension}:{value}", algorithm="sha256"
            ).hexdigest()
            LoginBucket.objects.get_or_create(key=key, defaults={"window_started_at": now})
            bucket = LoginBucket.objects.select_for_update().get(pk=key)
            expiry = bucket.window_started_at + timedelta(seconds=seconds)
            if now >= expiry:
                bucket.window_started_at = now
                bucket.attempts = 0
                expiry = now + timedelta(seconds=seconds)
            if bucket.attempts >= limit:
                wait = max(1, math.ceil((expiry - now).total_seconds()))
                break
            bucket.attempts += 1
            bucket.save(update_fields=["attempts", "window_started_at"])
    # Raise after commit: already consumed IP budget must not roll back.
    if wait:
        raise Throttled(wait=wait)
