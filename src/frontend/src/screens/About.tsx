// About ATLAS: what it is, how a test runs, what it can do. Public (reachable before sign-in) and in the app menu.
// The mascot reacts to the page: drag the load slider and it strains (and cracks past the target); scroll through
// "How a test runs" and it acts out each step.
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Atlas } from '../components/Atlas';
import { AppearancePopover } from '../components/AppearancePopover';
import { SpeechBubble } from './Login';
import { useTheme } from '../context/ThemeContext';
import { navigate, paths } from '../lib/router';
import type { HealthStatus } from '../lib/campaign';

interface Step {
  title: string;
  body: ReactNode;
  status: HealthStatus;
  strain?: number;
  beams?: boolean;
  scan?: boolean;
  say: string;
}

const STEPS: Step[] = [
  {
    title: 'You describe what you want to know',
    body: <>In plain words: <em>“How many requests per second can this image take with p95 under 300 ms? Stay under 2,000 req/s and $5.”</em> Pick the service: a container image, a Git repository, or an approved running endpoint.</>,
    status: 'idle', scan: true,
    say: 'Tell me what you want to find out.',
  },
  {
    title: 'ATLAS understands it and checks it',
    body: <>The Request Understanding Agent turns the description into a structured test specification and asks a follow-up question when something is missing. The Request Validator checks it against platform limits.</>,
    status: 'idle',
    say: 'Got it. Let me check that against your limits.',
  },
  {
    title: 'You approve the plan',
    body: <>You see exactly what will run: target, load limits, SLOs, budget and the number of experiments. Nothing touches the service until you approve.</>,
    status: 'healthy',
    say: 'Nothing runs until you say so.',
  },
  {
    title: 'A fresh sandbox, every round',
    body: <>The Planning Agent proposes the next experiment and the Policy Validator authorizes it. In parallel, the Provisioning Agent prepares the deployment and the Harness starts a clean copy of the service in an isolated namespace.</>,
    status: 'running', strain: 0.3,
    say: 'Spinning up a clean copy of your service…',
  },
  {
    title: 'Real load, measured',
    body: <>k6 sends the planned traffic. The Result Processor turns the raw results into evidence: latency percentiles, error rate, achieved rate, and whether the measurement is trustworthy.</>,
    status: 'running', strain: 0.7, beams: true,
    say: 'Here comes the traffic!',
  },
  {
    title: 'Learn, then try again',
    body: <>The Result Analysis Agent interprets the evidence and the sandbox is removed. The Stop Evaluator decides whether ATLAS knows enough; if not, the next plan builds on everything learned so far, within the budget.</>,
    status: 'warning', strain: 0.85,
    say: 'Wobbly at this level. Let\'s narrow it down.',
  },
  {
    title: 'The answer, with evidence',
    body: <>A report with the capacity estimate and its uncertainty, latency against load, a diagnosis and recommendations. Every experiment, policy decision and deployment stays on record.</>,
    status: 'healthy',
    say: 'Found it: your breaking point, with the evidence.',
  },
];

const CAPABILITIES: { title: string; body: string; status: HealthStatus }[] = [
  { title: 'Ask in plain words', body: 'Describe the question and its limits; the agents turn it into a validated test plan and ask when something is unclear.', status: 'idle' },
  { title: 'Experiments that learn', body: 'Each round is planned from all the evidence so far, reviewed by a critic, and forecast against the budget before it runs.', status: 'running' },
  { title: 'Guardrails first', body: 'Limits on rate, concurrency, duration, experiments, runtime and cost are enforced on every experiment. A kill switch stops a campaign at any time.', status: 'warning' },
  { title: 'Fresh, isolated sandboxes', body: 'From a container image, a Git repository or an approved running endpoint. Deployed per round and removed afterwards.', status: 'running' },
  { title: 'Real load with k6', body: 'k6 runs as Kubernetes Jobs, raw results go to Cloud Storage, and runs that fall short of the requested rate are marked as partial.', status: 'running' },
  { title: 'Answers with evidence', body: 'Capacity with uncertainty, latency against load, diagnosis and recommendations, and a downloadable JSON report.', status: 'healthy' },
  { title: 'User journeys', body: 'Check multi-step flows such as log in, add to cart, check out. ATLAS can draft them from an API document, try one first, and fix a failing step.', status: 'healthy' },
  { title: 'History and comparisons', body: 'Every campaign is kept as a run, with capacity and latency trends and a side-by-side comparison of two runs.', status: 'idle' },
  { title: 'Signed-in and scoped', body: 'Google sign-in with server-side sessions. Each person sees their own campaigns; administrators manage endpoints and the global kill switch.', status: 'healthy' },
];

