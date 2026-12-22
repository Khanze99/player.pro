from datetime import date
from uuid import UUID

import pytest
from fastapi import HTTPException

from app.core import authz
from app.models.enums import ConsentAudience, ConsentScope
from app.models.team import Team
from app.models.user import User
from app.services import consent_service
from tests.conftest import register_user
from tests.test_authz import build_org
from tests.test_availability import submit


@pytest.mark.parametrize(
    "role,direction",
    [("fitness_coach", "coaching"), ("rehab_specialist", "medical"), ("masseur", "medical")],
)
async def test_staff_access_and_audit(client, db, role, direction):
    org = await build_org(client)
    identifier = f"{role}@org.com"
    result = await client.post(
        "/api/v1/organizations/invites",
        headers=org["coach"]["headers"],
        json={
            "identifier": identifier,
            "team_ids": [org["team_id"]],
            "global_role": "staff",
            "team_role": role,
        },
    )
    assert result.status_code == 201, result.text
    org[role] = await register_user(client, identifier, device_id=f"device-{role}-001")
    headers = org[role]["headers"]
    athlete_id = UUID(org["athlete1"]["user_id"])
    team = await db.get(Team, UUID(org["team_id"]))
    viewer = await db.get(User, UUID(org[role]["user_id"]))
    medical = direction == "medical"

    other = "coaching" if medical else "medical"
    assert (await submit(client, org, role, other, "modified")).status_code == 403
    response = await submit(client, org, role, direction, "modified")
    assert response.status_code == 201, response.text
    assert response.json()["state"]["editable_directions"] == [direction]
    assert response.json()["change"]["actor_role"] == role

    assert response.json()["state"]["can_write_diagnosis"] is False
    for diagnosis in ({"icd10_code": "S83.5"}, {"medical_note": "Diagnosis"}):
        response = await submit(client, org, role, direction, "modified", **diagnosis)
        assert response.status_code == 403

    exams = f"/api/v1/medical-exams/athletes/{athlete_id}"
    payload = {"kind": "umo", "passed_date": str(date.today()), "valid_until": str(date.today())}
    response = await client.post(exams, json=payload, headers=headers)
    assert response.status_code == (201 if medical else 403)
    diary = f"/api/v1/teams/{team.id}/athletes/{athlete_id}/diary?end={date.today()}"
    assert (await client.get(diary, headers=headers)).status_code == 200
    assert not await authz.can_view_team_cycle(db, viewer, team, athlete_id)
    await consent_service.grant(db, athlete_id, ConsentScope.cycle, ConsentAudience.medic)
    assert await authz.can_view_team_cycle(db, viewer, team, athlete_id) is medical
    if not medical:
        with pytest.raises(HTTPException) as exc:
            await authz.ensure_can_view_sensitive(db, viewer, athlete_id, ConsentScope.cycle)
        assert exc.value.status_code == 403
        await consent_service.grant(db, athlete_id, ConsentScope.cycle, ConsentAudience.coach)
    await authz.ensure_can_view_sensitive(db, viewer, athlete_id, ConsentScope.cycle)
    with pytest.raises(HTTPException) as exc:
        await authz.ensure_can_view_athlete(db, viewer, UUID(org["outsider"]["user_id"]))
    assert exc.value.status_code == 403
