// The story: every step of the six-minute loop, with its scene, beat, duration (seconds), globe camera and a line
// for whoever is at the booth (N shows it). Also mounts the cast and the crowds, and runs the counters.

// ---------- mount figures ----------
document.querySelectorAll('[data-cast]').forEach(el => {
  const who = el.dataset.cast;
  const moods = el.dataset.moods ? el.dataset.moods.split(' ') : null;
  el.innerHTML = moods
    ? moods.map(m => `<div class="mood mood-${m}">${Cast.figure(Cast[who]({ mood: m }), who)}</div>`).join('')
    : Cast.figure(Cast[who](), who);
});
document.querySelectorAll('[data-mascot]').forEach(el => {
  el.innerHTML = el.dataset.mascot.split(' ').map(m => `<div class="mood mood-${m}">${Mascot.svg(m)}</div>`).join('');
});

// the launch-day crowd: three rows, back to front, arriving from the right
(() => {
  const crowd = document.querySelector('#scene-asia .crowd');
  const rows = [{ y: 0, n: 11, s: 0.8 }, { y: 36, n: 10, s: 0.92 }, { y: 76, n: 9, s: 1.04 }];
  let k = 0;
  rows.forEach((r, ri) => {
    for (let j = 0; j < r.n; j++, k++) {
      const u = document.createElement('div');
      u.className = 'user';
      u.dataset.in = '1';
      u.dataset.out = '2';
      const x = j * (440 / r.n) + (ri % 2 ? 18 : 0) + Math.sin(k * 7.1) * 6;
      u.style.cssText = `left:${x.toFixed(0)}px; top:${r.y}px; --s:${r.s}; --d:${(k * 55) % 1500}ms; --dl:${(k * 37) % 700}ms; z-index:${ri + 1}`;
      u.innerHTML = `<div class="u-happy">${Cast.miniUser(k, { happy: true })}</div><div class="u-sad">${Cast.miniUser(k, { happy: false })}</div>`;
      crowd.appendChild(u);
    }
  });
})();

// the showcase crowd in Antarctica: visitors who all want to try ATLAS
(() => {
  const crowd = document.querySelector('#scene-an .an-crowd');
  for (let k = 0; k < 12; k++) {
    const u = document.createElement('div');
    u.className = 'user';
    u.dataset.in = '0';
    const row = k % 2;
    u.style.cssText = `left:${(Math.floor(k / 2) * 52 + row * 24).toFixed(0)}px; top:${row * 34}px; --s:${row ? 1 : 0.88}; --d:${(k * 130) % 1400 + 600}ms; z-index:${row + 1}`;
    u.innerHTML = `<div class="u-happy">${Cast.miniUser(k + 5, { happy: true })}</div>`;
    crowd.appendChild(u);
  }
})();

// ---------- Africa: the road a test travels, Casablanca to Cape Town ----------
// Stations are real cities projected exactly as the globe projects them for this chapter's camera, so the road sits on the map.
const AF_CAM = { lon: 14, lat: 2, x: 560, y: 480, r: 540 };
const AF_STOPS = [[-7.6, 33.6], [-17.4, 14.7], [3.4, 6.5], [15.3, -4.3], [36.8, -1.3], [28.3, -15.4], [28, -26.2], [18.4, -33.9]];
const AF_TRAVEL = { start: 1.0, dur: 8 };
(() => {
  const D = Math.PI / 180;
  const proj = ([lo, la]) => {
    const l = (lo - AF_CAM.lon) * D, p = la * D, p0 = AF_CAM.lat * D;
    return [AF_CAM.x + Math.cos(p) * Math.sin(l) * AF_CAM.r, AF_CAM.y - (Math.cos(p0) * Math.sin(p) - Math.sin(p0) * Math.cos(p) * Math.cos(l)) * AF_CAM.r];
  };
  const pts = AF_STOPS.map(proj);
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
  const meter = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  svg.appendChild(meter);
  meter.setAttribute('d', d);
  const total = meter.getTotalLength();
  const frac = pts.map((_, k) => { if (!k) return 0; meter.setAttribute('d', prefix(k)); return meter.getTotalLength() / total; });
  meter.remove();
  const t = k => (AF_TRAVEL.start + frac[k] * AF_TRAVEL.dur).toFixed(2);
  svg.querySelector('.stations').innerHTML = pts.map(([x, y], k) =>
    `<g class="station" style="--k:${k};--t:${t(k)}s" transform="translate(${x.toFixed(1)} ${y.toFixed(1)})">
      <circle r="17"/><text y="7" text-anchor="middle">${k + 1}</text></g>`).join('');
  document.querySelectorAll('#scene-af .stages li').forEach((li, k) => li.style.setProperty('--t', `${t(k)}s`));
  const parcel = document.querySelector('#scene-af .parcel');
  parcel.style.offsetPath = `path('${d}')`;
  parcel.style.setProperty('--start', `${AF_TRAVEL.start}s`);
  parcel.style.setProperty('--dur', `${AF_TRAVEL.dur}s`);
  const end = pts[pts.length - 1], flag = document.querySelector('#scene-af .deployed-flag');
  flag.style.left = `${(end[0] + 30).toFixed(0)}px`;
  flag.style.top = `${(end[1] - 30).toFixed(0)}px`;
  flag.style.setProperty('--t', `${AF_TRAVEL.start + AF_TRAVEL.dur}s`);
})();

