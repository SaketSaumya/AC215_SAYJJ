# Experiment Planning Agent

## V1 implementation contract

Status: draft. The sections below retain the original design; campaign/history,
tools and framework pseudocode still need reconciliation with implemented contracts.
The shared experiment models are now defined in
`shared/contracts/atlas_contracts/experiment.py`.

V1 supports one request from the approved `CampaignSpec.workload`, at a constant
integer requests-per-second rate. Planning does not regenerate the method, path,
headers or body. The current deployment resources are fixed independently of
planning. Ramping profiles, endpoint mixes and `service_change` are deferred.

```json
{
  "load": {
    "executor": "constant-arrival-rate",
    "rate_rps": 100,
    "duration_seconds": 60,
    "warmup_seconds": 10,
    "pre_allocated_vus": 10,
    "max_vus": 20
  },
  "hypothesis": "Measure latency and error rate at the user's requested 100 RPS."
}
```

All numeric load fields are strict integers. Rate, measurement duration and VU
counts must be positive; warm-up can be zero. Preallocated VUs cannot exceed
maximum VUs. Executor and warm-up default to `constant-arrival-rate` and 10 seconds;
all other fields are required. A hypothesis must contain non-whitespace text.
`hypothesis` describes what to investigate; the outer planning `justification`
explains why these parameters were chosen.

These structural checks do not authorize a run. Deterministic policy checks must
preserve a characterization campaign's `workload.target_rps`, enforce rate and
execution limits, and check remaining budgets. Proposed V1 duration semantics:
warm-up plus measurement counts against the experiment duration and runtime
budget; shutdown grace has a separate bounded allowance that must also be budgeted.
The policy/executor owners must agree these semantics and the concurrency mapping
before execution is wired.

The planning result includes `PROPOSE | STOP | FAILED`. The loop allows at most
two revisions (up to six model invocations, excluding explicitly bounded retries).
`STOP` is advisory; the Coordinator decides whether to stop. The pseudocode below
is the original sketch, not an implemented runtime.

## Workflow

```
                    Coordinator
                         │
                  PlanningContext
                         ▼
             ExperimentPlanningAgent
                         │
                  PlanningResult
                         ▼
                    Coordinator

```

## Data Schema

### Utility

```
Metric:
	type: p90 | p95 | p99
	value: float


Artifact:
	type: TEXT | JSON | ZIP
	link: str

Quality:
	status: VALID | PARTIAL | INVALID
	issues: list[str]
```

### Experiment

```
ExperimentSpec:
    load: LoadProfile
    hypothesis: string

LoadProfile:
    executor: constant-arrival-rate = constant-arrival-rate
    rate_rps: positive integer
    duration_seconds: positive integer
    warmup_seconds: nonnegative integer = 10
    pre_allocated_vus: positive integer
    max_vus: positive integer >= pre_allocated_vus

ExperimentEvidence:
	started_time: datetime
    ended_time: datetime
	experiment_spec: ExperimentSpec
	metrics: list[Metric]
	logs: list[Artifact]
	artifacts: list[Artifact]
	quality: Quality
	resource_usage:ResourceUsage

ExperimentFeedback:
	findings: list[str]
	hypotheses: list[str]
	recommendations: list[str]

Experiment:
	campaign_id: str
	experiment_id: str
	experiment_spec: ExperimentSpec
	status: PROPOSED | AUTHORIZED | RUNNING | FINISHED | FAILED | CANCELLED
	evidences: ExperimentEvidence | None
	feedback: ExperimentFeedback | None
	
```

### Campaign

