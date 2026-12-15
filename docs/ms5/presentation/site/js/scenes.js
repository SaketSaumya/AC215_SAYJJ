// The story: every step of the talk, with its scene, beat, globe camera and speaker notes. Also mounts the cast
// and the crowd into the scene markup, and runs the counters.

// ---------- mount figures ----------
document.querySelectorAll('[data-cast]').forEach(el => {
  const who = el.dataset.cast;
  const moods = el.dataset.moods ? el.dataset.moods.split(' ') : null;
  el.innerHTML = moods
    ? moods.map(m => `<div class="mood mood-${m}">${Cast.figure(Cast[who]({ mood: m }), who)}</div>`).join('')
    : Cast.figure(Cast[who](), who);
});

// the ATLAS mascot, one drawing per state, swapped by data-mood-map
document.querySelectorAll('[data-mascot]').forEach(el => {
  el.innerHTML = el.dataset.mascot.split(' ').map(m => `<div class="mood mood-${m}">${Mascot.svg(m)}</div>`).join('');
});


// the launch-day crowd: three rows, back to front, arriving from the right
(() => {
  const crowd = document.querySelector('#scene-asia .crowd');
  const rows = [{ y: 0, n: 12, s: 0.8 }, { y: 36, n: 11, s: 0.92 }, { y: 76, n: 10, s: 1.04 }];
  let k = 0;
  rows.forEach((r, ri) => {
    for (let j = 0; j < r.n; j++, k++) {
      const u = document.createElement('div');
      u.className = 'user';
      u.dataset.in = '1';
      u.dataset.out = '2';
      const x = j * (470 / r.n) + (ri % 2 ? 18 : 0) + Math.sin(k * 7.1) * 6;
      u.style.cssText = `left:${x.toFixed(0)}px; top:${r.y}px; --s:${r.s}; --d:${(k * 55) % 1500}ms; --dl:${(k * 37) % 700}ms; z-index:${ri + 1}`;
      u.innerHTML = `<div class="u-happy">${Cast.miniUser(k, { happy: true })}</div><div class="u-sad">${Cast.miniUser(k, { happy: false })}</div>`;
      crowd.appendChild(u);
    }
  });
})();

// ---------- Africa: the pipeline road, Casablanca to Cape Town ----------
// Stations are real cities projected exactly as the globe projects them for this chapter's camera, so the road sits on the map.
const AF_CAM = { lon: 14, lat: 2, x: 560, y: 480, r: 540 };
const AF_STOPS = [[-7.6, 33.6], [-17.4, 14.7], [3.4, 6.5], [15.3, -4.3], [36.8, -1.3], [28.3, -15.4], [28, -26.2], [18.4, -33.9]];
const AF_TRAVEL = { start: 1.3, dur: 6 };
(() => {
  const D = Math.PI / 180;
  const proj = ([lo, la]) => {
    const l = (lo - AF_CAM.lon) * D, p = la * D, p0 = AF_CAM.lat * D;
    return [AF_CAM.x + Math.cos(p) * Math.sin(l) * AF_CAM.r, AF_CAM.y - (Math.cos(p0) * Math.sin(p) - Math.sin(p0) * Math.cos(p) * Math.cos(l)) * AF_CAM.r];
  };
  const pts = AF_STOPS.map(proj);
  // Catmull-Rom through the stations, as cubic Béziers
  const seg = (i) => {
    const p0 = pts[Math.max(0, i - 1)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Math.min(pts.length - 1, i + 2)];
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6], c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    return ` C${c1.map(v => v.toFixed(1))} ${c2.map(v => v.toFixed(1))} ${p2.map(v => v.toFixed(1))}`;
  };
  const prefix = (k) => `M${pts[0].map(v => v.toFixed(1))}` + Array.from({ length: k }, (_, i) => seg(i)).join('');
  const d = prefix(pts.length - 1);
  const svg = document.querySelector('#scene-af .road');
  svg.querySelector('.road-bed').setAttribute('d', d);
  svg.querySelector('.road-line').setAttribute('d', d);
  // how far along the road each station is, to time the ticks with the parcel
  const meter = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  svg.appendChild(meter);
  meter.setAttribute('d', d);
  const total = meter.getTotalLength();
  const frac = pts.map((_, k) => { if (!k) return 0; meter.setAttribute('d', prefix(k)); return meter.getTotalLength() / total; });
  meter.remove();
  svg.querySelector('.stations').innerHTML = pts.map(([x, y], k) =>
    `<g class="station" style="--k:${k};--t:${(AF_TRAVEL.start + frac[k] * AF_TRAVEL.dur).toFixed(2)}s" transform="translate(${x.toFixed(1)} ${y.toFixed(1)})">
      <circle r="17"/><text y="7" text-anchor="middle">${k + 1}</text></g>`).join('');
  document.querySelectorAll('#scene-af .stages li').forEach((li, k) => li.style.setProperty('--t', `${(AF_TRAVEL.start + frac[k] * AF_TRAVEL.dur).toFixed(2)}s`));
  const parcel = document.querySelector('#scene-af .parcel');
  parcel.style.offsetPath = `path('${d}')`;
  parcel.style.setProperty('--start', `${AF_TRAVEL.start}s`);
  parcel.style.setProperty('--dur', `${AF_TRAVEL.dur}s`);
  const end = pts[pts.length - 1], flag = document.querySelector('#scene-af .deployed-flag');
  flag.style.left = `${(end[0] - 250).toFixed(0)}px`;
  flag.style.top = `${(end[1] - 40).toFixed(0)}px`;
  flag.style.setProperty('--t', `${AF_TRAVEL.start + AF_TRAVEL.dur}s`);
})();

