"""Личное расписание. Изменения сериализуются по участникам, затем по окнам."""

import hashlib
import json
from calendar import monthrange
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, delete, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import authz
from app.models.appointments import Appointment as Booking
from app.models.appointments import AppointmentRequest as Receipt
from app.models.appointments import AppointmentSlot as Slot
from app.models.appointments import AppointmentSlotTeam as Audience
from app.models.enums import STAFF_ROLES, TeamRole, UserStatus
from app.models.event import Event
from app.models.organization import Organization
from app.models.user import User, display_name
from app.schemas import appointments as dto
from app.services import audit_service, avatar_service, events_service, notifications_service


class Denied(Exception):
    pass


class Missing(Exception):
    pass


class Conflict(Exception):
    pass


class Invalid(Exception):
    pass


def now() -> datetime:
    return datetime.now(UTC)


def _bounds(start: date, end: date, zone: ZoneInfo) -> tuple[datetime, datetime]:
    if not 0 <= (end - start).days < 42 or not 1900 <= start.year <= end.year <= 9998:
        raise Invalid("invalid_range")
    return datetime.combine(start, time.min, zone), datetime.combine(end + timedelta(days=1), time.min, zone)


def _instant(day: date, value: time, zone: ZoneInfo) -> datetime:
    if not 1900 <= day.year <= 9998:
        raise Invalid("invalid_date")
    local = datetime.combine(day, value, zone)
    if local.utcoffset() != local.replace(fold=1).utcoffset():
        raise Invalid("ambiguous_local_time")
    return local.astimezone(UTC)


def _person(user: User, roles: list[str]) -> dto.Specialist:
    return dto.Specialist(
        id=user.id,
        name=display_name(user.last_name, user.first_name),
        avatar_url=avatar_service.avatar_url(user.id, user.avatar_path),
        roles=sorted(set(roles)),
    )


def _slot(slot: Slot) -> dict:
    return dto.Slot.model_validate(slot, from_attributes=True).model_dump()


def _visit(slot: Slot, booking: Booking, staff: User, roles: list[str]) -> dto.Visit:
    return dto.Visit(
        **_slot(slot),
        booking_id=booking.id,
        specialist=_person(staff, roles),
        cancelled=booking.cancelled_at is not None,
        can_cancel=booking.cancelled_at is None and slot.starts_at > now(),
    )


def _active():
    return and_(Booking.slot_id == Slot.id, Booking.cancelled_at.is_(None))


def _owned(user: User):
    return and_(Slot.org_id == user.org_id, Slot.specialist_id == user.id, Slot.closed_at.is_(None))