// ---------- pins ----------
Globe.addPin('blr', 77.6, 12.97, 'Bangalore');
Globe.addPin('harvard', -71.12, 42.37, 'Harvard, Cambridge MA', 'left');

// ---------- counters and typing ----------
const fmt = n => Math.round(n).toLocaleString('en-US');
const counters = new WeakMap();
function countTo(el, to, ms, { prefix = '', curve = 'expo', delay = 0 } = {}) {
  if (!el) return;
  const from = counters.get(el) ?? 0;
  counters.set(el, to);
  cancelAnimationFrame(el._raf);
  clearTimeout(el._wait);
  if (ms <= 0) { el.textContent = prefix + fmt(to); return; }
  const shape = curve === 'expo' && from > 0 && to > 0
    ? k => from * Math.pow(to / from, k)
    : k => from + (to - from) * (1 - Math.pow(1 - k, 3));
  el._wait = setTimeout(() => {
    const t0 = performance.now();
    const tick = now => {
      const k = Math.min(1, (now - t0) / ms);
      el.textContent = prefix + fmt(shape(k));
      if (k < 1) el._raf = requestAnimationFrame(tick);
    };
    el._raf = requestAnimationFrame(tick);
  }, delay);
}
function typeInto(el, text, { delay = 0, cps = 28 } = {}) {
  clearTimeout(el._type);
  el.innerHTML = '<span></span><i class="caret"></i>';
  const span = el.firstChild;
  let n = 0;
  const step = () => {
    span.textContent = text.slice(0, ++n);
    if (n < text.length) el._type = setTimeout(step, 1000 / cps);
  };
  el._type = setTimeout(step, delay);
}
const $ = s => document.querySelector(s);
const usersAt = (n, ms) => ({ instant }) => countTo($('#asia-users'), n, instant ? 0 : ms);
const QUESTION = 'How many orders a second can ChaiCart take before checkout gets slower than 1 second?';
const queueAt = (n, ms, delay = 0) => ({ instant }) => countTo($('#an-queue'), n, instant ? 0 : ms, { curve: 'lin', delay: instant ? 0 : delay });

// ---------- steps ----------
const NA_GLOBE = { lon: -71.12, lat: 42.37, highlight: 'na' };
const EU_GLOBE = { lon: 10, lat: 50, highlight: 'eu' };
const AU_GLOBE = { lon: 134, lat: -25, highlight: 'au' };
const SA_GLOBE = { lon: -60, lat: -15, highlight: 'sa' };
const AN_GLOBE = { lon: 20, lat: -82, highlight: 'an' };
const AF_GLOBE = at => ({ lon: AF_CAM.lon, lat: AF_CAM.lat, highlight: 'af', ...at(AF_CAM.x, AF_CAM.y, AF_CAM.r), opacity: 0.95, pins: [] });
const ASIA = (opacity = 0.95) => at => ({ lon: 77.6, lat: 12.97, ...at(270, 500, 640), opacity, highlight: 'as', pins: ['blr'] });
const NA_DIM = at => ({ ...NA_GLOBE, ...at(1460, 560, 640), opacity: 0.16, pins: [] });
const EU_DIM = at => ({ ...EU_GLOBE, ...at(150, 620, 640), opacity: 0.12, pins: [] });
const AU_DIM = at => ({ ...AU_GLOBE, ...at(150, 640, 640), opacity: 0.12 });
const SA_SIDE = at => ({ ...SA_GLOBE, ...at(1420, 520, 560), opacity: 0.3 });
const AN_SIDE = at => ({ ...AN_GLOBE, ...at(1470, 420, 430), opacity: 0.35 });
const OVERVIEW = { lon: 20, lat: 18, zoom: 1, ox: 0, oy: 0, opacity: 1, spin: true, deco: true };
const asia = { chapter: 'asia', chapterName: 'Asia' }, na = { chapter: 'na', chapterName: 'N. America' };
const eu = { chapter: 'eu', chapterName: 'Europe' }, af = { chapter: 'af', chapterName: 'Africa' };
const au = { chapter: 'au', chapterName: 'Australia' }, sa = { chapter: 'sa', chapterName: 'S. America' };
const an = { chapter: 'an', chapterName: 'Antarctica' };

