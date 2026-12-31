import json
import socket
from contextlib import ExitStack
from pathlib import Path

import pytest

from benchmark.ci import eligible, engines_ready, load_settings, run_locked
from benchmark.runner import retry_surya, validate_corpus
from benchmark.sandbox import proxy, sandbox_command
from src.domain.ocr import OcrError


@pytest.mark.parametrize("failures", [1, 2])
def test_surya_retries_once_and_counts_the_failed_call(failures):
    calls = []

    def recognize(*args):
        calls.append(args)
        if len(calls) <= failures:
            raise OcrError("Surya indisponible")
        return "ok"

    counts = {"surya_reprises": 0}
    reader = retry_surya(recognize, counts)
    if failures == 1:
        assert reader(b"page", 10, 500) == "ok"
    else:
        with pytest.raises(OcrError):
            reader(b"page", 10, 500)
    assert calls == [(b"page", 10, 500)] * 2
    assert counts["surya_reprises"] == 1


@pytest.mark.parametrize(
    "role, path, status",
    [
        ("surya", "/health", 200),
        ("surya", "/v1/models", 200),
        ("qwen", "/api/pull", 403),
        ("qwen", "/api/delete", 403),
        ("surya", "/other", 403),
    ],
)
def test_proxy_only_exposes_inference_and_surya_health(
    tmp_path, monkeypatch, role, path, status
):
    from benchmark.sandbox import Inference

    monkeypatch.setattr(Inference, "forward", lambda self, body: self.send_error(200))
    with ExitStack() as stack, socket.socket(socket.AF_UNIX) as client:
        proxy(stack, tmp_path, role, 11441, "local")
        client.connect(str(tmp_path / role))
        client.sendall(f"GET {path} HTTP/1.0\r\n\r\n".encode())
        assert int(client.recv(1024).split()[1]) == status


def _run(**changes):
    return {
        "id": 123,
        "run_attempt": 1,
        "event": "push",
        "path": ".github/workflows/benchmark.yml",
        "head_branch": "dev",
        "head_sha": "a" * 40,
        "actor": {"login": "NathanBourdere"},
        "head_repository": {"full_name": "LAB-IA-Loire-valley/PEP45"},
        "status": "completed",
        "conclusion": "success",
        **changes,
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"event": "pull_request"},
        {"head_branch": "feature/test"},
        {"conclusion": "failure"},
        {"status": "in_progress"},
        {"head_sha": "../other"},
        {"actor": {"login": "contributor"}},
        {"head_repository": {"full_name": "fork/PEP45"}},
        {"path": ".github/workflows/backend.yml"},
    ],
)
def test_only_successful_authorized_pushes_can_start_a_benchmark(changes):
    assert not eligible(_run(**changes))
    assert eligible(_run())
    assert eligible(_run(head_branch="main"))


def test_settings_are_private_and_never_executed(tmp_path):
    settings = tmp_path / ".env"
    settings.write_text("CORPUS=/srv/corpus\n")
    settings.chmod(0o644)
    with pytest.raises(ValueError):
        load_settings(settings)
    settings.chmod(0o600)
    settings.write_text("CORPUS=$(touch injected)\n")
    with pytest.raises(ValueError):
        load_settings(settings)
    assert not (tmp_path / "injected").exists()


def test_completed_runs_are_not_repeated_and_concurrent_workers_do_not_start(tmp_path):
    calls = []

    def benchmark(run):
        calls.append(run["id"])
        assert not run_locked(tmp_path, [_run()], benchmark)

    assert run_locked(tmp_path, [_run(), _run(id=124, head_branch="main")], benchmark)
    assert run_locked(tmp_path, [_run()], benchmark)
    assert calls == [123, 124]


def test_isolated_benchmark_can_use_the_checked_office_build(tmp_path):
    example = Path(__file__).parents[1] / "benchmark" / ".env.example"
    configuration = tmp_path / ".env"
    office = tmp_path / "office"
    (office / "program").mkdir(parents=True)
    binary = office / "program" / "soffice"
    binary.touch(mode=0o700)
    configuration.write_text(example.read_text() + f"\nLIBREOFFICE_DIR={office}\n")
    configuration.chmod(0o600)
    settings = load_settings(configuration)
    command = sandbox_command(settings, tmp_path, tmp_path / "sockets", "dev-test")
    position = command.index(str(office))
    assert command[position - 1 : position + 2] == [
        "--ro-bind",
        str(office),
        "/opt/office",
    ]
    assert "/opt/office/program/soffice" in command
    assert "/opt/bin/libreoffice" in command
    assert command[command.index("PATH") + 1].startswith("/opt/bin:")
    assert "--unshare-all" in command


def test_failure_is_recorded_once_and_next_revision_still_runs(tmp_path):
    calls = []

    def benchmark(run):
        calls.append(run["id"])
        if run["id"] == 123:
            raise RuntimeError("private source name")

    runs = [_run(), _run(id=124, head_sha="b" * 40)]
    run_locked(tmp_path, runs, benchmark)
    run_locked(tmp_path, runs, benchmark)
    assert calls == [123, 124]
    receipt = (tmp_path / ("dev-" + "a" * 40 + ".json")).read_text()
    assert json.loads(receipt)["status"] == "failed"
    assert "private source name" not in receipt


def test_unavailable_engines_leave_the_push_eligible_for_the_next_poll(tmp_path):
    calls = []
    run_locked(tmp_path, [_run()], calls.append, ready=lambda: False)
    assert not calls
    assert not list(tmp_path.glob("*.json"))
    run_locked(tmp_path, [_run()], calls.append, ready=lambda: True)
    assert calls == [_run()]


@pytest.mark.parametrize(
    "surya, qwen, expected",
    [
        ("datalab-to/surya-ocr-2.5", "qwen4", True),
        ("other", "qwen4", False),
        ("datalab-to/surya-ocr-2.5", "other", False),
    ],
)
def test_benchmark_requires_both_configured_models(surya, qwen, expected):
    settings = {"SURYA_PORT": "11441", "QWEN_PORT": "11436", "QWEN_MODEL": "qwen4"}
    replies = {
        "11441": {"data": [{"id": surya}]},
        "11436": {"models": [{"name": qwen}]},
    }
    assert engines_ready(settings, lambda port, path: replies[port]) is expected


def test_benchmark_rejects_an_incomplete_or_modified_corpus(tmp_path):
    (tmp_path / "entrees").mkdir()
    (tmp_path / "profils.json").write_text(json.dumps({}))
    with pytest.raises(ValueError):
        validate_corpus(tmp_path)
    cases = {}
    for i in range(10):
        filename = f"doc{i}.pdf"
        (tmp_path / "entrees" / filename).write_bytes(b"modified")
        cases[str(i)] = {"source": filename, "sha256": "a" * 64, "profile": {}}
    (tmp_path / "profils.json").write_text(json.dumps(cases))
    with pytest.raises(ValueError):
        validate_corpus(tmp_path)
