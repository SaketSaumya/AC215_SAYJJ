# Flow Drafting agent

**Owner:** Saumya. **Design:** [User flows](https://github.com/SaketSaumya/AC215_SAYJJ/blob/7ef3dfc680791f09939329a1173a75af7738ef33/docs/design/user-flows.md#atlas-drafts-the-flow)

Turns a description of a user journey ("log in, search, add to cart, check out") and the service's API document into a `UserFlow` draft, which the user reviews in the step-by-step form. After a trial run fails, it repairs the flow from the failing step's reason and masked response sample.

| File | Purpose |
|---|---|
| `service.py` | `FlowDraftingAgent.draft()`: prompt, one model call, checks (contract, shared flow rules, documented paths), one corrective retry |
| `document.py` | `compact_document()`: OpenAPI 3 / Swagger 2 (JSON or YAML) to one block per operation, with the server prefix applied; other text passed through; both capped at 60,000 characters |
| `prompts/draft.md` | Rules and output format |

Contract: `atlas_contracts.flow_draft` (`FlowDraftRequest` → `FlowDraftResult`). Route: `POST /internal/v1/flow-drafting`.

- **Input values never reach the model.** The request has input names and secret flags only, and the contract refuses a `current_flow` with input values. The draft's inputs come back with blank values for the user to fill in; inputs the draft added are listed in `added_inputs`.
- **The run size is the user's.** A draft keeps the default run (a repair keeps the tried flow's run), and the form keeps whatever the user set.
- **Untrusted text.** The description, the document and the trial sample are placed between tags the prompt names as data; the tags are stripped from the text itself.
- **No model, no draft.** Without Gemini the agent returns `FAILED` with a reason; the hand-written form still works.

## Tests

```bash
PYTHONPATH=shared/contracts:shared/persistence:src/agents-service \
  src/agents-service/.venv/bin/python -m pytest src/agents-service/tests/unit/test_flow_drafting.py
```
