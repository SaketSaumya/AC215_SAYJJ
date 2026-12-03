"""Create database Secrets or check the deployed databases using kubectl.

Run in an authenticated Cloud Shell. Passwords travel over stdin, never in
command arguments or printed connection strings. This script does not deploy
workloads or change existing database passwords.
"""

import argparse
import base64
import json
import secrets
import subprocess

NAMESPACE = "atlas"
CONTEXT = "gke_atlas-513600_us-east1_atlas-dev-cluster"


def kubectl(*args, stdin=None):
    result = subprocess.run(
        ["kubectl", "--context", CONTEXT, "-n", NAMESPACE, *args],
        input=stdin,
        text=True,
        capture_output=True,
    )
    if result.returncode:
        # Never echo stdin or captured output: Secret data may be present.
        raise RuntimeError("kubectl failed; check cluster access, permissions and resource readiness.")
    return result.stdout


def guard_context():
    current = subprocess.run(
        ["kubectl", "config", "current-context"],
        text=True,
        capture_output=True,
        check=True,
    ).stdout.strip()
    if current != CONTEXT:
        raise RuntimeError("Select atlas-dev-cluster in project atlas-513600 before continuing.")
    kubectl("get", "namespace", NAMESPACE, "-o", "name")


def read_secret(name):
    raw = kubectl("get", "secret", name, "--ignore-not-found", "-o", "json")
    if not raw.strip():
        return None
    return {key: base64.b64decode(value).decode() for key, value in json.loads(raw).get("data", {}).items()}


def create_secret(name, values):
    body = {
        "apiVersion": "v1",
        "kind": "Secret",
        "type": "Opaque",
        "metadata": {"name": name, "namespace": NAMESPACE},
        "stringData": values,
    }
    kubectl("create", "-f", "-", "-o", "name", stdin=json.dumps(body))
    print(f"Created Secret {name} (values hidden).")


def application_secrets(admin):
    # Hex passwords are safe in both connection URLs and Mongo init variables.
    return {
        "atlas-coordinator-db": {
            "ATLAS_POSTGRES_URL": f"postgresql+asyncpg://atlas:{admin['POSTGRES_PASSWORD']}@postgres:5432/atlas",
            "ATLAS_MONGO_URL": f"mongodb://atlas:{admin['ATLAS_MONGO_PASSWORD']}@mongo:27017/atlas?authSource=atlas",
            "ATLAS_MONGO_DATABASE": "atlas",
        },
        "atlas-agents-db": {
            "ATLAS_ANALYSIS_MONGO_URL": (
                f"mongodb://atlas_agent_ro:{admin['ATLAS_AGENT_RO_PASSWORD']}"
                "@mongo:27017/atlas?authSource=atlas"
            ),
            "ATLAS_ANALYSIS_MONGO_DATABASE": "atlas",
        },
    }


def init_secrets():
    admin = read_secret("atlas-db-admin")
    required = ("POSTGRES_PASSWORD", "MONGO_ROOT_PASSWORD", "ATLAS_MONGO_PASSWORD", "ATLAS_AGENT_RO_PASSWORD")
    if admin is None:
        # A Secret disappearing does not make an existing database empty. Never
        # generate new passwords over a disk initialized with unknown passwords.
        pvcs = json.loads(kubectl("get", "pvc", "-o", "json"))["items"]
        existing_apps = any(read_secret(name) is not None for name in ("atlas-coordinator-db", "atlas-agents-db"))
        if existing_apps or any(item["metadata"]["name"] in ("data-postgres-0", "data-mongo-0") for item in pvcs):
            raise RuntimeError(
                "Existing database storage/config found without admin Secret; "
                "restore it rather than regenerate passwords."
            )
        admin = {key: secrets.token_hex(24) for key in required}
        create_secret("atlas-db-admin", admin)
    else:
        # URL construction below intentionally accepts only the generated format.
        if any(not admin.get(key) or any(c not in "0123456789abcdef" for c in admin[key]) for key in required):
            raise RuntimeError("Existing admin Secret has an unexpected format; no credentials were changed.")
        print("Reusing atlas-db-admin; database passwords are unchanged.")
    for name, values in application_secrets(admin).items():
        existing = read_secret(name)
        if existing is None:
            create_secret(name, values)
        elif existing != values:
            raise RuntimeError(f"{name} differs from the admin Secret; no existing Secret was overwritten.")
        else:
            print(f"Reusing {name}.")


def verify(persistence=False):
    # Check the real client-to-Service path from a different Pod. A database
    # connecting through its own Service also exercises the self-routing path,
    # which is unnecessary for checking credentials or disk persistence.
    network_check = """
import socket
for host, port in [('postgres', 5432), ('mongo', 27017)]:
    with socket.create_connection((host, port), timeout=5):
        pass
"""
    try:
        kubectl("exec", "deployment/atlas-agents", "--", "python", "-c", network_check)
    except RuntimeError:
        raise RuntimeError(
            "Client network check failed: verify atlas-agents can resolve and connect to both database Services."
        ) from None
    print("PASS Service network: Agents can reach PostgreSQL and MongoDB (TCP check).")
    if persistence:
        sql = "SELECT 1 / count(*)::integer FROM public.atlas_db_smoke WHERE id = 1;"
    else:
        sql = """CREATE TABLE IF NOT EXISTS public.atlas_db_smoke (id integer PRIMARY KEY, note text NOT NULL);
        INSERT INTO public.atlas_db_smoke VALUES (1, 'database connectivity check')
        ON CONFLICT (id) DO NOTHING;
        SELECT 1 / count(*)::integer FROM public.atlas_db_smoke WHERE id = 1;"""
    kubectl(
        "exec",
        "-i",
        "statefulset/postgres",
        "--",
        "sh",
        "-c",
        'export PGPASSWORD="$POSTGRES_PASSWORD"; exec psql -h 127.0.0.1 -U atlas -d atlas -v ON_ERROR_STOP=1',
        stdin=sql,
    )
    print("PASS PostgreSQL: local authenticated connection and persisted marker.")
    setup = (
        ""
        if persistence
        else ("writer.getCollection('_atlas_db_smoke').updateOne({_id:'marker'}, "
              "{$set:{note:'database connectivity check'}}, {upsert:true});")
    )
    js = """
const writer = new Mongo('mongodb://atlas:' + process.env.ATLAS_MONGO_PASSWORD +
    '@127.0.0.1:27017/atlas?authSource=atlas').getDB('atlas');
SETUP
const reader = new Mongo('mongodb://atlas_agent_ro:' + process.env.ATLAS_AGENT_RO_PASSWORD +
    '@127.0.0.1:27017/atlas?authSource=atlas').getDB('atlas');
if (!reader.getCollection('_atlas_db_smoke').findOne({_id:'marker'})) quit(2);
let denied = false;
try { reader.getCollection('_atlas_db_smoke').insertOne({_id:'must-not-write'}); }
catch (error) { if (error.code === 13) denied = true; else quit(3); }
if (!denied) quit(4);
quit(0);
""".replace("SETUP", setup)
    kubectl("exec", "-i", "statefulset/mongo", "--", "mongosh", "--quiet", "--file", "/dev/stdin", stdin=js)
    print("PASS MongoDB: local authentication, reader sees marker, reader write denied.")
    if persistence:
        print("Existing markers were read without recreating them.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init-secrets", "verify", "verify-persistence"))
    args = parser.parse_args()
    guard_context()
    if args.action == "init-secrets":
        init_secrets()
    else:
        verify(persistence=args.action == "verify-persistence")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError) as exc:
        raise SystemExit(str(exc)) from None
