"""SQLAdmin adapter: HTML forms -> validated schemas -> existing services."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import ValidationError
from redis.exceptions import RedisError
from sqladmin import Admin, BaseView, expose
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker
from starlette.datastructures import UploadFile
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.routing import Route

from app.admin.auth import OperatorAuthentication, csrf_token
from app.admin.views import METADATA_VIEWS
from app.config import settings
from app.core import authz
from app.core.public_requests import limit_public_request
from app.database import AsyncSessionLocal, engine
from app.models.enums import GlobalRole, TeamRole
from app.schemas.ops_admin import OpsAvatarIn, OpsInvitationIn, OpsRecalcIn
from app.services import avatar_service
from app.services import ops_admin_service as service


class OperatorAdmin(Admin):
    async def login(self, request: Request) -> Response:
        context = {"csrf": csrf_token(request)}
        code = 200
        if request.method == "POST":
            try:
                context.update(await self._login_submission(request))
                if context.get("authenticated"):
                    return RedirectResponse("/admin/", status_code=303)
            except (HTTPException, ValidationError, RedisError, SQLAlchemyError) as exc:
                code = (
                    exc.status_code
                    if isinstance(exc, HTTPException)
                    else 422
                    if isinstance(exc, ValidationError)
                    else 503
                )
                context["error"] = {
                    429: "Слишком много попыток. Попробуйте позже.",
                    503: "Вход временно недоступен. Попробуйте позже.",
                }.get(code, "Неверный логин или пароль.")
        return await self.templates.TemplateResponse(request, "login.html", context, status_code=code)

    async def _login_submission(self, request: Request) -> dict:
        await limit_public_request(request, "ops-login")
        return {"authenticated": await self.authentication_backend.login(request)}

    async def logout(self, request: Request) -> Response:
        if request.method == "GET":
            return await self.templates.TemplateResponse(
                request, "logout.html", {"csrf": csrf_token(request)}
            )
        try:
            await self.authentication_backend.logout(request)
        except SQLAlchemyError:
            return await self.templates.TemplateResponse(
                request,
                "operation_error.html",
                {"message": "Не удалось отозвать сессию. Повторите выход."},
                status_code=503,
            )
        return RedirectResponse("/admin/login", status_code=303)

    async def index(self, request: Request) -> Response:
        return await self.templates.TemplateResponse(request, "index.html", {"title": "Техническая консоль"})


def _invitation_form(form: dict) -> OpsInvitationIn:
    role = TeamRole(form.get("team_role", "athlete"))
    return OpsInvitationIn(
        org_id=form.get("org_id", ""),
        identifier=form.get("identifier", ""),
        team_ids=[form.get("team_id", "")],
        team_role=role,
        global_role=GlobalRole.player if role == TeamRole.athlete else GlobalRole.staff,
        confirm=form.get("confirm", ""),
    )


class OperationsView(BaseView):
    name = "Действия"
    icon = "fa-solid fa-gears"

    @expose("/operations", methods=["GET", "POST"])
    async def operations(self, request: Request) -> Response:
        if request.method == "POST":
            return await self._submit(request)
        async with AsyncSessionLocal() as db:
            choices = await service.operation_choices(db, request.state.ops_user)
        return await self.templates.TemplateResponse(
            request,
            "operations.html",
            {
                "title": "Действия",
                "csrf": csrf_token(request),
                **choices,
                "today": datetime.now(UTC).date().isoformat(),
                "jobs": request.session.get("jobs", []),
                "invited": request.query_params.get("invited") == "1",
            },
        )

    async def _submit(self, request: Request) -> Response:
        try:
            await limit_public_request(request, "ops-actions")
            form = dict(await request.form())
            async with AsyncSessionLocal() as db:
                if form.get("intent") == "invite":
                    await service.invite(db, request.state.ops_user, _invitation_form(form))
                    return RedirectResponse("/admin/operations?invited=1", status_code=303)
                if form.get("intent") != "recalc":
                    raise HTTPException(status_code=422, detail="Неизвестное действие")
                data = OpsRecalcIn.model_validate(
                    {key: form.get(key) for key in ("org_id", "scope", "resource_id", "end_date", "confirm")}
                )
                task_id = await service.enqueue_recalc(db, request.state.ops_user, data)
            request.session["jobs"] = [*request.session.get("jobs", []), task_id][-10:]
            return RedirectResponse(f"/admin/jobs/{task_id}", status_code=303)
        except (ValidationError, ValueError):
            return await self._error(request, "Проверьте поля и подтвердите действие", 422)
        except HTTPException as exc:
            return await self._error(request, str(exc.detail), exc.status_code)
        except (RedisError, SQLAlchemyError):
            return await self._error(request, "Хранилище временно недоступно", 503)

    async def athlete_avatar(self, request: Request) -> Response:
        try:
            await limit_public_request(request, "ops-actions")
            async with request.form(max_files=1) as form, AsyncSessionLocal() as db:
                data = OpsAvatarIn.model_validate(
                    {key: form.get(key) for key in ("org_id", "athlete_id", "confirm")}
                )
                file = form.get("file")
                if not isinstance(file, UploadFile):
                    raise HTTPException(422, "Выберите фотографию")
                root = request.state.ops_user
                target = await authz.require_avatar_target(db, root, data.athlete_id, org_id=data.org_id)
                raw = await file.read(settings.avatar_max_upload_bytes + 1)
                await avatar_service.store(db, target, raw, file.content_type, actor=root)
            return RedirectResponse(f"/admin/user/details/{data.athlete_id}?uploaded=1", status_code=303)
        except ValidationError:
            return await self._error(request, "Проверьте поля и подтвердите замену фотографии", 422)
        except HTTPException as exc:
            return await self._error(request, str(exc.detail), exc.status_code)
        except (OSError, RedisError, SQLAlchemyError):
            return await self._error(request, "Хранилище временно недоступно", 503)

    async def job(self, request: Request) -> Response:
        task_id = request.path_params["task_id"]
        if task_id not in request.session.get("jobs", []):
            raise HTTPException(status_code=404, detail="Задача не найдена в текущей сессии")
        try:
            status = await asyncio.to_thread(service.job_status, task_id)
        except (RedisError, OSError):
            return await self._error(request, "Статус временно недоступен", 503)
        return await self.templates.TemplateResponse(
            request,
            "job.html",
            {
                "title": "Пересчёт метрик",
                "task_id": task_id,
                "job": status,
            },
        )

    async def _error(self, request: Request, message: str, code: int) -> Response:
        return await self.templates.TemplateResponse(
            request, "operation_error.html", {"message": message}, status_code=code
        )


def mount_admin(app: FastAPI) -> OperatorAdmin:
    if not settings.debug and (
        len(settings.secret_key) < 32 or settings.secret_key == "dev-secret-key-change-in-production"
    ):
        raise ValueError("Консоли в production нужен надёжный SECRET_KEY")
    admin = OperatorAdmin(
        app,
        session_maker=async_sessionmaker(engine, expire_on_commit=False),
        base_url="/admin",
        title="PlayerPro · Admin",
        templates_dir=str(Path(__file__).parent / "templates"),
        authentication_backend=OperatorAuthentication(),
    )
    # SQLAdmin's stock logout is GET. Our GET only confirms; revocation is CSRF-protected POST.
    admin.admin.router.routes = [
        Route("/logout", endpoint=admin.logout, name="logout", methods=["GET", "POST"])
        if getattr(route, "name", None) == "logout"
        else route
        for route in admin.admin.router.routes
    ]
    for view in METADATA_VIEWS:
        admin.add_view(view)
    admin.add_view(OperationsView)
    # Parameterized status URL is not a menu item; mount-wide security still applies.
    admin.admin.add_route("/jobs/{task_id}", OperationsView().job, methods=["GET"], name="job")
    admin.admin.add_route(
        "/athlete-avatar", OperationsView().athlete_avatar, methods=["POST"], name="athlete-avatar"
    )
    return admin
