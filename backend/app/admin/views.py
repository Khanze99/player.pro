"""Explicit read-only metadata views. Never register health/authentication tables here."""

from sqladmin import ModelView
from sqladmin.filters import StaticValuesFilter
from sqlalchemy import Select
from starlette.exceptions import HTTPException
from starlette.requests import Request

from app.models.enums import GlobalRole, TeamRole, UserStatus
from app.models.lead import LeadRequest
from app.models.organization import Organization
from app.models.system_admin import SystemAdmin
from app.models.team import Team, TeamMembership
from app.models.user import User


class ReadOnlyView(ModelView):
    can_create = False
    can_edit = False
    can_delete = False
    can_export = False
    can_view_details = True
    page_size = 25
    page_size_options = [25, 50, 100]

    def is_accessible(self, request: Request) -> bool:
        return isinstance(getattr(request.state, "ops_user", None), SystemAdmin)

    def sort_query(self, stmt: Select, request: Request) -> Select:
        allowed = {column if isinstance(column, str) else column.key for column in self.column_sortable_list}
        sort_by = request.query_params.get("sortBy")
        if sort_by and sort_by not in allowed:
            raise HTTPException(status_code=422, detail="Недопустимое поле сортировки")
        return super().sort_query(stmt, request)


class UsersView(ReadOnlyView, model=User):
    details_template = "user_details.html"
    name = "Пользователь"
    name_plural = "Пользователи"
    icon = "fa-solid fa-users"
    column_list = [
        User.id,
        User.last_name,
        User.first_name,
        User.email,
        User.org_id,
        User.global_role,
        User.status,
    ]
    column_details_list = column_list + [User.phone, User.email_verified, User.created_at]
    column_searchable_list = [User.email, User.last_name, User.first_name]
    column_sortable_list = [User.created_at, User.email, User.last_name]
    column_default_sort = [(User.created_at, True), (User.id, True)]
    column_filters = [
        StaticValuesFilter(User.status, [(item.value, item.value) for item in UserStatus], title="Статус"),
        StaticValuesFilter(User.global_role, [(item.value, item.value) for item in GlobalRole], title="Роль"),
    ]
    column_labels = {
        User.org_id: "Организация ID",
        User.email: "Email",
        User.last_name: "Фамилия",
        User.first_name: "Имя",
        User.global_role: "Роль",
        User.status: "Статус",
    }


class OrganizationsView(ReadOnlyView, model=Organization):
    name = "Организация"
    name_plural = "Организации"
    icon = "fa-solid fa-building"
    column_list = [Organization.id, Organization.name, Organization.timezone, Organization.created_at]
    column_details_list = column_list
    column_searchable_list = [Organization.name]
    column_sortable_list = [Organization.name, Organization.created_at]
    column_default_sort = [(Organization.created_at, True), (Organization.id, True)]
    column_labels = {Organization.name: "Название", Organization.timezone: "Часовой пояс"}


class TeamsView(ReadOnlyView, model=Team):
    name = "Команда"
    name_plural = "Команды"
    icon = "fa-solid fa-people-group"
    column_list = [Team.id, Team.name, Team.org_id, Team.sport, Team.created_at]
    column_details_list = column_list + [Team.short_name]
    column_searchable_list = [Team.name]
    column_sortable_list = [Team.name, Team.created_at]
    column_default_sort = [(Team.created_at, True), (Team.id, True)]
    column_labels = {Team.name: "Название", Team.org_id: "Организация ID", Team.sport: "Вид спорта"}


class MembershipsView(ReadOnlyView, model=TeamMembership):
    name = "Членство"
    name_plural = "Составы команд"
    icon = "fa-solid fa-list"
    column_list = [
        TeamMembership.user_id,
        TeamMembership.team_id,
        TeamMembership.team_role,
        TeamMembership.created_at,
    ]
    column_details_list = column_list
    column_sortable_list = [TeamMembership.created_at]
    column_default_sort = [(TeamMembership.created_at, True), (TeamMembership.user_id, True)]
    column_filters = [
        StaticValuesFilter(
            TeamMembership.team_role, [(item.value, item.value) for item in TeamRole], title="Командная роль"
        )
    ]


class LeadsView(ReadOnlyView, model=LeadRequest):
    name = "Заявка"
    name_plural = "Заявки лендинга"
    icon = "fa-solid fa-envelope"
    column_list = [
        LeadRequest.id,
        LeadRequest.name,
        LeadRequest.organization,
        LeadRequest.contact,
        LeadRequest.status,
        LeadRequest.delivery_status,
        LeadRequest.created_at,
    ]
    column_details_list = column_list + [LeadRequest.role, LeadRequest.message, LeadRequest.delivery_attempts]
    column_searchable_list = [LeadRequest.organization, LeadRequest.contact, LeadRequest.name]
    column_sortable_list = [LeadRequest.created_at]
    column_default_sort = [(LeadRequest.created_at, True), (LeadRequest.id, True)]
    column_filters = [
        StaticValuesFilter(
            LeadRequest.delivery_status,
            [
                ("pending", "Ожидает"),
                ("processing", "Отправляется"),
                ("failed", "Ошибка"),
                ("delivered", "Доставлена"),
            ],
            title="Доставка уведомления",
        )
    ]
    column_labels = {
        LeadRequest.name: "Имя",
        LeadRequest.organization: "Организация",
        LeadRequest.contact: "Контакт",
        LeadRequest.message: "Текст заявки",
    }


METADATA_VIEWS = (UsersView, OrganizationsView, TeamsView, MembershipsView, LeadsView)
