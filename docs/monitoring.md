# Мониторинг PlayerPro на одной ВМ

API отдаёт метрики в формате Prometheus. OpenTelemetry Collector считывает их по внутренней сети Docker каждые 30 секунд и отправляет вместе с техническими событиями в [Yandex Monium](https://monium.yandex.cloud/). Там же находятся дашборд, поиск по логам и алерты. Отдельных серверов Prometheus и Grafana в этой схеме нет. Техадминка не меняется.

Для этого изменения миграции не нужны. В текущей ветке есть отдельные миграции записи к специалистам, сроков ограничений и МКБ-10. Сверьте релизную ревизию и схему БД перед запуском. Инструкция далее относится к мониторингу на совместимой версии приложения.

## 1. Проверка на Mac без облака

Из корня проекта в первой вкладке запустите обычную локальную БД и API. Если dev-сервер уже работает, перезапустите его с указанными переменными. Используйте локальные настройки БД и канал OTP для разработки.

```bash
cd backend
make infra-up
make install
METRICS_HOST=127.0.0.1 METRICS_PORT=9101 OTEL_LOGS_ENDPOINT='' make dev
```

Во второй вкладке проверьте состояние через 15–20 секунд.

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:9101/metrics | grep -E '^pp_(up|active|api|error_events|poll_age_seconds)'
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/metrics
```

- Ожидается `ok`, по единице для postgres, redis и broker, а на порту 8000 для `/metrics` ожидается 404. При нулевом postgres проверьте миграции локальной БД.
- Откройте веб-кабинет через `cd web && API_URL=http://localhost:8000 npm run dev` либо PWA через `cd mobile && EXPO_PUBLIC_API_URL=http://localhost:8000 npx expo start --web`. Войдите тренером и откройте состав команды либо отправьте опрос от спортсмена. Можно использовать review-аккаунт. Для телефона укажите локальный адрес компьютера вместо localhost.
- Проверьте успешный ответ API на загрузку состава (`GET /api/v1/dashboard/teams/{team_id}/squad-status`) или отправку опроса (`POST /api/v1/wellness`). Через 15–20 секунд выполните `curl -fsS http://127.0.0.1:9101/metrics | grep '^pp_active'`. Первый такой запрос аккаунта за день увеличит DAU на единицу. Повторное открытие состава с другого устройства сохранит то же значение. Тестовые аккаунты домена demo.playerpro.local пропускаются.
- Учёт запускается на сервере после ответа API. Клиент отправляет на `/api/v1/telemetry/events` только ошибки. Старые сигналы `active` получают 204 для совместимости и пропускаются при расчёте. В Monium учитывайте ещё до 30 секунд на очередной опрос Collector и время доставки.
- Для проверки ошибок в консоли **локального** кабинета после входа выполните `window.dispatchEvent(new ErrorEvent('error'))`. В течение минуты появится `pp_error_events{source="web"}` больше нуля. На PWA источник будет `pwa`. Передавать персональные данные для проверки не нужно.
- Для проверки Celery на отдельной локальной среде запустите `METRICS_PORT=9101 make worker` и `METRICS_PORT=9101 make beat` в двух вкладках из backend. Не запускайте второй экземпляр beat на том же брокере. Спустя две минуты проверьте `pp_heartbeat_age_seconds` на порту 9101. Возраст сигналов worker, beat и processed должен сбрасываться. Без этих процессов начальное значение 259200 означает отсутствие сигнала. Снимки Docker и метрики ВМ нужны только на сервере.

Быстрые проверки конфигурации из корня без ключей и без обращения к облаку

```bash
python3 -m unittest discover -s infra/monitoring
python3 infra/monitoring/dashboard.py --folder demo > /tmp/playerpro-dashboard.json
MONIUM_PROJECT=folder__demo MONIUM_API_KEY=test docker compose --env-file infra/.env.example \
  -f infra/docker-compose.stand.yml -f infra/docker-compose.monitoring.yml --profile web config -q
```

## 2. Подготовка Yandex Cloud

1. Выберите каталог продакшена и проект Monium `folder__<ID каталога>`. Создайте отдельный сервисный аккаунт для Collector. Дайте ему роль `monium.telemetry.writer` в этом каталоге и создайте API-ключ с областью `yc.monium.telemetry.write`. [Авторизация и заголовки OTLP](https://yandex.cloud/ru/docs/monium/collector/otlp-protocol).
2. На ВМ добавьте в существующий `/opt/player.pro/infra/.env` три строки ниже, подставив реальные значения. Доступ к файлу оставьте только владельцу. Ключ используется только контейнером collector. Не выводите полный `docker compose config` в общий лог.
3. Проверьте исходящий доступ с ВМ к `ingest.monium.yandex.cloud:443` и публичным HTTPS-адресам PlayerPro. Открывать входящие порты 9101 или 4318 не нужно.

```dotenv
MONIUM_PROJECT=folder__<ID каталога>
MONIUM_CLUSTER=production
MONIUM_API_KEY=<секрет API-ключа>
```

## 3. Запуск на ВМ

Сначала доставьте проверенную ревизию с новыми файлами на ВМ обычным релизным процессом. Сохраните локальные TLS-конфиги и настройки сервера. Выполняйте от root. Для следующих обновлений также используйте оба файла Compose, иначе при пересоздании API и Celery настройки мониторинга пропадут. Не собирайте все сервисы одновременно с `up --build` из-за общего тега backend.

```bash
cd /opt/player.pro
git status --short
git log -1 --oneline
dcmon() {
  docker compose --env-file infra/.env -f infra/docker-compose.stand.yml \
    -f infra/docker-compose.monitoring.yml --profile web "$@"
}
dcmon config -q &&
dcmon pull collector &&
dcmon build api &&
dcmon build admin &&
dcmon run --rm --no-deps api alembic current &&
dcmon run --rm --no-deps api alembic heads
```

Если ревизии различаются, сначала пройдите обычный релиз с резервной копией и миграциями по [руководству деплоя](deploy.md). Команды ниже предполагают уже работающие PostgreSQL и Redis, совпадающие ревизии и запускают только нужные сервисы. Возможен короткий перерыв при замене API и кабинета.

```bash
install -d -m 755 /var/lib/playerpro-monitoring/runtime
install -m 644 infra/monitoring/containers.py /var/lib/playerpro-monitoring/containers.py
dcmon up -d --no-deps --force-recreate collector &&
dcmon up -d --no-deps --wait api worker beat &&
dcmon up -d --no-deps admin
dcmon ps
dcmon logs --tail=40 collector worker beat
curl -fsS https://app.player-pro.ru/health
curl -fsSI https://admin.player-pro.ru/login
```

Для графиков Docker проверьте, что на ВМ работает cron. Установите опрос раз в минуту. Скрипт пишет только числа по известным сервисам в JSON, API читает его через том только для чтения. Docker socket контейнерам не передаётся. При изменении скрипта обновите установленную копию.

```bash
/usr/bin/python3 /var/lib/playerpro-monitoring/containers.py &&
printf '%s\n' 'PATH=/usr/local/bin:/usr/bin:/bin' \
  '* * * * * root /usr/bin/python3 /var/lib/playerpro-monitoring/containers.py' \
  > /etc/cron.d/playerpro-monitoring
chmod 644 /etc/cron.d/playerpro-monitoring
systemctl is-active cron
```

Через две минуты проверьте внутренний экспорт и логи сборщика.

```bash
dcmon exec -T api python -c 'from urllib.request import urlopen; print(urlopen("http://127.0.0.1:9101/metrics", timeout=3).read().decode())' \
  | grep -E '^pp_(active|up|queue|heartbeat_age_seconds|container_age_seconds|poll_age_seconds)'
dcmon logs --since=2m collector
```

Проверьте `pp_up=1` у трёх зависимостей, возраст снимка Docker 0–120 секунд, обновление worker, beat и processed. Возраст ночного пересчёта станет корректным после первого успешного прогона. Проверьте доступы к ключу и проекту при ошибках Unauthenticated или PermissionDenied. Пустые логи Collector сами по себе не подтверждают доставку.

## 4. Дашборд

Откройте метрики в Monium и проверьте [запрос](https://yandex.cloud/ru/docs/monium/concepts/querying-functions) со своим ID. Должен появиться ряд со значением 1.

```text
{project="folder__<ID каталога>", cluster="production", service="playerpro", name="up"}
```

Создайте дашборд **один раз** с компьютера, где настроен `yc` и есть права на создание дашбордов в нужном каталоге. В `--folder` передайте ID без префикса. Подставьте значение вручную. Без `--create` скрипт только печатает JSON. [Справка по DashboardService](https://yandex.cloud/ru/docs/monium/operations/dashboard/api-examples).

```bash
FOLDER_ID='<ID каталога>'
python3 -m venv infra/monitoring/.venv
infra/monitoring/.venv/bin/python -m pip install yandexcloud==0.421.0
infra/monitoring/.venv/bin/python infra/monitoring/dashboard.py --folder "$FOLDER_ID" --create
```

Откройте **PlayerPro · production**, выберите последний час. Проверьте 30 графиков, в том числе `up`, RPS, ошибки, Docker и четыре URL. Для поиска ошибок в разделе логов выберите тот же проект, кластер production и сервис playerpro. Откройте свежий отчёт в приложении и проверьте DAU после обновления API. В первый день DAU, WAU и MAU могут совпадать.

## 5. Алерты и VK

Создайте в Monium пороговые алерты по запросам соответствующих графиков. Это стартовые настройки для одной ВМ. Для нескольких рядов проверяйте каждый отдельно. Отключите заполнение пропусков последним значением для контроля доступности.

| Сигнал | Когда уведомить |
| --- | --- |
| `up` | 0 в течение 2 минут либо **нет данных 3 минуты**. Последнее обнаруживает остановку всей ВМ или Collector |
| `pp_poll_age_seconds` | выше 90 секунд |
| `pp_up` | любая зависимость равна 0 две минуты |
| `pp_heartbeat_age_seconds` | worker старше 90 секунд, beat или processed старше 180 секунд |
| `pp_heartbeat_age_seconds{component="nightly"}` | старше 26 часов. Включить после первого успешного ночного пересчёта, только если он включён |
| `pp_stale_readiness` | больше 0 ещё 5 минут после появления |
| `pp_api{stat="5xx"}` | от 3 ошибок за минуту, отдельное предупреждение при p95 выше 1500 мс 5 минут |
| `pp_error_events` | от 5 событий за минуту по источнику. Для celery достаточно одного |
| `pp_disk_percent` | больше 85% в течение 5 минут |
| `pp_container_age_seconds` | меньше 0 либо больше 180 секунд |
| `httpcheck.status` для 2xx | 0 или нет данных по URL 3 минуты |
| `httpcheck.tls.cert_remaining` | меньше 1 209 600 секунд, то есть 14 дней |

Для уведомлений при падении ВМ обработчик VK работает в облаке. [Инструкция по каналу Cloud Functions](https://yandex.cloud/ru/docs/monium/operations/alert/create-channel-function).

1. Создайте приватную функцию Python с файлом `infra/monitoring/vk_alert.py`, точкой входа `vk_alert.handler`, таймаутом 10 с и асинхронным вызовом. Для вызова из Monium создайте отдельный сервисный аккаунт с ролями `functions.functionInvoker` и `functions.viewer`.
2. В настройках функции укажите `VK_BOT_TOKEN` через секрет Lockbox, `VK_PEER_ID` для беседы с ботом, `VK_API_VERSION` для используемой версии API VK и `DASHBOARD_URL` из браузера. Боту нужны права отправлять сообщения в эту беседу.
3. В Monium откройте **Алерты и SLO → Алерты**. Скопируйте полные ID созданных алертов вместе с префиксом проекта. В переменной окружения функции `ALERT_TITLES_JSON` замените `id1` и `id2` в примере `{"id1":"API недоступен","id2":"Нет сигнала Celery"}` на эти ID. Заголовки справа задают текст для VK. Пока алерты создаются, можно указать `{}`. Функция отправит уведомление только для указанного ID и известного статуса.
4. В Monium откройте **Алерты и SLO → Способы уведомления**, создайте канал Cloud Function, выберите функцию и аккаунт вызова, привяжите его к нужным алертам. Включите уведомления об отсутствии данных и восстановлении. Для проверки используйте отдельную тестовую беседу и временный порог на `up`, затем верните нормальный порог и проверьте восстановление. Останавливать рабочую ВМ для теста не нужно.

## 6. Клиенты и границы измерений

- Кабинет обновляется при сборке admin. Для PWA соберите `cd mobile && EXPO_PUBLIC_API_URL=https://app.player-pro.ru npx expo export --platform web` и выложите содержимое `mobile/dist/` в `/opt/player.pro/infra/web/` по [шагу 4b](deploy.md). iOS использует PWA. Для Android включите изменения в следующий APK по профилю `voice-preview`. Новый APK нужен для отправки клиентских ошибок. Серверный учёт активности работает и со старыми версиями.
- API учитывает пользователя после успешного (2xx) запроса из списка ACTIVITY_ROUTES в backend/app/services/telemetry_service.py. Среди действий — отправка wellness или RPE, просмотр состава, отчёта, аналитики, запись к специалисту. При чтении отчёта тренером учитывается тренер. Вход, refresh токена, периодические запросы уведомлений и клиентские ошибки пропускаются. Чтение из кэша без запроса к API не учитывается. При смене определения прежние записи остаются до выхода из соответствующего окна. DAU, WAU, MAU охватывают 1, 7 и 30 календарных дней по Москве, включая сегодня. В Redis хранится время последнего события по HMAC идентификатора. Очистка Redis или смена ключа влияет на статистику. В Monium уходят только общие числа, без разреза по игрокам и командам.
- Запросы API считаются для `/api/v1/` за последнюю минуту. Для p50/p95/p99 берутся до 20 000 последних запросов из этой минуты. Схема рассчитана на один процесс API. Опрос зависимостей выполняется примерно раз в 15 секунд. Интервал выгрузки метрик API и ВМ составляет 30 секунд, проверки HTTPS с самой ВМ выполняются раз в минуту. Отдельный внешний пробник не создаётся.
- Логи содержат технические события API, Celery и доступные клиенту JS-ошибки. Исключения передаются без текста и аргументов. Нет полной трассировки, нативных краш-дампов и гарантии доставки при мгновенном завершении приложения. Сбой отправки не блокирует запросы, часть событий может потеряться. Смотрите `pp_logs_dropped_total` и логи Collector. Доставка текущих заявок лендинга в Telegram не меняется.
- Контейнер Collector ограничен 160 МиБ и 0,30 CPU. Это лимиты, фактическое потребление проверьте через `docker stats --no-stream`. После первых суток проверьте объём переданных данных и расходы в биллинге.

## 7. Отключение

Приостановите алерты на отсутствие данных, чтобы плановое отключение не вызвало тревогу. На ВМ в той же сессии остановите сборщик, уберите задание из cron и пересоздайте только три сервиса базовым Compose. БД и тома останутся на месте. Для отключения сохраните переменные Monium до завершения команды `dcmon`.

```bash
dcmon stop collector
mv /etc/cron.d/playerpro-monitoring /var/lib/playerpro-monitoring/cron.disabled
docker compose --env-file infra/.env -f infra/docker-compose.stand.yml --profile web \
  up -d --no-deps --force-recreate api worker beat
curl -fsS https://app.player-pro.ru/health
```

Без METRICS_PORT экспорт выключен. Обновлённые клиенты по-прежнему могут отправлять события, API отвечает 204 без записи. Если отказ от мониторинга постоянный, отзовите ключ и отключите облачные уведомления.
