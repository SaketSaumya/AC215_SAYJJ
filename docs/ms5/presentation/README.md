# Milestone 5 presentation

A scroll-driven story deck in the ATLAS notebook style: seven continents, one chapter each. The default talk has 13 steps for a 5½-minute slot; `?full=1` opens the full 31-step story. Adapted from the [milestone 4 deck](../../ms4/presentation/) for milestone 5.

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

## Reviewed local version

The 31-step version keeps the seven-continent story and removes six transition-only stops, adding one saved campaign report. Allow 10–12 minutes for a storytelling delivery, or 8–9 minutes at a brisk pace, excluding Q&A. Rehearse with the presenter timer.

- Results use the committed December 14 three-project sample. The full history includes the initial failed verification attempt.
- The campaign report establishes a passing load of 10 RPS; the breaking point is unmeasured.
- Four application deployments run on GKE, with a separate public frontend on Cloud Run.
- Deployment follows passing main CI when CD is enabled. Review is described as team practice, not an asserted GitHub protection rule.
- Scaling evidence covers only frontend replicas, not throughput improvement or autoscaling.
- N and P show links to the underlying evidence. Small reports are bundled in `site/evidence/`; other links use the pinned repository revision.

The published blog and final video links still need to be attached to the delivery checklist. This deck does not assert those artifacts have been submitted.

## 5½-minute delivery

The default route uses a 13-stop script with a 5:00 target and 0:30 buffer. Press P for speaker notes, each slide's target time window and the total clock. At 5:00 the clock turns amber; at 5:30 it turns red. Advancing remains manual.

| Section | Time window |
| --- | --- |
| Introduction and problem | 0:00–0:35 |
| Product loop and architecture | 0:35–1:40 |
| CI/CD and release evidence | 1:40–2:40 |
| User journeys | 2:40–3:05 |
| Evaluation and what the report proves | 3:05–4:00 |
| Scaling and limitations | 4:00–4:55 |
| Close | 4:55–5:00 |

Rehearse once with the timer. Explain the main finding on each evidence slide instead of reading every number. If behind at 4:30, move to the limitations slide and close. Use saved reports rather than a live campaign within this slot. The complete deck remains available at `http://localhost:8769/?full=1` for Q&A or a longer presentation.
