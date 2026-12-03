"""Offline checks for credential lifecycle; no cluster or passwords required."""

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("database_bootstrap", Path(__file__).with_name("bootstrap.py"))
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)

ADMIN = {
    "POSTGRES_PASSWORD": "a" * 48,
    "MONGO_ROOT_PASSWORD": "b" * 48,
    "ATLAS_MONGO_PASSWORD": "c" * 48,
    "ATLAS_AGENT_RO_PASSWORD": "d" * 48,
}


class CredentialsTest(unittest.TestCase):
    def test_existing_credentials_are_reused_without_rotation(self):
        stored = {"atlas-db-admin": ADMIN, **bootstrap.application_secrets(ADMIN)}
        with patch.object(bootstrap, "read_secret", side_effect=stored.get), patch.object(
            bootstrap, "create_secret"
        ) as create:
            bootstrap.init_secrets()
        create.assert_not_called()

    def test_partial_setup_recovers_from_original_admin_credentials(self):
        with patch.object(
            bootstrap, "read_secret", side_effect=lambda name: ADMIN if name == "atlas-db-admin" else None
        ), patch.object(bootstrap, "create_secret") as create:
            bootstrap.init_secrets()
        self.assertEqual(create.call_count, 2)
        self.assertEqual(
            create.call_args_list[0].args,
            ("atlas-coordinator-db", bootstrap.application_secrets(ADMIN)["atlas-coordinator-db"]),
        )

    def test_missing_secret_with_existing_disk_does_not_generate_new_passwords(self):
        with patch.object(bootstrap, "read_secret", return_value=None), patch.object(
            bootstrap, "kubectl", return_value='{"items":[{"metadata":{"name":"data-mongo-0"}}]}'
        ), patch.object(bootstrap, "create_secret") as create:
            with self.assertRaisesRegex(RuntimeError, "restore"):
                bootstrap.init_secrets()
        create.assert_not_called()

    def test_conflicting_application_secret_is_not_overwritten(self):
        stored = {"atlas-db-admin": ADMIN, "atlas-coordinator-db": {"unexpected": "configuration"}}
        with patch.object(bootstrap, "read_secret", side_effect=stored.get), patch.object(
            bootstrap, "create_secret"
        ) as create:
            with self.assertRaisesRegex(RuntimeError, "no existing Secret was overwritten"):
                bootstrap.init_secrets()
        create.assert_not_called()

    def test_reader_configuration_contains_no_writer_or_root_password(self):
        configs = bootstrap.application_secrets(ADMIN)
        reader = str(configs["atlas-agents-db"])
        self.assertIn("atlas_agent_ro:", reader)
        self.assertNotIn(ADMIN["ATLAS_MONGO_PASSWORD"], reader)
        self.assertNotIn(ADMIN["MONGO_ROOT_PASSWORD"], reader)

    def test_wrong_context_is_rejected_before_cluster_access(self):
        result = type("Result", (), {"stdout": "some-other-cluster\n"})()
        with patch.object(bootstrap.subprocess, "run", return_value=result), patch.object(
            bootstrap, "kubectl"
        ) as kubectl:
            with self.assertRaisesRegex(RuntimeError, "Select atlas-dev-cluster"):
                bootstrap.guard_context()
        kubectl.assert_not_called()

    def test_verification_separates_service_network_from_database_self_connection(self):
        with patch.object(bootstrap, "kubectl", return_value="") as kubectl:
            bootstrap.verify()
        calls = kubectl.call_args_list
        self.assertIn("deployment/atlas-agents", calls[0].args)
        self.assertIn("-h 127.0.0.1", calls[1].args[-1])
        self.assertIn("@127.0.0.1:27017", calls[2].kwargs["stdin"])
        self.assertIn("@mongo:27017", bootstrap.application_secrets(ADMIN)["atlas-coordinator-db"]["ATLAS_MONGO_URL"])

    def test_persistence_check_does_not_recreate_missing_markers(self):
        with patch.object(bootstrap, "kubectl", return_value="") as kubectl:
            bootstrap.verify(persistence=True)
        sql = kubectl.call_args_list[1].kwargs["stdin"]
        js = kubectl.call_args_list[2].kwargs["stdin"]
        self.assertNotIn("CREATE TABLE", sql)
        self.assertNotIn("INSERT INTO", sql)
        self.assertNotIn("updateOne", js)


if __name__ == "__main__":
    unittest.main()
