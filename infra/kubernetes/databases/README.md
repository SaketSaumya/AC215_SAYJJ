# ATLAS databases on GKE

This bundle starts one PostgreSQL instance and one MongoDB instance in the existing `atlas` namespace. Each has a 10 GiB PVC using GKE's `standard-rwo` StorageClass. Both Services are internal: `postgres:5432` and `mongo:27017`. Application deployments and GCS are managed separately.

Target: project `atlas-513600`, regional cluster `atlas-dev-cluster`, region `us-east1`. The bootstrap helper checks the active context and explicitly targets this cluster. It generates credentials in Kubernetes Secrets without printing passwords or saving them in this repository.

## 1. Connect and check prerequisites

Run from the repository root in **Cloud Shell**, with `kubectl` and Python 3 available:

```bash
gcloud container clusters get-credentials atlas-dev-cluster --region us-east1 --project atlas-513600
kubectl get namespace atlas
kubectl get storageclass standard-rwo
kubectl auth can-i create statefulsets.apps -n atlas
kubectl auth can-i create persistentvolumeclaims -n atlas
kubectl auth can-i create secrets -n atlas
```

Permission checks should return `yes`. This uses the namespace already agreed with the application deployment owner; it does not recreate it or modify the three existing application Deployments.

## 2. Generate credentials and deploy

```bash
python3 infra/kubernetes/databases/bootstrap.py init-secrets
kubectl apply -k infra/kubernetes/databases
kubectl rollout status statefulset/postgres -n atlas --timeout=15m
kubectl rollout status statefulset/mongo -n atlas --timeout=15m
kubectl get pods,pvc,services -n atlas
```

The deployment provisions billable database compute and disks. On an idle Autopilot cluster, scheduling can include node provisioning. PVCs can remain Pending until their consuming Pods can be scheduled. If rollout times out, inspect `kubectl get events -n atlas --sort-by=.metadata.creationTimestamp` and `kubectl describe pod postgres-0 -n atlas` (or `mongo-0`) before retrying. Do not delete disks or regenerate credentials to fix a scheduling problem.

Expected: `postgres-0` and `mongo-0` are Ready, and `data-postgres-0` / `data-mongo-0` are Bound. The Mongo initializer creates writer `atlas` with `readWrite` and reader `atlas_agent_ro` with `read`. PostgreSQL retains the existing local setup's `atlas` initialization user. Passwords are randomly generated rather than taken from Compose development defaults.

Running `init-secrets` again reuses existing credentials. It stops if existing PVCs are found without the admin Secret, or application Secrets conflict; it does not reset database passwords. Database image initialization runs only on an empty data directory. Changing Secret values alone is not password rotation.

## 3. Verify connections and access

```bash
python3 infra/kubernetes/databases/bootstrap.py verify
```

This checks TCP access to both database Services from the existing `atlas-agents` Deployment, then uses local database connections inside the database Pods to write/read marker records and check that Mongo's reader cannot write. This separates client networking from credentials and storage, avoiding a requirement for a database Pod to connect back through its own Service. The helper requires `atlas-agents` to be running. Authenticated connections from the actual application clients should also be checked when their connection Secrets are wired in.

During the initial setup, before other teammates use the databases, test a controlled Pod restart:

```bash
kubectl delete pod postgres-0 mongo-0 -n atlas
kubectl rollout status statefulset/postgres -n atlas --timeout=15m
kubectl rollout status statefulset/mongo -n atlas --timeout=15m
python3 infra/kubernetes/databases/bootstrap.py verify-persistence
```

`verify-persistence` reads the existing markers without creating them again. Deleting these Pods temporarily interrupts database access; coordinate later restart tests. Do not delete PVCs. PVC retention protects ordinary StatefulSet deletion/scaling; it does not replace a backup or protect against explicit PVC/disk deletion.

## 4. Create ATLAS PostgreSQL tables