```
BudgetLimits:
    max_experiments: int
    max_total_runtime_seconds: int
    max_cost: Money | None

ExecutionLimits:
    max_rps: float
    max_concurrency: int              
    max_experiment_duration_seconds: int

CampaignTarget:
	type: ENDPOINT | REPOSITORY | IMAGE
	link: str

CampaignObjective:
	type: CHARACTERIZATION | CAPACITY | DIAGNOSIS
	configuration: 
		CHARACTERIZATION:
            workload: float
			duration_secs: float
            metrics: list[Metric]
        CAPACITY:
            slo: list[SLO]
        DIAGNOSIS:
            description: str
            hypothesis: list[str]

CampaignConstraints:
	budgets: BudgetLimits
	execution: ExecutionLimits
	environment: EnvironmentConstraints

CampaignSpec:
	target: CampaignTarget
	objective: CampaignObjective
	constraints: CampaignConstraints

CampaignState:
	status: ACTIVE | FINISHED | FAILED | CANCLED
	remaining_budget: Budget
	
Campaign:
	campaign_id: str
	campaign_spec: CampaignSpec
	campaign_state: CampaignState
	campaign_history: list[Experiment]
```

### Interface

```
Justification:
	rationale: str
	references: list[Reference] | None

Critique:
	verdict: PASS | REJECT | REVISE
	issues: list[str] | None
	suggestions: list[str] | None

PlanningContext:
    campaign: Campaign

PlanningResult:
    type: PROPOSE | STOP | FAILED
    content:
        PROPOSE:
            proposal: ExperimentSpec
            justification: Justification
        STOP:
            reason: OBJECTIVE_REACHED |
                    BUDGET_EXHAUSTED |
                    NO_FEASIBLE_EXPERIMENT |
                    INSUFFICIENT_INFORMATION
            justification: Justification
		FAILED:
			reason: REVIEW_REJECTED | REVISION_LIMIT_REACHED
			critique: Critique
```



## Core Methods

```


ExperimentPlanningAgent:
	tools:
		retrieve_knowledge,
		check_policy,
		query_experiment_evidence,
		get_optimization_strategy

		planning_tools = [
			retrieve_knowledge,
			check_policy,
			query_experiment_evidence,
			get_optimization_strategy
		]	

		critic_tools = [
			retrieve_knowledge
    		query_experiment_evidence
		]

	Initialization:
		planner = Agent(
			name="ExperimentPlanner",
			instructions=PLANNING_PROMPT,
			tools=planning_tools,
			output_type=PlanningDecision
		)

		critic = Agent(
			name="ExperimentPlanningCritic"
	        instructions=CRITIC_PROMPT,
			tools=critic_tools,
	        output_type=Critique
	    )

		reviser = Agent(
			name="ExperimentPlanningReviser"
	        instructions=REVISION_PROMPT,
	        tools=planning_tools,
	        output_type=PlanningDecision
	    )

	public:
		aysnc plan(context: PlanningContext) -> PlanningResult
			intput = build_planning_input(context)
			runtime = create_runtime()
			decision = await generate_decision(input, runtime)

			for revision in range(MAX_REVISIONS + 1):  # MAX_REVISIONS = 2
				critique = await review_decision(input, decision, runtime)
				if critique.verdict == PASS:
					return build_planning_result(decision)
				if critique.verdict == REJECT:
					return build_planning_result(decision, critique)
				if revision == MAX_REVISIONS:
					return FAILED(reason=REVISION_LIMIT_REACHED, critique=critique)
				else:
					decision = await revise_decision(input, decision, critique, runtime)

	private:
		build_planning_input(context: PlanningContext) -> PlanningInput
		build_planning_result(decision: PlanningDecision, critique: Critique | None) -> PlanningResult
			
		async generate_decision(input: PlanningInput) -> PlanningDecision
			response = await Runner.run(planner...)
			return response.final_output_as(PlanningDecision)

		async review_decision(input: PlanningInput, decision: PlanningDecision) -> Critique
			response = await Runner.run(critic...)
			return response.final_output_as(Critique)

		async revise_decision(input: PlanningInput, decision: PlanningDecision, critique: Critique) -> PlanningDecision
			response = await Runner.run(reviser...)
			return response.final_output_as(PlanningDecision)
```
