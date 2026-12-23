"""Offline checks. Run with python3 -m unittest discover -s infra/monitoring."""

import io
import json
import os
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs

import containers
import dashboard
import vk_alert


class MonitoringTest(unittest.TestCase):
    def test_dashboard_scoped_to_one_project(self):
        payload = dashboard.build("demo", "staging")
        positions = set()
        for widget in payload["widgets"]:
            position = widget["position"]
            positions.add((position["x"], position["y"]))
            for target in widget["chart"]["queries"]["targets"]:
                self.assertIn('project="folder__demo"', target["query"])
                self.assertIn('cluster="staging"', target["query"])
                self.assertIn('service="playerpro"', target["query"])
        self.assertEqual(len(positions), len(payload["widgets"]))

    def test_docker_snapshot(self):
        with patch.object(
            containers,
            "docker",
            side_effect=[
                ["1", "2", "3"],
                ["1 api running 1", "2 beat restarting 7", "3 migrate exited 0"],
                ["1 1.53% 0.3%"],
            ],
        ):
            services = containers.snapshot("playerpro-stand")["services"]
        self.assertEqual(
            services,
            {
                "api": {"running": 1, "restarts": 1, "cpu": 1.53, "memory": 0.3},
                "beat": {"running": 0, "restarts": 7},
            },
        )

    @patch.dict(
        os.environ,
        {
            "ALERT_TITLES_JSON": '{"a":"API"}',
            "DASHBOARD_URL": "https://example.invalid",
            "VK_PEER_ID": "1",
            "VK_API_VERSION": "test",
            "VK_BOT_TOKEN": "dummy",
        },
    )
    @patch.object(vk_alert, "urlopen")
    def test_private_notification(self, send):
        for event in (
            {"alertId": "other", "alertStatus": "ALARM"},
            {"alertId": "a", "alertStatus": "bad"},
        ):
            self.assertFalse(vk_alert.handler(event, None)["sent"])
        send.assert_not_called()
        for state in ("ALARM", "NO_DATA", "OK"):
            send.return_value = io.BytesIO(b'{"response": 7}')
            event = {
                "alertId": "a",
                "alertStatus": state,
                "labels": {"name": "private"},
            }
            self.assertTrue(vk_alert.handler(event, None)["sent"])
            body = parse_qs(send.call_args.args[0].data.decode())
            self.assertEqual(
                body["message"],
                [f"PlayerPro · {vk_alert.STATES[state]}\nAPI\nhttps://example.invalid"],
            )
        send.return_value = io.BytesIO(
            json.dumps({"error": {"error_code": 5}}).encode()
        )
        with self.assertRaises(RuntimeError):
            vk_alert.handler(event, None)
