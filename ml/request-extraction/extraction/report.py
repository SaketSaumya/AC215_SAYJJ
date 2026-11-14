"""Create or update the W&B report that compares the extraction models, and draw its charts as files.

    pip install wandb-workspaces matplotlib
    python -m extraction.report publish                 # creates the report and prints its URL
    python -m extraction.report publish --url <report>  # rewrites an existing report in place
    python -m extraction.report figures --out ../../docs/ms3/images

Both read the runs in the W&B project, so every number shown is a logged one.
"""

import argparse
from pathlib import Path

ENTITY = "saumya_saket-brown-university"
PROJECT = "atlas-request-extraction"
TITLE = "Request extraction: LoRA fine-tune of Qwen2.5-1.5B against the Gemini baseline"
DESCRIPTION = ("One LoRA training run on Vertex AI (Agent Platform), scored on a held-out test split against "
               "the base model and the production Gemini extractor, then served from a Vertex AI endpoint.")

# Run ids in the project. Names repeat across retried jobs, so the report pins the finished runs.
GEMINI, BASE, TUNED = "217uky6n", "ov9v5mde", "4v8n6qs1"
ENDPOINT_V1, ENDPOINT_V2, ENDPOINT_V3 = "uemfxao7", "7l6y2y5m", "2idmq58h"
COLORS = {GEMINI: "#2a78d6", TUNED: "#eb6834", ENDPOINT_V3: "#1baf7a", BASE: "#eda100",
          ENDPOINT_V1: "#e87ba4", ENDPOINT_V2: "#6250d6"}
LABELS = {GEMINI: "Gemini 3.1 Flash-Lite (production)", BASE: "Qwen2.5-1.5B base",
          TUNED: "Qwen2.5-1.5B + LoRA (training job)", ENDPOINT_V3: "Qwen2.5-1.5B + LoRA (Vertex AI endpoint)"}
SCENARIOS = ["perf", "capacity", "bottleneck", "perf_plus_capacity", "multi_rate", "constraints",
             "sparse", "followup", "change_mind", "injection"]

SUMMARY = """
ATLAS turns a user's description of a load test into a request JSON (a target, one or more campaign
specs and a budget). Production uses Gemini 3.1 Flash-Lite with a long prompt. This experiment asks
whether a 1.5B-parameter open model, fine-tuned with LoRA, can do the same extraction.

| Model | Valid JSON | Exact match | Field F1 | Invented-field rate | Campaign count |
|---|---|---|---|---|---|
| Gemini 3.1 Flash-Lite, production prompt (all 250 turns) | 0.964 | 0.936 | 0.981 | 0.028 | 0.964 |
| Gemini 3.1 Flash-Lite, the 241 turns the API answered | 1.000 | 0.971 | 0.998 | 0.029 | 1.000 |
| Qwen2.5-1.5B-Instruct, base, production prompt | 0.972 | 0.132 | 0.642 | 0.748 | 0.864 |
| Qwen2.5-1.5B-Instruct + LoRA, scored in the training job | 1.000 | 0.852 | 0.984 | 0.088 | 0.992 |
| The same model served from a Vertex AI endpoint | 1.000 | 0.852 | 0.984 | 0.088 | 0.992 |

Fine-tuning takes the small model from 13% to 85% exact matches and from 0.64 to 0.98 field F1. It
does not reach Gemini: it adds a value the user never stated in 8.8% of turns, against under 3% for
Gemini. Under the rule fixed before training, Gemini stays in production and this model remains a
tracked experiment.
"""

TASK = """
**Input.** The request draft so far, the follow-up questions the service asked, and the user's new
message. **Output.** The updated request JSON.

**Data.** 2,050 synthetic conversation turns: 1,600 train, 200 validation, 250 test
(`extraction/generate.py`, seed 7). Each example samples the facts first and then writes a message
that states them, so the label is exact by construction and no model wrote it. Train and validation
use one family of phrasings; the test split uses a second family that training never sees.

**Metrics** (`extraction/scoring.py`). Each JSON is flattened into leaves such as `target.port`.
*Exact match*: every leaf equals the label. *Field F1*: precision and recall over leaves.
*Invented-field rate*: share of turns where the output holds a leaf the label does not.
*Campaign count*: the number of specs is right.
"""