const STACK = ['React + Vite', 'FastAPI coordinator', 'Gemini on Vertex AI', 'k6', 'PostgreSQL', 'MongoDB', 'GKE', 'Cloud Run', 'Cloud Storage'];

const SCOPE = [
  'One load test measures at a time; other campaigns wait their turn, so runs never disturb each other.',
  'Each campaign targets one endpoint (or one user journey); traffic mixes across endpoints are not part of the plan contract yet.',
  'In the cloud, the Gemini planner characterizes fixed request rates; the automated capacity search runs with the rule-based planner.',
];

export function About({ signedIn }: { signedIn: boolean }) {
  const { colors } = useTheme();
  const page = (
    <div style={{ maxWidth: 1080, margin: '0 auto', padding: '40px clamp(16px, 4vw, 48px) 72px clamp(52px, 6vw, 64px)' }}>
      <Hero signedIn={signedIn} />
      <LoadDemo />
      <HowItWorks />

      <Section kicker="What it can do" title="Built to answer one question well: how much can it take?">
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(min(260px, 100%), 1fr))', gap: 18 }}>
          {CAPABILITIES.map((c, i) => <CapabilityCard key={c.title} {...c} tilt={i % 3 === 0 ? -0.6 : i % 3 === 1 ? 0.4 : -0.2} />)}
        </div>
      </Section>

      <Section kicker="Under the hood" title="A deterministic coordinator, five agents and a rule-enforced harness">
        <p style={{ fontSize: 15, lineHeight: 1.7, color: colors.text, maxWidth: 760, margin: '0 0 16px' }}>
          The Coordinator runs every campaign as an ordered workflow and owns all decisions about what happens next. The agents
          (request understanding, experiment planning, provisioning, result analysis and flow drafting) reason with Gemini on
          Vertex AI. The Harness validates every request and experiment against the rules, deploys the service under test and runs
          k6. The agents propose; the rules decide.
        </p>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          {STACK.map(s => (
            <span key={s} style={{ padding: '4px 12px', border: `1.5px solid ${colors.borderStrong}`, borderRadius: 'var(--sketch-radius-sm)', background: colors.surface, fontSize: 13, fontFamily: 'var(--font-display)' }}>{s}</span>
          ))}
        </div>
      </Section>

      <Section kicker="Current scope" title="Deliberate limits">
        <ul style={{ margin: 0, paddingLeft: 22, maxWidth: 780, fontSize: 15, lineHeight: 1.75, color: colors.text }}>
          {SCOPE.map(s => <li key={s}>{s}</li>)}
        </ul>
      </Section>

      <Section kicker="Where it started" title="The first sketch">
        <figure style={{ margin: 0 }}>
          <img
            src="/brand/atlas-sketch.webp"
            alt="Pencil sketch on lined paper: a figure in a SAYJJ top kneels on a rock and holds up a globe covered in servers, containers and clouds, with a small crack on its side."
            width={1536}
            height={864}
            loading="lazy"
            style={{ width: '100%', maxWidth: 760, height: 'auto', display: 'block', border: `1.5px solid ${colors.borderStrong}`, borderRadius: 'var(--sketch-radius)', boxShadow: 'var(--sketch-shadow)', transform: 'rotate(-0.8deg)' }}
          />
          <figcaption style={{ fontFamily: 'var(--font-hand)', fontSize: 22, color: colors.textMuted, marginTop: 14 }}>
            Our mascot holds up the services you depend on, and shows you where the cracks appear first.
          </figcaption>
        </figure>
      </Section>

      <footer style={{ marginTop: 56, paddingTop: 18, borderTop: `1.5px dashed ${colors.border}`, display: 'flex', flexWrap: 'wrap', gap: 16, justifyContent: 'space-between', fontSize: 13, color: colors.textMuted }}>
        <span>ATLAS is built by Team SAYJJ for AC215 at Harvard.</span>
        <span style={{ display: 'flex', gap: 16 }}>
          <a className="atlas-link" href="/privacy.html">Privacy</a>
          <a className="atlas-link" href="/docs">API documentation</a>
        </span>
      </footer>
    </div>
  );

  if (signedIn) return page;
  return (
    <div className="atlas-paper" style={{ minHeight: '100vh' }}>
      <div className="atlas-holes" aria-hidden />
      <header style={{ position: 'sticky', top: 0, zIndex: 50, display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '12px clamp(16px, 4vw, 48px) 12px clamp(52px, 6vw, 64px)', background: `color-mix(in srgb, ${colors.bg} 88%, transparent)`, backdropFilter: 'blur(6px)', borderBottom: `1.5px dashed ${colors.border}` }}>
        <a href="#/" style={{ display: 'flex', alignItems: 'center', gap: 10, textDecoration: 'none', color: colors.text }}>
          <Atlas size="sm" status="idle" />
          <span style={{ fontFamily: 'var(--font-display)', fontWeight: 700, fontSize: 24, letterSpacing: '0.06em' }}>ATLAS</span>
        </a>
        <button className="btn-primary" onClick={() => navigate(paths.home)}>Sign in</button>
      </header>
      <div className="animate-page">{page}</div>
      <div style={{ position: 'fixed', bottom: 20, right: 24, zIndex: 200 }}>
        <AppearancePopover />
      </div>
    </div>
  );
}

