from slowapi import Limiter
from slowapi.util import get_remote_address

from web.config import settings


def _client_ip(request) -> str:
    """Return the rate-limit key for the request.

    If the request's direct peer is a trusted proxy (configured via
    settings.trusted_proxies), trust the left-most IP in the X-Forwarded-For
    header. Otherwise, fall back to the raw peer address — preventing
    untrusted clients from spoofing their identity via X-Forwarded-For.
    """
    peer = get_remote_address(request)
    if settings.trusted_proxies and peer in settings.trusted_proxies:
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            return xff.split(",")[0].strip()
    return peer


limiter = Limiter(key_func=_client_ip)
