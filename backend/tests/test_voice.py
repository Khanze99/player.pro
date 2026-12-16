import json
from uuid import UUID

import httpx
import pytest
from pydantic import SecretStr

from app.config import settings
from app.main import app
from app.models.enums import PolicyConsentKind
from app.services import policy_consent_service, voice_service
from tests.conftest import register_user

URL = "/api/v1/voice/parse/"
AUDIO = bytes(32000)


@pytest.fixture
async def voice(client, monkeypatch):
    user = await register_user(client, "voice@example.test")
    monkeypatch.setattr(settings, "feature_voice_enabled", True)
    monkeypatch.setattr(settings, "voice_folder_id", "test-folder")
    monkeypatch.setattr(settings, "voice_api_key", SecretStr("test-only"))
    monkeypatch.setattr(settings, "voice_requests_per_hour", 6)
    calls = []
    draft = {}

    def reply(request):
        calls.append(request)
        assert request.headers["authorization"] == "Api-Key test-only"
        if request.url.path.endswith("recognize"):
            assert request.content == AUDIO and request.url.params["format"] == "lpcm"
            return httpx.Response(200, json={"result": "Синтетическая фраза"})
        assert "voice@example.test" not in request.content.decode()
        assert user["user_id"] not in request.content.decode()
        return httpx.Response(
            200, json={"result": {"alternatives": [{"message": {"text": json.dumps(draft)}}]}}
        )

    app.dependency_overrides[voice_service.voice_client] = lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(reply)
    )
    try:
        yield user, user["headers"] | {"Content-Type": "audio/pcm", "X-Voice-Consent": "yes"}, draft, calls
    finally:
        app.dependency_overrides.pop(voice_service.voice_client)


@pytest.mark.parametrize(
    ("language", "code"), [(None, "ru-RU"), ("ru", "ru-RU"), ("en", "en-US"), ("es", "es-ES")]
)
async def test_voice_language(client, voice, language, code):
    _, headers, _, calls = voice
    if language:
        headers["X-Voice-Language"] = language
    response = await client.post(URL + "rpe", headers=headers, content=AUDIO)
    assert response.status_code == 200
    assert calls[0].url.params["lang"] == code


async def test_unknown_voice_language(client, voice):
    _, headers, _, calls = voice
    headers["X-Voice-Language"] = "auto"
    assert (await client.post(URL + "wellness", headers=headers, content=AUDIO)).status_code == 422
    assert not calls


async def test_voice_access(client, db, voice, monkeypatch):
    user, headers, _, calls = voice
    assert (await client.post(URL + "rpe")).status_code == 401
    assert (await client.post(URL + "rpe", headers=user["headers"])).status_code == 403
    assert (await client.post(URL + "rpe", headers=headers, content=AUDIO * 30)).status_code == 413
    assert (await client.post(URL + "rpe", headers=headers, content=b"a")).status_code == 422
    monkeypatch.setattr(settings, "voice_api_key", SecretStr(""))
    assert (await client.post(URL + "rpe", headers=headers, content=AUDIO)).status_code == 503
    await policy_consent_service.revoke(db, UUID(user["user_id"]), PolicyConsentKind.health_data)
    await db.commit()
    assert (await client.post(URL + "rpe", headers=headers, content=AUDIO)).status_code == 403
    assert not calls


async def test_voice_points_are_not_overall_soreness(client, voice):
    user, headers, draft, calls = voice
    draft.update(
        sleep_hours=7.5,
        recovery_methods=["massage"],
        pain_points=[{"region": "calf", "side": s, "severity": 5} for s in ("left", "right", "center")],
    )
    draft["pain_points"].append({"region": "knee", "severity": 4})
    response = await client.post(URL + "wellness", headers=headers, content=AUDIO)
    assert response.status_code == 200
    parsed = response.json()["draft"]
    assert parsed["sleep_hours"] == 7.5
    assert "soreness" not in parsed and "injury" not in parsed
    assert parsed["needs_review"] and parsed["pain_points"] == draft["pain_points"][:2]
    assert len(calls) == 2 and response.headers["cache-control"] == "no-store"
    assert (await client.get("/api/v1/wellness/me", headers=user["headers"])).json() == []


async def test_voice_rpe_limits_and_bad_provider_response(client, voice, monkeypatch):
    _, headers, draft, calls = voice
    monkeypatch.setattr(settings, "voice_requests_per_hour", 2)
    draft.update(duration_min=90, exertion=8)
    response = await client.post(URL + "rpe", headers=headers, content=AUDIO)
    assert response.json()["draft"] == dict(draft, needs_review=False)
    draft.update(performance=11, comment="private")
    response = await client.post(URL + "rpe", headers=headers, content=AUDIO)
    assert response.status_code == 200 and "private" not in response.text
    assert response.json()["draft"] == {"duration_min": 90, "exertion": 8, "needs_review": True}
    assert (await client.post(URL + "rpe", headers=headers, content=AUDIO)).status_code == 429
    assert len(calls) == 4


