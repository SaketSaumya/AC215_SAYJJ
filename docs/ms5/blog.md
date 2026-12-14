# From “How much can it handle?” to a repeatable experiment

A web application can feel fast during development and still struggle when real users arrive. Finding its limits usually means more than pressing a load-test button. Someone must choose a workload, prepare an environment, decide what counts as acceptable performance, run experiments, and interpret the results. Each decision can introduce mistakes, wasted infrastructure, or a misleading conclusion.

ATLAS is our response to that problem. Built by Team SAYJJ for Harvard's AC215 course, it helps users investigate an HTTP service through guarded, repeatable experiments. A user describes what they want to learn and supplies constraints. The platform coordinates the work, records evidence, and presents the results. Our goal is to make experimentation more accessible while keeping execution under explicit control.

Imagine a developer asking whether a small shopping service can handle its expected traffic while keeping most responses below a latency target. ATLAS turns that request into a structured specification. When information is missing, it asks for clarification. The user reviews the proposed experiment before approving execution. This review step matters: a plausible AI-generated plan is not permission to spend resources or send traffic anywhere.

The application separates responsibilities across a frontend, a coordinator, an agents service, and an execution harness. Agents help interpret requests and reason about experiments. The coordinator manages the campaign's state and progress. The harness applies validation and policy rules, provisions permitted targets, and runs k6 load tests. Databases preserve campaign history, and cloud storage holds execution evidence. This separation gives us places to enforce constraints independently of a model's suggestions.

```mermaid
flowchart LR
    U[User describes and approves] --> F[Frontend]
    F --> C[Coordinator]
    C <--> A[Reasoning agents]
    C --> H[Policy checks and execution harness]
    H --> K[k6 and permitted target]
    K --> R[Measurements and report]
    R --> F
```

We also added multi-step user flows. Instead of measuring one request, a user can check a journey such as signing in, adding an item, and checking out. Responses can supply values for later steps. The results identify which step failed and why. Users can write the sequence themselves or ask ATLAS to draft it from an API reference, then review and trial it. This distinguishes a working endpoint from a working experience across several endpoints.

Trust also depends on access control. Google sign-in establishes a user's identity, while ATLAS maintains its own application session and applies permissions. Campaign ownership keeps private work separated. We avoid treating a successful login as permission to perform every operation. Likewise, secrets supplied for a flow are masked in reports and excluded from drafting inputs rather than treated as ordinary model context.

Making this system reliable required work beyond application features. Our GitHub Actions pipeline runs linting, tests, coverage checks, builds, and connected-system checks. After successful main-branch checks, the release process builds production images and checks the application's readiness and database compatibility. Images are identified by immutable digests. Failed rollouts attempt to restore the previous state and verify recovery, while preserving logs and a failed-release outcome.

One practical lesson came from a healthy but outdated public website. Updating the frontend inside Kubernetes did not update its separately hosted Cloud Run counterpart. We added that public service to the release sequence and checked its JavaScript and stylesheet versions. A green health response alone cannot establish that users received the intended release. Traceable versions and checks at the actual public boundary are equally important.

Our ML work includes a smaller request-extraction model, trained and evaluated through a Vertex AI pipeline. The MS5 implementation adds dataset validation, fingerprints, automatic release triggers, and explicit quality thresholds before model deployment. This automation still needs its configured cloud identity, endpoint, and a verified live run; simulated recovery tests are not substitutes for production evidence. The default application's Gemini path remains separate from this model endpoint.

The project is not a claim of unlimited autonomy or guaranteed availability. Synthetic evaluations have limits, rollback cannot undo arbitrary database changes, and cloud billing must remain active. A billing interruption temporarily blocked deployment. After access was restored, we verified frontend scaling from one ready Kubernetes replica to two and back to one, retaining commands and readiness logs. These boundaries are part of the engineering story. ATLAS's contribution is a structured route from a question to an inspectable experiment, with human approval, measurable outcomes, and clear evidence of what actually happened.
