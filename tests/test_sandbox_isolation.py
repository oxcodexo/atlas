from __future__ import annotations

import yaml

from tests.conftest import REPO_ROOT

COMPOSE_PATH = REPO_ROOT / "compose.yaml"


def compose() -> dict:
    return yaml.safe_load(COMPOSE_PATH.read_text(encoding="utf-8"))


def test_runner_is_the_only_service_with_the_docker_socket() -> None:
    services = compose()["services"]

    sandbox_volumes = services["sandbox"].get("volumes", [])
    assert "/var/run/docker.sock:/var/run/docker.sock" in sandbox_volumes

    for name in ("study", "gateway", "worker", "router", "migrate", "db"):
        volumes = services[name].get("volumes", [])
        assert all("docker.sock" not in str(volume) for volume in volumes), name


def test_runner_has_no_internet_and_study_reaches_it_over_the_sandbox_network() -> None:
    document = compose()
    services = document["services"]

    assert document["networks"]["sandbox"]["internal"] is True
    assert services["sandbox"]["networks"] == ["sandbox"]
    assert "edge" not in services["sandbox"]["networks"]
    assert "data" not in services["sandbox"]["networks"]
    assert "sandbox" in services["study"]["networks"]
    assert "sandbox" not in services["gateway"]["networks"]
    assert "sandbox" not in services["worker"]["networks"]
    assert services["study"]["environment"]["ATLAS_SANDBOX_URL"] == ("http://sandbox:8090")


def test_runner_image_and_limits_are_configured() -> None:
    sandbox = compose()["services"]["sandbox"]

    assert sandbox["image"] == "atlas-sandbox:0.1.0"
    assert sandbox["build"]["dockerfile"] == "docker/sandbox/Dockerfile"
    assert sandbox["read_only"] is True
    assert "ALL" in sandbox["cap_drop"]
    assert "no-new-privileges:true" in sandbox["security_opt"]
    assert sandbox["environment"]["ATLAS_SANDBOX_IMAGE"] == "atlas-sandbox:0.1.0"
    assert sandbox["environment"]["ATLAS_SANDBOX_RUN_TIMEOUT_SECONDS"] == (
        "${ATLAS_SANDBOX_RUN_TIMEOUT_SECONDS:-15}"
    )
    assert "ports" not in sandbox

    dockerfile = (REPO_ROOT / "docker" / "sandbox" / "Dockerfile").read_text(encoding="utf-8")
    assert "pytest" in dockerfile
    assert "COPY exercises /opt/atlas/exercises" in dockerfile
    assert "COPY docker/sandbox/sitecustomize.py" in dockerfile
