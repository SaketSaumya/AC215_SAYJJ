(() => {
  const INK = Cast.INK;
  const stroke = `stroke="${INK}" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"`;
  const ICON = {
    rock: `<svg viewBox="0 0 120 120"><g filter="url(#rough)">
      <path d="M20 84 Q12 58 32 42 Q46 24 70 30 Q98 30 104 58 Q112 86 88 96 Q58 106 20 84 Z" fill="#C9CCD2" ${stroke}/>
      <path d="M48 46 Q56 52 54 62 M74 44 L80 56 L76 66 M40 78 Q52 76 58 84" fill="none" ${stroke} stroke-width="2"/>
      <circle cx="88" cy="74" r="2.5" fill="${INK}"/><circle cx="34" cy="64" r="2" fill="${INK}"/></g></svg>`,
    paper: `<svg viewBox="0 0 120 120"><g filter="url(#rough)">
      <path d="M28 14 L80 14 L96 30 L96 106 L28 106 Z" fill="#fff" ${stroke}/>
      <path d="M80 14 L80 30 L96 30" fill="none" ${stroke}/>
      <path d="M38 14 V106" stroke="rgba(229,96,96,.7)" stroke-width="2"/>
      <path d="M28 46 H96 M28 60 H96 M28 74 H96 M28 88 H96" stroke="rgba(91,140,214,.45)" stroke-width="2"/></g></svg>`,
    scissors: `<svg viewBox="0 0 120 120"><g filter="url(#rough)">
      <path d="M56 64 L104 18 L110 24 L62 70 Z" fill="#E6E8EC" ${stroke}/>
      <path d="M56 58 L112 44 L113 52 L60 68 Z" fill="#E6E8EC" ${stroke}/>
      <path d="M58 66 L38 90 M58 64 L30 66" ${stroke} stroke-width="9"/>
      <path d="M58 66 L38 90 M58 64 L30 66" stroke="#D2372C" stroke-width="4" stroke-linecap="round"/>
      <ellipse cx="30" cy="98" rx="15" ry="11" fill="none" stroke="${INK}" stroke-width="10"/>
      <ellipse cx="30" cy="98" rx="15" ry="11" fill="none" stroke="#D2372C" stroke-width="5"/>
      <ellipse cx="18" cy="66" rx="15" ry="11" fill="none" stroke="${INK}" stroke-width="10"/>
      <ellipse cx="18" cy="66" rx="15" ry="11" fill="none" stroke="#D2372C" stroke-width="5"/>
      <circle cx="58" cy="64" r="4" fill="#fff" ${stroke} stroke-width="2"/></g></svg>`,
  };
  const PICKS = ['rock', 'paper', 'scissors'];
  const BEATS = { rock: 'scissors', paper: 'rock', scissors: 'paper' };
  const KEYS = { 1: 'rock', 2: 'paper', 3: 'scissors', r: 'rock', p: 'paper', s: 'scissors' };
  const LAST = window.STEPS[window.STEPS.length - 1].id;

  const fig = (who, cls) => `<div class="rps-fig ${cls}">${Cast.figure(Cast[who](), 'Pavlos')}</div>`;
  const root = document.createElement('div');
  root.id = 'rps';
  root.setAttribute('role', 'dialog');
  root.setAttribute('aria-label', 'Rock, paper, scissors with Pavlos');
  root.dataset.state = 'idle';
  root.innerHTML = `
    <header class="chapter-head rps-head"><small>secret level</small><h2>Rock, paper, scissors</h2></header>
    <p class="rps-score">you <b data-score="you">0</b> · Pavlos <b data-score="pv">0</b></p>
    <div class="rps-card you"><div class="rps-face" data-face="you">?</div><span>you</span></div>
    <div class="rps-vs">vs</div>
    <div class="rps-card pv"><div class="rps-face" data-face="pv">?</div><span>Pavlos</span></div>
    <div class="rps-pv">
      ${fig('pavlos', 'f-calm')}${fig('pavlosAngry', 'f-angry')}${fig('pavlosJoy', 'f-joy')}
      <div class="flash"></div>
      <div class="kabrie">KA-BRIE!</div>
      <div class="wedges">
        <i style="--tx:-170px;--ty:-150px;--r:-200deg"></i><i style="--tx:150px;--ty:-170px;--r:240deg"></i>
        <i style="--tx:-210px;--ty:20px;--r:-140deg"></i><i style="--tx:130px;--ty:-40px;--r:180deg"></i>
        <i style="--tx:-130px;--ty:150px;--r:-260deg"></i><i style="--tx:110px;--ty:140px;--r:300deg"></i>
        <i style="--tx:-30px;--ty:-210px;--r:120deg"></i><i style="--tx:20px;--ty:190px;--r:-90deg"></i>
      </div>
      <svg class="specs" viewBox="0 0 54 16"><rect x="1.5" y="1.5" width="22" height="11" rx="4"/><rect x="30.5" y="1.5" width="22" height="11" rx="4"/><path d="M23.5 6 Q27 2.5 30.5 6"/></svg>
    </div>
    <div class="bubble rps-bubble"></div>
    <p class="rps-say">Pick one.</p>
    <div class="rps-picks">
      ${PICKS.map((p, i) => `<button class="rps-pick" data-pick="${p}">${ICON[p]}<span>${i + 1} · ${p}</span></button>`).join('')}
    </div>
    <p class="rps-hint">1 · 2 · 3 (or R · P · S) to throw · Esc to go back</p>`;
  document.getElementById('scene-finale').appendChild(root);

  const $ = (sel) => root.querySelector(sel);
  const say = $('.rps-say'), bubble = $('.rps-bubble');
  const score = { you: 0, pv: 0 };
  let open = false, busy = false, timers = [];
  const later = (ms, fn) => timers.push(setTimeout(fn, ms));

  function face(who, pick) { $(`[data-face="${who}"]`).innerHTML = pick ? ICON[pick] : '?'; }

  function reset() {
    timers.forEach(clearTimeout); timers = []; busy = false;
    root.dataset.state = 'idle'; root.classList.remove('busy');
    face('you'); face('pv'); say.textContent = 'Pick one.'; bubble.textContent = '';
  }

  function show() { open = true; reset(); document.body.classList.add('rps-on'); }
  function hide() { open = false; reset(); document.body.classList.remove('rps-on'); }

  function play(mine) {
    if (busy) return;
    reset();
    busy = true; root.classList.add('busy');
    const his = PICKS[Math.floor(Math.random() * 3)];
    root.dataset.state = 'shake';
    ['rock…', 'paper…', 'scissors…', 'shoot!'].forEach((w, i) => later(i * 420, () => { say.textContent = w; }));
    later(1300, () => {
      face('you', mine); face('pv', his);
      if (mine === his) {
        root.dataset.state = 'tie'; say.textContent = `Both ${mine}. Tie!`; bubble.textContent = 'Again!';
      } else if (BEATS[mine] === his) {
        root.dataset.state = 'boom'; score.you++; say.textContent = `${cap(mine)} beats ${his}. You win!`;
      } else {
        root.dataset.state = 'joy'; score.pv++; say.textContent = `${cap(his)} beats ${mine}. Pavlos wins!`;
        bubble.textContent = 'Thanks Cheejus';
      }
      $('[data-score="you"]').textContent = score.you; $('[data-score="pv"]').textContent = score.pv;
    });
    later(2600, () => { busy = false; root.classList.remove('busy'); });
  }
  const cap = (w) => w[0].toUpperCase() + w.slice(1);

  root.addEventListener('click', (e) => { const b = e.target.closest('.rps-pick'); if (b) play(b.dataset.pick); });

  addEventListener('keydown', (e) => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const k = e.key.toLowerCase();
    if (!open) {
      if (k === 'r' && window.Deck?.step?.id === LAST) { e.stopPropagation(); e.preventDefault(); show(); }
      return;
    }
    if (k === 'f') return;
    e.stopPropagation(); e.preventDefault();
    if (k === 'escape') hide();
    else if (KEYS[k]) play(KEYS[k]);
  }, true);
  addEventListener('wheel', (e) => { if (open) e.stopPropagation(); }, { capture: true, passive: true });
})();
