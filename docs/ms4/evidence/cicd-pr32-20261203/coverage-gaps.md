# Backend coverage gaps

Backend line + branch coverage: **91.40%** (required: 70%).
Line coverage: **93.75%** (7400/7893 lines).

Download backend-reports for JUnit results, HTML coverage and coverage-gaps.md.

These functions have unexecuted lines in this run. External services may be mocked even in covered code.

| Module | Coverage | Functions with missing lines |
| --- | --- | --- |
| `shared/contracts/atlas_contracts/compose.py` | 92.86% | `validate_context`, `compose_document` |
| `shared/contracts/atlas_contracts/endpoints.py` | 92.16% | `endpoint_origin`, `allowed_origins` |
| `shared/contracts/atlas_contracts/execution.py` | 97.83% | `ExecutionRecord.consistent_lifecycle` |
| `shared/contracts/atlas_contracts/flow.py` | 93.33% | `flow_problems`, `mask_spec` |
| `shared/contracts/atlas_contracts/flow_draft.py` | 93.22% | `FlowDraftResult._shape` |
| `shared/contracts/atlas_contracts/git_hosts.py` | 85.71% | `git_host_allowed` |
| `shared/contracts/atlas_contracts/image_archive.py` | 88.07% | `_name`, `inspect_image_archive`, `inspect_image_archive.read_json`, `<module>` |
| `shared/contracts/atlas_contracts/kubernetes.py` | 80.00% | `validate_context`, `check_manifests` |
| `shared/contracts/atlas_contracts/provisioning.py` | 91.38% | `ProvisioningResult.matches_status`, `AuthorizedProvisioning.matches_backend`, `ProvisioningWorkerResult.matches_status` |
| `shared/contracts/atlas_contracts/request.py` | 96.49% | `RequestUnderstandingResult._matches_status` |
| `shared/persistence/atlas_persistence/history.py` | 88.16% | `_metric`, `summarize_experiment`, `HistoryReader.history` |
| `shared/persistence/atlas_persistence/migrate.py` | 76.19% | `main`, `<module>` |
| `src/agents-service/atlas_agents/__main__.py` | 0.00% | `main`, `<module>` |
| `src/agents-service/atlas_agents/analysis/basic.py` | 90.00% | `analyze` |
| `src/agents-service/atlas_agents/analysis/history.py` | 0.00% | `MongoEvidenceHistory.__init__`, `MongoEvidenceHistory.history`, `MongoEvidenceHistory.close`, `<module>` |
| `src/agents-service/atlas_agents/analysis/service.py` | 88.70% | `ResultAnalysisAgent.__init__`, `ResultAnalysisAgent.analyze`, `ResultAnalysisAgent._analyze` |
| `src/agents-service/atlas_agents/api/app.py` | 95.41% | `create_app`, `create_app.lifespan` |
| `src/agents-service/atlas_agents/flow_drafting/document.py` | 85.42% | `_openapi`, `_prefix`, `_security_schemes`, `_security_names`, `_operation`, `_request_body`, `_response_schema`, `_resolve`, `_shape` |
| `src/agents-service/atlas_agents/flow_drafting/service.py` | 87.83% | `FlowDraftingAgent.draft`, `FlowDraftingAgent._read`, `_step` |
| `src/agents-service/atlas_agents/planning/service.py` | 92.31% | `ExperimentPlanningAgent.__init__`, `ExperimentPlanningAgent._plan`, `ExperimentPlanningAgent._check_proposal` |
| `src/agents-service/atlas_agents/provisioning/service.py` | 93.33% | `ProvisioningAgent.__init__` |
| `src/agents-service/atlas_agents/request_understanding/service.py` | 97.70% | `RequestUnderstandingAgent.understand`, `_missing`, `_leaves_of` |
| `src/agents-service/atlas_agents/runtime/config.py` | 95.45% | `check_gemini` |
| `src/agents-service/atlas_agents/runtime/rules.py` | 91.71% | `_between`, `RuleBasedExtractor.extract`, `RuleBasedPlanningBackend._decide`, `RuleBasedPlanningBackend.revise` |
| `src/coordinator-service/atlas_coordinator/__main__.py` | 0.00% | `main`, `<module>` |
| `src/coordinator-service/atlas_coordinator/api/app.py` | 90.91% | `create_app.lifespan` |
| `src/coordinator-service/atlas_coordinator/api/deps.py` | 89.23% | `update_campaign` |
| `src/coordinator-service/atlas_coordinator/api/routers/admin.py` | 90.14% | `_harness_error`, `endpoint_allowlist`, `revoke_user_sessions` |
| `src/coordinator-service/atlas_coordinator/api/routers/campaigns.py` | 96.51% | `approve` |
| `src/coordinator-service/atlas_coordinator/api/routers/flows.py` | 95.12% | `draft` |
| `src/coordinator-service/atlas_coordinator/api/routers/targets.py` | 87.88% | `allowed_endpoints`, `remember_approved_targets` |
| `src/coordinator-service/atlas_coordinator/api/routers/uploads.py` | 90.00% | `resolve_upload`, `upload_image` |
| `src/coordinator-service/atlas_coordinator/api/views.py` | 86.44% | `health`, `experiment_view` |
| `src/coordinator-service/atlas_coordinator/auth/google.py` | 96.74% | `_Response.headers` |
| `src/coordinator-service/atlas_coordinator/clients/gateway.py` | 97.62% | `ServiceGateway._body` |
| `src/coordinator-service/atlas_coordinator/clients/http.py` | 93.33% | `_body` |
| `src/coordinator-service/atlas_coordinator/clients/stubs.py` | 86.83% | `StubServices.handle`, `StubServices._request_understanding`, `StubServices._request_validation`, `StubServices._authorize_provisioning`, `StubServices._add_allowed_endpoint`, `StubServices._remove_allowed_endpoint`, `StubServices._planning`, `StubServices._policy_decision`, `StubServices._get_run`, `StubServices._cancel_run`, `_stop` |
| `src/coordinator-service/atlas_coordinator/config.py` | 98.61% | `get_settings` |
| `src/coordinator-service/atlas_coordinator/store/memory.py` | 96.09% | `MemoryStore.session_user`, `MemoryStore.delete_old_sessions` |
| `src/coordinator-service/atlas_coordinator/store/postgres.py` | 94.30% | `PostgresStore.append_events`, `PostgresStore.upsert_user`, `PostgresStore.approve_target` |
| `src/coordinator-service/atlas_coordinator/workflow/commands.py` | 85.71% | `create_campaign`, `answer`, `approve`, `decline`, `request_stop` |
| `src/coordinator-service/atlas_coordinator/workflow/engine.py` | 83.55% | `Engine.step`, `Engine._reject`, `Engine._retry_round`, `Engine._understanding`, `Engine._validating`, `Engine._preparing`, `Engine._branch_a`, `Engine._planning_context`, `Engine._branch_b`, `Engine._executing`, `Engine._cleaning_up`, `Engine._processing`, `Engine._analyzing`, `Engine._stop_now`, `_draft_from.keep` |
| `src/coordinator-service/atlas_coordinator/workflow/report.py` | 95.45% | `build_report` |
| `src/coordinator-service/atlas_coordinator/workflow/runner.py` | 90.61% | `WorkflowRunner.tick`, `WorkflowRunner.sweep_orphans`, `WorkflowRunner._sync`, `WorkflowRunner._on_error`, `WorkflowRunner._run_worker`, `WorkflowRunner._run_maintenance` |
| `src/coordinator-service/atlas_coordinator/workflow/stop.py` | 92.21% | `evaluate_stop` |
| `src/harness-service/atlas_harness/__main__.py` | 0.00% | `main`, `<module>` |
| `src/harness-service/atlas_harness/api/app.py` | 92.73% | `create_app.active_runs`, `create_app.verify_execution`, `create_app.register_endpoint`, `create_app.remove_allowed_endpoint`, `create_app.submit_run` |
| `src/harness-service/atlas_harness/endpoint_allowlist.py` | 96.94% | `EndpointAllowlist.remove` |
| `src/harness-service/atlas_harness/executor/executor.py` | 81.64% | `ExperimentExecutor.__init__`, `ExperimentExecutor._load`, `ExperimentExecutor._save`, `ExperimentExecutor.start`, `ExperimentExecutor._require_started`, `ExperimentExecutor.submit`, `ExperimentExecutor._observe_task`, `ExperimentExecutor._drive`, `ExperimentExecutor.get_record`, `ExperimentExecutor.get_result`, `ExperimentExecutor.cancel`, `ExperimentExecutor.close` |
| `src/harness-service/atlas_harness/executor/k6/flow_script.py` | 86.67% | `render_flow_script` |
| `src/harness-service/atlas_harness/executor/k6/k8s_runtime.py` | 85.68% | `InClusterKubeApi.get`, `InClusterKubeApi.list`, `K8sK6Runtime.read_record`, `K8sK6Runtime.needs_recovery`, `K8sK6Runtime._job`, `K8sK6Runtime.run`, `K8sK6Runtime._wait_for_job`, `K8sK6Runtime._interpret`, `K8sK6Runtime._pod_failure`, `K8sK6Runtime._fetch_artifacts`, `K8sK6Runtime._cleanup`, `K8sK6Runtime.recover`, `K8sK6Runtime._check_limits` |
| `src/harness-service/atlas_harness/executor/k6/renderer.py` | 90.00% | `render_script` |
| `src/harness-service/atlas_harness/executor/k6/runtime.py` | 88.49% | `DockerCLI.run`, `K6Runtime.read_record`, `K6Runtime.needs_recovery`, `K6Runtime.recover`, `K6Runtime.run`, `K6Runtime.run.execute`, `K6Runtime._cleanup`, `K6Runtime._check_limits` |
| `src/harness-service/atlas_harness/executor/k6/targets.py` | 83.33% | `check_endpoint_run` |
| `src/harness-service/atlas_harness/policy_validator/basic.py` | 94.33% | `check_experiment_rules`, `BasicPolicyValidator._evaluate`, `_rejected` |
| `src/harness-service/atlas_harness/provisioning_worker/external.py` | 94.44% | `ExternalEndpoints.is_allowed`, `ExternalEndpoints.register` |
| `src/harness-service/atlas_harness/provisioning_worker/kubernetes.py` | 86.15% | `TargetKubeApi._path`, `TargetKubeApi.delete_owned`, `_quantity`, `_contains`, `KubernetesProvisioningWorker.authorize`, `KubernetesProvisioningWorker._create_once`, `KubernetesProvisioningWorker._record`, `KubernetesProvisioningWorker._marker`, `KubernetesProvisioningWorker.get_status`, `KubernetesProvisioningWorker.deploy`, `KubernetesProvisioningWorker._deploy`, `KubernetesProvisioningWorker._diagnostic`, `KubernetesProvisioningWorker.cleanup`, `KubernetesProvisioningWorker.cleanup_orphans` |
| `src/harness-service/atlas_harness/provisioning_worker/runtime.py` | 74.63% | `DockerCLI.run`, `fetch_git`, `fetch_git.git` |
| `src/harness-service/atlas_harness/provisioning_worker/store.py` | 92.86% | `atomic_write`, `DeploymentStore.lock` |
| `src/harness-service/atlas_harness/provisioning_worker/worker.py` | 87.74% | `ProvisioningWorker._validate`, `ProvisioningWorker.authorize`, `ProvisioningWorker._load_upload`, `ProvisioningWorker._build_git`, `ProvisioningWorker._remove_upload_tag`, `ProvisioningWorker._ensure_network`, `ProvisioningWorker._ready`, `ProvisioningWorker.deploy`, `ProvisioningWorker.cleanup`, `ProvisioningWorker.cleanup_orphans` |
| `src/harness-service/atlas_harness/request_validator/validator.py` | 95.66% | `HttpProbe.__call__`, `RequestValidator._check_objective`, `RequestValidator._check_flow`, `RequestValidator._check_constraints`, `RequestValidator._check_budget`, `RequestValidator._check_target`, `_check_dockerfile_zip` |
| `src/harness-service/atlas_harness/result_processor/k6.py` | 91.83% | `_remote_references`, `_metric_value`, `read_measurement`, `process`, `_cache_and_compress`, `read_flow`, `flow_evidence` |
| `src/harness-service/atlas_harness/result_processor/retrieval.py` | 97.22% | `_local_copy` |
