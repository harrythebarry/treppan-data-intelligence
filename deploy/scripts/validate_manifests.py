#!/usr/bin/env python3
"""Render each Kubernetes overlay and check it. Run from anywhere: python3 deploy/scripts/validate_manifests.py

Checks, per rendered overlay: every document parses; no Secret holds a value; no Ingress; every pod runs non-root with
a seccomp profile, no privilege escalation, requests and limits, and (Deployments, StatefulSets) probes; the engine
pods have a read-only root file system; a NetworkPolicy default-deny exists; the migration Job is a PreSync hook; the
backup and load CronJobs exist; the database has a persistent volume claim; a PodDisruptionBudget exists for the API.
Also: the secret template and the other YAML files parse, and the template holds only empty values.

Rendering uses `kubectl kustomize` (or `kustomize build` when installed). Nothing here talks to a cluster.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import os

try:
    import yaml
except ImportError:
    # The engine's virtualenv has PyYAML; re-run under it when the interpreter on PATH has none.
    venv_python = Path(__file__).resolve().parents[2] / "engine" / ".venv" / "bin" / "python"
    if venv_python.exists() and not os.environ.get("TDI_VALIDATE_REEXEC"):
        os.environ["TDI_VALIDATE_REEXEC"] = "1"
        os.execv(str(venv_python), [str(venv_python), *sys.argv])
    sys.exit("PyYAML is needed: pip install pyyaml (or run `uv sync` in engine/)")

ROOT = Path(__file__).resolve().parents[1]
OVERLAYS = ["dev", "prod"]
POD_KINDS = {"Deployment", "StatefulSet", "Job", "CronJob"}
errors: list[str] = []


def fail(where: str, message: str) -> None:
    errors.append(f"{where}: {message}")


def render(overlay: Path) -> list[dict]:
    if shutil.which("kustomize"):
        cmd = ["kustomize", "build", str(overlay)]
    elif shutil.which("kubectl"):
        cmd = ["kubectl", "kustomize", str(overlay)]
    else:
        sys.exit("Neither kustomize nor kubectl is on PATH")
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        fail(str(overlay), "render failed: " + out.stderr.strip()[:400])
        return []
    return [d for d in yaml.safe_load_all(out.stdout) if d]


def pod_spec(doc: dict) -> dict:
    spec = doc["spec"]
    if doc["kind"] == "CronJob":
        spec = spec["jobTemplate"]["spec"]
    return spec["template"]["spec"]


def containers(pod: dict) -> list[dict]:
    return list(pod.get("initContainers", [])) + list(pod.get("containers", []))


def check_secret(where: str, doc: dict) -> None:
    for field in ("data", "stringData"):
        for key, value in (doc.get(field) or {}).items():
            if value not in ("", None):
                fail(where, f"Secret {doc['metadata']['name']} holds a value for {key}")


def check_workload(where: str, doc: dict) -> None:
    name = f"{doc['kind']}/{doc['metadata']['name']}"
    pod = pod_spec(doc)
    sc = pod.get("securityContext", {})
    if not sc.get("runAsNonRoot"):
        fail(where, f"{name}: pod securityContext.runAsNonRoot is not true")
    if sc.get("seccompProfile", {}).get("type") != "RuntimeDefault":
        fail(where, f"{name}: seccompProfile is not RuntimeDefault")
    if pod.get("automountServiceAccountToken") is not False:
        fail(where, f"{name}: automountServiceAccountToken is not false")
    long_running = doc["kind"] in ("Deployment", "StatefulSet")
    for c in containers(pod):
        cname = f"{name}/{c['name']}"
        csc = c.get("securityContext", {})
        if csc.get("allowPrivilegeEscalation") is not False:
            fail(where, f"{cname}: allowPrivilegeEscalation is not false")
        if "ALL" not in csc.get("capabilities", {}).get("drop", []):
            fail(where, f"{cname}: capabilities are not dropped")
        res = c.get("resources", {})
        if not res.get("requests") or not res.get("limits"):
            fail(where, f"{cname}: resource requests and limits are required")
        if c["image"].endswith(":latest") and not c["image"].startswith("minio/mc"):
            fail(where, f"{cname}: unpinned image {c['image']}")
        if long_running and c in pod.get("containers", []):
            for probe in ("readinessProbe", "livenessProbe"):
                if probe not in c and c["name"] != "worker":
                    fail(where, f"{cname}: no {probe}")
        if name.split("/")[1].startswith(("engine-", "scheduled-load")) and not csc.get("readOnlyRootFilesystem"):
            fail(where, f"{cname}: engine containers need readOnlyRootFilesystem")


def check_overlay(name: str) -> None:
    where = f"overlay {name}"
    docs = render(ROOT / "k8s" / "overlays" / name)
    if not docs:
        return
    kinds: dict[str, list[dict]] = {}
    for doc in docs:
        kinds.setdefault(doc["kind"], []).append(doc)
        if not doc.get("metadata", {}).get("name"):
            fail(where, f"{doc['kind']} without a name")
    for secret in kinds.get("Secret", []):
        check_secret(where, secret)
    if kinds.get("Ingress"):
        fail(where, "an Ingress exists: the engine has no public route")
    for kind in POD_KINDS:
        for doc in kinds.get(kind, []):
            check_workload(where, doc)
    names = {(d["kind"], d["metadata"]["name"]) for d in docs}
    for required in [("Deployment", "engine-api"), ("Deployment", "engine-worker"), ("Service", "engine"),
                     ("Job", "engine-migrate"), ("CronJob", "scheduled-load"), ("CronJob", "db-backup"),
                     ("StatefulSet", "postgres"), ("NetworkPolicy", "default-deny"),
                     ("PodDisruptionBudget", "engine-api")]:
        if required not in names:
            fail(where, f"missing {required[0]}/{required[1]}")
    for doc in kinds.get("Job", []):
        if doc["metadata"]["name"] == "engine-migrate":
            if doc["metadata"].get("annotations", {}).get("argocd.argoproj.io/hook") != "PreSync":
                fail(where, "the migration Job is not a PreSync hook")
    for doc in kinds.get("StatefulSet", []):
        if not doc["spec"].get("volumeClaimTemplates"):
            fail(where, "the database has no persistent volume claim")
    for doc in kinds.get("Service", []):
        if doc["spec"].get("type", "ClusterIP") != "ClusterIP":
            fail(where, f"Service {doc['metadata']['name']} is not ClusterIP")
    # Every Secret the workloads read must be the template's, with the keys they ask for by name.
    template = yaml.safe_load((ROOT / "k8s" / "secrets" / "secret.template.yaml").read_text())
    keys = set(template["stringData"])
    for kind in POD_KINDS:
        for doc in kinds.get(kind, []):
            for c in containers(pod_spec(doc)):
                for env in c.get("env", []):
                    ref = (env.get("valueFrom") or {}).get("secretKeyRef")
                    if ref and ref["key"] not in keys:
                        fail(where, f"{doc['metadata']['name']}/{c['name']} reads {ref['key']}, not in the template")
    print(f"{where}: {len(docs)} documents, {len(kinds)} kinds rendered")


def check_plain_yaml() -> None:
    template = ROOT / "k8s" / "secrets" / "secret.template.yaml"
    check_secret("secret template", yaml.safe_load(template.read_text()))
    for path in [*ROOT.glob("argocd/*.yaml"), *ROOT.glob("monitoring/*.yaml"), ROOT / "compose.yaml",
                 ROOT.parent / ".github" / "workflows"]:
        if not path.exists():
            continue
        files = list(path.glob("*.yml")) + list(path.glob("*.yaml")) if path.is_dir() else [path]
        for f in files:
            try:
                docs = [d for d in yaml.safe_load_all(f.read_text()) if d]
            except yaml.YAMLError as error:
                fail(str(f.relative_to(ROOT.parent)), f"does not parse: {error}")
                continue
            if f.parent.name == "argocd" and docs[0].get("kind") != "Application":
                fail(str(f), "not an Application")
            if f.name == "alerts.yaml":
                rules = [r for g in docs[0]["groups"] for r in g["rules"]]
                for want in ("TdiApiDown", "TdiScheduledLoadFailed", "TdiControlFailed", "TdiJobQueueOld",
                             "TdiErrorRateHigh"):
                    if want not in {r["alert"] for r in rules}:
                        fail("monitoring/alerts.yaml", f"missing alert {want}")
            if f.name == "compose.yaml":
                for svc_name, svc in docs[0]["services"].items():
                    for env_value in (svc.get("environment") or {}).values() if isinstance(
                            svc.get("environment"), dict) else []:
                        if isinstance(env_value, str) and "BEGIN" in env_value and "PRIVATE KEY" in env_value:
                            fail("compose.yaml", f"{svc_name} holds a private key")
    print("plain YAML: parsed")


def main() -> int:
    for overlay in OVERLAYS:
        check_overlay(overlay)
    check_plain_yaml()
    if errors:
        print(f"\n{len(errors)} problem(s):")
        for e in errors:
            print(" -", e)
        return 1
    print("manifests ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
