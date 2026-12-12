// The step engine, in booth mode: every step has a duration (seconds) and the story plays by itself, then loops.
// Space pauses and resumes; the arrow keys, PageUp/PageDown (a clicker) and swipes skip a step and keep playing.
// Inside a scene, elements declare when they change: data-in="n" (shown from beat n), data-out="n" (hidden from
// beat n), data-cls="n:class n:class" and data-mood-map="n:mood ...". Going back sets the earlier beat.
window.Deck = (() => {
  const STEPS = window.STEPS;
  const canvas = document.getElementById('canvas');
  const scenes = [...document.querySelectorAll('.scene')];
  let cur = -1, enterTimer = 0;

  // ---------- fit the 1600x900 design canvas into the window ----------
  const scale = () => Math.min(innerWidth / 1600, innerHeight / 900);
  function fit() { canvas.style.setProperty('--s', scale()); }
  addEventListener('resize', fit);
  fit();

  // a point and radius on the design canvas -> globe camera offset and zoom
  function at(x, y, r) {
    const s = scale(), W = innerWidth, H = innerHeight;
    const o = { ox: (x - 800) * s / W, oy: (y - 450) * s / H };
    if (r) o.zoom = r * s / (Math.min(W, H) * 0.34);
    return o;
  }

  // ---------- beats ----------
  function setBeat(scene, b, instant) {
    if (instant) scene.classList.add('instant');
    scene.dataset.beat = b;
    scene.querySelectorAll('[data-in]').forEach(e => e.classList.toggle('in', b >= +e.dataset.in));
    scene.querySelectorAll('[data-out]').forEach(e => e.classList.toggle('out', b >= +e.dataset.out));
    scene.querySelectorAll('[data-cls]').forEach(e => {
      for (const pair of e.dataset.cls.split(/\s+/)) {
        const [n, c] = pair.split(':');
        e.classList.toggle(c, b >= +n);
      }
    });
    scene.querySelectorAll('[data-mood-map]').forEach(e => {
      let mood = '';
      for (const pair of e.dataset.moodMap.split(/\s+/)) {
        const [n, m] = pair.split(':');
        if (b >= +n) mood = m;
      }
      e.dataset.mood = mood;
      for (const m of e.querySelectorAll(':scope > .mood')) m.classList.toggle('on', m.classList.contains(`mood-${mood}`));
    });
    if (instant) { void scene.offsetWidth; scene.classList.remove('instant'); }
  }

  function apply(i, { instant = false, forward = null } = {}) {
    i = Math.max(0, Math.min(STEPS.length - 1, i));
    const prev = cur, step = STEPS[i];
    const dir = forward === null ? (i >= prev ? 1 : -1) : (forward ? 1 : -1);
    const prevScene = prev >= 0 ? STEPS[prev].scene : null;
    cur = i;
    clearTimeout(enterTimer);
    const g = typeof step.globe === 'function' ? step.globe(at) : step.globe;
    const travel = Globe.go(g, { instant });
    for (const sc of scenes) {
      const active = sc.id === `scene-${step.scene}`;
      if (!active) { sc.classList.remove('active'); continue; }
      if (instant) { sc.classList.add('active'); setBeat(sc, step.beat, true); }
      else if (prevScene !== step.scene || !sc.classList.contains('active')) {
        // entering a scene: set the state just before this beat, wait for the globe to (nearly) arrive, then animate in
        setBeat(sc, dir > 0 ? step.beat - 1 : step.beat, true);
        enterTimer = setTimeout(() => {
          sc.classList.add('active');
          requestAnimationFrame(() => requestAnimationFrame(() => { if (cur === i) setBeat(sc, step.beat); }));
        }, Math.max(0, travel - 650));
      } else setBeat(sc, step.beat);
    }
    step.enter?.({ dir, instant });
    document.body.dataset.step = step.id;
    document.body.dataset.chapter = step.chapter || '';
    progress();
    notes();
    schedule();
    if (location.hash !== `#${step.id}`) history.replaceState(null, '', `#${step.id}`);
  }

  // ---------- the timer ----------
  const bar = document.querySelector('#timer i');
  const TOTAL = STEPS.reduce((t, s) => t + s.dur, 0);
  let playing = true, tick = 0, left = 0, startedAt = 0;

  function schedule(ms = STEPS[cur].dur * 1000) {
    clearTimeout(tick);
    left = ms;
    const full = STEPS[cur].dur * 1000;
    bar.style.transition = 'none';
    bar.style.width = `${(1 - ms / full) * 100}%`;
    if (!playing) return;
    void bar.offsetWidth;
    bar.style.transition = `width ${ms}ms linear`;
    bar.style.width = '100%';
    startedAt = performance.now();
    tick = setTimeout(advance, ms);
  }
  function advance() { cur < STEPS.length - 1 ? apply(cur + 1) : restart(); }

  // the loop: fade to paper, clear every scene, start again from the top as if for the first time
  const curtain = document.getElementById('curtain');
  function restart() {
    clearTimeout(tick);
    curtain.classList.add('down');
    setTimeout(() => {
      scenes.forEach(sc => { sc.classList.remove('active'); setBeat(sc, -1, true); });
      cur = -1;
      apply(0, { forward: true });
      setTimeout(() => curtain.classList.remove('down'), 200);
    }, 900);
  }

  function setPlaying(on) {
    if (on === playing) return;
    playing = on;
    document.body.classList.toggle('is-paused', !playing);
    if (playing) schedule(left);
    else {
      clearTimeout(tick);
      left = Math.max(400, left - (performance.now() - startedAt));
      const done = 1 - left / (STEPS[cur].dur * 1000);
      bar.style.transition = 'none';
      bar.style.width = `${done * 100}%`;
    }
  }

  const next = () => (cur < STEPS.length - 1 ? apply(cur + 1) : restart());
  const prev = () => cur > 0 && apply(cur - 1);
  const goto = (id) => { const i = STEPS.findIndex(s => s.id === id); if (i >= 0) apply(i); };

  // ---------- input ----------
  const KEYS_NEXT = ['ArrowDown', 'ArrowRight', 'PageDown', 'Enter'];
  const KEYS_PREV = ['ArrowUp', 'ArrowLeft', 'PageUp', 'Backspace'];
  function onKey(e) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === ' ' || e.key === 'k' || e.key === 'K') { e.preventDefault(); setPlaying(!playing); }
    else if (KEYS_NEXT.includes(e.key)) { e.preventDefault(); next(); }
    else if (KEYS_PREV.includes(e.key)) { e.preventDefault(); prev(); }
    else if (e.key === 'Home') restart();
    else if (e.key === 'n' || e.key === 'N') document.body.classList.toggle('show-notes');
    else if (e.key === 'f' || e.key === 'F') document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
  }
  addEventListener('keydown', onKey);
  // the page scrolls nothing: swallow wheel and trackpad gestures so a passer-by can't skip ahead by accident
  addEventListener('wheel', e => e.preventDefault(), { passive: false });

  let touchY = null;
  addEventListener('touchstart', e => { touchY = e.touches[0].clientY; }, { passive: true });
  addEventListener('touchend', e => {
    if (touchY === null) return;
    const dy = touchY - e.changedTouches[0].clientY;
    if (Math.abs(dy) > 40) dy > 0 ? next() : prev();
    touchY = null;
  });

  // hide the pointer when it rests
  let idle = 0;
  addEventListener('mousemove', () => {
    document.body.classList.remove('idle');
    clearTimeout(idle);
    idle = setTimeout(() => document.body.classList.add('idle'), 2000);
  });

  // ---------- chapter progress (bottom) and the clock ----------
  const nav = document.getElementById('progress');
  const CHAPTERS = [];
  STEPS.forEach((s, i) => { if (s.chapter && !CHAPTERS.find(c => c.key === s.chapter)) CHAPTERS.push({ key: s.chapter, name: s.chapterName, first: i }); });
  nav.innerHTML = CHAPTERS.map(c => `<button data-key="${c.key}"><i></i><span>${c.name}</span></button>`).join('');
  nav.addEventListener('click', e => { const b = e.target.closest('button'); if (b) apply(CHAPTERS.find(c => c.key === b.dataset.key).first); });
  const clock = s => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;
  function progress() {
    const step = STEPS[cur];
    nav.classList.toggle('visible', !!step.chapter);
    const ci = CHAPTERS.findIndex(c => c.key === step.chapter);
    [...nav.children].forEach((b, k) => { b.classList.toggle('done', ci > k); b.classList.toggle('now', ci === k); });
    const at = STEPS.slice(0, cur).reduce((t, s) => t + s.dur, 0);
    document.getElementById('counter').textContent = `${cur + 1}/${STEPS.length} · ${clock(at)} of ${clock(TOTAL)}`;
  }

  // ---------- speaker notes (N): a line for whoever is standing at the booth ----------
  const notesEl = document.getElementById('notes');
  function notes() {
    const s = STEPS[cur], n = STEPS[cur + 1];
    notesEl.innerHTML = `<b>${cur + 1}. ${s.title}</b> <small>(${s.dur}s)</small><p>${s.notes || ''}</p>${n ? `<small>Next: ${n.title}</small>` : '<small>Next: back to the start</small>'}`;
  }

  // ---------- start ----------
  const startId = decodeURIComponent(location.hash.slice(1));
  const start = Math.max(0, STEPS.findIndex(s => s.id === startId));
  apply(start, { instant: start > 0 });
  if (new URLSearchParams(location.search).has('paused')) setPlaying(false);

  return { next, prev, goto, restart, at, scale, pause: () => setPlaying(false), play: () => setPlaying(true), TOTAL, get step() { return STEPS[cur]; } };
})();
