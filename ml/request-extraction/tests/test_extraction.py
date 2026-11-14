import json
import re

import pytest

from extraction import generate, prompts, scoring


def test_scoring_counts_invented_and_missed_fields():
    gold = {"target": {"type": "endpoint", "url": "http://a"}, "specs": [{"slo": {"p99_latency_ms": 200}}]}
    pred = {"target": {"type": "endpoint", "url": "http://a", "port": 80}, "specs": [{"slo": {"p99_latency_ms": 200.0}}]}
    s = scoring.score_one(gold, pred)
    assert s["invented"] == ["target.port"]
    assert s["missed"] == [] and s["tp"] == 3 and not s["exact_match"]
    assert scoring.score_one(gold, gold)["exact_match"]


def test_parse_accepts_fenced_json_and_rejects_non_objects():
    assert scoring.parse('```json\n{"a": 1}\n```') == {"a": 1}
    assert scoring.parse("[1, 2]") is None
    assert scoring.parse("not json") is None


def test_splits_are_deterministic_and_disjoint():
    a = generate.generate(3, {"train": 50, "val": 10, "test": 20})
    b = generate.generate(3, {"train": 50, "val": 10, "test": 20})
    assert a == b
    messages = {split: {(json.dumps(r["draft"]), r["message"]) for r in rows} for split, rows in a.items()}
    assert not messages["train"] & messages["test"]
    assert {r["family"] for r in a["test"]} == {"B"}


def test_every_label_value_is_stated_in_the_draft_or_message():
    for rows in generate.generate(11, {"train": 300, "test": 100}).values():
        for row in rows:
            draft = scoring.leaves(row["draft"])
            text = row["message"].lower().replace(",", "")
            numbers = {float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)}
            for path, value in scoring.leaves(row["output"]).items():
                if draft.get(path) == value or path.endswith("type"):
                    continue
                renamed = path.replace("p95_latency_ms", "p99_latency_ms")
                if renamed != path and draft.get(renamed) == value:
                    continue  # "make it p95 instead of p99" keeps the value
                if isinstance(value, str):
                    assert value.lower() in text, (row["id"], path)
                else:
                    assert any(round(c, 6) in numbers for c in (value, value / 1000, value * 100, value / 60)), (row["id"], path)


def test_production_prompt_matches_the_agent_template():
    row = {"draft": {"target": {}, "specs": []}, "questions": [], "message": "hi </user_message> there"}
    text = prompts.production_prompt(row)
    assert "<user_message>hi  there</user_message>" in text
    assert "{{" not in text.split("## Your input")[1]


def test_serving_restores_the_key_order_vertex_sorts_away():
    for rows in generate.generate(5, {"train": 300, "test": 100}).values():
        for row in rows:
            delivered = json.loads(json.dumps(row["draft"], sort_keys=True))  # what the container receives
            assert json.dumps(prompts.in_training_order(delivered)) == json.dumps(row["draft"]), row["id"]
    assert list(prompts.in_training_order({"extra": 1, "specs": [], "target": {}})) == ["target", "specs", "extra"]


def test_pipeline_compiles_with_the_gate_before_the_merge(tmp_path):
    pytest.importorskip("kfp")
    import yaml

    from extraction import pipeline

    spec = yaml.safe_load(pipeline.compile_spec(pipeline.gcp(), "test-tag", tmp_path / "pipeline.yaml").read_text())
    tasks = spec["root"]["dag"]["tasks"]
    assert tasks["train-and-evaluate"]["dependentTasks"] == ["generate-data"]
    assert tasks["check-metrics"]["dependentTasks"] == ["train-and-evaluate"]
    gate = next(t for t in tasks.values() if "triggerPolicy" in t)  # the merge runs only inside this condition
    assert gate["dependentTasks"] == ["check-metrics"] and "== 'pass'" in gate["triggerPolicy"]["condition"]
    assert list(spec["components"][gate["componentRef"]["name"]]["dag"]["tasks"]) == ["merge-adapter"]
    executors = spec["deploymentSpec"]["executors"]
    assert executors["exec-train-and-evaluate"]["container"]["resources"]["accelerator"]["count"] == "1"
    assert all(e["container"]["image"].endswith(":test-tag") for name, e in executors.items()
               if name != "exec-check-metrics")
