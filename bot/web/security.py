"""Bounded rate limiting and opt-in server-side bot challenge for public forms."""
from functools import lru_cache
from ipaddress import ip_address, ip_network
from time import monotonic
from urllib.parse import urlsplit

from aiohttp import ClientSession, ClientTimeout, web

from bot.config import get_settings

MAX_RATE_KEYS = 10000
MAX_RATE_WINDOW = 3600
TURNSTILE_HEADER = "X-Altcam-Turnstile"
TURNSTILE_ACTION = "altcam_lead"
TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


@lru_cache(maxsize=8)
def _trusted_networks(value: str):
    try:
        networks = tuple(ip_network(part.strip(), strict=False) for part in value.split(",") if part.strip())
    except ValueError:
        return ()
    # Never allow an entire address family to assert arbitrary client IPs.
    return tuple(net for net in networks if net.prefixlen > 0)


def client_ip(request) -> str:
    """Use forwarded addresses only when the socket peer is configured as trusted."""
    try:
        peer = ip_address(request.remote or "")
    except ValueError:
        return "unknown"
    trusted = _trusted_networks(get_settings().trusted_proxy_cidrs)
    def is_trusted(addr):
        return any(addr in net for net in trusted)
    if not is_trusted(peer):
        return str(peer)
    forwarded = getattr(request, "headers", {}).get("X-Forwarded-For", "")
    if len(forwarded) > 1024:
        return str(peer)
    try:
        chain = [ip_address(part.strip()) for part in forwarded.split(",") if part.strip()]
    except ValueError:
        return str(peer)
    if len(chain) > 16:
        return str(peer)
    # A client can supply arbitrary addresses to the left. Stop at the first
    # untrusted hop, walking from our trusted ingress toward the client.
    return str(next((hop for hop in reversed(chain) if not is_trusted(hop)), peer))


def rate_limited(request, scope: str, limit: int, window: int = 60) -> bool:
    store = request.app["rate_limits"]
    key = f"{scope}:{client_ip(request)}"
    now = monotonic()
    if key not in store and len(store) >= MAX_RATE_KEYS:
        for old_key, stamps in list(store.items()):
            if not stamps or now - stamps[-1] >= MAX_RATE_WINDOW:
                store.pop(old_key, None)
        if len(store) >= MAX_RATE_KEYS:
            return True
    attempts = [stamp for stamp in store.get(key, []) if now - stamp < window]
    if len(attempts) >= limit:
        store[key] = attempts
        return True
    store[key] = attempts + [now]
    return False


def valid_website_honeypot(payload):
    if not isinstance(payload, dict):
        return False
    value = payload.get("website", "")
    return isinstance(value, str) and len(value) <= 200 and not value.strip()


async def verify_turnstile(token: str, secret: str, hostnames: set[str]) -> bool:
    # Don't include tokens, secrets or upstream response content in exceptions/logs.
    try:
        async with ClientSession(timeout=ClientTimeout(total=8)) as session:
            async with session.post(TURNSTILE_VERIFY_URL, data={"secret": secret, "response": token}) as resp:
                if resp.status != 200:
                    return False
                data = await resp.json()
                return (isinstance(data, dict) and data.get("success") is True
                        and data.get("action") == TURNSTILE_ACTION
                        and str(data.get("hostname", "")).lower() in hostnames)
    except Exception:
        return False


async def public_form_gate(request, headers: dict[str, str]):
    """Compatible default; activate mandatory Turnstile only after the UI is deployed."""
    origin = getattr(request, "headers", {}).get("Origin")
    # CORS alone stops reading responses, not every cross-site write.
    if origin and origin != headers["Access-Control-Allow-Origin"]:
        return web.json_response({"ok": False, "error": "invalid_origin"}, status=403, headers=headers)
    # Public lead consumers already use JSON. No untrusted multipart/file intake.
    media_type = getattr(request, "content_type", "application/json")
    if media_type != "application/json":
        return web.json_response({"ok": False, "error": "unsupported_media_type"}, status=415, headers=headers)
    settings = get_settings()
    if not settings.lead_turnstile_required:
        return None
    if not settings.lead_turnstile_sitekey or not settings.lead_turnstile_secret:
        return web.json_response({"ok": False, "error": "challenge_unavailable"}, status=503, headers=headers)
    token = getattr(request, "headers", {}).get(TURNSTILE_HEADER, "")
    hostnames = {"alt-cam.net.ua", "www.alt-cam.net.ua", "oficeit-pixel.github.io"}
    configured = urlsplit(settings.site_public_origin).hostname
    if configured:
        hostnames.add(configured.lower())
    if not isinstance(token, str) or not 0 < len(token) <= 2048 or not await verify_turnstile(
        token, settings.lead_turnstile_secret, hostnames
    ):
        return web.json_response({"ok": False, "error": "challenge_required",
                                  "sitekey": settings.lead_turnstile_sitekey}, status=403, headers=headers)
    return None


def apply_response_headers(request, response):
    # Render serves JSON API only; no JS/styles are needed on the API origin.
    # This cannot configure the independent GitHub Pages frontend's HTTP headers.
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; object-src 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    if request.secure or request.headers.get("X-Forwarded-Proto") == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.path in {"/site-lead", "/api/lead", "/api/orders"} or request.path.startswith(("/api/admin/", "/api/web-chat/", "/api/ai/")):
        response.headers["Cache-Control"] = "no-store"
    return response
