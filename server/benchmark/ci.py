"""Private poller for successful GitHub pushes and aggregate publication."""

import fcntl
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

REPOSITORY = "LAB-IA-Loire-valley/PEP45"
ACTOR = "NathanBourdere"
WORKFLOW = ".github/workflows/benchmark.yml"
API = f"https://api.github.com/repos/{REPOSITORY}"
SETTINGS = {
    "CORPUS",
    "PYTHON",
    "PACKAGES",
    "SURYA_PACKAGES",
    "NODE",
    "NODE_MODULES",
    "FONTS",
    "SURYA_PORT",
    "QWEN_PORT",
    "QWEN_MODEL",
}
OPTIONAL_SETTINGS = {"GITHUB_TOKEN", "LIBREOFFICE_DIR"}


def load_settings(path):
    if (
        path.is_symlink()
        or not path.is_file()
        or path.stat().st_uid != os.getuid()
        or path.stat().st_mode & 0o077
    ):
        raise ValueError(
            "Le fichier .env doit être privé et appartenir au compte de recette."
        )
    values = {}
    for line in path.read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if (
            not sep
            or key not in SETTINGS | OPTIONAL_SETTINGS
            or key in values
            or not re.fullmatch(r"[a-zA-Z0-9_./:+-]+", value)
        ):
            raise ValueError("Paramètre de recette invalide.")
        if key == "GITHUB_TOKEN":
            if not re.fullmatch(r"github_pat_[a-zA-Z0-9_]+", value):
                raise ValueError("Jeton de publication invalide.")
        elif key.endswith("_PORT"):
            if not value.isdecimal() or not 1 <= int(value) <= 65535:
                raise ValueError("Port local invalide.")
        elif key != "QWEN_MODEL":
            if not Path(value).is_absolute() or ".." in Path(value).parts:
                raise ValueError("Chemin de recette invalide.")
        values[key] = value
    if values.keys() - OPTIONAL_SETTINGS != SETTINGS:
        raise ValueError("Configuration de recette incomplète.")
    return values


def eligible(run):
    return (
        run.get("event") == "push"
        and run.get("head_branch") in ("dev", "main")
        and run.get("path") == WORKFLOW
        and (run.get("actor") or {}).get("login") == ACTOR
        and (run.get("head_repository") or {}).get("full_name") == REPOSITORY
        and run.get("status") == "completed"
        and run.get("conclusion") == "success"
        and re.fullmatch(r"[0-9a-f]{40}", run.get("head_sha") or "") is not None
        and type(run.get("id")) is int
        and run["id"] > 0
    )


def local_json(port, path):
    opener = build_opener(ProxyHandler({}))
    with opener.open(f"http://127.0.0.1:{port}{path}", timeout=5) as response:
        return json.load(response)


def engines_ready(settings, read=local_json):
    try:
        surya = read(settings["SURYA_PORT"], "/v1/models")
        qwen = read(settings["QWEN_PORT"], "/api/tags")
        return any(
            item["id"] == "datalab-to/surya-ocr-2.5" for item in surya["data"]
        ) and any(item["name"] == settings["QWEN_MODEL"] for item in qwen["models"])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def run_locked(root, runs, benchmark, *, ready=None, publish=None):
    with (root / "benchmark.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        for run in sorted(runs, key=lambda item: item["id"]):
            if not eligible(run):
                continue
            key = f"{run['head_branch']}-{run['head_sha']}"
            receipt = root / f"{key}.json"
            if receipt.exists():
                if publish is not None:
                    publish(key)
                continue
            if ready is not None and not ready():
                print(
                    "Moteurs indisponibles. Nouvelle vérification au prochain passage."
                )
                break
            start = time.monotonic()
            status = {"run": run["id"], "status": "running"}
            receipt.write_text(json.dumps(status))
            try:
                benchmark(run)
            except Exception as error:
                print(f"{key} · échec {type(error).__name__}", file=sys.stderr)
                status.update(status="failed", error=type(error).__name__)
            else:
                status.update(status="completed")
            status["elapsed_s"] = round(time.monotonic() - start)
            temporary = receipt.with_suffix(".tmp")
            temporary.write_text(json.dumps(status))
            temporary.replace(receipt)
            if publish is not None and status["status"] == "completed":
                publish(key)
    return True


def recent_runs():
    opener = build_opener(ProxyHandler({}))
    with opener.open(
        f"{API}/actions/runs?event=push&per_page=100", timeout=20
    ) as response:
        return json.load(response)["workflow_runs"]


def checkout(root, run, destination):
    """Fetch only the allowed branch, then export its exact successful revision."""
    ref = run["head_branch"]
    sha = run["head_sha"]
    mirror = root / "mirror.git"
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(root),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
    }
    if not mirror.exists():
        subprocess.run(
            ["git", "init", "--bare", str(mirror)],
            env=env,
            check=True,
            capture_output=True,
        )

    def git(*args):
        return subprocess.run(
            ["git", "--git-dir", str(mirror), *args],
            env=env,
            check=True,
            capture_output=True,
            timeout=120,
        ).stdout

    git(
        "fetch",
        "--no-tags",
        "--no-recurse-submodules",
        f"https://github.com/{REPOSITORY}.git",
        f"+refs/heads/{ref}:refs/heads/{ref}",
    )
    git("merge-base", "--is-ancestor", sha, f"refs/heads/{ref}")
    archive = git("archive", "--format=tar", sha, "server/")
    destination.mkdir(mode=0o700)
    subprocess.run(
        [
            "tar",
            "-xf",
            "-",
            "--no-same-owner",
            "--no-same-permissions",
            "-C",
            str(destination),
        ],
        input=archive,
        env=env,
        check=True,
        timeout=60,
    )
    (destination / "server/reading-engine/node_modules").mkdir()


def main():
    from artifact import dispatch, publish
    from sandbox import run_isolated

    os.umask(0o077)
    root = Path(__file__).resolve().parent
    if root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
        raise ValueError("Le dossier de recette doit être privé.")
    settings = load_settings(root / ".env")
    token = settings.pop("GITHUB_TOKEN", None)

    def publish_result(key):
        try:
            publish(root, key, lambda inputs: dispatch(inputs, token))
        except Exception as error:
            print(
                f"{key} · publication à vérifier ({type(error).__name__})",
                file=sys.stderr,
            )

    def benchmark(run):
        key = f"{run['head_branch']}-{run['head_sha']}"
        folder = root / "runs" / key
        folder.mkdir(parents=True, exist_ok=True)
        checkout(root, run, folder / "source")
        run_isolated(settings, folder, key)

    run_locked(
        root,
        recent_runs(),
        benchmark,
        ready=lambda: engines_ready(settings),
        publish=publish_result if token else None,
    )


if __name__ == "__main__":
    main()
