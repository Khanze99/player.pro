# PlayerPro backend
VENV := .venv
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
COMPOSE := docker compose -f ../infra/docker-compose.yml

.PHONY: help install dev worker beat test lint format migration upgrade downgrade seed seed-reset seed-akbars seed-second-team seed-season-stats set-admin add-member branding foods foods-off exercises exercises-media delete-user delete-account seed-review-org infra-up infra-celery infra-down clean admin-root admin-root-disable

help: ## Список команд
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-12s\033[0m %s\n", $$1, $$2}'

$(VENV)/bin/activate:
	python3.12 -m venv $(VENV) || python3 -m venv $(VENV)

install: $(VENV)/bin/activate ## Создать venv и поставить зависимости
	$(PIP) install -r requirements.txt

dev: ## Запустить dev-сервер (нужны postgres+redis: make infra-up)
	$(VENV)/bin/uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

admin-root: ## Создать/сменить пароль системного root админки (интерактивно, 16–128 символов)
	$(PYTHON) scripts/manage_system_admin.py

admin-root-disable: ## Заблокировать системного root и отозвать его сессии
	$(PYTHON) scripts/manage_system_admin.py --disable

worker: ## Celery-воркер пересчёта DailyMetric (нужны postgres+redis)
	# OBJC_DISABLE_INITIALIZE_FORK_SAFETY — иначе prefork-воркер виснет на macOS
	# (в Docker/Linux не нужно).
	OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES $(VENV)/bin/celery -A app.celery_app worker --loglevel=info --concurrency=2

beat: ## Celery Beat: ставит ночной пересчёт по расписанию (нужен redis)
	$(VENV)/bin/celery -A app.celery_app beat --loglevel=info

test: ## Прогнать тесты (реальная PostgreSQL, БД playerpro_test)
	$(VENV)/bin/pytest -q

lint: ## Проверка ruff (линт + формат)
	$(VENV)/bin/ruff check app tests
	$(VENV)/bin/ruff format --check app tests

format: ## Автоформатирование и автофиксы
	$(VENV)/bin/ruff check --fix app tests
	$(VENV)/bin/ruff format app tests

migration: ## Создать autogenerate-миграцию: make migration m="описание"
	@test -n "$(m)" || (echo 'Нужно описание: make migration m="add locations table"'; exit 1)
	$(VENV)/bin/alembic revision --autogenerate -m "$(m)"

upgrade: ## Применить миграции до head
	$(VENV)/bin/alembic upgrade head

downgrade: ## Откатить последнюю миграцию
	$(VENV)/bin/alembic downgrade -1

seed: ## Демо-данные: команда 25 игроков + месяц нагрузки (не трогает реальных юзеров)
	$(PYTHON) scripts/seed_demo.py

seed-reset: ## Пересоздать демо-данные с нуля
	$(PYTHON) scripts/seed_demo.py --reset

seed-review-org: ## Тестовая организация для ревью сторов: выдуманный состав + review-player@ и review-coach@player-pro.ru [org="PlayerPro Demo"] [team="Демо-команда"] [refresh=1]
	$(PYTHON) scripts/seed_review_org.py $(if $(org),--org "$(org)",) $(if $(team),--team "$(team)",) $(if $(filter 1,$(refresh)),--refresh,)

seed-akbars: ## Локальное демо ХК Ак Барс: проверка без записи; apply=1 — создать 25 игроков и ревью-аккаунты
	$(PYTHON) scripts/seed_akbars_demo.py $(if $(filter 1,$(apply)),--apply,)

seed-second-team: ## Вторая команда в организации — проверка перевода игрока: make seed-second-team org="ФK РУБИН" team="Молодёжка" [count=4]
	@test -n "$(org)" -a -n "$(team)" || (echo 'Нужно: make seed-second-team org="ФK РУБИН" team="Молодёжка"'; exit 1)
	$(PYTHON) scripts/seed_second_team.py --org "$(org)" --team "$(team)" $(if $(count),--count $(count),)

seed-season-stats: ## Паспорт игрока — статистика по сезонам для уже существующих игроков команды: make seed-season-stats [org="ФK РУБИН"] [team="Основа"]
	$(PYTHON) scripts/seed_season_stats.py $(if $(org),--org "$(org)",) $(if $(team),--team "$(team)",)

branding: ## Тема организации: make branding org="ФК Рубин" f=themes/rubin.json [logo_file=герб.png]
	@test -n "$(org)" -a -n "$(f)" || (echo 'Нужно: make branding org="ФК Рубин" f=themes/rubin.json'; exit 1)
	$(PYTHON) scripts/seed_branding.py --org "$(org)" --file $(f) $(if $(logo),--logo $(logo),) $(if $(logo_file),--logo-file $(logo_file),)

foods: ## Базовый справочник продуктов (~50 позиций)
	$(PYTHON) scripts/import_foods.py

# country= (пустое) — импортировать без фильтра по стране: ~4 млн записей,
# поиск на таком объёме потребует pg_trgm (docs/plan-food-catalog.md)
country ?= russia
limit ?= 0
# cyrillic=0 — только пометка страны; по умолчанию берём и товары с кириллицей
# в названии: у трёх четвертей российского ассортимента страна не проставлена
cyrillic ?= 1

foods-off: ## Импорт дампа Open Food Facts: make foods-off f=dump.csv.gz [country=russia] [limit=0]
	@test -n "$(f)" || (echo 'Нужен путь: make foods-off f=en.openfoodfacts.org.products.csv.gz'; exit 1)
	$(PYTHON) scripts/import_foods.py --off $(f) --country "$(country)" --limit $(limit) $(if $(filter 1,$(cyrillic)),--cyrillic,)

exercises: ## Справочник упражнений: make exercises file=exercises.json [limit=0]
	@test -n "$(file)" || (echo 'Нужен путь: make exercises file=exercises.json'; exit 1)
	$(PYTHON) scripts/import_exercises.py --file $(file) --limit $(or $(limit),0)

# Картинки/GIF (180×180, Gym Visual — лицензия на использование подтверждена
# напрямую с правообладателем, не только условиями самого датасета). В git не
# кладём — те же 137 МБ бинарников навсегда раздули бы историю, как и дамп
# датасета выше; качаем по требованию тем же приёмом. Повторный запуск ничего
# не перекачивает, если каталог уже заполнен — удалите media/exercises для реимпорта.
# Заодно кладёт сам справочник: make exercises file=media/exercises/data/exercises.json
exercises-media: ## Картинки/GIF и exercises.json с GitHub: make exercises-media
	@if [ -d media/exercises/images ] && [ -d media/exercises/videos ] && [ -f media/exercises/data/exercises.json ]; then \
		echo "Уже загружено: $$(ls media/exercises/images | wc -l) картинок, $$(ls media/exercises/videos | wc -l) GIF."; \
		echo "Для повторной загрузки удалите media/exercises и запустите заново."; \
	else \
		mkdir -p media/exercises && \
		curl -sL -o /tmp/exercises-media.tar.gz "https://codeload.github.com/hasaneyldrm/exercises-dataset/tar.gz/refs/heads/main" && \
		tar -xzf /tmp/exercises-media.tar.gz -C media/exercises --strip-components=1 exercises-dataset-main/images exercises-dataset-main/videos exercises-dataset-main/data/exercises.json && \
		rm -f /tmp/exercises-media.tar.gz && \
		echo "Готово: $$(ls media/exercises/images | wc -l) картинок, $$(ls media/exercises/videos | wc -l) GIF."; \
	fi

delete-user: ## Удалить юзера со всеми данными: make delete-user identifier="a@b.com" [yes=1]
	@test -n "$(identifier)" || (echo 'Нужно: make delete-user identifier="a@b.com" [yes=1]'; exit 1)
	$(PYTHON) scripts/delete_user.py --identifier "$(identifier)" $(if $(filter 1,$(yes)),--yes,)

delete-account: ## Боевое удаление аккаунта по запросу (надгробие, как кнопка в приложении): make delete-account identifier="a@b.com" | user_id="<uuid>" [yes=1]
	@test -n "$(identifier)$(user_id)" || (echo 'Нужно: make delete-account identifier="a@b.com" [yes=1] или user_id="<uuid>" [yes=1]'; exit 1)
	$(PYTHON) scripts/delete_account.py $(if $(identifier),--identifier "$(identifier)",--user-id "$(user_id)") $(if $(filter 1,$(yes)),--yes,)

invite: ## Пригласить email в демо-организацию тестовой ролью: make invite org="ФK РУБИН" team="Основа" email="a@b.com" role=head_coach
	@test -n "$(org)" -a -n "$(team)" -a -n "$(email)" -a -n "$(role)" || (echo 'Нужно: make invite org="ФK РУБИН" team="Основа" email="a@b.com" role=head_coach'; exit 1)
	$(PYTHON) scripts/invite_staff.py --org "$(org)" --team "$(team)" --email "$(email)" --role "$(role)"

seed-player: ## Довключить реальный email в демо-команду с историей опросов/RPE (игрок уже должен существовать): make seed-player email="a@b.com" org="ФK РУБИН" team="Основа" [days=21] [load=steady] [wellness=mixed] [injured=1] [sex=female] [cycle=1]
	@test -n "$(email)" -a -n "$(org)" -a -n "$(team)" || (echo 'Нужно: make seed-player email="a@b.com" org="ФK РУБИН" team="Основа"'; exit 1)
	$(PYTHON) scripts/seed_player.py --email "$(email)" --org "$(org)" --team "$(team)" $(if $(days),--days $(days),) $(if $(load),--load $(load),) $(if $(wellness),--wellness $(wellness),) $(if $(filter 1,$(injured)),--injured,) $(if $(sex),--sex $(sex),) $(if $(filter 1,$(cycle)),--cycle,)

set-role: ## Сменить роль уже состоящего в организации участника (global_role + team_role разом): make set-role email="a@b.com" org="ФK РУБИН" team="Основа" role=coach
	@test -n "$(email)" -a -n "$(org)" -a -n "$(team)" -a -n "$(role)" || (echo 'Нужно: make set-role email="a@b.com" org="ФK РУБИН" team="Основа" role=coach'; exit 1)
	$(PYTHON) scripts/set_role.py --email "$(email)" --org "$(org)" --team "$(team)" --role "$(role)"

set-personal: ## Перевести участника организации в личный режим игрока (org_id=None), обратно — make set-role: make set-personal email="a@b.com"
	@test -n "$(email)" || (echo 'Нужно: make set-personal email="a@b.com"'; exit 1)
	$(PYTHON) scripts/set_personal.py --email "$(email)"

set-admin: ## Сделать уже существующего участника глобальным админом его организации: make set-admin email="a@b.com" org="ФK РУБИН"
	@test -n "$(email)" -a -n "$(org)" || (echo 'Нужно: make set-admin email="a@b.com" org="ФK РУБИН"'; exit 1)
	$(PYTHON) scripts/set_global_admin.py --email "$(email)" --org "$(org)"

add-member: ## Добавить в ещё одну команду без смены global_role: make add-member email="a@b.com" org="ФK РУБИН" team="Молодёжка" role=athlete
	@test -n "$(email)" -a -n "$(org)" -a -n "$(team)" -a -n "$(role)" || (echo 'Нужно: make add-member email="a@b.com" org="ФK РУБИН" team="Молодёжка" role=athlete'; exit 1)
	$(PYTHON) scripts/add_team_member.py --email "$(email)" --org "$(org)" --team "$(team)" --role "$(role)"

infra-up: ## Поднять PostgreSQL + Redis
	$(COMPOSE) up -d postgres redis

infra-celery: ## Поднять Celery worker + beat в контейнерах (проверка контейнерного пути)
	$(COMPOSE) up -d --build worker beat

infra-down: ## Остановить инфраструктуру
	$(COMPOSE) down

clean: ## Удалить venv и кэши
	rm -rf $(VENV) .pytest_cache .ruff_cache
	find . -type d -name __pycache__ -exec rm -rf {} +
