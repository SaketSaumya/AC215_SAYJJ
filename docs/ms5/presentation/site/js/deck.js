// The step engine. The presenter moves one step at a time (wheel, arrows, space, PageUp/PageDown from a clicker,
// swipe); each step names a scene, a beat inside it and a globe camera. Inside a scene, elements declare when they
// change: data-in="n" (shown from beat n), data-out="n" (hidden from beat n), data-cls="n:class n:class" and
// data-mood-map="n:mood ...". Going back sets the earlier beat, so every change reverses.
window.Deck = (() => {
  const STEPS = window.STEPS;
  const canvas = document.getElementById('canvas');
  const scenes = [...document.querySelectorAll('.scene')];
  let cur = -1, lock = 0, enterTimer = 0;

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

  function apply(i, { instant = false } = {}) {
    i = Math.max(0, Math.min(STEPS.length - 1, i));
    const prev = cur, dir = i >= prev ? 1 : -1, step = STEPS[i];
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
          // skip if the presenter has already moved on (clearTimeout can't cancel queued frames)
          requestAnimationFrame(() => requestAnimationFrame(() => { if (cur === i) setBeat(sc, step.beat); }));
        }, Math.max(0, travel - 650));
      } else setBeat(sc, step.beat);
    }
    step.enter?.({ dir, instant });
    document.body.dataset.step = step.id;
    document.body.dataset.chapter = step.chapter || '';
    progress();
    notes();
    if (location.hash !== `#${step.id}`) history.replaceState(null, '', `#${step.id}`);
  }

  const next = () => cur < STEPS.length - 1 && apply(cur + 1);
  const prev = () => cur > 0 && apply(cur - 1);
  const goto = (id) => { const i = STEPS.findIndex(s => s.id === id); if (i >= 0) apply(i); };

  // ---------- input ----------
  const KEYS_NEXT = ['ArrowDown', 'ArrowRight', 'PageDown', ' ', 'Enter'];
  const KEYS_PREV = ['ArrowUp', 'ArrowLeft', 'PageUp', 'Backspace'];
  function onKey(e) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (KEYS_NEXT.includes(e.key)) { e.preventDefault(); next(); }
    else if (KEYS_PREV.includes(e.key)) { e.preventDefault(); prev(); }
    else if (e.key === 'Home') apply(0);
    else if (e.key === 'End') apply(STEPS.length - 1);
    else if (e.key === 'n' || e.key === 'N') document.body.classList.toggle('show-notes');
    else if (e.key === 'p' || e.key === 'P') openPresenter();
    else if (e.key === 'f' || e.key === 'F') document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
  }
  addEventListener('keydown', onKey);

  // one wheel gesture = one step; trackpad momentum is swallowed until it settles
  let acc = 0, quietTimer = 0;
  addEventListener('wheel', (e) => {
    e.preventDefault();
    clearTimeout(quietTimer);
    quietTimer = setTimeout(() => { acc = 0; lock = 0; }, 180);
    if (lock) return;
    acc += e.deltaY;
    if (Math.abs(acc) > 45) {
      acc > 0 ? next() : prev();
      acc = 0;
      lock = 1;
    }
  }, { passive: false });

  let touchY = null;
  addEventListener('touchstart', e => { touchY = e.touches[0].clientY; }, { passive: true });
  addEventListener('touchend', e => {
    if (touchY === null) return;
    const dy = touchY - e.changedTouches[0].clientY;
    if (Math.abs(dy) > 40) dy > 0 ? next() : prev();
    touchY = null;
  });

  // ---------- chapter progress (top) ----------
  const nav = document.getElementById('progress');
  const CHAPTERS = [];
  STEPS.forEach((s, i) => { if (s.chapter && !CHAPTERS.find(c => c.key === s.chapter)) CHAPTERS.push({ key: s.chapter, name: s.chapterName, first: i }); });
  nav.innerHTML = CHAPTERS.map(c => `<button data-key="${c.key}"><i></i><span>${c.name}</span></button>`).join('');
  nav.addEventListener('click', e => { const b = e.target.closest('button'); if (b) apply(CHAPTERS.find(c => c.key === b.dataset.key).first); });
  function progress() {
    const step = STEPS[cur];
    nav.classList.toggle('visible', !!step.nav);
    const ci = CHAPTERS.findIndex(c => c.key === step.chapter);
    [...nav.children].forEach((b, k) => { b.classList.toggle('done', ci > k); b.classList.toggle('now', ci === k); });
    document.getElementById('counter').textContent = `${cur + 1} / ${STEPS.length}`;
  }

  // ---------- speaker notes: N toggles them on the page, P opens them in their own window ----------
  const notesEl = document.getElementById('notes');
  let presenter = null, t0 = 0;
  const escapeHtml = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function sourceLinks(step) {
    if (!step.sources?.length) return '';
    return '<div class="note-sources"><b>Sources</b><ul>' + step.sources.map(source => {
      const href = new URL(source.url, location.href).href;
      return `<li><a href="${escapeHtml(href)}" target="_blank" rel="noopener">${escapeHtml(source.label)}</a></li>`;
    }).join('') + '</ul></div>';
  }
  const clockText = seconds => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
  const pacing = step => step.durationSeconds ? `Target ${clockText(step.startSeconds)}–${clockText(step.endSeconds)} · ${step.durationSeconds}s on this slide` : '';
  function notes() {
    const s = STEPS[cur], n = STEPS[cur + 1];
    notesEl.innerHTML = `<b>${cur + 1}. ${s.title}</b><p>${s.notes || ''}</p><small>${pacing(s)}</small><br>${n ? `<small>Next: ${n.title}</small>` : ''}${sourceLinks(s)}`;
    if (presenter && !presenter.closed) {
      const d = presenter.document;
      d.getElementById('now').textContent = `${cur + 1} / ${STEPS.length} · ${s.title}`;
      d.getElementById('say').textContent = s.notes || '';
      d.getElementById('pace').textContent = pacing(s);
      d.getElementById('sources').innerHTML = sourceLinks(s);
      d.getElementById('next').textContent = n ? `Next: ${n.title}` : 'Last step';
    }
  }
  function openPresenter() {
    presenter = open('', 'atlas-presenter', 'width=720,height=520');
    if (!presenter) return;
    const d = presenter.document;
    d.open();
    d.write(`<!DOCTYPE html><title>ATLAS · speaker notes</title>
      <style>body{font:20px/1.45 Nunito,system-ui,sans-serif;background:#FBF9F1;color:#23262D;margin:0;padding:24px 28px}
      #now{font:700 18px system-ui;color:#5E6370;padding-right:130px} #pace{font:700 17px system-ui;color:#2B63C9;margin-top:10px} #say{font-size:26px;margin:14px 0 18px} #next{color:#5E6370}
      .note-sources{font:16px/1.4 system-ui}.note-sources a{color:#2B63C9}.note-sources li{margin:6px 0} #clock{position:fixed;top:18px;right:24px;font:700 28px ui-monospace,monospace} button{font:16px system-ui;padding:8px 16px;margin-right:8px}</style>
      <div id="clock">0:00</div><div id="now"></div><div id="pace"></div><div id="say"></div><div id="next"></div><div id="sources"></div>
      <p><button id="b-prev">◀ back</button><button id="b-next">next ▶</button></p>`);
    d.close();
    d.getElementById('b-next').onclick = () => next();
    d.getElementById('b-prev').onclick = () => prev();
    d.addEventListener('keydown', onKey);
    t0 = Date.now();
    const tick = () => {
      if (!presenter || presenter.closed) return;
      const sec = Math.floor((Date.now() - t0) / 1000);
      const clock = d.getElementById('clock');
      clock.textContent = clockText(sec) + (window.TALK_LIMIT_SECONDS ? ' / 5:30' : '');
      clock.style.color = window.TALK_LIMIT_SECONDS && sec >= window.TALK_LIMIT_SECONDS ? '#D2372C' : window.TALK_TARGET_SECONDS && sec >= window.TALK_TARGET_SECONDS ? '#B86E00' : '#23262D';
      setTimeout(tick, 1000);
    };
    tick();
    notes();
  }

  // ---------- start ----------
  const startId = decodeURIComponent(location.hash.slice(1));
  const start = Math.max(0, STEPS.findIndex(s => s.id === startId));
  apply(start, { instant: start > 0 || window.TALK_MODE === 'short' });

  return { next, prev, goto, at, scale, get step() { return STEPS[cur]; } };
})();
