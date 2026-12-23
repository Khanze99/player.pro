"""Private Yandex Cloud Function. Configure as a Monium notification channel."""

import json
import os
import secrets
from urllib.parse import urlencode
from urllib.request import Request, urlopen

STATES = {
    "ALARM": "🔴 Сбой",
    "WARN": "🟠 Предупреждение",
    "WARNING": "🟠 Предупреждение",
    "OK": "🟢 Восстановлено",
    "NO_DATA": "🔵 Нет данных",
    "NODATA": "🔵 Нет данных",
}


def handler(event, context):
    # Only public, pre-approved titles from our config can reach the chat.
    title = json.loads(os.environ["ALERT_TITLES_JSON"]).get(event.get("alertId"))
    status = STATES.get(str(event.get("alertStatus", "")).upper().replace(" ", "_"))
    if not title or not status:
        return {"sent": False}
    message = f"PlayerPro · {status}\n{title}\n{os.environ['DASHBOARD_URL']}"
    data = urlencode(
        {
            "peer_id": os.environ["VK_PEER_ID"],
            "access_token": os.environ["VK_BOT_TOKEN"],
            "message": message,
            "random_id": secrets.randbelow(2**31 - 1) + 1,
            "v": os.environ["VK_API_VERSION"],
        }
    )
    request = Request("https://api.vk.com/method/messages.send", data=data.encode())
    with urlopen(request, timeout=5) as response:
        result = json.load(response)
    if not result.get("response"):
        raise RuntimeError("VK rejected the alert")
    return {"sent": True}
