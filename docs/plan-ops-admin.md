# Техническая консоль PlayerPro на SQLAdmin

Дата: 2026-12-14. Статус: реализовано и проверено локально — только системный root
и пароль, без OTP и клубных аккаунтов. Консоль не задеплоена; production root и пароль
не создавались.
Дополняет ТЗ о клубных ролях, не заменяет Next.js-кабинет тренера.

## Принятые решения

- Путь https://player-pro.ru/admin, SQLAdmin внутри FastAPI. Дополнительного процесса,
  ORM, базы данных и frontend-сборки нет. Консоль всегда подключена к API.
- Учётная запись root независима от users, global_role, team memberships, email,
  OTP/review-кодов и продуктовых JWT. Клубный admin/coach/medic/player никогда не
  получает доступ автоматически. Предыдущий UUID-allowlist удаляется.
- Только один username=root (CHECK + UNIQUE), создаётся вручную CLI. Нет дефолтного
  пароля, автосоздания при старте или пароля в конфиге. CLI запрашивает пароль дважды
  через getpass, не принимает его аргументом и не печатает. Минимум 16 символов.
- Argon2id (64 MiB, time_cost=3, parallelism=1), хэш в отдельной таблице.
  Проверка в worker thread с ограничением параллелизма, IP rate limit до проверки
  хэша. Пароль — SecretStr, без логов, raw errors и возвращения формы с паролем.
- Сессия: отдельная таблица, случайный токен, в БД только SHA-256, 15 минут
  абсолютного TTL; блокировка root/смена пароля/выход отзывают сессии.
  Подписанная cookie HttpOnly/SameSite Strict/Path=/admin/Secure в production.
  Новый salt подписи инвалидирует все прежние OTP-cookie. Product refresh не используется.
- CSRF на login/logout/actions, проверка Origin (null/foreign запрещены), GET не меняет
  данные. No-store, Referrer-Policy=same-origin, frame-ancestors none, локальные ассеты.
  В production HTTPS на player-pro.ru или явно доверенный TLS-терминирующий proxy.
- Метаданные пользователей/организаций/команд/членств/заявок читаются root по всем
  организациям. Медицинские модели, профили, auth/root credentials/session таблицы и
  экспорт не регистрируются. Generic create/edit/delete отключены.
- Root не привязан к клубу. Формы действий требуют явную организацию; team/athlete
  сверяются с выбранным org_id. Приглашения используют существующий сервис, категории
  ролей и явное принятие; root сохраняется как настоящий отправитель, без подмены
  пользователя клуба. Пересчёт через существующие Celery задачи, notify=false.
- Новый тип actor — SystemAdminActor(id, org_id) только внутри сервисов. Он не
  создаётся из токена или входа публичного API. Нормальные authz-правила не расширяют
  права клубных пользователей. При принятии приглашения проверяется активность root.

## Схема и миграция (db-architect)

- system_admins: UUID PK, username=root UNIQUE/CHECK, password_hash, is_active,
  created_at/updated_at timestamptz. Никаких email/org_id/глобальных ролей.
- system_admin_sessions: UUID PK, system_admin_id FK+index, token_hash UNIQUE,
  expires_at index, revoked, created_at timestamptz.
- AuditLog: прежний actor_id nullable + system_admin_id nullable FK/index;
  CHECK ровно один actor. Старый аудит сохраняется без изменения actor_id.
- Invitation: прежний invited_by nullable + invited_by_system_admin_id FK/index;
  CHECK ровно один отправитель. Существующие приглашения не изменяются.
- Это необходимо, чтобы действия root не выполнялись и не логировались от имени
  реального пользователя клуба. Нельзя создавать фиктивного athlete/admin в users.
- Alembic autogenerate на одноразовой БД до старого head, ревью, upgrade/downgrade.
  Откат не должен терять credentials/историю молча: при наличии хотя бы одной записи
  system_admins downgrade явно блокируется до отдельного решения по данным.

## Контракт и выкатка

