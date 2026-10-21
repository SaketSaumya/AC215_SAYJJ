# Milestone 2: structure review and submission checklist

Reviewed 20 October 2026 against the [course milestone2 template](https://github.com/dlops-io/project-setup-template/tree/milestone2), its [README](https://github.com/dlops-io/project-setup-template/blob/milestone2/README.md), the [team HackMD](https://hackmd.io/XgUbEBolRlCEihf9sVXxpQ), and the submission instructions supplied by the team. This is a structural/readiness review, not a claim that every grading criterion has been satisfied.

## Structure verdict

**ATLAS already follows the template's relevant service/container structure. No code relocation is needed.** The template is a starter for several kinds of ML/agent applications; it does not require this project to create unused model-training, MCP or data-ingestion services. Its inspected branch does not prescribe a documentation/diagram folder layout. The team treats it as a guideline.

| Template convention | ATLAS equivalent | Assessment |
|---|---|---|
| Root README | `README.md` → `docs/milestone2.md` | Present; MS2 entry point added |
| `src/<service>/` | `src/frontend`, `src/coordinator-service`, `src/agents-service`, `src/harness-service` | Matches the service-oriented layout; names reflect ATLAS responsibilities |
| Dockerfile per service | Dockerfile in each of the four directories | Present |
| Python `pyproject.toml`, uv dependencies | `pyproject.toml` and `uv.lock` in all three Python services | Present |
| Service README and tests | README and `tests/` in all four services | Present; frontend correctly uses `package.json` / `package-lock.json` instead of Python packaging |
| Root `docker-compose.yml` | `infra/compose/docker-compose.yml`, launched by `scripts/start_local.sh` | Equivalent function at a documented path; retained to avoid changing builds and mounts |
| Root `.env.example` | `infra/compose/.env.example` plus service examples | Equivalent documented configuration; private Gemini key is outside the repo |
| PostgreSQL and ChromaDB example services | PostgreSQL and MongoDB | PostgreSQL state + MongoDB evidence fit current scope. Vector retrieval is not implemented |
| `src/deployment/` | `infra/compose/` plus future `infra/kind`, `infra/kubernetes`, `infra/pulumi` | Equivalent separation of infrastructure; current runtime is local Compose |
| Separate model training / deployment / collector / processor / MCP / workflow example folders | Agents and Harness contain the components ATLAS actually implements; Coordinator handles workflow; `shared/` holds libraries | No placeholder folders added merely to match names. Not evidence that MCP, model training or RAG exists |

The additions are documentation-only: an MS2 report, original HackMD export, local copy of its diagram, documentation navigation, screenshot index, this review and a data/versioning inventory. Existing code, tests, Dockerfiles, Compose settings, scripts, and LaTeX assets remain in place. The submission also includes the previously implemented and tested conversation/failure-reporting changes; the documentation review itself did not alter that code.

## Documentation and evidence map

| Material | Location |
|---|---|
| Main MS2 narrative | [milestone2.md](milestone2.md) |
| Documentation entry point | [README.md](README.md) |
| Exact original HackMD Markdown and source notes | [reference/ms2-source-notes.md](reference/ms2-source-notes.md) |
| Current architecture and reproduction steps | [MS2 report](milestone2.md), [user manual](user-manual.md) |
| Detailed contracts and component designs | [design/README.md](design/README.md) |
| Current service-by-service data inventory | [milestone2-data-management.md](milestone2-data-management.md) |
| Original proposal/SOW and diagram sources | `latex/` (retained so relative LaTeX paths keep working) |
| Original UI mock-ups | `latex/figures/ui/` |
| User-captured runtime screenshots (19) | [application_screenshots](../application_screenshots/README.md) |
| Independently recorded browser run (34 screenshots) | [screenshots/quickpizza-2026-10-20](../screenshots/quickpizza-2026-10-20/INDEX.md) |
| Sanitized execution/application logs and campaign evidence | [logs/quickpizza-2026-10-20](../logs/quickpizza-2026-10-20/README.md) |

## Submission checklist

These are the supplied course submission instructions. The branch/commit rows were updated during submission preparation. Verify the final remote SHA with the commands below before submitting to Canvas.

| Item | Status | Evidence / remaining action |
|---|---|---|
| Repo named `AC215_<GroupName>` | Verified | `SaketSaumya/AC215_SAYJJ`; `SAYJJ` uses permitted ASCII characters |
| Lowercase `milestone2` branch | Prepared | This submission is on `milestone2`, created from current `main`; the final remote SHA must match the submitted revision |
| Repository private | **Unverified** | Authenticated GitHub connector returned 404 for repository metadata. SSH access succeeds, but that does not prove visibility. Repo owner should confirm Settings / visibility |
| `ac215harvard` collaborator | **Unverified** | Connector returned no permission data. This is not proof the account is absent. Owner should confirm accepted collaborator access in Settings → Collaborators |
| Course spreadsheet GroupName and GitHub URL | Verified on exported first tab | A row lists `SAYJJ` and `https://github.com/SaketSaumya/AC215_SAYJJ`; no spreadsheet edits made |
| Final MS2 commit created and pushed | Submission revision | Use the commit containing this report on `origin/milestone2`; obtain and compare its full SHA using the commands below |
| Final commit hash submitted on Canvas | **Pending team action** | Canvas submission was not checked or changed; one team member must submit the final pushed commit SHA |

[Course spreadsheet](https://docs.google.com/spreadsheets/d/1nuIo1i_mpAnyGEJre4_Skaj4OdPwlQ0YNUtibINTpA8/edit?usp=sharing).

## Remaining content questions

1. **RAG:** the team HackMD lists initial chunking/embedding/vector retrieval as a requirement gap. It is not implemented. The inspected template alone does not establish a universal RAG requirement; confirm the milestone rubric or an agreed alternative with the TF. Directory organization cannot resolve this scope question.
2. **Data reproducibility:** the new inventory documents IDs, migrations, lockfiles, archive hashes and artifact retention. It does not implement DVC, full database snapshots, or immutable pinning of every image/model. A mutable `latest` target tag and remote Gemini behavior limit exact reproduction.
3. **Capacity evidence:** the team screenshots demonstrate an automatic ten-round search and a lower bound. They do not show a valid failing-rate upper bound or a precisely located breaking point. Repeated PARTIAL evidence remains a documented planner limitation.
4. **Persistence demonstration:** the report includes the restart-verification procedure. The browser run evidence linked here does not establish that this particular restart procedure was executed. Do not label an instruction block as a completed test log.
5. **Historical diagrams:** older Kubernetes/GCS and Figma references are labeled as proposals. The implemented MS2 system uses Compose, PostgreSQL/MongoDB and local artifacts.

## Final branch and SHA procedure

The branch has been prepared as `milestone2`. After publication, obtain the commit to submit and verify the remote matches it:

```bash
git switch milestone2
git status --short
git rev-parse HEAD
git ls-remote origin refs/heads/milestone2
```

The working tree should be clean and the two full SHAs should match. Submit that SHA on Canvas. New changes after this revision require a new commit and an updated submission SHA. Coordinate with teammates; do not force-push the grading branch.

A commit SHA identifies a specific saved repository revision. New commits produce a new SHA; uncommitted changes are not part of any SHA. The earlier base `5c2e0a2eed1b1830019aa515e79a9cc43cece4f9` **does not include the submission changes and should not be used as the final submission hash**.

The grading URL is `https://github.com/SaketSaumya/AC215_SAYJJ/tree/milestone2`. Repository visibility, collaborator access, the spreadsheet and Canvas were not modified. Visibility and staff access still require owner confirmation; one team member must submit the final SHA on Canvas.
