"""Uptime configuration and response checks; no GCP credentials or emails."""

import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

spec = importlib.util.spec_from_file_location("cloud_uptime", Path(__file__).resolve().parents[1] / "cloud_uptime.py")
uptime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(uptime)


class Response(io.BytesIO):
    status = 200


class FakeAPI:
    project = "atlas-513600"

    def __init__(self):
        self.resources = {}
        self.writes = []

    def list(self, collection):
        return self.resources.get(collection, [])

    def request(self, method, path, body):
        self.writes.append((method, path, body))
        if method == "POST":
            collection = path.rsplit("/", 1)[-1]
            items = self.resources.setdefault(collection, [])
            item = dict(body, name=path + "/" + str(len(items) + 1))
            items.append(item)
            return item
        name = path.split("?")[0]
        collection = name.split("/")[-2]
        items = self.resources[collection]
        index = next(i for i, x in enumerate(items) if x["name"] == name)
        items[index] = dict(items[index], **body)
        return items[index]


class UptimeTest(unittest.TestCase):
    def test_api_errors_identify_resource_and_redact_email(self):
        api = object.__new__(uptime.Monitoring)
        api.token = "not-a-real-token"
        error = HTTPError("https://monitoring.googleapis.com", 400, "Bad Request", {},
                          io.BytesIO(json.dumps({"error": {"message":
                              "Invalid field labels for person@example.com"}}).encode()))
        with patch.object(uptime, "urlopen", side_effect=error):
            with self.assertRaises(RuntimeError) as caught:
                api.request("PATCH", "projects/atlas-513600/notificationChannels/1", {})
        self.assertIn("notificationChannels/1", str(caught.exception))
        self.assertIn("Invalid field labels", str(caught.exception))
        self.assertNotIn("person@example.com", str(caught.exception))
        self.assertNotIn(api.token, str(caught.exception))

    def test_rejects_credentials_paths_and_insecure_origins(self):
        for url in ("http://example.com", "https://user:password@example.com",
                    "https://example.com/path", "https://example.com?token=secret",
                    "https://example.com:8443", "https://example.com#fragment"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                uptime.check_configs("atlas-513600", url)

    def test_readiness_checks_json_not_just_http_success(self):
        def opener(url, **kwargs):
            return Response(b"<title>ATLAS</title>" if url.endswith("/") else b'{"status":"broken"}')
        with self.assertRaisesRegex(RuntimeError, "content from /readyz"):
            uptime.preflight(uptime.DEFAULT_URL, opener)

    def test_jsonpath_exact_match_uses_a_json_encoded_literal(self):
        check = uptime.check_configs("atlas-513600", uptime.DEFAULT_URL)[1]
        matcher = check["contentMatchers"][0]
        # The remote API parses this field as JSON before comparing $.status.
        # A plain 'ready' string is invalid JSON and causes creation to fail.
        expected = json.loads(matcher["content"])
        self.assertEqual(expected, "ready")
        self.assertEqual(json.loads('{"status":"ready"}')["status"], expected)
        self.assertNotEqual(json.loads('{"status":"broken"}')["status"], expected)

    def test_homepage_rejects_unrelated_success_page(self):
        with self.assertRaisesRegex(RuntimeError, "content from /"):
            uptime.preflight(uptime.DEFAULT_URL, lambda *a, **k: Response(b"Upstream error"))

    def test_both_expected_responses_pass(self):
        seen = []

        def opener(url, **kwargs):
            seen.append(url)
            return Response(b"<title>ATLAS</title>" if url.endswith("/") else b'{"status": "ready"}')
        uptime.preflight(uptime.DEFAULT_URL, opener)
        self.assertEqual(len(seen), 2)

    def test_repeat_apply_reuses_resources_and_rotates_recipient(self):
        api = FakeAPI()
        uptime.apply(api, uptime.DEFAULT_URL, "first@example.com")
        self.assertEqual([len(api.list(k)) for k in
                          ("notificationChannels", "uptimeCheckConfigs", "alertPolicies")], [1, 2, 2])
        uptime.apply(api, uptime.DEFAULT_URL, "second@example.com")
        self.assertEqual(len([x for x in api.writes if x[0] == "POST"]), 5)
        for method, path, body in api.writes:
            if method == "PATCH" and "/uptimeCheckConfigs/" in path:
                self.assertNotIn("monitoredResource", path)
                self.assertNotIn("monitoredResource", body)
        self.assertEqual(api.list("notificationChannels")[0]["labels"]["email_address"], "second@example.com")
        for policy in api.list("alertPolicies"):
            channel = api.list("notificationChannels")[0]["name"]
            self.assertEqual(policy["notificationChannels"], [channel])
            threshold = policy["conditions"][0]["conditionThreshold"]
            self.assertIn('metric.label.check_id=', threshold["filter"])
            self.assertEqual(threshold["thresholdValue"], 1)
            self.assertEqual(threshold["duration"], "300s")

    def test_existing_check_cannot_silently_switch_to_a_different_host(self):
        api = FakeAPI()
        config = uptime.check_configs(api.project, uptime.DEFAULT_URL)[0]
        uptime.upsert(api, "uptimeCheckConfigs", config, "httpCheck")
        other = uptime.check_configs(api.project, "https://other.example.com")[0]
        with self.assertRaisesRegex(RuntimeError, "another resource"):
            uptime.upsert(api, "uptimeCheckConfigs", other, "httpCheck")
        self.assertEqual(len(api.writes), 1)

    def test_unmanaged_resources_and_duplicates_are_not_overwritten(self):
        api = FakeAPI()
        config = uptime.check_configs(api.project, uptime.DEFAULT_URL)[0]
        api.resources["uptimeCheckConfigs"] = [dict(config, userLabels={})]
        with self.assertRaisesRegex(RuntimeError, "unmanaged"):
            uptime.upsert(api, "uptimeCheckConfigs", config, "httpCheck")
        api.resources["uptimeCheckConfigs"] *= 2
        with self.assertRaisesRegex(RuntimeError, "Duplicate"):
            uptime.upsert(api, "uptimeCheckConfigs", config, "httpCheck")
        self.assertEqual(api.writes, [])

    def test_plan_is_offline_and_contains_no_recipient(self):
        with patch.object(uptime, "Monitoring") as api, patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(uptime.main(["plan"]), 0)
        api.assert_not_called()
        plan = json.loads(out.getvalue())
        self.assertEqual(len(plan["checks"]), 2)
        self.assertNotIn("email_address", out.getvalue())
        for check in plan["checks"]:
            self.assertTrue(check["httpCheck"]["validateSsl"])
            self.assertEqual(check["period"], "300s")
            self.assertEqual(check["monitoredResource"]["labels"]["project_id"], "atlas-513600")

    def test_apply_without_recipient_cannot_change_cloud(self):
        with patch.object(uptime, "Monitoring") as api, patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(uptime.main(["apply"]), 1)
        api.assert_not_called()


if __name__ == "__main__":
    unittest.main()
