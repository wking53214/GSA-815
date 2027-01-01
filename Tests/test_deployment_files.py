"""The deployment files give the service everything it refuses to start without.

These read the files as text. CI's `container` job builds the image and starts docker-compose-prod.yml for real.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
# Without each of these the server, or the ledger under it, refuses to start in production.
REQUIRED = {"POSTGRES_PASSWORD", "ICEBERG_API_KEYS", "ICEBERG_LEDGER_RUNTIME_USER", "ICEBERG_LEDGER_RUNTIME_PASSWORD",
            "ICEBERG_LEDGER_ATTESTATION_KEY", "ICEBERG_LEDGER_ANCHOR_PATH", "CERT_FILE", "KEY_FILE"}


def _load(name):
    return yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))


def _pod():
    spec = _load("k8s/deployment.yaml")["spec"]["template"]["spec"]
    return spec, spec["containers"][0]


def _under(path, folders):
    return any(path.startswith(folder.rstrip("/") + "/") for folder in folders)


def test_compose_sets_what_the_service_requires():
    service = _load("docker-compose-prod.yml")["services"]["iceberg"]
    env = service["environment"]
    assert REQUIRED <= set(env) and env["FORTRESS_ENV"] == "production"
    for name in ("POSTGRES_PASSWORD", "ICEBERG_API_KEYS", "ICEBERG_LEDGER_RUNTIME_PASSWORD",
                 "ICEBERG_LEDGER_ATTESTATION_KEY"):
        assert env[name].startswith("${" + name + ":?"), f"compose must stop by name when {name} is unset"
    assert env["ICEBERG_LEDGER_RUNTIME_USER"] != env["POSTGRES_USER"]
    targets = [v["target"] if isinstance(v, dict) else v.split(":")[1] for v in service["volumes"]]
    for name in ("ICEBERG_LEDGER_ANCHOR_PATH", "CERT_FILE", "KEY_FILE"):
        assert _under(env[name], targets), f"{name} is not on a mounted volume"


def test_kubernetes_sets_what_the_service_requires():
    pod, container = _pod()
    env = {e["name"]: e for e in container["env"]}
    assert REQUIRED <= set(env) and env["FORTRESS_ENV"]["value"] == "production"
    assert "ICEBERG_ENV" not in env, "no code reads it"
    template = _load("k8s/secret.yaml.example")["stringData"]
    for entry in env.values():
        ref = entry.get("valueFrom", {}).get("secretKeyRef")
        if ref:
            assert ref["key"] in template, f"{entry['name']}: the secret template has no {ref['key']}"
    for name in ("ICEBERG_LEDGER_RUNTIME_USER", "ICEBERG_LEDGER_RUNTIME_PASSWORD"):
        assert not env[name]["valueFrom"]["secretKeyRef"].get("optional"), f"{name} is required"
    mounts = {m["name"]: m["mountPath"] for m in container["volumeMounts"]}
    assert set(mounts) == {v["name"] for v in pod["volumes"]}
    for name in ("ICEBERG_LEDGER_ANCHOR_PATH", "CERT_FILE", "KEY_FILE"):
        assert _under(env[name]["value"], mounts.values()), f"{name} is not on a mounted volume"


def test_kubernetes_probes_speak_https_and_old_pods_stop_first():
    _, container = _pod()
    for probe in ("livenessProbe", "readinessProbe"):
        assert container[probe]["httpGet"]["scheme"] == "HTTPS", "the server refuses plain HTTP"
    assert _load("k8s/deployment.yaml")["spec"]["strategy"]["type"] == "Recreate"


def test_secrets_stay_out_of_the_image_and_the_repository():
    assert "certs/" in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "certs/" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