window.STEPS = [
  // ---------- Opening · 21s ----------
  { id: 'hello', scene: 'opening', beat: 0, dur: 6, title: 'Hi Harvard!',
    globe: at => ({ lon: 20, lat: 18, ...at(796, 210, 148), opacity: 0, deco: true }),
    notes: 'Welcome! This is ATLAS, from team SAYJJ.' },
  { id: 'logo', scene: 'opening', beat: 1, dur: 9, title: 'ATLAS',
    globe: at => ({ lon: 20, lat: 18, ...at(796, 210, 148), opacity: 0, deco: true }),
    notes: 'Like the titan holding up the sky, ATLAS takes the weight of your website, so your users never have to.' },
  { id: 'globe', scene: 'opening', beat: 2, dur: 6, title: 'Seven continents',
    globe: { ...OVERVIEW, dur: 900 },
    notes: 'The story travels across seven continents.' },

  // ---------- Asia · the problem · 51s ----------
  { id: 'asia-sangat', scene: 'asia', beat: 0, dur: 8, title: 'Meet Sangat', ...asia, globe: ASIA(),
    enter: usersAt(10, 600),
    notes: 'Meet Sangat in Bangalore. He just launched ChaiCart: hot chai at your door in ten minutes.' },
  { id: 'asia-launch', scene: 'asia', beat: 1, dur: 9, title: 'Launch day', ...asia, globe: ASIA(),
    enter: usersAt(100000, 3000),
    notes: 'Launch day goes better than planned: ten users, a thousand, a hundred thousand. The server starts to sweat.' },
  { id: 'asia-crash', scene: 'asia', beat: 2, dur: 10, title: 'The crash', ...asia, globe: ASIA(),
    enter: ({ instant }) => {
      countTo($('#asia-users'), 0, instant ? 0 : 1400, { curve: 'lin' });
      countTo($('#asia-money'), 2000000, instant ? 0 : 2400, { prefix: '−$', curve: 'lin' });
    },
    notes: 'Then it falls over. Every request gets an error, the users leave, and the business goes with them.' },
  { id: 'asia-ask', scene: 'asia', beat: 3, dur: 11, title: 'Sangat asks for help', ...asia, globe: ASIA(0.55),
    enter: () => { countTo($('#asia-users'), 0, 0); countTo($('#asia-money'), 2000000, 0, { prefix: '−$' }); },
    notes: 'The real problem: you don\'t know your website\'s limits until real users find them.' },
  { id: 'asia-hard', scene: 'asia', beat: 4, dur: 13, title: 'Testing, the hard way', ...asia, globe: ASIA(0.3),
    notes: 'Testing before launch is possible, but slow and expert work: tools, scripts, guesses, servers, graphs, repeat. So most teams skip it.' },

  // ---------- North America · the idea · 63s ----------
  { id: 'na-harvard', scene: 'na', beat: 0, dur: 9, title: 'Team SAYJJ at Harvard', ...na,
    globe: at => ({ ...NA_GLOBE, ...at(1330, 500, 640), opacity: 0.95, pins: ['harvard'] }),
    notes: 'The challenge lands at Harvard with the five of us: Saumya, Akul, Yuanke, Jiayu and Jiaqing.' },
  { id: 'na-ask', scene: 'na', beat: 1, dur: 12, title: 'Just ask', ...na, globe: NA_DIM,
    enter: ({ instant }) => typeInto($('#na-typed'), QUESTION, { delay: instant ? 0 : 900, cps: instant ? 1000 : 26 }),
    notes: 'With ATLAS you just ask, in plain English, and point it at your website.' },
  { id: 'na-answer', scene: 'na', beat: 2, dur: 12, title: 'The answer', ...na, globe: NA_DIM,
    enter: () => { const el = $('#na-typed'); clearTimeout(el._type); el.innerHTML = `<span>${QUESTION}</span>`; },
    notes: 'ATLAS runs the experiments and comes back with an answer: the breaking point, why, and what to try next.' },
  { id: 'na-questions', scene: 'na', beat: 3, dur: 12, title: 'What you can ask', ...na, globe: NA_DIM,
    notes: 'Three kinds of question: how much can it take, how does it behave at the traffic I expect, and why is it slow.' },
  { id: 'na-localhost', scene: 'na', beat: 4, dur: 7, title: 'It works… on localhost', ...na, globe: NA_DIM,
    notes: 'We built it, and it worked! On our own laptops.' },
  { id: 'na-pavlos', scene: 'na', beat: 5, dur: 11, title: 'Pavlos sees localhost', ...na, globe: NA_DIM,
    notes: 'Our professor was not impressed. Fair: Sangat can\'t use something that only runs on our laptops. Off to the cloud.' },

  // ---------- Europe · how it's built · 45s ----------
  { id: 'eu-spell', scene: 'eu', beat: 0, dur: 9, title: 'The cloud spell', ...eu,
    globe: at => ({ ...EU_GLOBE, ...at(300, 520, 640), opacity: 0.95 }),
    notes: 'The spell: pack every part of ATLAS in a container and let Kubernetes run them on Google Cloud.' },
  { id: 'eu-parts', scene: 'eu', beat: 1, dur: 18, title: 'ATLAS in a few boxes', ...eu, globe: EU_DIM,
    notes: 'You use the website. The Coordinator runs every step in order. The AI agents do the thinking; the Harness does the doing, only after checking the rules. Databases remember everything, and your website gets tested in its own fresh copy.' },
  { id: 'eu-agents', scene: 'eu', beat: 2, dur: 18, title: 'Meet the agents', ...eu, globe: EU_DIM,
    notes: 'Four AI agents, each built by one of us, plus the Coordinator that conducts them.' },

  // ---------- Africa · one test, start to finish · 49s ----------
  { id: 'af-road', scene: 'af', beat: 0, dur: 13, title: 'The road a test travels', ...af, globe: AF_GLOBE,
    notes: 'Here is one test, start to finish, as a road across Africa.' },
  { id: 'af-travel', scene: 'af', beat: 1, dur: 14, title: 'Round by round', ...af, globe: AF_GLOBE,
    notes: 'Planning and setup happen at the same time. Then load, measure, explain. If ATLAS isn\'t sure yet, it plans a smarter round.' },
  { id: 'af-report', scene: 'af', beat: 2, dur: 14, title: 'The report', ...af, globe: AF_GLOBE,
    notes: 'At the end, a report: the breaking point, how sure ATLAS is, the bottleneck and what to try next.' },
  { id: 'af-kick', scene: 'af', beat: 3, dur: 8, title: 'Pavlos kicks us to Australia', ...af, globe: AF_GLOBE,
    notes: '"Good. Now make it do more!"' },

  // ---------- Australia · the treasure chest · 36s ----------
  { id: 'au-land', scene: 'au', beat: 0, dur: 8, title: 'Crash-landing in Australia', ...au,
    globe: at => ({ ...AU_GLOBE, ...at(300, 500, 600), opacity: 0.95 }),
    notes: 'We landed next to a chest of feature requests.' },
  { id: 'au-flows', scene: 'au', beat: 1, dur: 15, title: 'Whole journeys', ...au, globe: AU_DIM,
    notes: 'Test a whole journey, like log in, browse, add to cart, check out, with hundreds of virtual shoppers. Gemini can draft the steps from your API docs.' },
  { id: 'au-sources', scene: 'au', beat: 2, dur: 13, title: 'Test it from anywhere', ...au, globe: AU_DIM,
    notes: 'Bring a container image, upload one, point at a public GitHub repo, or test a website that\'s already running.' },

  // ---------- South America · the guard rails · 29s ----------
  { id: 'sa-rules', scene: 'sa', beat: 0, dur: 15, title: 'Agents think, the Harness acts', ...sa, globe: SA_SIDE,
    notes: 'The AI proposes; fixed rules decide. A plan that can\'t fit is rejected, and ATLAS asks you instead of guessing.' },
  { id: 'sa-safe', scene: 'sa', beat: 1, dur: 14, title: 'Safe by design', ...sa, globe: SA_SIDE,
    notes: 'Hard budgets, a stop button, automatic cleanup, secrets kept from the AI, and honest results.' },

  // ---------- Antarctica · ready for a crowd · 37s ----------
  { id: 'an-crowd', scene: 'an', beat: 0, dur: 10, title: 'Everyone at once?', ...an, globe: AN_SIDE,
    enter: queueAt(24, 3500, 1800),
    notes: 'What if the whole showcase tries ATLAS at once? The tests start to pile up.' },
  { id: 'an-up', scene: 'an', beat: 1, dur: 16, title: 'Scale up', ...an, globe: AN_SIDE,
    enter: queueAt(2, 7000, 2200),
    notes: 'Kubernetes runs more copies of ATLAS. Each step is handed to exactly one copy, so nothing runs twice.' },
  { id: 'an-down', scene: 'an', beat: 2, dur: 11, title: 'Scale down', ...an, globe: AN_SIDE,
    enter: queueAt(0, 1200),
    notes: 'When it\'s quiet again, back down to one copy, so it costs less.' },

  // ---------- Finale · 29s ----------
  { id: 'try', scene: 'finale', beat: 0, dur: 29, title: 'Your turn: try ATLAS',
    globe: at => ({ lon: 20, lat: 18, ...at(797, 150, 86), opacity: 0, dur: 1300, deco: true }),
    notes: 'Scan the code and try it. Happy to answer questions!' },
];
