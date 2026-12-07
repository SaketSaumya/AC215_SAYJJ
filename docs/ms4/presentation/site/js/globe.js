// A pen-drawn orthographic globe on the full window. The deck moves a camera: centre (lon, lat), zoom, an offset of
// the centre on screen (ox, oy as fractions of the window), the highlighted continent and which pins are showing.
// Zooming "into a continent" is just a big zoom with the continent's point at the centre.
window.Globe = (() => {
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.getElementById('globe');
  const DEG = Math.PI / 180;
  const cam = { lon: 20, lat: 18, zoom: 1, ox: 0, oy: 0 };
  let W = innerWidth, H = innerHeight;
  let spin = false, tween = null, last = performance.now();

  const el = (tag, attrs = {}, parent) => {
    const n = document.createElementNS(NS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  };

  // ---------- scene graph ----------
  const root = el('g', { class: 'g-root' }, svg);
  const shadow = el('circle', { class: 'g-shadow' }, root);
  const ocean = el('circle', { class: 'g-ocean' }, root);
  const grat = el('path', { class: 'g-grat' }, root);
  const lands = el('g', { class: 'g-lands' }, root);
  const faceG = el('g', { class: 'g-face', 'clip-path': 'url(#g-face-clip)' }, root);
  const limb = el('circle', { class: 'g-limb' }, root);
  const decoG = el('g', { class: 'g-deco' }, root);
  const pinG = el('g', { class: 'g-pins' }, root);

  // densify each ring so edges follow the sphere and horizon crossings are smooth
  const densify = (ring) => {
    const out = [];
    for (let i = 0; i < ring.length; i++) {
      const a = ring[i], b = ring[(i + 1) % ring.length];
      const steps = Math.max(1, Math.ceil(Math.max(Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1])) / 2.5));
      for (let s = 0; s < steps; s++) out.push([a[0] + (b[0] - a[0]) * s / steps, a[1] + (b[1] - a[1]) * s / steps]);
    }
    return out;
  };
  const shapes = WORLD.map((w, i) => ({
    key: w.key, pts: densify(w.ring), seed: i * 97,
    sketch: el('path', { class: 'g-land-sketch' }, lands),
    path: el('path', { class: `g-land k-${w.key}`, 'data-name': w.name }, lands),
  }));

  // a picture painted onto one land shape, clipped to its outline
  const faceLand = shapes.find(s => s.path.dataset.name === 'Africa').path;
  faceLand.id = 'g-face-land';
  el('use', { href: '#g-face-land' }, el('clipPath', { id: 'g-face-clip' }, el('defs', {}, svg)));
  let faceSvg = null;
  function setFace(markup, viewBox) {
    faceG.innerHTML = markup;
    faceSvg = faceG.querySelector('svg');
    faceSvg.setAttribute('viewBox', viewBox);
    faceSvg.setAttribute('preserveAspectRatio', 'xMidYMid slice');
    render();
  }
  function placeFace() {
    if (!faceSvg) return;
    const b = faceLand.getBBox();
    const size = Math.max(b.width, b.height) * 0.92;
    faceSvg.setAttribute('x', (b.x + b.width / 2 - size / 2).toFixed(1));
    faceSvg.setAttribute('y', (b.y + b.height * 0.42 - size / 2).toFixed(1));
    faceSvg.setAttribute('width', size.toFixed(1));
    faceSvg.setAttribute('height', size.toFixed(1));
  }

  // little doodles on the surface, after the logo: servers, containers, clouds
  const DECO = [
    ['server', -100, 42], ['cloud', -40, 20], ['cube', 10, 50], ['server', 20, 5], ['cloud', 60, 48], ['cube', 78, 25],
    ['server', 105, 35], ['cloud', 135, 5], ['cube', 140, -28], ['server', -60, -12], ['cube', -120, 15], ['cloud', 30, -25],
  ];
  const DECO_SVG = {
    server: '<rect x="-11" y="-14" width="22" height="28" rx="2" class="d-box"/><path d="M-11 -5 H11 M-11 4 H11" class="d-line"/><circle cx="6" cy="-9.5" r="1.6" class="d-led"/><circle cx="6" cy="-0.5" r="1.6" class="d-led"/><circle cx="6" cy="8.5" r="1.6" class="d-led"/>',
    cube: '<path d="M0 -11 L10 -5 L10 7 L0 12 L-10 7 L-10 -5 Z" class="d-box"/><path d="M-10 -5 L0 1 L10 -5 M0 1 V12" class="d-line"/>',
    cloud: '<path d="M-16 6 Q-20 -4 -9 -5 Q-7 -14 3 -11 Q12 -15 14 -5 Q22 -3 17 6 Z" class="d-box"/>',
  };
  const decos = DECO.map(([kind, lon, lat]) => {
    const g = el('g', { class: 'g-doodle' }, decoG);
    g.innerHTML = DECO_SVG[kind];
    return { g, lon, lat };
  });

  // pins: registered by the deck, shown per step
  const pins = new Map();
  function addPin(id, lon, lat, label, side = 'right') {
    const g = el('g', { class: 'g-pin', 'data-id': id }, pinG);
    const tx = side === 'right' ? 22 : -22, anchor = side === 'right' ? 'start' : 'end';
    g.innerHTML = `<g class="pin-drop">
        <ellipse cx="0" cy="2" rx="9" ry="3.5" class="pin-shadow"/>
        <path d="M0 0 C-4 -12 -15 -20 -15 -31 A15 15 0 1 1 15 -31 C15 -20 4 -12 0 0 Z" class="pin-body"/>
        <circle cx="0" cy="-31" r="5.5" class="pin-hole"/>
        <text x="${tx}" y="-26" text-anchor="${anchor}" class="pin-label">${label}</text>
      </g>`;
    pins.set(id, { g, lon, lat });
  }

  // ---------- projection ----------
  function project(lon, lat) {
    const l = (lon - cam.lon) * DEG, p = lat * DEG, p0 = cam.lat * DEG;
    const cp = Math.cos(p);
    return {
      x: cp * Math.sin(l),
      y: -(Math.cos(p0) * Math.sin(p) - Math.sin(p0) * cp * Math.cos(l)),
      z: Math.sin(p0) * Math.sin(p) + Math.cos(p0) * cp * Math.cos(l),
    };
  }
  const geom = () => {
    const R = Math.min(W, H) * 0.34 * cam.zoom;
    return { R, cx: W / 2 + cam.ox * W, cy: H / 2 + cam.oy * H };
  };
  const wob = (i, seed) => Math.sin(i * 12.9898 + seed * 78.233) * 0.9;

  // ring -> SVG path, clipping the far side at the horizon and following the limb between exit and re-entry
  function ringPath(pts, seed, R, cx, cy) {
    const P = pts.map(([lo, la]) => project(lo, la));
    const n = P.length;
    let start = P.findIndex(p => p.z > 0);
    if (start < 0) return '';
    const sx = (p, i) => (cx + p.x * R + wob(i, seed)).toFixed(1);
    const sy = (p, i) => (cy + p.y * R + wob(i + 7, seed)).toFixed(1);
    const cross = (a, b) => {
      const t = a.z / (a.z - b.z);
      const x = a.x + (b.x - a.x) * t, y = a.y + (b.y - a.y) * t, m = Math.hypot(x, y) || 1;
      return { x: x / m, y: y / m };
    };
    let d = `M${sx(P[start], start)} ${sy(P[start], start)}`;
    let exit = null;
    for (let k = 1; k <= n; k++) {
      const i = (start + k) % n, prev = P[(start + k - 1) % n], cur = P[i];
      if (cur.z > 0) {
        if (exit) {
          const entry = cross(prev, cur);
          let da = Math.atan2(entry.y, entry.x) - Math.atan2(exit.y, exit.x);
          while (da > Math.PI) da -= 2 * Math.PI;
          while (da < -Math.PI) da += 2 * Math.PI;
          d += ` A${R.toFixed(1)} ${R.toFixed(1)} 0 0 ${da > 0 ? 1 : 0} ${(cx + entry.x * R).toFixed(1)} ${(cy + entry.y * R).toFixed(1)}`;
          exit = null;
        }
        d += ` L${sx(cur, i)} ${sy(cur, i)}`;
      } else if (!exit && prev.z > 0) {
        exit = cross(prev, cur);
        d += ` L${(cx + exit.x * R).toFixed(1)} ${(cy + exit.y * R).toFixed(1)}`;
      }
    }
    return d + ' Z';
  }

  function graticule(R, cx, cy) {
    let d = '';
    const line = (ptsFn) => {
      let pen = false;
      for (const [lo, la] of ptsFn()) {
        const p = project(lo, la);
        if (p.z > 0.02) { d += `${pen ? 'L' : 'M'}${(cx + p.x * R).toFixed(1)} ${(cy + p.y * R).toFixed(1)}`; pen = true; }
        else pen = false;
      }
    };
    for (let lo = -180; lo < 180; lo += 30) line(function* () { for (let la = -80; la <= 80; la += 4) yield [lo, la]; });
    for (const la of [-60, -30, 0, 30, 60]) line(function* () { for (let lo = -180; lo <= 180; lo += 4) yield [lo, la]; });
    return d;
  }

  function render() {
    const { R, cx, cy } = geom();
    for (const c of [ocean, limb]) { c.setAttribute('cx', cx); c.setAttribute('cy', cy); c.setAttribute('r', R); }
    shadow.setAttribute('cx', cx + 7); shadow.setAttribute('cy', cy + 7); shadow.setAttribute('r', R);
    grat.setAttribute('d', graticule(R, cx, cy));
    for (const s of shapes) {
      const d = ringPath(s.pts, s.seed, R, cx, cy);
      s.path.setAttribute('d', d);
      s.sketch.setAttribute('d', d);
      s.sketch.setAttribute('transform', 'translate(2.2 1.6)');
    }
    placeFace();
    const place = (item, minZ) => {
      const p = project(item.lon, item.lat);
      const on = p.z > minZ;
      item.g.style.visibility = on ? 'visible' : 'hidden';
      if (on) item.g.setAttribute('transform', `translate(${(cx + p.x * R).toFixed(1)} ${(cy + p.y * R).toFixed(1)}) scale(${(0.55 + 0.45 * p.z).toFixed(2)})`);
    };
    for (const dd of decos) place(dd, 0.15);
    for (const pin of pins.values()) {
      const p = project(pin.lon, pin.lat);
      const on = p.z > 0.05;
      pin.g.style.visibility = on ? 'visible' : 'hidden';
      if (on) pin.g.setAttribute('transform', `translate(${(cx + p.x * R).toFixed(1)} ${(cy + p.y * R).toFixed(1)})`);
    }
  }

  // ---------- camera moves ----------
  const ease = t => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
  const lonDelta = (a, b) => ((b - a + 540) % 360) - 180;
  const angDist = (a, b) => {
    const p1 = a.lat * DEG, p2 = b.lat * DEG, dl = lonDelta(a.lon, b.lon) * DEG;
    return Math.acos(Math.min(1, Math.sin(p1) * Math.sin(p2) + Math.cos(p1) * Math.cos(p2) * Math.cos(dl))) / DEG;
  };

  function phase(to, dur) {
    return { to, dur };
  }
  function plan(to, dur) {
    const t = { lon: cam.lon, lat: cam.lat, zoom: cam.zoom, ox: cam.ox, oy: cam.oy, ...to };
    if (dur) return [phase(t, dur)];
    const far = angDist(cam, t);
    if (cam.zoom > 1.3 && far > 12) {
      // zoom out of this continent, turn the globe, zoom into the next
      return [
        phase({ lon: cam.lon, lat: cam.lat, zoom: 1, ox: 0, oy: 0 }, 900),
        phase({ lon: t.lon, lat: t.lat, zoom: 1, ox: 0, oy: 0 }, 650 + far * 6),
        phase(t, 1100),
      ];
    }
    return [phase(t, Math.max(900, Math.min(1800, 700 + far * 6 + Math.abs(t.zoom - cam.zoom) * 220)))];
  }

  function go(target, { instant = false } = {}) {
    spin = !!target.spin;
    svg.style.opacity = target.opacity ?? 1;
    svg.classList.toggle('show-deco', !!target.deco);
    svg.classList.toggle('show-face', !!target.face);
    for (const s of shapes) s.path.classList.toggle('hl', s.key === target.highlight);
    for (const [id, pin] of pins) pin.g.classList.toggle('show', (target.pins || []).includes(id));
    const to = {};
    for (const k of ['lon', 'lat', 'zoom', 'ox', 'oy']) if (target[k] !== undefined) to[k] = target[k];
    if (instant) {
      Object.assign(cam, to);
      tween = null;
      render();
      return 0;
    }
    const phases = plan(to, target.dur);
    tween = { phases, i: 0, t0: performance.now(), from: { ...cam } };
    kick();
    return phases.reduce((t, p) => t + p.dur, 0);
  }

  let raf = 0;
  function kick() { if (!raf) { last = performance.now(); raf = requestAnimationFrame(frame); } }
  function frame(now) {
    raf = 0;
    const dt = Math.min(64, now - last); last = now;
    let moving = false;
    if (tween) {
      const ph = tween.phases[tween.i];
      const k = Math.min(1, (now - tween.t0) / ph.dur), e = ease(k), f = tween.from;
      cam.lon = f.lon + lonDelta(f.lon, ph.to.lon) * e;
      cam.lat = f.lat + (ph.to.lat - f.lat) * e;
      cam.zoom = f.zoom * Math.pow(ph.to.zoom / f.zoom, e);
      cam.ox = f.ox + (ph.to.ox - f.ox) * e;
      cam.oy = f.oy + (ph.to.oy - f.oy) * e;
      if (k >= 1) {
        tween.i++;
        if (tween.i >= tween.phases.length) tween = null;
        else { tween.t0 = now; tween.from = { ...cam }; }
      }
      moving = true;
    } else if (spin) {
      cam.lon = ((cam.lon + dt * 0.006 + 180) % 360) - 180;
      moving = true;
    }
    render();
    if (moving) raf = requestAnimationFrame(frame);
  }

  addEventListener('resize', () => { W = innerWidth; H = innerHeight; render(); });
  render();

  // where a lon/lat currently sits on screen (for placing scene elements next to a pin)
  function screenOf(lon, lat) {
    const { R, cx, cy } = geom(); const p = project(lon, lat);
    return { x: cx + p.x * R, y: cy + p.y * R, visible: p.z > 0 };
  }

  return { go, addPin, screenOf, setFace, cam };
})();
