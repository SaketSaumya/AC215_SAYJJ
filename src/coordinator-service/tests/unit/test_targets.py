from atlas_coordinator.targets import approved_target, image_name, image_ref


def test_image_refs_are_normalized_and_named():
    assert image_ref(" repo/app ") == "repo/app:latest"
    assert image_ref("localhost:5000/app") == "localhost:5000/app:latest"
    assert image_ref("ghcr.io/x/app:1.2") == "ghcr.io/x/app:1.2"
    assert image_ref("app@sha256:abc") == "app@sha256:abc"
    assert image_name("ghcr.io/grafana/quickpizza-local:latest") == "quickpizza-local"
    assert image_name("app@sha256:abc") == "app"


def test_only_registry_images_become_targets_without_env():
    target = {"type": "docker_image", "image": "repo/app:1", "port": 80, "health_path": "/h", "env": {"K": "secret"}}
    entry = approved_target("u1", target)
    assert entry["owner_id"] == "u1" and entry["name"] == "app" and "env" not in entry["target"]
    assert entry["id"] == approved_target("u1", target)["id"] != approved_target("u2", target)["id"]
    assert approved_target("u1", {**target, "upload": {"kind": "image_tar", "path": "/x"}}) is None
    assert approved_target("u1", {"type": "endpoint", "url": "http://x"}) is None
    assert approved_target("u1", None) is None
