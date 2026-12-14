# Provisioning agent

Owner: Akul. [Local design](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/lld/provisioning.md).

`await ProvisioningAgent().propose(context)` generates and checks Compose YAML using Gemini.
The coordinator supplies `ProvisioningContext` built from an accepted `CampaignSpec`.
The agent returns `ProvisioningResult` (`PROPOSE` with YAML/service name, or `FAILED` with a reason).
It has no Docker access and no dependency on the current planning result.

Use `ProvisioningAgent(TemplateGenerator())` explicitly for offline generation of the same real manifests.
This template mode does not call an LLM. Gemini mode reuses Request Understanding's `google-genai`
adapter and `GEMINI_API_KEY` / optional `GEMINI_MODEL`; it is not yet an ADK wrapper.

- `agent.py`: template and Gemini generators.
- `service.py`: validation, bounded generation, result construction.
- `prompts/generate.md`: model instructions.
- `atlas_contracts.provisioning`: shared input/output models.
- `atlas_contracts.compose`: shared pure rendering and strict V1 manifest checks.

See the [demo guide](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/lld/provisioning-local-demo.md) for installation and real deployment.
