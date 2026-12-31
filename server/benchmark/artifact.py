"""Publish only aggregate measurements from a completed benchmark."""

import http.client
import json
import re
from pathlib import Path

REPO = "LAB-IA-Loire-valley/PEP45"
WORKFLOW = "benchmark-artifact.yml"


def _number(value, maximum):
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError("Mesure publique invalide.")
    return value


def build_inputs(key, receipt, report):
    if not re.fullmatch(r"(dev|main)-[0-9a-f]{40}", key):
        raise ValueError("Révision invalide.")
    branch, sha = key.split("-")
    cases = report["cas"]
    if (
        receipt["status"] != "completed"
        or report["revision"] != key
        or report["reussites"] != 10
        or len(cases) != 10
        or any(case["etat"] != "termine" for case in cases)
    ):
        raise ValueError("Recette incomplète.")
    pages = sum(_number(case["pages_pdf"], 100000) for case in cases)
    return {
        "revision": sha,
        "branche": branch,
        "ci": str(_number(receipt["run"], 10**18)),
        "duree_s": str(_number(receipt["elapsed_s"], 86400)),
        "profils": "10",
        "pages_pdf": str(pages),
    }


def dispatch(inputs, token):
    connection = http.client.HTTPSConnection("api.github.com", timeout=20)
    try:
        connection.request(
            "POST",
            f"/repos/{REPO}/actions/workflows/{WORKFLOW}/dispatches",
            json.dumps({"ref": "main", "inputs": inputs}),
            {
                "Accept": "application/vnd.github+json",
                "Authorization": "Bearer " + token,
                "Content-Type": "application/json",
                "X-GitHub-Api-Version": "2026-03-10",
                "User-Agent": "PEP45-benchmark",
            },
        )
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f"GitHub HTTP {response.status}")
        return _number(json.load(response)["workflow_run_id"], 10**18)
    finally:
        connection.close()


def publish(root: Path, key, send):
    folder = root / "runs" / key
    marker = folder / "publication.json"
    if marker.exists():
        return
    receipt = json.loads((root / f"{key}.json").read_text())
    if receipt["status"] != "completed":
        return
    report = json.loads((folder / "resultats/rapport.json").read_text())
    inputs = build_inputs(key, receipt, report)
    # Reserve the dispatch before the request. A lost response must not
    # produce a second public run on the next poll.
    with marker.open("x") as stream:
        json.dump({"status": "pending"}, stream)
    try:
        run_id = send(inputs)
    except Exception:
        print("Publication à vérifier sur GitHub avant toute reprise.")
        raise
    temp = marker.with_suffix(".tmp")
    temp.write_text(json.dumps({"status": "dispatched", "run": run_id}))
    temp.replace(marker)