@dataclass
class Schedule:
    db: AsyncSession
    user: User
    teams: dict[UUID, str]
    zone: ZoneInfo

    @classmethod
    async def open(cls, db: AsyncSession, user: User, roles: set[TeamRole]) -> "Schedule":
        teams = await authz.appointment_teams(db, user, roles)
        if not teams:
            raise Denied
        name = await db.scalar(select(Organization.timezone).where(Organization.id == user.org_id))
        try:
            return cls(db, user, teams, ZoneInfo(name))
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise Invalid("invalid_timezone") from exc

    def _owner_rows(self):
        return (
            select(Slot, Booking)
            .outerjoin(Booking, _active())
            .where(
                _owned(self.user),
                select(Audience.slot_id)
                .where(Audience.slot_id == Slot.id, Audience.team_id.in_(self.teams))
                .exists(),
                or_(Booking.id.is_(None), authz.appointment_roles(Booking.athlete_id).exists()),
            )
        )

    async def month(self, month: str | None) -> dto.Month:
        today = now().astimezone(self.zone).date()
        try:
            first = date.fromisoformat(month + "-01") if month else today.replace(day=1)
        except ValueError as exc:
            raise Invalid("invalid_month") from exc
        start, end = _bounds(first, first.replace(day=monthrange(first.year, first.month)[1]), self.zone)
        rows = await self.db.execute(self._owner_rows().where(Slot.starts_at >= start, Slot.starts_at < end))
        days = {}
        for slot, booking in rows:
            key = slot.starts_at.astimezone(self.zone).date()
            counts = days.setdefault(key, dto.Counts())
            if booking:
                counts.booked += 1
            elif slot.starts_at > now():
                counts.available += 1
        return dto.Month(timezone=self.zone.key, today=today, month=first.isoformat()[:7], days=days)

    async def day(self, day: date) -> dto.Day:
        start, end = _bounds(day, day, self.zone)
        stmt = (
            self._owner_rows()
            .outerjoin(User, User.id == Booking.athlete_id)
            .add_columns(User)
            .where(Slot.starts_at >= start, Slot.starts_at < end)
            .order_by(Slot.starts_at)
        )
        rows = (await self.db.execute(stmt)).all()
        audience = {slot.id: [] for slot, _, _ in rows}
        for sid, team in await self.db.execute(
            select(Audience.slot_id, Audience.team_id).where(
                Audience.slot_id.in_(audience.keys()), Audience.team_id.in_(self.teams)
            )
        ):
            audience[sid].append(team)
        items = [
            dto.OwnerSlot(
                **_slot(slot),
                team_ids=audience[slot.id],
                booking_id=booking.id if booking else None,
                athlete_name=display_name(player.last_name, player.first_name) if player else None,
                editable=slot.starts_at > now(),
            )
            for slot, booking, player in rows
        ]
        return dto.Day(
            timezone=self.zone.key,
            items=items,
            teams=[dto.TeamOption(id=k, name=v) for k, v in self.teams.items()],
        )

    def _free(self, role: TeamRole | None):
        roles = authz.appointment_roles(self.user.id)
        if role:
            roles = roles.where(roles.selected_columns.team_role == role)
        return select(Slot).where(
            Slot.org_id == self.user.org_id,
            Slot.starts_at > now(),
            Slot.closed_at.is_(None),
            ~select(Booking.id).where(_active()).exists(),
            roles.exists(),
        )

    async def directory(self, role: TeamRole | None, day: date | None, cursor: int) -> dto.Directory:
        query = self._free(role)
        if day:
            start, end = _bounds(day, day, self.zone)
            query = query.where(Slot.starts_at >= start, Slot.starts_at < end)
        eligible = (
            query.with_only_columns(Slot.specialist_id, func.min(Slot.starts_at).label("first"))
            .group_by(Slot.specialist_id)
            .order_by("first", Slot.specialist_id)
            .offset(cursor)
            .limit(31)
            .subquery()
        )
        roles = authz.appointment_roles(self.user.id)
        # Выбираем только роли по окнам, доступным спортсмену в этой выдаче.
        visible = query.with_only_columns(Slot.id).subquery()
        details = roles.lateral()
        stmt = (
            select(User, eligible.c.first, func.array_agg(details.c.team_role.distinct()))
            .join_from(User, eligible, eligible.c.specialist_id == User.id)
            .join(Slot, Slot.specialist_id == User.id)
            .join(visible, visible.c.id == Slot.id)
            .join(details, true())
            .group_by(User.id, eligible.c.first)
            .order_by(eligible.c.first, User.id)
        )
        rows = (await self.db.execute(stmt)).all()
        items = [
            dto.Candidate(**_person(user, rs).model_dump(), next_at=first) for user, first, rs in rows[:30]
        ]
        return dto.Directory(
            timezone=self.zone.key, items=items, next_cursor=cursor + 30 if len(rows) > 30 else None
        )

    async def options(
        self, specialist: UUID, period: tuple[date, date], role: TeamRole | None
    ) -> dto.Options:
        start, end = _bounds(*period, self.zone)
        stmt = self._free(role).where(Slot.specialist_id == specialist).order_by(Slot.starts_at)
        conflict = (
            select(Event.id)
            .where(
                or_(
                    and_(Event.team_id.in_(self.teams), events_service.participant_of(self.user.id)),
                    and_(Event.team_id.is_(None), Event.created_by == self.user.id),
                ),
                Event.planned_start < Slot.ends_at,
                Event.planned_start + Event.planned_duration_min * timedelta(minutes=1) > Slot.starts_at,
            )
            .exists()
        )
        rows = await self.db.execute(
            stmt.add_columns(conflict).where(Slot.starts_at >= start, Slot.starts_at < end)
        )
        items = [dto.FreeSlot(**_slot(slot), event_conflict=clash) for slot, clash in rows]
        later = await self.db.scalar(
            stmt.with_only_columns(Slot.starts_at).where(Slot.starts_at >= end).limit(1)
        )
        return dto.Options(
            timezone=self.zone.key,
            items=items,
            next_date=later.astimezone(self.zone).date() if later else None,
        )

    def _visits(self):
        roles = authz.appointment_roles(self.user.id)
        labels = roles.with_only_columns(func.array_agg(roles.selected_columns.team_role)).scalar_subquery()
        return (
            select(Slot, Booking, User, labels)
            .join_from(Slot, Booking, Booking.slot_id == Slot.id)
            .join(User, User.id == Slot.specialist_id)
            .where(Booking.athlete_id == self.user.id, Slot.org_id == self.user.org_id, roles.exists())
            .order_by(Slot.starts_at)
        )

    async def mine(self, first: date, last: date) -> dto.Mine:
        start, end = _bounds(first, last, self.zone)
        stmt = self._visits().where(Booking.cancelled_at.is_(None), Slot.closed_at.is_(None))
        rows = await self.db.execute(stmt.where(Slot.starts_at >= start, Slot.starts_at < end))
        nearest = (await self.db.execute(stmt.where(Slot.starts_at > now()).limit(1))).first()
        return dto.Mine(
            timezone=self.zone.key,
            items=[_visit(*row) for row in rows],
            next_visit=_visit(*nearest) if nearest else None,
        )

    async def _begin(self, command: dto.Command, action: str, other: UUID | None = None) -> Receipt:
        # Блокируем и при пустом календаре. Повтор запроса ждёт коммита первого.
        ids = {self.user.id}
        if other:
            ids.add(other)
        await self.db.execute(select(User.id).where(User.id.in_(ids)).order_by(User.id).with_for_update())
        org = self.user.org_id
        await self.db.refresh(self.user)
        if self.user.org_id != org or self.user.status != UserStatus.active:
            raise Denied
        payload = command.model_dump(mode="json")
        if "team_ids" in payload:
            payload["team_ids"].sort()
        fingerprint = hashlib.sha256(
            json.dumps([str(org), action, payload], sort_keys=True).encode()
        ).hexdigest()
        receipt = await self.db.get(Receipt, (self.user.id, command.request_id))
        if receipt:
            if receipt.fingerprint != fingerprint:
                raise Conflict("request_reused")
            return receipt
        return Receipt(
            actor_id=self.user.id, request_id=command.request_id, fingerprint=fingerprint, result={}
        )

    async def _save(self, receipt: Receipt, result: dict) -> None:
        receipt.result = result
        self.db.add(receipt)
        await self.db.commit()

    async def _owner(self) -> None:
        self.teams = await authz.appointment_teams(self.db, self.user, STAFF_ROLES)
        if not self.teams:
            raise Denied

    async def publish(self, data: dto.Publish) -> dto.Changes:
        receipt = await self._begin(data, "publish")
        await self._owner()
        if not data.team_ids.issubset(self.teams):
            raise Missing
        if receipt.result:
            return dto.Changes(**receipt.result)
        spans = sorted(
            (_instant(data.date, i.start, self.zone), _instant(data.date, i.end, self.zone))
            for i in data.intervals
        )
        await self._check_intervals(spans)
        slots = [
            Slot(
                org_id=self.user.org_id,
                specialist_id=self.user.id,
                location=data.location,
                starts_at=a,
                ends_at=b,
            )
            for a, b in spans
        ]
        self.db.add_all(slots)
        await self.db.flush()
        for slot in slots:
            self.db.add_all(Audience(slot_id=slot.id, team_id=t) for t in data.team_ids)
            audit_service.log(self.db, self.user.id, "appointment.publish", "appointment_slot", slot.id)
        changes = dto.Changes(ids=[s.id for s in slots])
        await self._save(receipt, changes.model_dump(mode="json"))
        return changes

    async def _check_intervals(self, spans: list[tuple[datetime, datetime]]) -> None:
        if spans[0][0] <= now():
            raise Conflict("started")
        existing = await self.db.execute(
            select(Slot.starts_at, Slot.ends_at).where(
                _owned(self.user), Slot.starts_at < spans[-1][1], Slot.ends_at > spans[0][0]
            )
        )
        all_spans = sorted([*spans, *[(a, b) for a, b in existing]])
        if any(a >= b or (i and a < all_spans[i - 1][1]) for i, (a, b) in enumerate(all_spans)):
            raise Conflict("overlap")

    async def close(self, data: dto.Close) -> dto.Changes:
        receipt = await self._begin(data, "close")
        await self._owner()
        if receipt.result:
            return dto.Changes(**receipt.result)
        versions = {t.id: t.version for t in data.slots}
        rows = (
            await self.db.execute(
                select(Slot, Booking.id)
                .outerjoin(Booking, _active())
                .where(
                    Slot.id.in_(versions), Slot.specialist_id == self.user.id, Slot.org_id == self.user.org_id
                )
                .order_by(Slot.id)
                .with_for_update(of=Slot)
            )
        ).all()
        if len(rows) != len(versions):
            raise Missing
        changes = dto.Changes(ids=[])
        for slot, bid in rows:
            if bid or slot.closed_at or slot.version != versions[slot.id] or slot.starts_at <= now():
                changes.skipped.append(slot.id)
                continue
            slot.closed_at = now()
            slot.version += 1
            changes.ids.append(slot.id)
            audit_service.log(self.db, self.user.id, "appointment.close", "appointment_slot", slot.id)
        await self._save(receipt, changes.model_dump(mode="json"))
        return changes

    async def book(self, sid: UUID, data: dto.Book) -> dto.Visit:
        owner = await self.db.scalar(
            select(Slot.specialist_id).where(
                Slot.id == sid,
                Slot.org_id == self.user.org_id,
                authz.appointment_roles(self.user.id).exists(),
            )
        )
        if owner is None:
            raise Missing
        receipt = await self._begin(data, f"book/{sid}", owner)
        slot = await self.db.scalar(
            select(Slot)
            .where(
                Slot.id == sid,
                Slot.org_id == self.user.org_id,
                authz.appointment_roles(self.user.id).exists(),
            )
            .with_for_update()
        )
        if not slot:
            raise Missing
        if receipt.result:
            bid = UUID(receipt.result["booking_id"])
        else:
            bid = await self._reserve(slot, data.expected_version)
        row = (await self.db.execute(self._visits().where(Booking.id == bid))).first()
        if row is None:
            raise Missing
        visit = _visit(*row)
        await self._save(receipt, {"booking_id": str(bid)})
        return visit

    async def _reserve(self, slot: Slot, version: int) -> UUID:
        if slot.closed_at or slot.version != version or slot.starts_at <= now():
            raise Conflict("unavailable")
        clash = (
            select(Booking.id)
            .join(Slot, Slot.id == Booking.slot_id)
            .where(
                Booking.cancelled_at.is_(None),
                Slot.starts_at < slot.ends_at,
                Slot.ends_at > slot.starts_at,
                or_(Booking.slot_id == slot.id, Booking.athlete_id == self.user.id),
            )
        )
        if await self.db.scalar(clash.limit(1)):
            raise Conflict("overlap")
        booking = Booking(slot_id=slot.id, athlete_id=self.user.id)
        self.db.add(booking)
        slot.version += 1
        await self.db.flush()
        audit_service.log(self.db, self.user.id, "appointment.book", "appointment", booking.id)
        await notifications_service.notify_appointment(
            self.db, slot, booking, [slot.specialist_id], self.zone
        )
        return booking.id

    async def cancel(self, bid: UUID, data: dto.Command) -> dto.Cancellation:
        stmt = (
            select(Slot, Booking)
            .join(Booking, Booking.slot_id == Slot.id)
            .where(
                Booking.id == bid,
                Slot.org_id == self.user.org_id,
                or_(Booking.athlete_id == self.user.id, Slot.specialist_id == self.user.id),
                authz.appointment_roles(Booking.athlete_id).exists(),
            )
        )
        row = (await self.db.execute(stmt.with_only_columns(Slot.specialist_id, Booking.athlete_id))).first()
        if not row:
            raise Missing
        staff, athlete = row
        owner = staff == self.user.id
        other = athlete if owner else staff
        receipt = await self._begin(data, f"cancel/{bid}", other)
        current = (await self.db.execute(stmt.with_for_update(of=Slot))).first()
        if not current:
            raise Missing
        slot, booking = current
        if not receipt.result:
            if slot.starts_at <= now() or booking.cancelled_at:
                raise Conflict("unavailable")
            await _cancel(
                self.db, slot, booking, self.user.id, "staff" if owner else "athlete", [other], self.zone
            )
            await self._save(receipt, {"booking_id": str(bid)})
        return dto.Cancellation(booking_id=bid, closed=slot.closed_at is not None)


