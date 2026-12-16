"""HTTP/session boundary for SQLAdmin. No product JWT is accepted as admin access."""

import hashlib
import secrets
from ipaddress import ip_address, ip_network

from pydantic import SecretStr
from sqladmin.authentication import AuthenticationBackend
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as FormError
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request
from starlette.responses import PlainTextResponse, RedirectResponse, Response

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.system_admin import SystemAdmin
from app.schemas.ops_admin import OpsLoginIn
from app.services import ops_admin_service

COOKIE_NAME = "playerpro_admin"
MAX_FORM_BYTES = 16 * 1024


def csrf_token(request: Request) -> str:
    if "csrf" not in request.session:
        request.session["csrf"] = secrets.token_urlsafe(32)
    return request.session["csrf"]


def _trusted_tls_proxy(request: Request) -> bool:
    if request.client is None or request.headers.get("x-forwarded-proto") != "https":
        return False
    try:
        return any(
            ip_address(request.client.host) in ip_network(cidr.strip())
            for cidr in settings.public_trusted_proxy_cidrs.split(",")
            if cidr.strip()
        )
    except ValueError:
        return False


async def _check_csrf(request: Request) -> Response | None:
    # Browser forms send Content-Length. Reject streamed/unbounded form uploads.
    try:
        size = int(request.headers.get("content-length", "-1"))
    except ValueError:
        size = -1
    upload = request.url.path == "/admin/athlete-avatar"
    limit = settings.avatar_max_upload_bytes + 64 * 1024 if upload else MAX_FORM_BYTES
    if not 0 <= size <= limit:
        return PlainTextResponse("Форма слишком большая или не указана длина", status_code=413)
    body = await request.body()
    if len(body) > limit:
        return PlainTextResponse("Форма слишком большая", status_code=413)
    try:
        async with request.form(max_files=1) as form:
            supplied = form.get("csrf")
    except FormError:
        return PlainTextResponse("Некорректная форма", status_code=400)
    expected = request.session.get("csrf")
    if not isinstance(supplied, str) or not isinstance(expected, str):
        return PlainTextResponse("Обновите страницу формы", status_code=403)
    if not secrets.compare_digest(supplied, expected):
        return PlainTextResponse("Обновите страницу формы", status_code=403)
    origin = request.headers.get("origin")
    expected_origin = f"{request.url.scheme}://{request.url.netloc}"
    if origin and origin != expected_origin:
        return PlainTextResponse("Недопустимый источник запроса", status_code=403)
    return None


class AdminSecurityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not settings.debug:
            if request.headers.get("host") != "player-pro.ru":
                return Response(status_code=404)
            if _trusted_tls_proxy(request):
                request.scope["scheme"] = "https"
            if request.scope.get("scheme") != "https":
                return PlainTextResponse("Техническая консоль доступна только по HTTPS", status_code=400)
        response = await self._protected_request(request, call_next)
        response.headers.update(
            {
                "Cache-Control": "no-store, private",
                # no-referrer makes Chrome form submissions send Origin: null.
                "Referrer-Policy": "same-origin",
                "X-Frame-Options": "DENY",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "frame-ancestors 'none'; form-action 'self'; base-uri 'self'",
            }
        )
        return response

    async def _protected_request(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if path != "/admin/login" and not path.startswith("/admin/statics/"):
            try:
                async with AsyncSessionLocal() as db:
                    user = await ops_admin_service.current_operator(db, request.session)
            except SQLAlchemyError:
                return PlainTextResponse("Хранилище временно недоступно", status_code=503)
            if user is None:
                request.session.clear()
                return RedirectResponse("/admin/login", status_code=303)
            request.state.ops_user = user
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            error = await _check_csrf(request)
            if error is not None:
                return error
        return await call_next(request)


class OperatorAuthentication(AuthenticationBackend):
    def __init__(self) -> None:
        secret = hashlib.sha256((settings.secret_key + ":system-root-password-v1").encode()).hexdigest()
        self.middlewares = [
            Middleware(
                SessionMiddleware,
                secret_key=secret,
                session_cookie=COOKIE_NAME,
                max_age=ops_admin_service.SESSION_SECONDS,
                same_site="strict",
                https_only=not settings.debug,
                path="/admin",
            ),
            Middleware(AdminSecurityMiddleware),
        ]

    async def login(self, request: Request) -> bool:
        form = await request.form()
        data = OpsLoginIn(
            username=str(form.get("username", "")), password=SecretStr(str(form.get("password", "")))
        )
        async with AsyncSessionLocal() as db:
            session = await ops_admin_service.login(db, data)
        request.session.clear()
        request.session.update(session | {"csrf": secrets.token_urlsafe(32), "jobs": []})
        return True

    async def logout(self, request: Request) -> bool:
        async with AsyncSessionLocal() as db:
            await ops_admin_service.logout(db, request.session)
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        return isinstance(getattr(request.state, "ops_user", None), SystemAdmin)
