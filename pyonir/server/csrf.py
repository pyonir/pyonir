import secrets
from markupsafe import Markup, escape

from .exceptions import PyonirException


def csrf_token(request, as_html: bool = False):
    if 'session' not in request.scope:
        raise PyonirException("Session middleware not available for csrf_token generation.",status_code=403)
    token = request.session.get("csrf_token")

    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    if as_html:
        return Markup('<input type="hidden" name="_csrf" value="{}">'.format(escape(token)))
    return token

def validate_csrf(request) -> bool:
    if request.method.upper() in {"GET", "HEAD", "OPTIONS"}:
        return True

    session = getattr(request, "session", None)

    if session is None:
        raise PyonirException(
            "CSRF validation requires session middleware",
            status_code=500,
        )

    session_token = session.get("csrf_token")
    submitted_token = request.params.get("_csrf")

    if not session_token or not submitted_token:
        raise PyonirException(
            "CSRF validation failed",
            status_code=403,
        )

    if not isinstance(submitted_token, str):
        raise PyonirException(
            "Invalid CSRF token",
            status_code=403,
        )

    if not secrets.compare_digest(
        session_token,
        submitted_token,
    ):
        raise PyonirException(
            "Invalid CSRF token",
            status_code=403,
        )

    return True