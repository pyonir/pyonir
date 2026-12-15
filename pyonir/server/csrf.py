import secrets
from markupsafe import Markup, escape

from .exceptions import PyonirException


def csrf_token(request, as_html: bool = False):
    token = request.session.get("csrf_token")

    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf_token"] = token
    if as_html:
        return Markup('<input type="hidden" name="_csrf" value="{}">'.format(escape(token)))
    return token

async def validate_csrf(request):
    session_token = request.session.pop("csrf_token", 0)
    if request.method == 'GET': return True

    form = request.params
    submitted_token = form.get("_csrf")

    if not session_token or not submitted_token:
        raise PyonirException(f"CSRF validation failed.CSRF required on all forms", status_code=403)

    if not secrets.compare_digest(session_token, submitted_token):
        raise PyonirException("Invalid CSRF token", status_code=403)
    return True