"""Logging query and evidence-verification tests; no GCP access required."""

import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("cloud_logs", Path(__file__).resolve().parents[1] / "cloud_logs.py")
logs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(logs)


def event(run, name, severity, *, synthetic=True):
    return {"severity": severity, "jsonPayload": {
        "verification_id": run, "event": name, "synthetic": synthetic,
    }}


class LogsTest(unittest.TestCase):
    def test_queries_are_scoped_to_project_cluster_location_and_namespace(self):
        query = logs.build_filter()
        for field, value in (("project_id", "atlas-513600"), ("location", "us-east1"),
                             ("cluster_name", "atlas-dev-cluster"), ("namespace_name", "atlas")):
            self.assertIn(f'resource.labels.{field}="{value}"', query)

    def test_campaign_id_is_a_quoted_literal_not_a_query_fragment(self):
        campaign = 'test"\nOR severity>=DEBUG'
        query = logs.build_filter(campaign_id=campaign)
        self.assertIn("jsonPayload.campaign_id=" + json.dumps(campaign), query)
        self.assertNotIn('\nOR severity>=DEBUG', query)

    def test_unknown_service_cannot_inject_a_regex(self):
        with self.assertRaises(ValueError):
            logs.build_filter(service=".*")

    def test_errors_query_includes_plain_python_error_messages(self):
        query = logs.build_filter(service="coordinator", errors=True)
        self.assertIn('^atlas-coordinator-', query)
        self.assertIn("severity>=ERROR", query)
        self.assertIn("Traceback", query)

    def test_smoke_requires_two_severities_from_the_same_run(self):
        entries = [event("one", "logging.smoke.started", "INFO"),
                   event("two", "logging.smoke.handled_error", "ERROR")]
        self.assertEqual(logs.check_smoke(entries), [])
        entries.append(event("one", "logging.smoke.handled_error", "ERROR"))
        self.assertEqual(logs.check_smoke(entries), ["one"])

    def test_smoke_rejects_payload_severity_not_promoted_by_logging(self):
        entries = [event("one", "logging.smoke.started", "INFO"),
                   event("one", "logging.smoke.handled_error", "DEFAULT")]
        self.assertEqual(logs.check_smoke(entries), [])

    def test_smoke_does_not_accept_non_synthetic_application_events(self):
        entries = [event("one", "logging.smoke.started", "INFO", synthetic=False),
                   event("one", "logging.smoke.handled_error", "ERROR", synthetic=False)]
        self.assertEqual(logs.check_smoke(entries), [])

    def test_gcloud_query_uses_argument_list_without_shell_execution(self):
        response = type("Response", (), {"returncode": 0, "stdout": "[]"})()
        with patch.object(logs.subprocess, "run", return_value=response) as run:
            self.assertEqual(logs.read_logs('textPayload:"example"',
                             project="atlas-513600", freshness="1h", limit=20), [])
        argv = run.call_args.args[0]
        self.assertIn('textPayload:"example"', argv)
        self.assertIn("--order=desc", argv)  # gcloud freshness applies to descending queries.
        self.assertNotIn("shell", run.call_args.kwargs)

    def test_empty_read_is_not_reported_as_success(self):
        with patch.object(logs, "read_logs", return_value=[]), patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(logs.main(["read"]), 1)

    def test_evidence_file_cannot_be_silently_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "evidence.json"
            path.write_text("existing")
            with patch.object(logs, "read_logs") as read, patch("sys.stderr", new_callable=io.StringIO):
                with self.assertRaises(SystemExit):
                    logs.main(["read", "--output", str(path)])
            read.assert_not_called()
            self.assertEqual(path.read_text(), "existing")

    def test_verify_requires_explicit_run_to_avoid_accepting_old_evidence(self):
        with patch.object(logs, "read_logs") as read, patch("sys.stderr", new_callable=io.StringIO):
            with self.assertRaises(SystemExit):
                logs.main(["verify"])
        read.assert_not_called()

    def test_verify_does_not_accept_a_different_run_even_if_reader_returns_it(self):
        entries = [event("old", "logging.smoke.started", "INFO"),
                   event("old", "logging.smoke.handled_error", "ERROR")]
        with patch.object(logs, "read_logs", return_value=entries), patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(logs.main(["verify", "--verification-id", "new"]), 1)


if __name__ == "__main__":
    unittest.main()