function Hero({ signedIn }: { signedIn: boolean }) {
  const { colors } = useTheme();
  return (
    <section style={{ display: 'flex', alignItems: 'center', gap: 48, flexWrap: 'wrap-reverse', justifyContent: 'center', marginBottom: 56 }}>
      <div style={{ flex: '1 1 420px', minWidth: 0 }}>
        <div style={{ fontFamily: 'var(--font-hand)', fontSize: 26, color: colors.accent, marginBottom: 4 }}>Meet ATLAS</div>
        <h1 style={{ fontSize: 'clamp(32px, 5vw, 46px)', lineHeight: 1.1, margin: '0 0 18px', color: colors.text }}>
          Find the <span className="marker">breaking point</span> before your users do.
        </h1>
        <p style={{ fontSize: 17, lineHeight: 1.7, color: colors.text, margin: '0 0 14px' }}>
          ATLAS is a guarded, agentic platform for load testing HTTP services. Describe in plain words what you want to know about a
          service and the limits the test must respect. ATLAS turns that into a validated plan, waits for your approval, then deploys a
          fresh copy of the service, runs real traffic against it and keeps experimenting until it can tell you how much load the
          service takes before it breaks its latency or error targets, and why.
        </p>
        <p style={{ fontSize: 15, lineHeight: 1.6, color: colors.textMuted, margin: '0 0 24px' }}>
          Like its namesake, ATLAS holds the weight so you can see where the cracks appear first.
        </p>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
          {signedIn ? (
            <button className="btn-primary" onClick={() => navigate(paths.newTest())}>Start a new test</button>
          ) : (
            <button className="btn-primary" onClick={() => navigate(paths.home)}>Sign in to start</button>
          )}
          <a className="btn-ghost" href="#how-it-works" onClick={e => { e.preventDefault(); document.getElementById('how-it-works')?.scrollIntoView({ behavior: 'smooth' }); }} style={{ textDecoration: 'none', display: 'inline-block' }}>
            How a test runs
          </a>
        </div>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4 }}>
        <SpeechBubble text="Click me, I can spin the world!" />
        <Atlas size="hero" status="idle" interactive />
      </div>
    </section>
  );
}

// Drag the load up: the mascot strains, sweats, and cracks once the (illustrative) latency passes the target.
const CAPACITY = 1200;
function illustrativeP95(rps: number) {
  const x = rps / CAPACITY;
  return Math.round(x <= 1 ? 35 + 265 * x ** 3 : 300 * x ** 6);
}