TRAINING = """
One Vertex AI custom job (`python -m extraction.submit train --config configs/qwen2.5-1.5b-lora.yaml
--machine t4`), one NVIDIA T4 in `us-central1`. LoRA rank 16, alpha 32, dropout 0.05 on all linear
layers; 3 epochs, learning rate 2e-4, effective batch size 16, fp16 mixed precision, seed 7. Training
took 20.8 minutes (300 steps). Validation loss falls from 0.011 at step 50 to 0.0017 at step 300 and
keeps falling with the training loss; the test split below uses phrasings the training data never
contains.
"""

RESULTS = """
All four runs score the same 250 test turns. The base model and Gemini receive the production prompt;
the fine-tuned model receives a short prompt, because the task description is in its weights. Gemini's
row counts 9 requests the free-tier API did not answer as misses; the `answered/` metrics on its run
leave those out.
"""

SCENARIO = """
Exact match by scenario, base against fine-tuned. The fine-tuned model is weakest on `constraints`
(0.35 exact match, 0.95 field F1). Most of those misses concern the overall budget: in 9 of the 26
turns it adds a `total_budget_usd` the user never gave, and in 4 it drops one that was stated.
Follow-up answers and bottleneck requests are all correct.
"""

SERVING = """
The adapter was merged into the base weights (`extraction.submit merge`), registered in the Vertex AI
Model Registry and deployed to an endpoint on one T4 (`extraction.submit register`, `deploy`).
`extraction.endpoint_eval` sends the 250 test turns to the endpoint one at a time.

Versions 1 and 2 scored 0.38 and 0.40 exact match. The cause was not the model: Vertex AI delivers
each prediction instance with its JSON keys sorted, so the draft reached the model in an order it was
never trained on. Version 3 restores the training order in the serving container
(`prompts.in_training_order`) and reproduces the training-job scores exactly. Median latency is 3.6 s
per request and the 95th percentile 6.5 s.
"""

DECISION = """
The rule written down before training: switch to the fine-tuned model only if its field F1 is at least
Gemini's, its invented-field rate is no higher than Gemini's, it reaches a resolved request at least as
often as Gemini, and serving it fits the cost limits.

| Check | Fine-tuned | Gemini | Holds |
|---|---|---|---|
| Field F1 | 0.984 | 0.998 on answered turns (0.981 with unanswered calls as misses) | No |
| Invented-field rate | 0.088 | 0.029 | No |
| Resolved requests in the service | not measured: the model is not connected to the service | | - |
| Serving cost | one always-on T4 node, about $0.55 per hour | free tier | No |

**Decision.** Gemini remains the production extractor. The fine-tuned model is not connected to the
services; its adapter, merged weights and serving image stay in the bucket and Model Registry, and the
endpoint is removed when not in use.

**What would change the result.** Train with shuffled draft key orders so the model no longer depends
on one order, and add drafts that already contain constraints, which the training data lacks.
"""


