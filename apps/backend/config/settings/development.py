from .base import *  # noqa: F403

# Local HTTP only. Production does not import these overrides.
DEBUG = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
