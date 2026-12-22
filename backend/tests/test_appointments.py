import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import update

from app.models.event import Event, EventWorkoutAthlete
from app.models.organization import Organization
from tests.test_authz import build_org

BASE = "/api/v1/appointments"
DAY = (datetime.now(UTC).date() + timedelta(days=3)).isoformat()
RANGE = f"?from={DAY}&to={DAY}"
DAY_URL = f"{BASE}/schedule/day?date={DAY}"


@pytest.fixture
async def club(client):
    users = await build_org(client)
    return {k: v["headers"] if isinstance(v, dict) else v for k, v in users.items()}


def command():
    return {"request_id": str(uuid4())}


async def publish(client, c, staff="medic", teams=None):
    data = command() | {
        "date": DAY,
        "team_ids": teams or [c["team_id"]],
        "location": "Кабинет 4",
        "intervals": [{"start": "10:00", "end": "10:30"}, {"start": "10:30", "end": "11:00"}],
    }
    resp = await client.post(BASE + "/schedule/slots", headers=c[staff], json=data)
    assert resp.status_code == 201, resp.text
    return resp.json()["ids"]


def book(client, headers, sid, version=1, data=None):
    return client.post(
        f"{BASE}/slots/{sid}/book", headers=headers, json=(data or command()) | {"expected_version": version}
    )


async def test_personal_schedule(client, club):
    c = club
    a, m = c["athlete1"], c["medic"]
    one, two = await publish(client, c)
    listing = (await client.get(BASE + "/specialists?role=medic", headers=a)).json()["items"]
    assert len(listing) == 1 and listing[0]["roles"] == ["medic"]
    options = f"{BASE}/specialists/{listing[0]['id']}/slots{RANGE}"
    assert [s["id"] for s in (await client.get(options, headers=a)).json()["items"]] == [one, two]
    data = command()
    visit = await book(client, a, one, data=data)
    assert visit.status_code == 201, visit.text
    bid = visit.json()["booking_id"]
    assert (await book(client, a, one, data=data)).json()["booking_id"] == bid
    assert (await book(client, a, two, data=data)).status_code == 409
    assert (await client.get(DAY_URL, headers=m)).json()["items"][0]["booking_id"] == bid
    month = await client.get(BASE + "/schedule/month?month=" + DAY[:7], headers=m)
    assert month.json()["days"][DAY] == {"available": 1, "booked": 1}
    assert (await client.get(BASE + "/mine" + RANGE, headers=a)).json()["next_visit"]["booking_id"] == bid
    assert (await client.get(BASE + "/mine" + RANGE, headers=c["athlete2"])).json()["items"] == []
    assert (await client.get(options, headers=a)).json()["items"][0]["id"] == two
    feed = "/api/v1/notifications"
    assert not (await client.get(feed, headers=m)).json()["items"]
    alerts = (await client.get(feed + "?appointments=true", headers=m)).json()["items"]
    assert len(alerts) == 1 and alerts[0]["type"] == "appointment_booked"
    assert not alerts[0]["athlete"]
    cancel = f"{BASE}/bookings/{bid}/cancel"
    for other in ("coach", "athlete2"):
        assert (await client.post(cancel, headers=c[other], json=command())).status_code == 404
    assert (await client.post(cancel, headers=m, json=command())).json()["closed"]
    assert (await book(client, a, one, 3)).status_code == 409
    assert (await client.get(feed + "?appointments=true", headers=a)).json()["items"][0][
        "type"
    ] == "appointment_cancelled"


async def test_concurrent_book_and_close(client, club):
    c = club
    sid, second = await publish(client, c)
    responses = await asyncio.gather(*(book(client, c[k], sid) for k in ("athlete1", "athlete2")))
    assert sorted(r.status_code for r in responses) == [201, 409]
    bid = next(r.json()["booking_id"] for r in responses if r.status_code == 201)
    result = await client.post(
        BASE + "/schedule/slots/close",
        headers=c["medic"],
        json=command() | {"slots": [{"id": s, "version": 1} for s in (sid, second)]},
    )
    assert result.json() == {"ids": [second], "skipped": [sid]}
    player = c["athlete1" if responses[0].status_code == 201 else "athlete2"]
    data = command()
    cancel = f"{BASE}/bookings/{bid}/cancel"
    assert not (await client.post(cancel, headers=player, json=data)).json()["closed"]
    assert (await book(client, c["athlete2"], sid, 3)).status_code == 201
    assert (await client.post(cancel, headers=player, json=data)).status_code == 200
    assert (await book(client, player, sid, 4)).status_code == 409