async def _cancel(
    db: AsyncSession,
    slot: Slot,
    booking: Booking,
    actor: UUID,
    kind: str,
    recipients: list[UUID],
    zone: ZoneInfo,
) -> None:
    booking.cancelled_at = now()
    booking.cancelled_by = actor
    booking.cancellation_kind = kind
    slot.version += 1
    if kind == "staff":
        slot.closed_at = booking.cancelled_at
    audit_service.log(db, actor, "appointment.cancel", "appointment", booking.id, {"kind": kind})
    await notifications_service.notify_appointment(db, slot, booking, recipients, zone)


async def reconcile(db: AsyncSession, uid: UUID, actor: UUID, *, deleting: bool = False) -> None:
    """Вызывается до commit смены состава. Потеря одной из двух общих команд допустима."""
    await db.flush()
    user = await db.scalar(select(User).where(User.id == uid).with_for_update())
    if user is None:
        return
    teams = set() if deleting else set(await authz.appointment_teams(db, user, STAFF_ROLES))
    booked = select(Booking.slot_id).where(Booking.athlete_id == uid, Booking.cancelled_at.is_(None))
    stmt = (
        select(Slot)
        .where(
            Slot.starts_at > now(),
            Slot.closed_at.is_(None),
            or_(Slot.specialist_id == uid, Slot.id.in_(booked)),
        )
        .order_by(Slot.id)
        .with_for_update()
    )
    for slot in await db.scalars(stmt):
        if slot.specialist_id == uid:
            removed = await db.execute(
                delete(Audience).where(Audience.slot_id == slot.id, Audience.team_id.not_in(teams))
            )
            if removed.rowcount:
                slot.version += 1
            if not await db.scalar(select(Audience.team_id).where(Audience.slot_id == slot.id).limit(1)):
                slot.closed_at = now()
        booking = await db.scalar(
            select(Booking).where(Booking.slot_id == slot.id, Booking.cancelled_at.is_(None))
        )
        if not booking:
            continue
        valid = select(Slot.id).where(
            Slot.id == slot.id, authz.appointment_roles(booking.athlete_id).exists()
        )
        if not deleting and await db.scalar(valid):
            continue
        zone = await db.scalar(select(Organization.timezone).where(Organization.id == slot.org_id))
        recipients = [i for i in (slot.specialist_id, booking.athlete_id) if i != uid or not deleting]
        await _cancel(db, slot, booking, actor, "membership", recipients, ZoneInfo(zone))
