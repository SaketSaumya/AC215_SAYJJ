// Default delivery: five minutes of content plus a 30-second buffer.
// ?full=1 restores the complete 31-step story for rehearsal and Q&A.
(() => {
  window.TALK_MODE = new URLSearchParams(location.search).get('full') === '1' ? 'full' : 'short';
  if (window.TALK_MODE === 'full') return;
  document.body.classList.add('short-talk');
  const script = [
    ['logo', 15, "Hi Alyssa. We are team SAYJJ, and this is ATLAS: a platform for testing a service under load before its users discover the limits. Here is our journey across seven continents."],
    ['asia-crash', 20, "We start in Asia with an imagined launch: ChaiCart becomes popular, its server overloads, and requests fail. The cartoon numbers illustrate the risk. Our question is simple: how can a developer measure those limits before launch?"],
    ['na-how', 30, "In North America, we built the loop. Describe a service, plan an experiment, deploy the target, generate real k6 traffic, then analyze the results. The Coordinator records each round and decides whether to continue. Capacity search uses a rules planner. Gemini supports understanding, provisioning and analysis. Each teammate owns part of this system."],
    ['eu-arch', 35, "Europe takes us from laptops to the cloud. GKE runs four application deployments: frontend, Coordinator, Agents and Harness. Cloud Run separately serves the public frontend with the same image. PostgreSQL stores campaign state, and MongoDB stores history. Harness creates isolated targets and k6 Jobs, then uploads results to Cloud Storage. This separates the application from the service being tested."],
    ['af-pipeline', 40, "In Africa, we built the road every change travels: CI/CD. A push or pull request triggers lint, type checks, tests and container builds. Backend tests use real databases, with a seventy-percent line-coverage gate for both backend and API code. Browser tests use controlled stubs; a separate HTTP smoke test executes real k6 traffic. After review and merge, passing main CI can deploy when CD is enabled. The pipeline verifies digests and readiness and checks recovery after a failed rollout."],
    ['af-numbers', 20, "Here is the recorded release evidence: all ten jobs passed, and deployment completed on December fourteenth. Backend line coverage was 93.77 percent and API coverage was 95.85 percent, both above seventy percent. The model job checks CPU contracts, rather than running live training."],
    ['au-open', 25, "Australia brings the user-facing features. ATLAS accepts several target sources and tests ordered journeys with saved values and secret inputs. This actual QuickPizza report shows one completed journey: log in, get a recommendation, rate it, and retrieve the ratings. Every step passed. This is a functionality example at a small scale."],
    ['sa-tested', 30, "In South America, we tested three public projects with real services and k6, using deterministic agents. The final sample completed three campaigns, persisted reports and cleaned up targets. Each measured two hundred requests at ten requests per second. We also kept the failed initial verification attempt: across both attempts, five of six passed. These are bounded local measurements."],
    ['sa-result', 25, "The QuickPizza report shows why interpretation matters. Ten requests per second passed both configured SLOs. That proves a tested passing load of ten RPS in this environment. Higher loads were never tested, so the breaking point remains unknown. To find it, the search must increase load and narrow the interval between passing and failing experiments."],
    ['an-up', 20, "Finally, Antarctica: scaling. We asked GKE for two frontend replicas and waited until both were ready. This is a real recorded cluster operation, with the commands and readiness checks saved in the repository."],
    ['an-down', 15, "Then we restored one replica. The full exercise took about fourteen seconds. It demonstrates manual replica scaling; throughput improvement and autoscaling remain unmeasured."],
    ['an-secret', 20, "Our next steps are to repeat load levels and measure capacity boundaries, then support safe concurrent execution. Harness currently owns a single execution registry, so we must externalize that ownership before adding workers."],
    ['thanks', 5, "Thank you. We are happy to discuss the reports and implementation."],
  ];
  const byId = new Map(window.STEPS.map(step => [step.id, step]));
  let elapsed = 0;
  window.STEPS = script.map(([id, seconds, notes]) => {
    const step = byId.get(id);
    if (!step) throw new Error(`Missing talk step: ${id}`);
    const startSeconds = elapsed;
    elapsed += seconds;
    return { ...step, notes, startSeconds, endSeconds: elapsed, durationSeconds: seconds,
      globe: at => ({ ...(typeof step.globe === 'function' ? step.globe(at) : step.globe), dur: 650 }),
      enter: context => step.enter?.({ ...context, instant: true }),
    };
  });
  window.TALK_TARGET_SECONDS = elapsed;
  window.TALK_LIMIT_SECONDS = 330;
})();