function LoadDemo() {
  const { colors } = useTheme();
  const [rps, setRps] = useState(300);
  const p95 = illustrativeP95(rps);
  const status: HealthStatus = rps === 0 ? 'idle' : p95 > 300 ? 'failure' : p95 > 240 ? 'warning' : 'healthy';
  const strain = Math.min(1, rps / 1350);
  const say =
    rps === 0 ? 'No traffic. Easy.'
      : status === 'healthy' ? (rps < 600 ? 'Light work!' : 'Getting heavier, still fine.')
        : status === 'warning' ? 'Close to the target… careful!'
          : 'Past the target: that\'s the breaking point!';

  return (
    <Section kicker="Try it" title="Drag to add load">
      <div className="atlas-card" style={{ padding: '26px 30px', display: 'flex', gap: 36, alignItems: 'center', flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4, width: 220 }}>
          <SpeechBubble text={say} />
          <Atlas size="xl" status={status} strain={strain} pulse={rps > 0} />
        </div>
        <div style={{ flex: '1 1 320px', minWidth: 0 }}>
          <label htmlFor="load-demo" className="atlas-label">Requests per second</label>
          <input
            id="load-demo"
            type="range"
            min={0}
            max={1600}
            step={25}
            value={rps}
            onChange={e => setRps(Number(e.target.value))}
            style={{ width: '100%', accentColor: status === 'failure' ? colors.bad : status === 'warning' ? colors.warn : colors.accent, height: 28 }}
          />
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(110px, 1fr))', gap: 12, marginTop: 14 }}>
            <Readout label="Load" value={`${rps.toLocaleString()} req/s`} />
            <Readout label="p95 latency" value={`${p95.toLocaleString()} ms`} color={status === 'failure' ? 'var(--atlas-bad)' : status === 'warning' ? 'var(--atlas-warn)' : undefined} />
            <Readout label="Target" value="p95 ≤ 300 ms" />
          </div>
          <p style={{ fontSize: 13, color: colors.textMuted, margin: '14px 0 0', lineHeight: 1.6 }}>
            An illustration, not a measurement. A real campaign finds this point for your service by experiment: it raises the load
            round by round, within the limits and budget you approved, and reports the highest rate that still meets the target.
          </p>
        </div>
      </div>
    </Section>
  );
}

function Readout({ label, value, color }: { label: string; value: string; color?: string }) {
  const { colors } = useTheme();
  return (
    <div style={{ padding: '10px 12px', border: `1.5px dashed ${colors.border}`, borderRadius: 'var(--sketch-radius-sm)' }}>
      <div style={{ fontSize: 12, color: colors.textMuted, fontFamily: 'var(--font-display)' }}>{label}</div>
      <div style={{ fontFamily: 'var(--font-mono)', fontSize: 16, fontWeight: 600, color: color ?? colors.text }}>{value}</div>
    </div>
  );
}

function useScan(on: boolean) {
  const [scan, setScan] = useState({ x: 0, y: 0 });
  useEffect(() => {
    if (!on) {
      setScan({ x: 0, y: 0 });
      return;
    }
    let t = 0;
    const id = setInterval(() => {
      t += 0.06;
      setScan({ x: Math.sin(t) * 4.5, y: 2 + Math.sin(t * 0.5) });
    }, 50);
    return () => clearInterval(id);
  }, [on]);
  return scan;
}