// ---------- pins ----------
Globe.addPin('blr', 77.6, 12.97, 'Bangalore');
Globe.addPin('harvard', -71.12, 42.37, 'Harvard, Cambridge MA', 'left');
Globe.addPin('ew1', 3.8, 50.45, 'europe-west1 · our public site');

// ---------- counters ----------
const fmt = n => Math.round(n).toLocaleString('en-US');
const counters = new WeakMap();
function countTo(el, to, ms, { prefix = '', curve = 'expo' } = {}) {
  if (!el) return;
  const from = counters.get(el) ?? 0;
  counters.set(el, to);
  cancelAnimationFrame(el._raf);
  const t0 = performance.now();
  const shape = curve === 'expo' && from > 0 && to > 0
    ? k => from * Math.pow(to / from, k)
    : k => from + (to - from) * (1 - Math.pow(1 - k, 3));
  const tick = now => {
    const k = Math.min(1, (now - t0) / ms);
    el.textContent = prefix + fmt(shape(k));
    if (k < 1) el._raf = requestAnimationFrame(tick);
  };
  if (ms <= 0) { el.textContent = prefix + fmt(to); return; }
  el._raf = requestAnimationFrame(tick);
}
const $ = s => document.querySelector(s);
const usersAt = (n, ms) => ({ instant }) => countTo($('#asia-users'), n, instant ? 0 : ms);

// ---------- steps ----------
const NA_GLOBE = { lon: -71.12, lat: 42.37, highlight: 'na' };
const EU_GLOBE = { lon: 10, lat: 50, highlight: 'eu' };
const AU_GLOBE = { lon: 134, lat: -25, highlight: 'au' };
const SA_GLOBE = { lon: -60, lat: -15, highlight: 'sa' };
const AN_GLOBE = { lon: 20, lat: -82, highlight: 'an' };
const AF_GLOBE = at => ({ lon: AF_CAM.lon, lat: AF_CAM.lat, highlight: 'af', ...at(AF_CAM.x, AF_CAM.y, AF_CAM.r), opacity: 0.95, pins: [] });
const AF_FACE = at => ({ ...AF_GLOBE(at), face: true });
Globe.setFace(Cast.figure(Cast.akul(), 'Akul'), '30 24 140 140');
const OVERVIEW = { lon: 20, lat: 18, zoom: 1, ox: 0, oy: 0, opacity: 1, spin: true, deco: true };

