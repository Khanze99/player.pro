"""Назначение упражнения — независимая подборка, не замена части тела."""

import json
from pathlib import Path

import pytest

from app.models.enums import ExerciseBodyPart, ExerciseSource
from tests.conftest import register_user
from tests.test_exercises_api import _exercise


@pytest.fixture
async def catalog(db):
    rows = [
        _exercise(
            external_id="0628",
            name_ru="Шаги монстра",
            body_part=ExerciseBodyPart.upper_legs,
            equipment="band",
        ),
        _exercise(external_id="0705", name_ru="Боковая планка", body_part=ExerciseBodyPart.waist),
        _exercise(external_id="0662", name_ru="Отжимания", body_part=ExerciseBodyPart.chest),
        _exercise(external_id="0001"),
        _exercise(external_id="0628", source=ExerciseSource.custom, name_ru="Личное упражнение"),
    ]
    db.add_all(rows)
    await db.commit()
    return rows


async def test_training_type_filters_existing_catalog_without_changing_full_list(client, catalog):
    actor = await register_user(client, "catalog@example.com")
    full = await client.get("/api/v1/exercises", headers=actor["headers"])
    assert full.status_code == 200 and full.json()["total"] == 5
    for training_type, expected in (("preactivation", catalog[:2]), ("general_fitness", catalog[1:3])):
        response = await client.get(
            "/api/v1/exercises", params={"training_type": training_type}, headers=actor["headers"]
        )
        assert response.status_code == 200, response.text
        assert response.json()["total"] == len(expected)
        assert {item["id"] for item in response.json()["items"]} == {str(row.id) for row in expected}
        assert all(training_type in item["training_types"] for item in response.json()["items"])


async def test_training_type_combines_with_search_body_part_equipment_and_pagination(client, catalog):
    actor = await register_user(client, "filter@example.com")
    params = {
        "training_type": "preactivation",
        "body_part": "upper_legs",
        "equipment": "band",
        "q": "монстра",
        "limit": 1,
    }
    response = await client.get("/api/v1/exercises", params=params, headers=actor["headers"])
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["id"] == str(catalog[0].id)
    next_page = await client.get(
        "/api/v1/exercises", params={**params, "offset": 1}, headers=actor["headers"]
    )
    assert next_page.json() == {"total": 1, "items": []}
    no_match = await client.get(
        "/api/v1/exercises", params={**params, "equipment": "barbell"}, headers=actor["headers"]
    )
    assert no_match.json() == {"total": 0, "items": []}


async def test_training_type_facets_count_only_loaded_dataset_exercises(client, catalog):
    actor = await register_user(client, "facets@example.com")
    response = await client.get("/api/v1/exercises/facets", headers=actor["headers"])
    assert response.status_code == 200, response.text
    assert response.json()["training_types"] == [
        {"value": "preactivation", "count": 2},
        {"value": "general_fitness", "count": 2},
    ]
    assert sum(value["count"] for value in response.json()["body_parts"]) == 5


async def test_training_type_facets_include_empty_collections(client):
    actor = await register_user(client, "empty-catalog@example.com")
    response = await client.get("/api/v1/exercises/facets", headers=actor["headers"])
    assert response.json()["training_types"] == [
        {"value": "preactivation", "count": 0},
        {"value": "general_fitness", "count": 0},
    ]


async def test_card_returns_both_types_without_exposing_dataset_identifiers(client, catalog):
    actor = await register_user(client, "card@example.com")
    response = await client.get(f"/api/v1/exercises/{catalog[1].id}", headers=actor["headers"])
    assert response.status_code == 200, response.text
    assert response.json()["training_types"] == ["preactivation", "general_fitness"]
    assert response.json()["body_part"] == "waist"
    assert not {"source", "external_id", "image_path", "gif_path"} & response.json().keys()
    custom = await client.get(f"/api/v1/exercises/{catalog[4].id}", headers=actor["headers"])
    assert custom.json()["training_types"] == []


async def test_invalid_training_type_is_rejected(client):
    actor = await register_user(client, "invalid-type@example.com")
    response = await client.get("/api/v1/exercises?training_type=unknown", headers=actor["headers"])
    assert response.status_code == 422


async def test_training_type_search_requires_authentication(client):
    response = await client.get("/api/v1/exercises?training_type=preactivation")
    assert response.status_code == 401


def test_curated_training_types_reference_known_translated_exercises():
    from app.core.exercise_catalog import ExerciseTrainingType, training_type_ids

    translations = json.loads((Path(__file__).parents[1] / "scripts/exercise_translations.json").read_text())
    for training_type in ExerciseTrainingType:
        ids = training_type_ids(training_type)
        assert ids and set(ids) <= translations.keys()