async def test_conflicting_specialists_and_scope(client, club):
    c = club
    admin = (await client.get("/api/v1/auth/me", headers=c["admin"])).json()["id"]
    assert (await client.get(DAY_URL, headers=c["admin"])).status_code == 200
    await client.delete(f"/api/v1/teams/{c['team_id']}/members/{admin}", headers=c["admin"])
    for role in ("outsider", "admin", "athlete1"):
        assert (await client.get(DAY_URL, headers=c[role])).status_code == 403
    first, second = await publish(client, c)
    other, _ = await publish(client, c, "coach")
    a = c["athlete1"]
    responses = await asyncio.gather(book(client, a, first), book(client, a, other))
    assert sorted(r.status_code for r in responses) == [201, 409]
    assert (await book(client, a, second)).status_code == 201
    foreign = await build_org(client, suffix="foreign")
    assert (await book(client, foreign["athlete1"]["headers"], first)).status_code == 404


async def test_two_teams_revoke_only_last_link(client, club):
    c = club
    team = (await client.post("/api/v1/teams", headers=c["admin"], json={"name": "Second"})).json()["id"]
    members = f"/api/v1/teams/{team}/members"
    for key, role in (("medic", "masseur"), ("athlete1", "athlete")):
        uid = (await client.get("/api/v1/auth/me", headers=c[key])).json()["id"]
        result = await client.put(members, headers=c["admin"], json={"user_id": uid, "team_role": role})
        assert result.status_code == 204, result.text
    one, _ = await publish(client, c, teams=[team, c["team_id"]])
    a = c["athlete1"]
    items = (await client.get(BASE + "/specialists", headers=a)).json()["items"]
    assert len(items) == 1 and set(items[0]["roles"]) == {"medic", "masseur"}
    assert (await book(client, a, one)).status_code == 201
    for tid, count in ((team, 1), (c["team_id"], 0)):
        result = await client.delete(f"/api/v1/teams/{tid}/members/{uid}", headers=c["admin"])
        assert result.status_code == 204
        slots = (await client.get(DAY_URL, headers=c["medic"])).json()["items"]
        assert sum(bool(s["booking_id"]) for s in slots) == count
    assert (await book(client, c["athlete2"], one, 3)).status_code == 201


async def test_concurrent_publication_and_selected_team(client, club):
    c = club
    team = (await client.post("/api/v1/teams", headers=c["admin"], json={"name": "Second"})).json()["id"]
    body = {
        "date": DAY,
        "team_ids": [team],
        "location": "A",
        "intervals": [{"start": "16:00", "end": "17:00"}],
    }
    results = await asyncio.gather(
        *(client.post(BASE + "/schedule/slots", headers=c["admin"], json=command() | body) for _ in range(2))
    )
    assert sorted(r.status_code for r in results) == [201, 409]
    sid = next(r.json()["ids"][0] for r in results if r.status_code == 201)
    assert (await book(client, c["athlete1"], sid)).status_code == 404
    assert (await client.get(BASE + "/specialists", headers=c["athlete1"])).json()["items"] == []


@pytest.mark.parametrize("role", ["fitness_coach", "rehab_specialist", "masseur", "head_coach"])
async def test_staff_roles_can_opt_in(client, club, role):
    c = club
    staff = (await client.get("/api/v1/auth/me", headers=c["coach"])).json()
    result = await client.put(
        f"/api/v1/teams/{c['team_id']}/members",
        headers=c["admin"],
        json={"user_id": staff["id"], "team_role": role},
    )
    assert result.status_code == 204
    url = BASE + "/specialists?role=" + role
    assert (await client.get(url, headers=c["athlete1"])).json()["items"] == []
    await publish(client, c, "coach")
    items = (await client.get(url, headers=c["athlete1"])).json()["items"]
    assert [item["id"] for item in items] == [staff["id"]]


async def test_account_removal_and_legacy_notifications(client, club):
    c = club
    sid, _ = await publish(client, c)
    assert (await book(client, c["athlete1"], sid)).status_code == 201
    feed = "/api/v1/notifications"
    staff = c["medic"]
    await client.post(feed + "/read-all", headers=staff)
    assert (await client.get(feed + "/unread-count", headers=staff)).json()["count"] == 0
    assert (await client.get(feed + "/unread-count?appointments=true", headers=staff)).json()["count"] == 1
    assert (await client.delete("/api/v1/account", headers=c["athlete1"])).status_code == 204
    assert (await book(client, c["athlete2"], sid, 3)).status_code == 201
    assert (await client.delete("/api/v1/account", headers=staff)).status_code == 204
    assert (await client.get(BASE + "/mine" + RANGE, headers=c["athlete2"])).json()["items"] == []
    alerts = (await client.get(feed + "?appointments=true", headers=c["athlete2"])).json()["items"]
    assert [a["type"] for a in alerts] == ["appointment_cancelled"]


