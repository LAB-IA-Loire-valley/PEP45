import json
from pathlib import Path

import pytest

from benchmark.artifact import build_inputs, publish
from benchmark.ci import load_settings, run_locked


def private_report(key):
    return {
        "revision": key,
        "reussites": 10,
        "empreinte_corpus": "SECRET_HASH",
        "modele": "SECRET_MODEL",
        "cas": [
            {
                "cas": "SECRET_NAME",
                "dossier": "SECRET_PATH",
                "etat": "termine",
                "pages_source": 1 if i < 9 else None,
                "pages_pdf": 2,
                "alertes": 4,
                "appels": {"surya": 1},
            }
            for i in range(10)
        ],
    }


def run():
    return {
        "id": 123,
        "head_branch": "dev",
        "head_sha": "a" * 40,
        "event": "push",
        "path": ".github/workflows/benchmark.yml",
        "actor": {"login": "NathanBourdere"},
        "head_repository": {"full_name": "LAB-IA-Loire-valley/PEP45"},
        "status": "completed",
        "conclusion": "success",
    }


def test_only_totals_and_ci_identifiers_are_public():
    key = "dev-" + "a" * 40
    receipt = {"run": 123, "status": "completed", "elapsed_s": 757}
    data = build_inputs(key, receipt, private_report(key))
    assert data == {
        "revision": "a" * 40,
        "branche": "dev",
        "ci": "123",
        "duree_s": "757",
        "profils": "10",
        "pages_pdf": "20",
    }


@pytest.mark.parametrize("change", ["wrong_revision", "partial", "negative", "text"])
def test_invalid_or_partial_reports_are_not_sent(change):
    key = "dev-" + "a" * 40
    receipt = {"run": 123, "status": "completed", "elapsed_s": 757}
    report = private_report(key)
    if change == "wrong_revision":
        report["revision"] = "main-" + "b" * 40
    elif change == "partial":
        report["cas"].pop()
    elif change == "negative":
        report["cas"][0]["pages_pdf"] = -1
    else:
        report["cas"][0]["pages_pdf"] = "secret"
    with pytest.raises(ValueError):
        build_inputs(key, receipt, report)


def test_publishing_an_existing_result_does_not_repeat_the_benchmark(tmp_path):
    key = "dev-" + "a" * 40
    result = tmp_path / "runs" / key / "resultats"
    result.mkdir(parents=True)
    (result / "rapport.json").write_text(json.dumps(private_report(key)))
    (tmp_path / f"{key}.json").write_text(
        json.dumps({"run": 123, "status": "completed", "elapsed_s": 757})
    )
    requests = []

    def send(inputs):
        requests.append(inputs)
        return 234

    for _ in range(2):
        run_locked(
            tmp_path, [run()], pytest.fail, publish=lambda k: publish(tmp_path, k, send)
        )
    assert len(requests) == 1
    assert "SECRET" not in json.dumps(requests)
    assert (
        json.loads((tmp_path / "runs" / key / "publication.json").read_text())["run"]
        == 234
    )


def test_token_is_optional_and_read_only_from_a_private_file(tmp_path):
    example = Path(__file__).parents[1] / "benchmark" / ".env.example"
    path = tmp_path / ".env"
    path.write_text(example.read_text())
    path.chmod(0o600)
    assert "GITHUB_TOKEN" not in load_settings(path)
    path.write_text(example.read_text() + "\nGITHUB_TOKEN=github_pat_test\n")
    assert load_settings(path)["GITHUB_TOKEN"] == "github_pat_test"
