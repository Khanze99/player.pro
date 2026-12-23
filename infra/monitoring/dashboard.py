"""Generate a Yandex Monium dashboard. Network access only with --create."""

import argparse
import json
import re
import subprocess


def selector(folder, cluster, name, *labels):
    parts = [
        f'project="folder__{folder}"',
        f'cluster="{cluster}"',
        'service="playerpro"',
        f'name="{name}"',
    ]
    return "{" + ", ".join([*parts, *labels]) + "}"


def build(folder, cluster):
    charts = [
        ("DAU / WAU / MAU · по Москве", [("pp_active", 'period="*"')]),
        ("Запросов в секунду · 1 мин", [("pp_api", 'stat="rps"')]),
        ("Задержка API · мс", [("pp_api", f'stat="p{p}_ms"') for p in (50, 95, 99)]),
        ("Доля ответов 5xx · %", [("pp_api", 'stat="error_pct"')]),
        (
            "Ошибки HTTP · за минуту",
            [("pp_api", 'stat="4xx"'), ("pp_api", 'stat="5xx"')],
        ),
        ("Ошибки по источникам · за минуту", [("pp_error_events", 'source="*"')]),
        ("Доступность PostgreSQL, Redis и брокера", [("pp_up", 'component="*"')]),
        ("Готовность не рассчитана за 5 минут", [("pp_stale_readiness",)]),
        (
            "Celery · время с последнего сигнала, с",
            [
                ("pp_heartbeat_age_seconds", f'component="{name}"')
                for name in ("worker", "beat", "processed")
            ],
        ),
        ("Celery · задачи в очереди", [("pp_queue",)]),
        ("Celery · задачи с момента сброса Redis", [("pp_tasks", 'result="*"')]),
        (
            "Ночной пересчёт · давность, с",
            [("pp_heartbeat_age_seconds", 'component="nightly"')],
        ),
        ("PostgreSQL · соединения", [("pp_db_connections",)]),
        (
            "PostgreSQL · блокировки и запросы дольше 1 с",
            [("pp_db_blocked",), ("pp_slow_queries",)],
        ),
        ("Redis · занято байт", [("pp_redis_bytes",)]),
        ("Диск данных API · занято, %", [("pp_disk_percent",)]),
        ("ВМ · доли времени CPU", [("system.cpu.utilization",)]),
        ("ВМ · память по состояниям, байт", [("system.memory.usage",)]),
        ("ВМ · нагрузка за минуту", [("system.cpu.load_average.1m",)]),
        ("HTTPS · успешный ответ", [("httpcheck.status", '"http.status_class"="2xx"')]),
        ("TLS · до истечения, с", [("httpcheck.tls.cert_remaining",)]),
        ("Потерянные записи логов API · накопительно", [("pp_logs_dropped_total",)]),
    ]
    charts.extend(
        [
            ("Docker · состояние контейнеров", [("pp_container", 'stat="running"')]),
            ("Docker · перезапуски", [("pp_container", 'stat="restarts"')]),
            ("Docker · CPU, %", [("pp_container", 'stat="cpu"')]),
            ("Docker · память от лимита, %", [("pp_container", 'stat="memory"')]),
            ("Docker · давность снимка, с", [("pp_container_age_seconds",)]),
            ("Доступность API для сборщика", [("up",)]),
            ("Давность опроса зависимостей, с", [("pp_poll_age_seconds",)]),
            ("HTTPS · время ответа, мс", [("httpcheck.duration",)]),
        ]
    )
    widgets = []
    for i, (title, items) in enumerate(charts):
        targets = [{"query": selector(folder, cluster, *fields)} for fields in items]
        widgets.append(
            {
                "position": {"x": (i % 2) * 18, "y": i // 2 * 8, "w": 18, "h": 8},
                "chart": {
                    "id": f"playerpro-{i}",
                    "title": title,
                    "queries": {"targets": targets},
                    "visualizationSettings": {"colorSchemeSettings": {"automatic": {}}},
                },
            }
        )
    return {
        "folderId": folder,
        "name": f"playerpro-{cluster}",
        "title": f"PlayerPro · {cluster}",
        "widgets": widgets,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", required=True)
    parser.add_argument("--cluster", default="production")
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch("[a-z0-9-]+", args.folder) or not re.fullmatch(
        "[a-z][a-z0-9-]{0,40}", args.cluster
    ):
        parser.error("Проверьте идентификатор каталога и имя кластера")
    payload = build(args.folder, args.cluster)
    if not args.create:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    import grpc
    import yandexcloud
    from google.protobuf.json_format import ParseDict
    from yandex.cloud.monitoring.v3.dashboard_pb2 import Dashboard
    from yandex.cloud.monitoring.v3.dashboard_service_pb2 import CreateDashboardRequest
    from yandex.cloud.monitoring.v3.dashboard_service_pb2_grpc import (
        DashboardServiceStub,
    )

    request = ParseDict(payload, CreateDashboardRequest())
    token = subprocess.check_output(["yc", "iam", "create-token"], text=True).strip()
    sdk = yandexcloud.SDK(iam_token=token)
    with grpc.secure_channel(
        "monitoring.api.cloud.yandex.net:443", grpc.ssl_channel_credentials()
    ) as channel:
        op = DashboardServiceStub(channel).Create(
            request, timeout=30, metadata=(("authorization", f"Bearer {token}"),)
        )
    result = sdk.wait_operation_and_get_result(op, response_type=Dashboard, timeout=90)
    if not getattr(result, "response", None):
        raise SystemExit(f"Проверьте результат операции {op.id} в Yandex Cloud")
    print(result.response.id)


if __name__ == "__main__":
    main()
