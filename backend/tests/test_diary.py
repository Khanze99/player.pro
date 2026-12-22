from datetime import timedelta
from uuid import UUID

from app.config import settings
from app.models.enums import MealType
from app.models.nutrition import FoodLogEntry
from app.services.workout_sessions_service import today_local
from tests.test_authz import build_org
from tests.test_workouts import _create_workout, exercises  # noqa: F401

API = "/api/v1"


async def test_staff_diary(client, db, exercises, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "feature_nutrition_enabled", True)
    monkeypatch.setattr(settings, "feature_workouts_enabled", True)
    org = await build_org(client)
    athlete = org["athlete1"]
    player = athlete["headers"]
    coach = org["coach"]["headers"]
    day = today_local()
    url = f"{API}/teams/{org['team_id']}/athletes/{athlete['user_id']}/diary?end="
    for role in ("athlete1", "athlete2", "outsider"):
        assert (await client.get(url + str(day), headers=org[role]["headers"])).status_code in (403, 404)
    other = await build_org(client, suffix="other")
    for role in ("coach", "medic", "admin"):
        assert (await client.get(url + str(day), headers=other[role]["headers"])).status_code == 404
    for target, date in [(athlete, day), (org["athlete2"], day), (athlete, day - timedelta(days=1))]:
        db.add(
            FoodLogEntry(
                athlete_id=UUID(target["user_id"]),
                date=date,
                meal=MealType.lunch,
                name="Рис",
                grams=150,
                kcal=190,
                protein=4.2,
                fat=0.5,
                carbs=42,
            )
        )
    await db.commit()
    template = await _create_workout(client, player, exercises)
    response = await client.post(
        f"{API}/workout-sessions", json={"workout_id": template["id"], "date": str(day)}, headers=player
    )
    session = response.json()
    assert (await client.get(url + str(day), headers=coach)).json()["workouts"] == []
    path = f"{API}/workout-sessions/{session['id']}"
    sets = session["sets"]
    sets[1].update(done=True, reps=7)
    assert (await client.put(path + "/sets", json={"sets": sets}, headers=player)).status_code == 200
    assert (await client.post(path + "/finish", headers=player)).status_code == 200
    report = (await client.get(url + str(day), headers=coach)).json()
    for role in ("medic", "admin"):
        assert (await client.get(url + str(day), headers=org[role]["headers"])).json() == report
    assert report["meals"] == [
        {
            "day": str(day),
            "meal": "lunch",
            "name": "Рис",
            "grams": 150,
            "kcal": 190,
            "protein": 4.2,
            "fat": 0.5,
            "carbs": 42,
        }
    ]
    (training,) = report["workouts"]
    (step,) = training["sets"]
    assert step["exercise_id"] == exercises["0025"] and step["has_image"] is True
    assert "image_path" not in step
    assert step["set_index"] == 1
    assert step["reps"] == 7 and step["name_ru"] == "Жим штанги лёжа"
    assert (await client.get(path, headers=coach)).status_code == 404
    empty = {"meals": [], "workouts": []}
    assert (await client.get(url + str(day + timedelta(days=7)), headers=coach)).json() == empty
    monkeypatch.setattr(settings, "feature_nutrition_enabled", False)
    monkeypatch.setattr(settings, "feature_workouts_enabled", False)
    assert (await client.get(url + str(day), headers=coach)).json() == empty


async def test_diary_individual_rpe_and_membership(client, db, monkeypatch):
    from datetime import UTC, datetime

    from app.models.enums import EventType
    from app.models.event import Event
    from app.models.rpe import RpeEntry
    from app.models.team import TeamMembership

    monkeypatch.setattr(settings, "feature_workouts_enabled", True)
    org = await build_org(client)
    athlete_id = UUID(org["athlete1"]["user_id"])
    team_id = UUID(org["team_id"])
    coach = org["coach"]["headers"]
    day = today_local()
    url = f"{API}/teams/{team_id}/athletes/{athlete_id}/diary?end={day}"
    for title, team, rated in [("Бег", None, True), ("План", None, False), ("Команда", team_id, True)]:
        event = Event(
            created_by=athlete_id,
            team_id=team,
            type=EventType.individual,
            title=title,
            planned_start=datetime.now(UTC),
            planned_duration_min=40,
        )
        db.add(event)
        await db.flush()
        if rated:
            db.add(
                RpeEntry(
                    event_id=event.id,
                    athlete_id=athlete_id,
                    date=day,
                    exertion=4,
                    performance=6,
                    duration_min=30,
                    session_load=120,
                )
            )
    await db.commit()
    report = (await client.get(url, headers=coach)).json()
    (training,) = report["workouts"]
    assert training["name"] == "Бег" and training["minutes"] == 30 and training["exertion"] == 4
    assert training["sets"] == []
    admin_member = await db.get(TeamMembership, (UUID(org["admin"]["user_id"]), team_id))
    await db.delete(admin_member)
    await db.commit()
    admin = org["admin"]["headers"]
    assert (await client.get(url, headers=admin)).json() == report
    await db.delete(await db.get(TeamMembership, (UUID(org["medic"]["user_id"]), team_id)))
    await db.commit()
    assert (await client.get(url, headers=org["medic"]["headers"])).status_code == 403
    await db.delete(await db.get(TeamMembership, (athlete_id, team_id)))
    await db.commit()
    assert (await client.get(url, headers=coach)).status_code == 404
    assert (await client.get(url, headers=admin)).status_code == 404
