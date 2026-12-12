# ATLAS · Harvard showcase story (MS5)

A six-minute, self-playing story about ATLAS for the showcase booth. It loops forever and shows a QR code for the ATLAS website on every page, in the same corner.

## Run it

```bash
python3 docs/ms5/showcase/serve.py
```

Open http://localhost:4816 in Chrome, press **F** for full screen, and leave it running.

| Key | Does |
|---|---|
| Space | pause / resume |
| → ↓ PageDown, or a clicker | next page (keeps playing) |
| ← ↑ PageUp | previous page |
| Home | restart from the top |
| N | a one-line note for the page (for whoever is at the booth) |
| F | full screen |

Scrolling is ignored on purpose, so a visitor brushing the trackpad can't skip ahead. `?paused` in the URL starts it paused, and `#<step id>` jumps to a page.

## The story (6:00)

| Chapter | Time | What it shows |
|---|---|---|
| Opening | 0:21 | Hi Harvard!, the logo, the globe |
| 1 · Asia: the problem | 0:51 | Sangat's ChaiCart crashes on launch day; testing first is slow, expert work |
| 2 · N. America: the idea | 1:03 | Ask in plain English, get the breaking point and why; three kinds of question; Pavlos vs localhost |
| 3 · Europe: how it's built | 0:45 | website, Coordinator, AI agents, Harness, memory; the four agents and who built them |
| 4 · Africa: one test, start to finish | 0:49 | the eight steps of a test as a road; the report; Pavlos kicks the team on |
| 5 · Australia: the treasure chest | 0:36 | whole-journey testing; test it from anywhere |
| 6 · S. America: the guard rails | 0:29 | agents think, the Harness acts; safe by design |
| 7 · Antarctica: ready for a crowd | 0:37 | scaling ATLAS up and down on Kubernetes |
| Finale | 0:29 | Your turn: scan the code |

Each page's duration (`dur`, seconds) and note are in `site/js/scenes.js`.

## The QR code

`site/assets/qr-atlas.svg` points to the public site. If the URL changes, regenerate it (no packages needed):

```bash
python3 docs/ms5/showcase/make_qr.py https://new-url.example
```

## Files

`site/index.html` (scenes), `site/css/deck.css` (the MS4 notebook theme) + `site/css/showcase.css` (this story's layout and the booth chrome), `site/js/deck.js` (timer, loop, keys), `site/js/scenes.js` (steps), and `cast.js`, `mascot.js`, `globe.js`, `world.js` carried over from the MS4 deck. Fonts load from Google Fonts, so the booth laptop needs internet (which visitors' phones need anyway to reach ATLAS).