Database readiness and the marker check do not create the application's tables. Ask the deployment owner for the pushed **Coordinator image**, which includes `atlas_persistence` and Alembic migrations. Replace `COORDINATOR_IMAGE` in `migrate-job.yaml.example`, save the result outside Git, and apply that rendered file:

```bash
kubectl apply -f /tmp/atlas-db-migrate.yaml
kubectl wait --for=condition=complete job/atlas-db-migrate -n atlas --timeout=10m
kubectl logs job/atlas-db-migrate -n atlas
```

The Job invokes the existing Coordinator image's `migrate` command; the Coordinator application does not need to be running. Before repeating a completed/failed Job, inspect its result and remove only `job/atlas-db-migrate` if another run is needed. Mongo collections and indexes are established by the Coordinator's existing evidence-store startup logic.

## 5. Handoff to application deployment

The helper creates three Secrets. Keep `atlas-db-admin` with the database workloads; it contains initialization/admin passwords. The application owner should configure:

**Coordinator:** `envFrom.secretRef.name: atlas-coordinator-db` supplies `ATLAS_POSTGRES_URL`, `ATLAS_MONGO_URL`, and `ATLAS_MONGO_DATABASE`. Set `ATLAS_STORE=database` separately. Run migrations before serving campaign requests.

**Agents:** `envFrom.secretRef.name: atlas-agents-db` supplies `ATLAS_ANALYSIS_MONGO_URL` and `ATLAS_ANALYSIS_MONGO_DATABASE` with the read-only Mongo account. Keep the existing Gemini configuration separate.

Both configurations assume the applications run in namespace `atlas`. Do not copy Secret values into chat, manifests, logs, or Git. Do not expose database Services with a public LoadBalancer. ClusterIP is internal addressing, not a substitute for cluster/network access controls.

The corresponding application container configurations should retain these references in the application owner's deployment manifests:

```yaml
# Coordinator container
envFrom:
  - secretRef:
      name: atlas-coordinator-db
env:
  - name: ATLAS_STORE
    value: database
```

```yaml
# Agents container
envFrom:
  - secretRef:
      name: atlas-agents-db
```

Merge these entries with the existing application configuration rather than replacing its other settings. An imperative `kubectl set env` update alone is not a substitute for saving the equivalent configuration in the application deployment files.

## Local checks

```bash
kubectl kustomize infra/kubernetes/databases > /tmp/atlas-databases-rendered.yaml
python3 -m unittest discover -s infra/kubernetes/databases -p 'test_*.py'
```

Offline checks validate rendering and credential reuse/refusal behavior. Actual scheduling, image startup, persistent disks, and database access require the cluster verification above.

Local image preflight also verified both database images starting with the configured non-root UIDs and dropped capabilities, plus Mongo writer/reader access separation. GKE scheduling and PVC persistence are checked separately during deployment.

Cloud Shell verification on 2026-11-09 confirmed both database Pods Ready, both 10 GiB PVCs Bound, Service connectivity from Agents, local database authentication/read-write checks, and Mongo reader write denial. Both Pods were recreated and `verify-persistence` read the original markers without recreating them.

The application owner's `atlas-migrate` Job subsequently completed and the ATLAS PostgreSQL tables were present. Coordinator settings confirmed database mode, the `postgres`/`mongo` hosts, and no stubbed services. An API-created campaign (`a08b50b8-f971-4bd5-860e-d751449f5c1e`) was immediately stopped without approval: its CANCELLED record was read from PostgreSQL and its final report was read from MongoDB using the Coordinator's configured client. After referencing `atlas-agents-db`, the Agents Pod could read the same report and its attempted write was denied. This verifies application database access; real experiment history and cloud artifact processing are checked in the full execution integration.

After integrating main `a0fe92d` on 2026-11-13, local compatibility checks passed 418 contract, Harness, Coordinator flow/failure, and database-bootstrap tests, with 22 database-dependent skips. The Agents unit suite passed another 131 tests. Database Kustomize rendering, artifact/migration YAML parsing, and updated README links also passed checks. These local checks complement the Cloud Shell verification above; they do not rerun the live cloud campaign.
