"""Кураторские подборки по назначению, независимо от части тела и инвентаря.

Ключи — external_id exercises-dataset, не UUID конкретной БД. Нагрузка и дозировка
задаются тренером: подборка не является готовым предматчевым комплексом.
"""

from enum import StrEnum


class ExerciseTrainingType(StrEnum):
    preactivation = "preactivation"
    general_fitness = "general_fitness"


_TRAINING_TYPE_IDS: dict[ExerciseTrainingType, frozenset[str]] = {
    ExerciseTrainingType.preactivation: frozenset(
        {
            "0628",  # Шаги «монстра» (с резинкой)
            "0705",  # Боковая планка
            "0710",  # Отведение бедра в сторону
            "0979",  # Горизонтальный жим Паллофа с резинкой
            "0984",  # Внутренняя ротация бедра лёжа с резинкой
            "0993",  # Обратные разведения рук с резинкой
            "1002",  # Подъём прямой ноги лёжа с резинкой
            "1422",  # Наклон таза с переходом в мостик
        }
    ),
    ExerciseTrainingType.general_fitness: frozenset(
        {
            "0336",  # Выпады с гантелями
            "0413",  # Присед с гантелями
            "0431",  # Зашагивания с гантелями
            "0464",  # Планка с поворотом
            "0493",  # Отжимания с упором на возвышение
            "0501",  # Бёрпи с прыжком ноги врозь
            "0534",  # Гоблет-присед с гирей
            "0662",  # Отжимания
            "0685",  # Бег
            "0705",  # Боковая планка
            "0979",  # Горизонтальный жим Паллофа с резинкой
            "1004",  # Присед с резинкой
            "1008",  # Зашагивания с резинкой
            "1422",  # Наклон таза с переходом в мостик
            "1460",  # Выпады в ходьбе
            "1685",  # Присед с подъёмом рук вверх
        }
    ),
}


def training_type_ids(training_type: ExerciseTrainingType) -> frozenset[str]:
    return _TRAINING_TYPE_IDS[training_type]


def training_types_for(source: str | None, external_id: str | None) -> list[ExerciseTrainingType]:
    if source != "exercises_dataset" or external_id is None:
        return []
    return [kind for kind in ExerciseTrainingType if external_id in training_type_ids(kind)]