def build(wr):
    def runset(name, ids):
        return wr.Runset(entity=ENTITY, project=PROJECT, name=name,
                         filters="ID in [" + ", ".join(f"'{i}'" for i in ids) + "]",
                         run_settings={i: wr.RunSettings(color=COLORS[i]) for i in ids})

    def bar(title, metric, x, y, w=8, h=7, **kwargs):
        return wr.BarPlot(title=title, metrics=[metric], orientation="h", layout=wr.Layout(x=x, y=y, w=w, h=h),
                          **kwargs)

    def line(title, y, x, row, **kwargs):
        return wr.LinePlot(title=title, x="train/global_step", y=y, layout=wr.Layout(x=x, y=row, w=12, h=7),
                           **kwargs)

    return [
        wr.H1("Summary"), wr.MarkdownBlock(SUMMARY),
        wr.H1("Task, data and metrics"), wr.MarkdownBlock(TASK),
        wr.H1("Training run"), wr.MarkdownBlock(TRAINING),
        wr.PanelGrid(runsets=[runset("Fine-tuning run", [TUNED])], panels=[
            line("Training loss", ["train/loss"], 0, 0, log_y=True),
            line("Validation loss", ["eval/loss"], 12, 0, log_y=True),
            line("Validation token accuracy", ["eval/mean_token_accuracy"], 0, 7),
            line("Learning rate", ["train/learning_rate"], 12, 7),
        ]),
        wr.H1("Results on the test split"), wr.MarkdownBlock(RESULTS),
        wr.PanelGrid(runsets=[runset("Models", [GEMINI, BASE, TUNED, ENDPOINT_V3])], panels=[
            bar("Exact match rate", "test/exact_match_rate", 0, 0, range_x=(0, 1)),
            bar("Field F1", "test/field_f1", 8, 0, range_x=(0, 1)),
            bar("Invented-field rate (lower is better)", "test/invented_field_rate", 16, 0, range_x=(0, 1)),
            bar("Valid JSON rate", "test/valid_json_rate", 0, 7, range_x=(0, 1)),
            bar("Campaign count accuracy", "test/campaign_count_accuracy", 8, 7, range_x=(0, 1)),
            bar("Field recall", "test/field_recall", 16, 7, range_x=(0, 1)),
        ]),
        wr.H2("By scenario"), wr.MarkdownBlock(SCENARIO),
        wr.PanelGrid(runsets=[runset("Base and fine-tuned", [BASE, TUNED])], panels=[
            bar(s.replace("_", " "), f"scenario/{s}/exact_match_rate", 6 * (n % 4), 5 * (n // 4), w=6, h=5,
                range_x=(0, 1))
            for n, s in enumerate(SCENARIOS)
        ]),
        wr.H1("Serving from a Vertex AI endpoint"), wr.MarkdownBlock(SERVING),
        wr.PanelGrid(runsets=[runset("Endpoint tests", [ENDPOINT_V1, ENDPOINT_V2, ENDPOINT_V3])], panels=[
            bar("Exact match rate by endpoint version", "test/exact_match_rate", 0, 0, w=12, range_x=(0, 1)),
            bar("Field F1 by endpoint version", "test/field_f1", 12, 0, w=12, range_x=(0, 1)),
            bar("Latency p50 (s)", "endpoint/latency_p50_s", 0, 7, w=12),
            bar("Latency p95 (s)", "endpoint/latency_p95_s", 12, 7, w=12),
        ]),
        wr.H1("Decision"), wr.MarkdownBlock(DECISION),
    ]


def publish(url: str | None) -> None:
    import wandb_workspaces.reports.v2 as wr

    if url:
        report = wr.Report.from_url(url)
        report.title, report.description, report.width = TITLE, DESCRIPTION, "fixed"
    else:
        report = wr.Report(entity=ENTITY, project=PROJECT, title=TITLE, description=DESCRIPTION, width="fixed")
    report.blocks = build(wr)
    report.save()
    print(report.url)


def figures(out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import wandb

    api = wandb.Api()
    runs = {i: api.run(f"{ENTITY}/{PROJECT}/{i}") for i in COLORS}
    ink, muted, grid, surface = "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 10, "text.color": ink, "axes.labelcolor": muted,
        "axes.edgecolor": grid, "xtick.color": muted, "ytick.color": muted, "axes.titlesize": 11,
        "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.spines.top": False,
        "axes.spines.right": False, "axes.grid": True, "grid.color": grid, "grid.linewidth": 0.8,
        "axes.axisbelow": True, "figure.facecolor": surface, "axes.facecolor": surface,
        "savefig.facecolor": surface, "savefig.dpi": 170, "savefig.bbox": "tight", "legend.frameon": False,
    })
    out.mkdir(parents=True, exist_ok=True)

    def save(fig, name):
        fig.savefig(out / name)
        plt.close(fig)
        print("wrote", out / name)

    # 1. Training curves.
    history = runs[TUNED].history(samples=2000)
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 3.8))
    for axis, title, series in [
        (left, "Loss (log scale)", [("train/loss", "Training", COLORS[GEMINI]), ("eval/loss", "Validation", COLORS[TUNED])]),
        (right, "Token accuracy", [("train/mean_token_accuracy", "Training", COLORS[GEMINI]),
                                   ("eval/mean_token_accuracy", "Validation", COLORS[TUNED])]),
    ]:
        for key, label, color in series:
            points = history[["train/global_step", key]].dropna()
            axis.plot(points["train/global_step"], points[key], color=color, linewidth=2, label=label,
                      marker="o" if key.startswith("eval/") else None, markersize=6)
        axis.set_title(title)
        axis.set_xlabel("Training step")
        axis.legend()
    left.set_yscale("log")
    right.set_ylim(0.8, 1.005)
    save(fig, "training-curves.png")

    # 2. The four models on the three headline metrics.
    order = [GEMINI, BASE, TUNED, ENDPOINT_V3]
    metrics = [("test/exact_match_rate", "Exact match rate"), ("test/field_f1", "Field F1"),
               ("test/invented_field_rate", "Invented-field rate (lower is better)")]
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.2), sharey=True)
    for axis, (key, title) in zip(axes, metrics):
        values = [runs[i].summary[key] for i in order]
        bars = axis.barh([LABELS[i] for i in order], values, color=[COLORS[i] for i in order], height=0.62)
        axis.bar_label(bars, labels=[f"{v:.3f}" for v in values], padding=4, color=ink)
        axis.set_title(title)
        axis.set_xlim(0, 1.14)
        axis.grid(axis="y", visible=False)
        axis.invert_yaxis()
    save(fig, "model-comparison.png")

    # 3. Exact match by scenario, base against fine-tuned.
    fig, axis = plt.subplots(figsize=(12, 3.8))
    width = 0.38
    for offset, i in [(-width / 2, BASE), (width / 2, TUNED)]:
        values = [runs[i].summary[f"scenario/{s}/exact_match_rate"] for s in SCENARIOS]
        bars = axis.bar([x + offset for x in range(len(SCENARIOS))], values, width=width - 0.03, color=COLORS[i],
                        label=LABELS[i])
        axis.bar_label(bars, labels=[f"{v:.2f}" for v in values], padding=2, fontsize=8, color=ink)
    axis.set_xticks(range(len(SCENARIOS)), [s.replace("_", "\n") for s in SCENARIOS])
    axis.set_ylim(0, 1.1)
    axis.set_yticks([0, 0.2, 0.4, 0.6, 0.8, 1.0])
    axis.set_title("Exact match rate by scenario", pad=30)
    axis.grid(axis="x", visible=False)
    axis.legend(loc="lower left", ncols=2, bbox_to_anchor=(0, 1.0), borderaxespad=0.2)
    save(fig, "scenario-exact-match.png")

    # 4. The endpoint before and after the key-order fix, and its latency.
    versions = [(ENDPOINT_V1, "v1 (50 turns)"), (ENDPOINT_V2, "v2"), (ENDPOINT_V3, "v3, key order restored")]
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 3), gridspec_kw={"width_ratios": [3, 2]})
    values = [runs[i].summary["test/exact_match_rate"] for i, _ in versions]
    bars = left.barh([label for _, label in versions], values, color=[COLORS[i] for i, _ in versions], height=0.6)
    left.bar_label(bars, labels=[f"{v:.3f}" for v in values], padding=4, color=ink)
    left.set_xlim(0, 1.1)
    left.invert_yaxis()
    left.grid(axis="y", visible=False)
    left.set_title("Exact match rate by endpoint version")
    latency = [("p50", "endpoint/latency_p50_s"), ("p95", "endpoint/latency_p95_s"), ("max", "endpoint/latency_max_s")]
    values = [runs[ENDPOINT_V3].summary[key] for _, key in latency]
    bars = right.barh([label for label, _ in latency], values, color=COLORS[ENDPOINT_V3], height=0.6)
    right.bar_label(bars, labels=[f"{v:.1f} s" for v in values], padding=4, color=ink)
    right.set_xlim(0, max(values) * 1.2)
    right.invert_yaxis()
    right.grid(axis="y", visible=False)
    right.set_title("Endpoint v3 latency per request (250 requests)")
    save(fig, "endpoint-versions.png")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("publish").add_argument("--url", help="existing report to rewrite; a new one is created without it")
    sub.add_parser("figures").add_argument("--out", type=Path, required=True, help="folder for the PNG files")
    args = parser.parse_args()
    if args.command == "publish":
        publish(args.url)
    else:
        figures(args.out)


if __name__ == "__main__":
    main()