async def test_club_day_boundary_and_conflict_with_training(client, club, db):
    c = club
    await db.execute(update(Organization).values(timezone="Europe/Moscow"))
    staff = (await client.get("/api/v1/auth/me", headers=c["medic"])).json()["id"]
    athlete = (await client.get("/api/v1/auth/me", headers=c["athlete1"])).json()["id"]
    db.add(
        Event(
            workout_athletes=[EventWorkoutAthlete(athlete_id=UUID(athlete))],
            team_id=UUID(c["team_id"]),
            created_by=UUID(staff),
            type="training",
            planned_start=datetime.fromisoformat(DAY + "T00:05:00+03:00"),
            planned_duration_min=15,
        )
    )
    await db.commit()
    data = command() | {
        "date": DAY,
        "team_ids": [c["team_id"]],
        "location": "A",
        "intervals": [{"start": "00:00", "end": "00:20"}, {"start": "00:20", "end": "00:40"}],
    }
    resp = await client.post(BASE + "/schedule/slots", headers=c["medic"], json=data)
    assert resp.status_code == 201
    opts = await client.get(f"{BASE}/specialists/{staff}/slots{RANGE}", headers=c["athlete1"])
    assert [o["event_conflict"] for o in opts.json()["items"]] == [True, False]
    other = await client.get(f"{BASE}/specialists/{staff}/slots{RANGE}", headers=c["athlete2"])
    assert [o["event_conflict"] for o in other.json()["items"]] == [False, False]
    assert (await book(client, c["athlete1"], resp.json()["ids"][0])).status_code == 201
    assert (await client.get(DAY_URL, headers=c["medic"])).json()["timezone"] == "Europe/Moscow"


async def test_close_races_confirmation(client, club):
    c = club
    sid, _ = await publish(client, c)
    closing, booking = await asyncio.gather(
        client.post(
            BASE + "/schedule/slots/close",
            headers=c["medic"],
            json=command() | {"slots": [{"id": sid, "version": 1}]},
        ),
        book(client, c["athlete1"], sid),
    )
    assert closing.status_code == 200
    if booking.status_code == 201:
        assert closing.json()["skipped"] == [sid]
        rows = (await client.get(DAY_URL, headers=c["medic"])).json()["items"]
        assert rows[0]["booking_id"] == booking.json()["booking_id"]
    else:
        assert booking.status_code == 409
        assert closing.json()["ids"] == [sid]


async def test_last_slot_shared_by_independent_teams(client, club):
    c = club
    team = (await client.post("/api/v1/teams", headers=c["admin"], json={"name": "U21"})).json()["id"]
    for who, role in (("medic", "medic"), ("athlete2", "athlete")):
        uid = (await client.get("/api/v1/auth/me", headers=c[who])).json()["id"]
        result = await client.put(
            f"/api/v1/teams/{team}/members", headers=c["admin"], json={"user_id": uid, "team_role": role}
        )
        assert result.status_code == 204
    removed = await client.delete(f"/api/v1/teams/{c['team_id']}/members/{uid}", headers=c["admin"])
    assert removed.status_code == 204
    sid, _ = await publish(client, c, teams=[team, c["team_id"]])
    responses = await asyncio.gather(*(book(client, c[key], sid) for key in ("athlete1", "athlete2")))
    assert sorted(r.status_code for r in responses) == [201, 409]
    assert next(r.json() for r in responses if r.status_code == 409) == {"detail": "unavailable"}
    alerts = await client.get("/api/v1/notifications?appointments=true", headers=c["medic"])
    assert [a["type"] for a in alerts.json()["items"]] == ["appointment_booked"]


async def test_cannot_cancel_or_book_after_start(client, club, db):
    from app.models.appointments import AppointmentSlot

    c = club
    sid, second = await publish(client, c)
    booking = await book(client, c["athlete1"], sid)
    assert booking.status_code == 201
    await db.execute(
        update(AppointmentSlot).values(
            starts_at=datetime.now(UTC) - timedelta(days=1), ends_at=datetime.now(UTC) - timedelta(hours=1)
        )
    )
    await db.commit()
    assert (await book(client, c["athlete2"], second)).status_code == 409
    url = f"{BASE}/bookings/{booking.json()['booking_id']}/cancel"
    assert (await client.post(url, headers=c["athlete1"], json=command())).status_code == 409
