# Cloud evidence exports

Retrieved at `2026-12-15T23:41:32.460924+00:00` from project `atlas-513600` using the reviewer’s authorized cluster and logging access. No campaigns were rerun and no cloud state was changed.

## What is preserved

For each of the ten primary campaigns: the saved final report, approved campaign input, selected lifecycle/resource/deployment metadata, and experiment evidence. The eight measured flows also include the original k6 summary (sanitized) and sanitized compressed raw metric points. Two failed-startup campaigns have matched Cloud Logging excerpts.

| Service | Full campaign ID | Outcome | Evidence |
|---|---|---|---|
| chroma | `c6fbaf5e-a44c-42ba-bf78-b39cbb682ded` | PASS 15/15 | [report](chroma/report.json) · [input](chroma/input.json) · [campaign](chroma/campaign.json) · [experiments](chroma/experiments.json) · [metrics](chroma/metrics.sanitized.json.gz) · [k6 summary](chroma/k6-summary.json) |
| gotify | `ea75ab02-fa73-4826-ba82-fe7d2b324e73` | PASS 15/15 | [report](gotify/report.json) · [input](gotify/input.json) · [campaign](gotify/campaign.json) · [experiments](gotify/experiments.json) · [metrics](gotify/metrics.sanitized.json.gz) · [k6 summary](gotify/k6-summary.json) |
| grafana | `957169a2-e2c9-4243-b035-4c2f7f0e7fbd` | PASS 15/15 | [report](grafana/report.json) · [input](grafana/input.json) · [campaign](grafana/campaign.json) · [experiments](grafana/experiments.json) · [metrics](grafana/metrics.sanitized.json.gz) · [k6 summary](grafana/k6-summary.json) |
| juice-shop | `9126dc03-0993-4251-86d7-c5b52841e8f1` | PASS 15/15 | [report](juice-shop/report.json) · [input](juice-shop/input.json) · [campaign](juice-shop/campaign.json) · [experiments](juice-shop/experiments.json) · [metrics](juice-shop/metrics.sanitized.json.gz) · [k6 summary](juice-shop/k6-summary.json) |
| kanboard | `7b44d9ec-10ec-4ae4-a094-357764eae66c` | NOT_MEASURED (startup failed) | [report](kanboard/report.json) · [input](kanboard/input.json) · [campaign](kanboard/campaign.json) · [experiments](kanboard/experiments.json) · [startup logs](kanboard/startup-logs.json) |
| languagetool | `8f407e58-3f9d-410d-8e39-acd4a09c6b80` | FAIL 0/15 | [report](languagetool/report.json) · [input](languagetool/input.json) · [campaign](languagetool/campaign.json) · [experiments](languagetool/experiments.json) · [metrics](languagetool/metrics.sanitized.json.gz) · [k6 summary](languagetool/k6-summary.json) |
| mealie | `fde9a8b9-1194-407a-a447-3c15162a833f` | NOT_MEASURED (startup failed) | [report](mealie/report.json) · [input](mealie/input.json) · [campaign](mealie/campaign.json) · [experiments](mealie/experiments.json) · [startup logs](mealie/startup-logs.json) |
| meilisearch | `42f43a10-feb7-4571-b31c-35b4e371043d` | FAIL 1/15 | [report](meilisearch/report.json) · [input](meilisearch/input.json) · [campaign](meilisearch/campaign.json) · [experiments](meilisearch/experiments.json) · [metrics](meilisearch/metrics.sanitized.json.gz) · [k6 summary](meilisearch/k6-summary.json) |
| nocodb | `5f8a5c26-8673-4911-b7fd-618fee70b823` | FAIL 1/15 | [report](nocodb/report.json) · [input](nocodb/input.json) · [campaign](nocodb/campaign.json) · [experiments](nocodb/experiments.json) · [metrics](nocodb/metrics.sanitized.json.gz) · [k6 summary](nocodb/k6-summary.json) |
| qdrant | `2827dfde-7ad3-4c49-8eea-156c5160f646` | PASS 15/15 | [report](qdrant/report.json) · [input](qdrant/input.json) · [campaign](qdrant/campaign.json) · [experiments](qdrant/experiments.json) · [metrics](qdrant/metrics.sanitized.json.gz) · [k6 summary](qdrant/k6-summary.json) |

## Provenance and verification

- Campaign data: read-only SQL transaction selecting only the ten campaign-ID prefixes named in the original report; no user/session tables were read. The exported approved input omits approval identities.
- Metrics: files referenced by those campaigns were read from the Harness runtime volume. [Manifest](manifest.json) records both original artifact SHA-256 and sanitized export SHA-256.
- Startup logs: 100 matching permission-error entries retrieved from Cloud Logging for `atlas-targets`, after `2026-12-15T00:00:00Z`. Each entry was assigned only when its `atlas_deployment` label matched the campaign’s stored deployment `project_name`. These are bounded excerpts, not complete logs or a record of every attempt.
- [Verification](verification.json): all eight measured flows’ journey totals, completion totals, per-step success/failure counts, and p50/p95 latencies reproduce from the sanitized raw points (40 steps). Percentiles use nearest rank, rounded to 0.1 ms, as in the result processor.
- [Export checksums](checksums.json) cover all evidence files except that checksum index itself. Hash consistency establishes file integrity, not independent attestation of the original execution.

## Redactions and reproduction limits

Literal authentication headers/passwords, email addresses, JWTs and token query parameters are redacted. Numerical measurements, verdicts, campaign IDs and deployment mappings are retained. NDJSON is reserialized and recompressed; it is not byte-identical to the source. Replace redaction placeholders with disposable test credentials before reproducing an input.

All ten approved inputs record `latest` image tags. Historical resolved target digests and the exact ATLAS source/build used when these campaigns ran have not been recovered. Current tags or currently deployed builds are not substitutes for that historical provenance. Results remain inspectable, but exact image-level reproduction is not yet possible.

The preliminary single-journey Juice Shop trial is described by the original author but is not included in these ten exports. The cited CPU/initialization and asynchronous-readiness explanations remain hypotheses; no controlled sizing, warmup or task-completion reruns were performed.

Cleanup is supported by persisted `deployment_cleaned` and final worker `DELETED` records. These records do not constitute a separate historical cluster audit or a general isolation/security test.