def test_conversational_wellness_preserves_known_fields():
    draft = voice_service._draft(
        "wellness",
        '```json\n{"sleep_hours":7.5,"recovery_methods":["massage"],"pain_points":null,"energy":"нормально"}\n```',
    )
    assert draft.sleep_hours == 7.5 and draft.recovery_methods == ["massage"]
    assert draft.needs_review and not draft.pain_points and draft.energy is None


@pytest.mark.parametrize(
    "text,count",
    [
        ("болят оба колена на четыре", 2),
        ("оба колена болят на 4", 2),
        ("правое колено на четыре", 1),
        ("оба колена на 4 нет только левое", 1),
        ("оба колена на пять", 1),
    ],
)
def test_shared_knee_score(text, count):
    draft = voice_service._draft("wellness", '{"pain_points":[{"region":"knee","side":"left","severity":4}]}')
    voice_service._complete_pain(draft, text)
    assert len({p.side for p in draft.pain_points}) == count
    assert all(p.severity == 4 for p in draft.pain_points)


@pytest.mark.parametrize(
    "text",
    [
        "болят оба колена на четыре, общая мышечная боль на три",
        "оба колена на 4 мышечная боль на 3 общая",
    ],
)
async def test_general_and_local_pain_are_independent(text):
    def reply(request):
        return httpx.Response(200, json={"result": {"alternatives": [{"message": {"text": "{}"}}]}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
        draft = (await voice_service._extract(client, "wellness", text)).draft
    assert draft.soreness == 3
    assert {(p.region, p.side, p.severity) for p in draft.pain_points} == {
        ("knee", "left", 4),
        ("knee", "right", 4),
    }


def test_both_calves_after_individual_knees():
    points = [
        {"region": "knee", "side": "left", "severity": 5},
        {"region": "knee", "side": "right", "severity": 2},
    ]
    draft = voice_service._draft("wellness", json.dumps({"pain_points": points}))
    voice_service._complete_pain(draft, "левое колено болит на пять правое колено на два обе икры на три")
    assert [(p.region, p.side, p.severity) for p in draft.pain_points] == [
        ("knee", "left", 5),
        ("knee", "right", 2),
        ("calf", "left", 3),
        ("calf", "right", 3),
    ]
    assert draft.soreness is None


@pytest.mark.parametrize(
    "text",
    [
        "обе икры",
        "обе икры на 3,5",
        "не обе икры на три",
        "обе икры на 3 или 4",
        "мышечная боль на три в левом бедре",
        "общая боль на 11",
        "обе икры на 3 нет правая на 5",
        "оба колена на 4 а левое на 5",
    ],
)
def test_no_inferred_pain_when_ambiguous(text):
    draft = voice_service._draft("wellness", "{}")
    voice_service._complete_pain(draft, text)
    assert draft.soreness is None and not draft.pain_points


@pytest.mark.parametrize(
    "score,label",
    enumerate(
        [
            "ужасно",
            "очень плохо",
            "плохо",
            "ниже среднего",
            "средне",
            "нормально",
            "хорошо",
            "очень хорошо",
            "отлично",
            "идеально",
        ],
        1,
    ),
)
def test_spoken_performance(score, label):
    assert voice_service._performance_score(f"Нагрузка восемь, сам сыграл {label}.") == score
    assert voice_service._performance_score(f"{label} выступила") == score


@pytest.mark.parametrize(
    "phrase",
    [
        "нагрузка средняя",
        "сыграл не плохо",
        "не очень хорошо сыграл",
        "команда сыграла отлично",
        "сыграл плохо или средне",
        "сыграл отлично, на 7",
        "сыграли нормально",
    ],
)
def test_no_ambiguous_performance(phrase):
    assert voice_service._performance_score(phrase) is None


@pytest.mark.parametrize("explicit", [None, 7])
async def test_performance_suggestion_is_separate_from_explicit_score(explicit):
    def reply(request):
        answer = json.dumps({"performance": explicit, "exertion": 8})
        return httpx.Response(200, json={"result": {"alternatives": [{"message": {"text": answer}}]}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
        text = "Нагрузка 8, сыграл средне" + (", на 7" if explicit else "")
        result = await voice_service._extract(client, "rpe", text)
    assert result.draft.performance == explicit and result.draft.exertion == 8
    assert result.performance_suggestion == (5 if explicit is None else None)


async def test_empty_stt_skips_gpt():
    def reply(request):
        assert request.url.path.endswith("recognize")
        return httpx.Response(200, json={"result": ""})

    with pytest.raises(voice_service.NoSpeech):
        await voice_service.parse(httpx.AsyncClient(transport=httpx.MockTransport(reply)), "rpe", AUDIO)