- GET/POST /admin/login: username/password, одинаковая ошибка для неверных данных.
- GET /admin/logout: подтверждение; POST: отзыв сессии.
- GET /admin/: metadata; GET/POST /admin/operations: invite/recalc с org_id.
- GET /admin/jobs/{id}: только последние 10 запусков текущей root-сессии.
- CLI make admin-root: создание/смена пароля; make admin-root-disable: блокировка.
- Сначала backend-образ и миграция на стенде/production штатным порядком, затем
  создать root интерактивно на сервере. Не задавать production
  пароль в чате, исходниках или tracked-файле. Самостоятельно production не менять.

## Приёмка

1. Новая схема и миграция: прямые ограничения, upgrade/downgrade, сохранение старых данных.
2. Пароль/CLI: хэш вместо plaintext, отсутствие дефолта, повторное создание/смена,
   отзыв старых сессий; отдельные негативные сценарии обычных пользователей и OTP.
3. Реальная PostgreSQL: root login/logout/expiry/disable/CSRF/rate-limit, права и
   отсутствие секретов в metadata, forged legacy/product cookie/JWT не принимаются.
4. Приглашение root → уведомление → принятие; корректный системный sender/audit,
   club invites и прочая логика не меняют поведения. Пересчёт на Celery eager.
5. Lint, dependency check, смежные тесты, Chrome smoke с живым сервером и синтетикой.
6. Security/code review, документация и обновлённые превью.

## Результаты проверки

- **211 passed** на настоящей одноразовой PostgreSQL 16, без рабочих томов.
  Состав прогона в `backend/tests/`:
  `test_ops_admin.py`, `test_system_root_migration.py`, `test_system_admin_cli.py`,
  `test_auth_flow.py`, `test_authz.py`, `test_invites.py`, `test_incoming_invites.py`,
  `test_invitation_notifications.py`, `test_multi_team_invites.py`,
  `test_head_coach_invites.py`, `test_role_category.py`, `test_account_deletion.py`,
  `test_team_transfer.py`, `test_invitation_migrations.py`.
- Отдельно проверены upgrade старого head → `c93e2d8db256`, `alembic check`,
  downgrade/re-upgrade. Старые приглашения и аудит сохраняются; откат с root-данными
  блокируется тестируемой ошибкой, ограничения actor/sender проверены напрямую.
- CLI проверен в настоящем PTY: создание без User, скрытый ввод, отсутствие пароля
  в выводе, смена/отзыв сессий и блокировка.
- Chrome/Playwright + живой uvicorn/PostgreSQL: root/password-вход, список metadata,
  формы с организацией, без JS ошибок и горизонтального переполнения. Снимки:
  `docs/design/sqladmin/`. Все данные синтетические; внешние запросы блокировались.
- На финальном ревью воспроизведено устаревшее состояние root в identity map ORM:
  смена пароля/блокировка через другое соединение не обновляла объект перед выдачей
  сессии. Исправлено принудительным обновлением под блокировкой строки; оба сценария
  покрыты регрессионными тестами на двух настоящих соединениях, сначала падавшими.
- `make lint`, отдельный lint/format CLI и миграции, `pip check`, `git diff --check` прошли.
- Выполнено целевое code/security review: изоляция root от продуктовых ролей,
  пароль и его обработка вне event loop, отзыв сессий, CSRF/Origin, закрытие CRUD/экспорта,
  соответствие организации, системный sender/audit, безопасная миграция.
- Это профильный регрессионный прогон, не весь backend suite и не полный аудит
  зависимостей. Production SMTP/Redis/TLS, производительность ВМ и Python 3.12 в
  production-контейнере не проверялись (локальное окружение Python 3.13).
- Известные ограничения: MFA нет; общий origin с лендингом повышает важность защиты
  от XSS; публикация Celery задач не exactly-once. Подробности и меры — `docs/ops-admin.md`.

Не входит: парольный вход пользователей продукта, новые роли в мобильном клиенте,
редактирование медданных, автоматический деплой, публичная регистрация root.
