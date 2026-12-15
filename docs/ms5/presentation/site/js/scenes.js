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
    id: 'hello', scene: 'opening', beat: 0, title: 'Dear Users!',
    globe: at => ({ lon: 20, lat: 18, ...at(796, 210, 148), opacity: 0, deco: true }),
    notes: 'Dear Users! Welcome to the milestone 5 story of team SAYJJ, the last one.',
  },
  {
    id: 'logo', scene: 'opening', beat: 1, title: 'ATLAS',
    globe: at => ({ lon: 20, lat: 18, ...at(796, 210, 148), opacity: 0, deco: true }),
    notes: 'This is ATLAS. Like the titan holding up the sky, it carries the weight of your system so your users don\'t have to.',
  },
  {
    id: 'globe', scene: 'opening', beat: 2, title: 'Seven continents', nav: true,
    globe: { ...OVERVIEW, dur: 900 },
    notes: 'Our story travels across seven continents. Each one is a stop on the way from a crash to a system that holds.',
  },

  // ---------- Chapter 1 · Asia ----------
  {
    id: 'asia-sangat', scene: 'asia', beat: 0, title: 'Meet Sangat', nav: true, chapter: 'asia', chapterName: 'Asia',
    globe: at => ({ lon: 77.6, lat: 12.97, ...at(270, 500, 640), opacity: 0.95, highlight: 'as', pins: ['blr'] }),
    enter: usersAt(10, 600),
    notes: 'Meet Sangat, a developer in Bangalore. He just deployed his first system, ChaiCart: hot chai at your door in ten minutes.',
  },
  {
    id: 'asia-launch', scene: 'asia', beat: 1, title: 'Launch day', nav: true, chapter: 'asia', chapterName: 'Asia',
    globe: at => ({ lon: 77.6, lat: 12.97, ...at(270, 500, 640), opacity: 0.95, highlight: 'as', pins: ['blr'] }),
    enter: usersAt(100000, 2800),
    notes: 'Launch day goes better than planned. Ten users, a thousand, a hundred thousand. The server starts to sweat.',
  },
  {
    id: 'asia-crash', scene: 'asia', beat: 2, title: 'The crash', nav: true, chapter: 'asia', chapterName: 'Asia',
    globe: at => ({ lon: 77.6, lat: 12.97, ...at(270, 500, 640), opacity: 0.95, highlight: 'as', pins: ['blr'] }),
    enter: ({ instant }) => {
      countTo($('#asia-users'), 0, instant ? 0 : 1400, { curve: 'lin' });
      countTo($('#asia-money'), 2000000, instant ? 0 : 2400, { prefix: '−$', curve: 'lin' });
    },
    notes: 'And then much worse. The server falls over, every request gets a 503, and the users walk away. Sangat loses two million dollars of business in an afternoon.',
  },
  {
    id: 'asia-ask', scene: 'asia', beat: 3, title: 'Sangat asks SAYJJ', nav: true, chapter: 'asia', chapterName: 'Asia',
    enter: () => { countTo($('#asia-users'), 0, 0); countTo($('#asia-money'), 2000000, 0, { prefix: '−$' }); },
    globe: at => ({ lon: 77.6, lat: 12.97, ...at(270, 500, 640), opacity: 0.55, highlight: 'as', pins: ['blr'] }),
    notes: 'So he asks us: how do I make sure my next launch survives? The problem is that you don\'t know your system\'s limits until real users find them. That is what ATLAS is for.',
  },

  // ---------- Chapter 2 · North America ----------
  {
    id: 'na-harvard', scene: 'na', beat: 0, title: 'Team SAYJJ at Harvard', nav: true, chapter: 'na', chapterName: 'N. America',
    globe: at => ({ ...NA_GLOBE, ...at(1330, 500, 640), opacity: 0.95, pins: ['harvard'] }),
    notes: 'Sangat\'s question lands at Harvard, with the five of us: Saumya, Akul, Yuanke, Jiayu and Jiaqing. The problem statement: find a system\'s breaking point before its users do, and explain why it breaks.',
  },
  {
    id: 'na-how', scene: 'na', beat: 1, title: 'How ATLAS works', nav: true, chapter: 'na', chapterName: 'N. America',
    globe: at => ({ ...NA_GLOBE, ...at(1460, 560, 640), opacity: 0.16, pins: [] }),
    notes: 'So we built ATLAS. You describe your service, agents plan an experiment, the Harness deploys it and hits it with real k6 load, and the analysis says where and why it broke. The Coordinator loops until it finds the limit or the budget runs out. Each of us owns one piece of it.',
  },
  {
    id: 'na-localhost', scene: 'na', beat: 2, title: 'It works on localhost', nav: true, chapter: 'na', chapterName: 'N. America',
    globe: at => ({ ...NA_GLOBE, ...at(1460, 560, 640), opacity: 0.16, pins: [] }),
    notes: 'One script brings the whole thing up: database, coordinator, agents, harness, frontend. It works! Problem solved… on localhost.',
  },
  {
    id: 'na-pavlos', scene: 'na', beat: 3, title: 'Pavlos sees localhost', nav: true, chapter: 'na', chapterName: 'N. America',
    globe: at => ({ ...NA_GLOBE, ...at(1460, 560, 640), opacity: 0.16, pins: [] }),
    notes: 'And then Pavlos saw the word localhost. (Pause for the cheese.) Fair point: Sangat can\'t use something that only runs on our laptops. So, off to Europe to find a way to kill localhost.',
  },
  // ---------- Chapter 3 · Europe ----------
  {
    id: 'eu-spell', scene: 'eu', beat: 0, title: 'The cloud spell', nav: true, chapter: 'eu', chapterName: 'Europe',
    globe: at => ({ ...EU_GLOBE, ...at(300, 520, 640), opacity: 0.95, pins: ['ew1'] }),
    notes: 'To kill localhost we needed the cloud. Fittingly, our public site really does run in Europe, in europe-west1. The spell: put every service in a container, push the images to the cloud, and let Kubernetes run them.',
  },
  {
    id: 'eu-arch', scene: 'eu', beat: 1, title: 'What runs where', nav: true, chapter: 'eu', chapterName: 'Europe',
    globe: at => ({ ...EU_GLOBE, ...at(150, 620, 640), opacity: 0.12, pins: [] }),
    enter: ({ instant }) => { counters.set($('#eu-changes'), 1); $('#eu-changes').textContent = '#1'; },
    notes: 'Here is what runs where. You open the frontend on Cloud Run. Behind it, a GKE cluster runs the Coordinator, the Agents and the Harness, with PostgreSQL and MongoDB on persistent disks. The Harness deploys the service under test into its own namespace and fires k6 Jobs at it; raw results go to Cloud Storage, the agents call Gemini on Vertex AI, and the images live in Artifact Registry.',
  },
  {
    id: 'eu-byhand', scene: 'eu', beat: 2, title: 'Every change, by hand', nav: true, chapter: 'eu', chapterName: 'Europe',
    globe: at => ({ ...EU_GLOBE, ...at(150, 620, 640), opacity: 0.12, pins: [] }),
    enter: ({ instant, dir }) => countTo($('#eu-changes'), 27, instant || dir < 0 ? 0 : 5200, { prefix: '#', curve: 'lin' }),
    notes: 'It worked, but every change meant doing all of it by hand: build four images, push them, apply the manifests, wait for the rollouts, check the pods, run a campaign, and hope nothing else broke. Again, and again, and again.',
  },
  {
    id: 'eu-akul', scene: 'eu', beat: 3, title: 'Change #28 (tell the joke)', nav: true, chapter: 'eu', chapterName: 'Europe',
    globe: at => ({ ...EU_GLOBE, ...at(150, 620, 640), opacity: 0.12, pins: [] }),
    notes: 'Tell the joke first, then scroll. Suggested: "Then came change number 28. Akul cracked his knuckles one more time… and his hands decided that was the last crack they were taking."',
    enter: ({ instant }) => countTo($('#eu-changes'), 28, instant ? 0 : 400, { prefix: '#', curve: 'lin' }),
  },
  {
    id: 'eu-casts', scene: 'eu', beat: 4, title: 'Both hands in casts', nav: true, chapter: 'eu', chapterName: 'Europe',
    enter: () => countTo($('#eu-changes'), 28, 0, { prefix: '#' }),
    globe: at => ({ ...EU_GLOBE, ...at(150, 620, 640), opacity: 0.12, pins: [] }),
    notes: 'Both hands. In casts. (He is fine. In real life his hands still work, mostly on CI configs.) No more kubectl by hand.',
  },
  {
    id: 'eu-pavlos', scene: 'eu', beat: 5, title: 'Pavlos brings CI/CD', nav: true, chapter: 'eu', chapterName: 'Europe',
    enter: () => countTo($('#eu-changes'), 28, 0, { prefix: '#' }),
    globe: at => ({ ...EU_GLOBE, ...at(150, 620, 640), opacity: 0.12, pins: [] }),
    notes: 'Luckily Pavlos showed up in an ambulance with the cure: CI/CD. Let a pipeline do it.',
  },
  // ---------- Chapter 4 · Africa ----------
  {
    id: 'af-pipeline', scene: 'af', beat: 0, title: 'The pipeline', nav: true, chapter: 'af', chapterName: 'Africa',
    globe: AF_FACE,
    enter: () => { counters.set($('#af-tests'), 0); $('#af-tests').textContent = '0'; },
    notes: 'In Africa we built the road every change now travels. A push or pull request starts it: lint and type checks, backend tests against real databases with a coverage gate, frontend and browser tests, four container builds and a smoke test with real k6 load. If CI passes and someone approves, it merges, deploys to GKE, checks the exact image digests, and updates the public site.',
  },
  {
    id: 'af-numbers', scene: 'af', beat: 1, title: 'The Dec 14 release', nav: true, chapter: 'af', chapterName: 'Africa',
    globe: AF_FACE,
    enter: ({ instant }) => countTo($('#af-tests'), 10, instant ? 0 : 1200, { curve: 'lin' }),
    notes: 'The release we shipped for MS5, on December 14: all ten jobs passed, backend, frontend, browser, containers with a real k6 smoke test, and the new model tests, and main deployed itself to GKE with exact image digests. Backend line coverage is 93.77 percent and the API is at 95.85; MS5 asks for 70.',
  },
  {
    id: 'af-merge', scene: 'af', beat: 2, title: 'Merge with your nose', nav: true, chapter: 'af', chapterName: 'Africa',
    globe: AF_FACE,
    notes: 'And Akul? He can merge with his nose. One boop, and the pipeline takes it all the way to production. Merging to main is the deployment. No hands needed.',
  },
  {
    id: 'af-kick', scene: 'af', beat: 3, title: 'Pavlos kicks us to Australia', nav: true, chapter: 'af', chapterName: 'Africa',
    globe: AF_GLOBE,
    notes: 'Pavlos was pleased, for about a second. "Good. Now go make it better!" And with one kick, we were on our way to Australia.',
  },
  // ---------- Chapter 5 · Australia ----------
  {
    id: 'au-land', scene: 'au', beat: 0, title: 'Crash-landing in Australia', nav: true, chapter: 'au', chapterName: 'Australia',
    globe: at => ({ ...AU_GLOBE, ...at(300, 500, 600), opacity: 0.95 }),
    notes: 'We landed in Australia, more or less. And on the beach: a treasure chest labelled feature requests.',
  },
  {
    id: 'au-open', scene: 'au', beat: 1, title: 'What was in the chest', nav: true, chapter: 'au', chapterName: 'Australia',
    globe: at => ({ ...AU_GLOBE, ...at(150, 640, 640), opacity: 0.12 }),
    notes: 'Inside: what MS4 added. User-flow testing, so ATLAS tests whole journeys instead of one endpoint: ordered steps, response checks, values saved between steps, secret inputs and a result per step. And you can test from anywhere: a registry image, an uploaded image archive, a public Git repo we build for you, or an approved running endpoint. Plus Gemini can draft a flow from your API doc, Google sign-in, and the notebook look.',
  },
  {
    id: 'au-ship', scene: 'au', beat: 2, title: 'CI/CD ships it', nav: true, chapter: 'au', chapterName: 'Australia',
    globe: at => ({ ...AU_GLOBE, ...at(150, 640, 640), opacity: 0.12 }),
    notes: 'And because the pipeline was in place, shipping all of it was just merging. CI/CD did the rest; nobody touched kubectl.',
  },
  {
    id: 'au-quake', scene: 'au', beat: 3, title: 'The earthquake', nav: true, chapter: 'au', chapterName: 'Australia',
    globe: at => ({ ...AU_GLOBE, ...at(150, 640, 640), opacity: 0.12 }),
    notes: 'Then the ground shook. The beach cracked open, and something was glowing down there. (Let it rumble, then scroll.)',
  },
  {
    id: 'au-tablet', scene: 'au', beat: 4, title: 'Milestone 5 rises', nav: true, chapter: 'au', chapterName: 'Australia',
    globe: at => ({ ...AU_GLOBE, ...at(150, 640, 640), opacity: 0.12 }),
    notes: 'Out of the crack rose a stone tablet: Milestone 5, our last set of instructions. Run everything on Kubernetes, scale it up and down by hand, test every pull request and deploy main, keep backend coverage above 70 percent, and finish with a video, a blog and the showcase. First stop: the Amazon.',
  },
  // ---------- Chapter 6 · South America ----------
  {
    id: 'sa-amazon', scene: 'sa', beat: 0, title: 'Welcome to the Amazon', nav: true, chapter: 'sa', chapterName: 'S. America',
    globe: at => ({ ...SA_GLOBE, ...at(1300, 500, 600), opacity: 0.95 }),
    notes: 'South America, by canoe, to the Amazon. Famous for having a service for everything: two hundred and something of them. Perfect for a team that tests services.',
  },
  {
    id: 'sa-wrong', scene: 'sa', beat: 1, title: 'Wrong Amazon', nav: true, chapter: 'sa', chapterName: 'S. America',
    globe: at => ({ ...SA_GLOBE, ...at(1460, 640, 640), opacity: 0.12 }),
    notes: 'Tell the joke first, then scroll: "Then we remembered we are a Google Cloud team." Wrong Amazon. But the jungle really was full of services, open-source ones we did not write: an online shop, Grafana, Qdrant, Chroma, Gotify, Podinfo, an echo server, WireMock, Flipt and JSON Server.',
  },
  {
    id: 'sa-tested', scene: 'sa', beat: 2, title: 'We tested them', nav: true, chapter: 'sa', chapterName: 'S. America',
    globe: at => ({ ...SA_GLOBE, ...at(1460, 640, 640), opacity: 0.12 }),
    enter: ({ instant }) => countTo($('#sa-passed'), 10, instant ? 0 : 3300, { curve: 'lin' }),
    notes: 'So we pointed ATLAS at them, on our laptops and on the live site, as user flows and as capacity searches. These ten passed every journey: checkout 15 of 15 on the shop, Qdrant search at 28 milliseconds, Podinfo and the echo server at a thousand requests a second, WireMock and Flipt at 95 and 32 milliseconds. Each report named the slowest step. (And Yuanke, who led the evaluations, is very excited about the logs.)',
  },
  {
    id: 'sa-alyssa', scene: 'sa', beat: 3, title: 'Alyssa asks: done?', nav: true, chapter: 'sa', chapterName: 'S. America',
    globe: at => ({ ...SA_GLOBE, ...at(1460, 640, 640), opacity: 0.12 }),
    notes: '(Let Alyssa\'s line land.) Almost. One more continent.',
  },
  // ---------- Chapter 7 · Antarctica ----------
  {
    id: 'an-ice', scene: 'an', beat: 0, title: 'Antarctica', nav: true, chapter: 'an', chapterName: 'Antarctica',
    globe: at => ({ ...AN_GLOBE, ...at(1240, 470, 470), opacity: 0.95 }),
    notes: 'Which brings us to Antarctica, where the penguins live, and where ATLAS learns to handle a crowd. (And yes, Akul\'s hands have healed.)',
  },
  {
    id: 'an-up', scene: 'an', beat: 1, title: 'Scale up', nav: true, chapter: 'an', chapterName: 'Antarctica',
    globe: at => ({ ...AN_GLOBE, ...at(1460, 660, 640), opacity: 0.12 }),
    notes: 'On December 14 we scaled ATLAS by hand on our GKE cluster. One kubectl command asks for two copies of the frontend, and Kubernetes starts a second one and waits until it is ready.',
  },
  {
    id: 'an-down', scene: 'an', beat: 2, title: 'Scale down', nav: true, chapter: 'an', chapterName: 'Antarctica',
    globe: at => ({ ...AN_GLOBE, ...at(1460, 660, 640), opacity: 0.12 }),
    notes: 'Then back to one. One, two, one ready copies, in 14 seconds, and every command and readiness check is recorded in the repo. We only scale the frontend: the Harness keeps a registry of running tests, so it stays at one.',
  },
  {
    id: 'an-check', scene: 'an', beat: 3, title: 'Milestone 5, checked', nav: true, chapter: 'an', chapterName: 'Antarctica',
    globe: at => ({ ...AN_GLOBE, ...at(1460, 660, 640), opacity: 0.12 }),
    notes: 'So, the tablet. Kubernetes: four services ready on GKE. Scaled by hand. CI/CD tests every pull request and deploys main. Coverage at 93.77 backend and 95.85 API. And the showcase happened on December 14; the blog and the video are due tonight.',
  },
  {
    id: 'an-secret', scene: 'an', beat: 4, title: 'More features incoming', nav: true, chapter: 'an', chapterName: 'Antarctica',
    globe: at => ({ ...AN_GLOBE, ...at(1460, 660, 640), opacity: 0.12 }),
    notes: 'And what comes after AC215? More features incoming.',
  },

  // ---------- Finale ----------
  {
    id: 'thanks', scene: 'finale', beat: 0, title: 'Thank you! Questions?',
    globe: at => ({ lon: 20, lat: 18, ...at(797, 138, 104), opacity: 0, dur: 1300, deco: true }),
    notes: 'Thank you, Users! Questions? Email us anytime.',
  },
];