window.STEPS = [
  {
    id: 'hello', scene: 'opening', beat: 0, title: 'Hi Alyssa!',
    globe: at => ({ lon: 20, lat: 18, ...at(796, 210, 148), opacity: 0, deco: true }),
    notes: "Hi Alyssa! Here is how ATLAS grew from a local prototype into a tested cloud application.",
  },
  {
    id: 'logo', scene: 'opening', beat: 1, title: 'ATLAS',
    globe: at => ({ lon: 20, lat: 18, ...at(796, 210, 148), opacity: 0, deco: true }),
    notes: "ATLAS tests a service under load and reports what the evidence says about its limits.",
  },
  {
    id: 'globe', scene: 'opening', beat: 2, title: 'Seven continents', nav: true,
    globe: { ...OVERVIEW, dur: 900 },
    notes: "Seven continents take us from the problem to our final milestone evidence.",
  },

  // ---------- Chapter 1 · Asia ----------
  {
    id: 'asia-sangat', scene: 'asia', beat: 0, title: 'Meet Sangat', nav: true, chapter: 'asia', chapterName: 'Asia',
    globe: at => ({ lon: 77.6, lat: 12.97, ...at(270, 500, 640), opacity: 0.95, highlight: 'as', pins: ['blr'] }),
    enter: usersAt(10, 600),
    notes: "Imagine Sangat launching ChaiCart, a delivery app. This opening is an illustrative story.",
  },
  {
    id: 'asia-launch', scene: 'asia', beat: 1, title: 'Launch day', nav: true, chapter: 'asia', chapterName: 'Asia',
    globe: at => ({ lon: 77.6, lat: 12.97, ...at(270, 500, 640), opacity: 0.95, highlight: 'as', pins: ['blr'] }),
    enter: usersAt(100000, 2800),
    notes: "The launch brings more users than the service can handle.",
  },
  {
    id: 'asia-crash', scene: 'asia', beat: 2, title: 'The crash', nav: true, chapter: 'asia', chapterName: 'Asia',
    globe: at => ({ lon: 77.6, lat: 12.97, ...at(270, 500, 640), opacity: 0.95, highlight: 'as', pins: ['blr'] }),
    enter: ({ instant }) => {
      countTo($('#asia-users'), 0, instant ? 0 : 1400, { curve: 'lin' });
      countTo($('#asia-money'), 2000000, instant ? 0 : 2400, { prefix: '−$', curve: 'lin' });
    },
    notes: "Requests fail and customers leave. The user count and dollar loss illustrate the risk, rather than measured project results.",
  },
  {
    id: 'asia-ask', scene: 'asia', beat: 3, title: 'Sangat asks SAYJJ', nav: true, chapter: 'asia', chapterName: 'Asia',
    enter: () => { countTo($('#asia-users'), 0, 0); countTo($('#asia-money'), 2000000, 0, { prefix: '−$' }); },
    globe: at => ({ lon: 77.6, lat: 12.97, ...at(270, 500, 640), opacity: 0.55, highlight: 'as', pins: ['blr'] }),
    notes: "Sangat asks us to find the limit before a real launch exposes it.",
  },

  // ---------- Chapter 2 · North America ----------
  {
    id: 'na-harvard', scene: 'na', beat: 0, title: 'Team SAYJJ at Harvard', nav: true, chapter: 'na', chapterName: 'N. America',
    globe: at => ({ ...NA_GLOBE, ...at(1330, 500, 640), opacity: 0.95, pins: ['harvard'] }),
    notes: "The five of us built ATLAS to test services under load and explain the observations.",
  },
  {
    id: 'na-how', scene: 'na', beat: 1, title: 'How ATLAS works', nav: true, chapter: 'na', chapterName: 'N. America',
    globe: at => ({ ...NA_GLOBE, ...at(1460, 560, 640), opacity: 0.16, pins: [] }),
    notes: "Describe the service. Agents plan experiments, the Harness deploys the target and generates real k6 traffic, and the Coordinator records and evaluates each round. Capacity search uses the rules planner. Gemini supports request understanding, provisioning and analysis. The loop stops at its objective, budget, or another recorded stopping condition.",
  },
  {
    id: 'na-localhost', scene: 'na', beat: 2, title: 'It works on localhost', nav: true, chapter: 'na', chapterName: 'N. America',
    globe: at => ({ ...NA_GLOBE, ...at(1460, 560, 640), opacity: 0.16, pins: [] }),
    notes: "One script starts the local stack. Next we needed a cloud deployment that others could use.",
  },
  {
    id: 'na-pavlos', scene: 'na', beat: 3, title: 'Pavlos sees localhost', nav: true, chapter: 'na', chapterName: 'N. America',
    globe: at => ({ ...NA_GLOBE, ...at(1460, 560, 640), opacity: 0.16, pins: [] }),
    notes: "Pavlos spots localhost. Fair point: it is time to ship.",
  },
  // ---------- Chapter 3 · Europe ----------
  {
    id: 'eu-spell', scene: 'eu', beat: 0, title: 'The cloud spell', nav: true, chapter: 'eu', chapterName: 'Europe',
    globe: at => ({ ...EU_GLOBE, ...at(300, 520, 640), opacity: 0.95, pins: ['ew1'] }),
    notes: "We containerized the application and deployed it on Google Cloud. The public frontend runs in europe-west1.",
  },
  {
    id: 'eu-arch', scene: 'eu', beat: 1, title: 'What runs where', nav: true, chapter: 'eu', chapterName: 'Europe',
    sources: [{"label": "Four GKE deployments", "url": "https://github.com/SaketSaumya/AC215_SAYJJ/blob/c2dc963a52906b1e9daa283f2531e71ab7dd6271/docs/ms5/evidence/main-release-20261214/deployments.txt"}, {"label": "Agent routing", "url": "https://github.com/SaketSaumya/AC215_SAYJJ/blob/c2dc963a52906b1e9daa283f2531e71ab7dd6271/src/agents-service/atlas_agents/api/app.py"}],
    globe: at => ({ ...EU_GLOBE, ...at(150, 620, 640), opacity: 0.12, pins: [] }),
    enter: ({ instant }) => { counters.set($('#eu-changes'), 1); $('#eu-changes').textContent = '#1'; },
    notes: "There are four application deployments on GKE: frontend, Coordinator, Agents and Harness. Cloud Run separately serves the public frontend using the same frontend image. Its API calls reach the Coordinator. PostgreSQL stores state and MongoDB stores experiment history. Harness deploys targets and runs k6 Jobs in atlas-targets, then uploads results. Capacity planning uses rules even when the other agent functions use Gemini.",
  },
  {
    id: 'eu-byhand', scene: 'eu', beat: 2, title: 'Every change, by hand', nav: true, chapter: 'eu', chapterName: 'Europe',
    globe: at => ({ ...EU_GLOBE, ...at(150, 620, 640), opacity: 0.12, pins: [] }),
    enter: ({ instant, dir }) => countTo($('#eu-changes'), 27, instant || dir < 0 ? 0 : 5200, { prefix: '#', curve: 'lin' }),
    notes: "Initially we built, pushed and checked each release by hand. Repeating that process made automation the next priority.",
  },
  {
    id: 'eu-pavlos', scene: 'eu', beat: 5, title: 'Pavlos brings CI/CD', nav: true, chapter: 'eu', chapterName: 'Europe',
    enter: () => countTo($('#eu-changes'), 28, 0, { prefix: '#' }),
    globe: at => ({ ...EU_GLOBE, ...at(150, 620, 640), opacity: 0.12, pins: [] }),
    notes: "The cure for all that manual work: CI/CD. The injured hands are just our running joke.",
  },
  // ---------- Chapter 4 · Africa ----------
  {
    id: 'af-pipeline', scene: 'af', beat: 0, title: 'The pipeline', nav: true, chapter: 'af', chapterName: 'Africa',
    sources: [{"label": "CI and deployment gate", "url": "https://github.com/SaketSaumya/AC215_SAYJJ/blob/c2dc963a52906b1e9daa283f2531e71ab7dd6271/.github/workflows/ci.yml"}],
    globe: AF_FACE,
    enter: () => { counters.set($('#af-tests'), 0); $('#af-tests').textContent = '0'; },
    notes: "Pushes and pull requests trigger lint, types, backend and frontend tests, container builds and real k6 smoke execution. Backend and API line coverage each have a 70 percent gate. We review changes before merging. A passing main push can deploy when CD is enabled. Deployments verify image digests and readiness, with recovery checks if rollout fails. The browser suite uses controlled agent and Harness stubs, while the separate HTTP smoke test runs real k6.",
  },
  {
    id: 'af-numbers', scene: 'af', beat: 1, title: 'The Dec 14 release', nav: true, chapter: 'af', chapterName: 'Africa',
    sources: [{"label": "Recorded workflow", "url": "evidence/workflow.json"}, {"label": "Line coverage gates", "url": "evidence/line-coverage-gates.json"}, {"label": "Combined coverage", "url": "https://github.com/SaketSaumya/AC215_SAYJJ/blob/c2dc963a52906b1e9daa283f2531e71ab7dd6271/docs/ms5/evidence/main-release-20261214/coverage-gaps.md"}],
    globe: AF_FACE,
    enter: ({ instant }) => countTo($('#af-tests'), 10, instant ? 0 : 1200, { curve: 'lin' }),
    notes: "The recorded release finished successfully on December 14, on attempt two of a run created December 12. All ten jobs passed. Backend line coverage was 93.77 percent, API line coverage 95.85 percent, and combined backend line-plus-branch coverage 91.42 percent. Model tests here mean CPU contract tests, not a live training run.",
  },
  {
    id: 'af-merge', scene: 'af', beat: 2, title: 'Merge with your nose', nav: true, chapter: 'af', chapterName: 'Africa',
    sources: [{"label": "CI and deployment gate", "url": "https://github.com/SaketSaumya/AC215_SAYJJ/blob/c2dc963a52906b1e9daa283f2531e71ab7dd6271/.github/workflows/ci.yml"}],
    globe: AF_FACE,
    notes: "A merge triggers main CI. Once its checks pass and CD is enabled, the pipeline deploys and verifies GKE and then the public frontend. A merge alone does not guarantee a successful release.",
  },
  // ---------- Chapter 5 · Australia ----------
  {
    id: 'au-open', scene: 'au', beat: 1, title: 'What was in the chest', nav: true, chapter: 'au', chapterName: 'Australia',
    sources: [{"label": "Original flow report", "url": "evidence/user-flow-report.json"}, {"label": "Original screenshot", "url": "assets/flow-results.png"}],
    globe: at => ({ ...AU_GLOBE, ...at(150, 640, 640), opacity: 0.12 }),
    notes: "MS4 added ordered user journeys and several target sources. This enlarged report is one real QuickPizza journey from December 3: login, recommendation, rating and retrieval. Each step passed. It demonstrates functionality, with no claim about performance at scale.",
  },
  {
    id: 'au-ship', scene: 'au', beat: 2, title: 'CI/CD ships it', nav: true, chapter: 'au', chapterName: 'Australia',
    globe: at => ({ ...AU_GLOBE, ...at(150, 640, 640), opacity: 0.12 }),
    notes: "Approved application changes now follow the same tested release process.",
  },
  {
    id: 'au-tablet', scene: 'au', beat: 4, title: 'Milestone 5 rises', nav: true, chapter: 'au', chapterName: 'Australia',
    globe: at => ({ ...AU_GLOBE, ...at(150, 640, 640), opacity: 0.12 }),
    notes: "MS5 asks us to demonstrate Kubernetes deployment and manual scaling, maintain the coverage gate, and deliver our presentation, blog and video.",
  },
  // ---------- Chapter 6 · South America ----------
  {
    id: 'sa-amazon', scene: 'sa', beat: 0, title: 'Welcome to the Amazon', nav: true, chapter: 'sa', chapterName: 'S. America',
    globe: at => ({ ...SA_GLOBE, ...at(1300, 500, 600), opacity: 0.95 }),
    notes: "Next stop: the Amazon. We might have picked the wrong cloud.",
  },
  {
    id: 'sa-wrong', scene: 'sa', beat: 1, title: 'Wrong Amazon', nav: true, chapter: 'sa', chapterName: 'S. America',
    globe: at => ({ ...SA_GLOBE, ...at(1460, 640, 640), opacity: 0.12 }),
    notes: "We are a Google Cloud team. Our evaluation instead uses three public projects: QuickPizza, go-httpbin and whoami.",
  },
  {
    id: 'sa-tested', scene: 'sa', beat: 2, title: 'We tested them', nav: true, chapter: 'sa', chapterName: 'S. America',
    sources: [{"label": "Final campaign results", "url": "evidence/feasibility-results.json"}, {"label": "Method and complete attempt history", "url": "https://github.com/SaketSaumya/AC215_SAYJJ/blob/c2dc963a52906b1e9daa283f2531e71ab7dd6271/docs/ms5/feasibility.md"}],
    globe: at => ({ ...SA_GLOBE, ...at(1460, 640, 640), opacity: 0.12 }),
    enter: ({ instant }) => countTo($('#sa-passed'), 3, instant ? 0 : 3300, { curve: 'lin' }),
    notes: "The final local sample completed all three campaigns using real services, databases and k6, with deterministic agents and no model calls. Each measured 200 requests at ten RPS. Reports persisted and targets were cleaned up. Across both attempts, five of six passed verification: the initial whoami attempt exposed a target-normalization mismatch in our evaluation guard. We retained that failure and reran the full sample after fixing the guard.",
  },
  {
    id: 'sa-result', scene: 'sa', beat: 3, title: 'A tested lower bound', nav: true, chapter: 'sa', chapterName: 'S. America',
    sources: [{"label": "Saved QuickPizza report", "url": "evidence/quickpizza-report.json"}],
    globe: at => ({ ...SA_GLOBE, ...at(1460, 640, 640), opacity: 0.12 }),
    notes: 'Here is the saved QuickPizza report. At ten RPS it passed the configured latency and error SLOs. That establishes a tested passing load of ten RPS in this environment. The experiment never tried a higher load, so it found no failing bound and cannot identify the breaking point. A capacity search must increase load and narrow an interval between passing and failing experiments.',
  },
  {
    id: 'sa-alyssa', scene: 'sa', beat: 4, title: 'Alyssa asks: done?', nav: true, chapter: 'sa', chapterName: 'S. America',
    globe: at => ({ ...SA_GLOBE, ...at(1460, 640, 640), opacity: 0.12 }),
    notes: "Are we done? One final infrastructure demonstration.",
  },
  // ---------- Chapter 7 · Antarctica ----------
  {
    id: 'an-up', scene: 'an', beat: 1, title: 'Scale up', nav: true, chapter: 'an', chapterName: 'Antarctica',
    sources: [{"label": "Exact commands and readiness", "url": "evidence/scaling.jsonl"}],
    globe: at => ({ ...AN_GLOBE, ...at(1460, 660, 640), opacity: 0.12 }),
    notes: "On December 14, we asked GKE for two frontend replicas and waited until both were ready. The command uses the atlas namespace and the intended cluster context.",
  },
  {
    id: 'an-down', scene: 'an', beat: 2, title: 'Scale down', nav: true, chapter: 'an', chapterName: 'Antarctica',
    sources: [{"label": "Exact commands and readiness", "url": "evidence/scaling.jsonl"}, {"label": "Scaling scope", "url": "https://github.com/SaketSaumya/AC215_SAYJJ/blob/c2dc963a52906b1e9daa283f2531e71ab7dd6271/docs/ms5/scaling.md"}],
    globe: at => ({ ...AN_GLOBE, ...at(1460, 660, 640), opacity: 0.12 }),
    notes: "Then we restored one ready replica. The full recorded exercise took about fourteen seconds. This proves manual replica scaling. We did not measure a throughput gain or autoscaling. Harness remains at one replica because it owns the execution registry.",
  },
  {
    id: 'an-check', scene: 'an', beat: 3, title: 'Milestone 5, checked', nav: true, chapter: 'an', chapterName: 'Antarctica',
    sources: [{"label": "Recorded workflow", "url": "evidence/workflow.json"}, {"label": "Line coverage gates", "url": "evidence/line-coverage-gates.json"}],
    globe: at => ({ ...AN_GLOBE, ...at(1460, 660, 640), opacity: 0.12 }),
    notes: "The deployment, scaling and coverage claims have recorded evidence. The showcase was December 14. Keep the final video and published blog links with the submission checklist.",
  },
  {
    id: 'an-secret', scene: 'an', beat: 4, title: 'Limits and next steps', nav: true, chapter: 'an', chapterName: 'Antarctica',
    sources: [{"label": "Harness scaling limitation", "url": "https://github.com/SaketSaumya/AC215_SAYJJ/blob/c2dc963a52906b1e9daa283f2531e71ab7dd6271/docs/ms5/scaling.md"}],
    globe: at => ({ ...AN_GLOBE, ...at(1460, 660, 640), opacity: 0.12 }),
    notes: "Two next steps follow from these limits: repeat load levels to measure the capacity boundary, and externalize execution ownership before adding Harness workers.",
  },

  // ---------- Finale ----------
  {
    id: 'thanks', scene: 'finale', beat: 0, title: 'Thank you! Questions?',
    globe: at => ({ lon: 20, lat: 18, ...at(797, 138, 104), opacity: 0, dur: 1300, deco: true }),
    notes: "Thank you! Happy to walk through a campaign report or the release evidence during questions.",
  },
];
