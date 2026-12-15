# Milestone 5 presentation

A scroll-driven story deck in the ATLAS notebook style: seven continents, one chapter each, 36 steps. Adapted from the [milestone 4 deck](../../ms4/presentation/) for milestone 5.

## Run it

```bash
python3 docs/ms5/presentation/serve.py
```

Then open http://localhost:4818. The deck has to be served; opening `index.html` directly blocks its scripts. Fonts load from Google Fonts, so present while online.

## Controls

| Key | Action |
|---|---|
| Scroll, arrow keys, Space, Page Up/Down | Next or previous step |
| Home / End | First or last step |
| N | Speaker notes |
| P | Presenter window with notes and a timer |
| F | Fullscreen |

The URL hash records the current step, so a refresh stays on the same slide.

## Files

- `site/index.html`: the scenes
- `site/css/deck.css`: theme and animations
- `site/js/scenes.js`: the steps, globe camera and speaker notes
- `site/js/deck.js`: the step engine and controls
- `site/js/globe.js`, `site/js/world.js`: the hand-drawn globe
- `site/js/cast.js`, `site/js/mascot.js`: the characters and the ATLAS mascot