function HowItWorks() {
  const { colors } = useTheme();
  const [active, setActive] = useState(0);
  const refs = useRef<(HTMLLIElement | null)[]>([]);
  const step = STEPS[active];
  const scan = useScan(!!step.scan);

  // The step whose middle is closest to the middle of the screen is the one the mascot acts out. Scroll events are
  // caught on the document (capture), so this works whether the window or the app's main area scrolls.
  useEffect(() => {
    const pick = () => {
      const mid = window.innerHeight * 0.5;
      let best = 0;
      let bestDist = Infinity;
      refs.current.forEach((el, i) => {
        if (!el) return;
        const r = el.getBoundingClientRect();
        const d = Math.abs(r.top + r.height / 2 - mid);
        if (d < bestDist) {
          bestDist = d;
          best = i;
        }
      });
      setActive(best);
    };
    // Measuring seven boxes is cheap, so every scroll event re-picks directly
    document.addEventListener('scroll', pick, { capture: true, passive: true });
    window.addEventListener('resize', pick);
    return () => {
      document.removeEventListener('scroll', pick, { capture: true });
      window.removeEventListener('resize', pick);
    };
  }, []);

  return (
    <Section id="how-it-works" kicker="How a test runs" title="From a sentence to a capacity estimate">
      <div style={{ display: 'flex', gap: 40, alignItems: 'flex-start', flexWrap: 'wrap' }}>
        <div className="about-sticky" style={{ width: 240, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4, flexShrink: 0, marginInline: 'auto' }}>
          <SpeechBubble text={step.say} />
          <Atlas size="xl" status={step.status} strain={step.strain} beams={step.beams} pulse={step.status === 'running'} eyeOffset={step.scan ? scan : undefined} />
          <div style={{ fontFamily: 'var(--font-hand)', fontSize: 20, color: colors.textMuted }}>step {active + 1} of {STEPS.length}</div>
        </div>
        <ol style={{ listStyle: 'none', margin: 0, padding: 0, flex: '1 1 380px', minWidth: 0 }}>
          {STEPS.map((s, i) => (
            <li
              key={s.title}
              ref={el => { refs.current[i] = el; }}
              onClick={() => setActive(i)}
              style={{
                display: 'flex', gap: 16, padding: '18px 20px', marginBottom: 14, minHeight: 150, cursor: 'pointer',
                borderRadius: 'var(--sketch-radius)', border: `1.5px solid ${i === active ? colors.borderStrong : 'transparent'}`,
                background: i === active ? colors.surface : 'transparent', boxShadow: i === active ? 'var(--sketch-shadow)' : 'none',
                transition: 'background 0.25s, border-color 0.25s, box-shadow 0.25s, transform 0.25s',
                transform: i === active ? 'rotate(-0.3deg)' : 'none',
              }}
            >
              <span
                aria-hidden
                style={{
                  flexShrink: 0, width: 38, height: 38, borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center',
                  fontFamily: 'var(--font-display)', fontWeight: 700, fontSize: 18, border: `2px solid ${colors.text}`,
                  background: i === active ? colors.highlight : colors.surface, color: i === active ? colors.onHighlight : colors.text,
                  transition: 'background 0.25s',
                }}
              >
                {i + 1}
              </span>
              <div>
                <h3 style={{ margin: '4px 0 6px', fontSize: 21, color: colors.text }}>{s.title}</h3>
                <p style={{ margin: 0, fontSize: 15, lineHeight: 1.65, color: colors.text }}>{s.body}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </Section>
  );
}

function CapabilityCard({ title, body, status, tilt }: { title: string; body: string; status: HealthStatus; tilt: number }) {
  const { colors } = useTheme();
  const [hover, setHover] = useState(false);
  return (
    <div
      className="atlas-card"
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        padding: '18px 20px', display: 'flex', gap: 14, alignItems: 'flex-start',
        transform: hover ? 'translate(-2px, -3px) rotate(0deg)' : `rotate(${tilt}deg)`,
        boxShadow: hover ? 'var(--ink-shadow)' : 'var(--sketch-shadow)',
        transition: 'transform 0.2s cubic-bezier(0.3, 1.5, 0.6, 1), box-shadow 0.2s',
      }}
    >
      <Atlas size="sm" status={hover ? status : 'idle'} pulse={hover && status === 'running'} />
      <div>
        <h3 style={{ margin: '0 0 6px', fontSize: 19, color: colors.text }}>{title}</h3>
        <p style={{ margin: 0, fontSize: 14, lineHeight: 1.6, color: colors.textMuted }}>{body}</p>
      </div>
    </div>
  );
}

function Section({ id, kicker, title, children }: { id?: string; kicker: string; title: string; children: ReactNode }) {
  const { colors } = useTheme();
  return (
    <section id={id} style={{ marginBottom: 64, scrollMarginTop: 80 }}>
      <div style={{ fontFamily: 'var(--font-hand)', fontSize: 24, color: colors.accent }}>{kicker}</div>
      <h2 style={{ fontSize: 'clamp(25px, 3.6vw, 32px)', lineHeight: 1.2, margin: '2px 0 24px', color: colors.text }}>{title}</h2>
      {children}
    </section>
  );
}
