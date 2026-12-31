"""Run the real queue and render both formats for the private reference corpus."""

import hashlib
import json
import logging
import os
import re
import resource
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from docx import Document
from pypdf import PdfReader

from src.adapters.ai.ollama_text import OllamaInstructionAdapter
from src.adapters.ai.ollama_vision import OllamaPageReviewer, _generate
from src.adapters.ai.surya_reader import SuryaPageReader
from src.adapters.reading.fonts import resolve_font
from src.adapters.review.document import Review
from src.adapters.storage.database import build_engine
from src.adapters.storage.job_files import JobFiles
from src.adapters.storage.jobs import JobQueue
from src.adapters.storage.profiles import ProfileRepository
from src.domain.jobs import JobStatus, SourceFormat
from src.domain.ocr import OcrError
from src.domain.profiles import ProfileSettings
from src.worker.main import process_next_job


def validate_corpus(root):
    cases = json.loads((root / "profils.json").read_text())
    if not isinstance(cases, dict) or len(cases) != 10:
        raise ValueError("Dix cas sont requis.")
    sources = set()
    for name, spec in cases.items():
        filename = spec["source"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", name) or filename not in (
            name + ".pdf",
            name + ".docx",
        ):
            raise ValueError("Identifiant ou source invalide.")
        path = root / "entrees" / filename
        if (
            path.is_symlink()
            or hashlib.sha256(path.read_bytes()).hexdigest() != spec["sha256"]
        ):
            raise ValueError("Empreinte de la source incorrecte.")
        sources.add(spec["sha256"])
    if len(sources) != 10:
        raise ValueError("Source dupliquée.")
    return cases


def retry_surya(handler, counts):
    def read(*args):
        try:
            return handler(*args)
        except OcrError:
            counts["surya_reprises"] += 1
            logging.warning("Nouvelle tentative Surya pour la page %s.", args[1])
            return handler(*args)

    return read


def readers(calls):
    model = os.environ["PEP45_QWEN_MODEL"]
    vision = OllamaPageReviewer(model, think=False, image_edge=1100)
    surya = SuryaPageReader(os.environ["PEP45_SURYA_PYTHON"])
    text = OllamaInstructionAdapter(model, _generate)

    def counted(key, handler):
        def read(*args):
            calls[key] += 1
            return handler(*args)

        return read

    return {
        "read_surya": retry_surya(counted("surya", surya), calls),
        "review_pdf_page": counted("vision", vision),
        "review_pdf_layout": counted("vision", vision.classify_layout),
        "adapt_pdf_text": counted("texte", text),
        "review_pdf_spacing": counted("espaces", text.resolve_spacing),
    }


def describe(job, files, spec):
    path = files.result_path(job.id, job.claim_id)
    doc = Document(path)
    pdf = PdfReader(path.with_suffix(".pdf"))
    if not pdf.pages:
        raise ValueError("PDF vide.")
    state = Review(path).state()
    if spec["pages"] and (not state or len(state["pages"]) != spec["pages"]):
        raise ValueError("Pages source incomplètes.")
    mapping = state.get("mapping", {}) if state else {}
    mapped = sum(
        bool(pages) and all(1 <= n <= len(pdf.pages) for n in pages)
        for pages in mapping.values()
    )
    alerts = state.get("alerts", {}) if state else {}
    font = resolve_font(job.profile.font, job.profile.bold)
    return {
        "pages_source": spec["pages"],
        "pages_rattachees": mapped,
        "pages_pdf": len(pdf.pages),
        "tableaux": len(doc.tables),
        "illustrations": len(doc.inline_shapes),
        "paragraphes": len(doc.paragraphs),
        "police": job.profile.font,
        "police_rendue": font.family if font else None,
        "pages_a_relire": len(job.review_pages),
        "alertes": sum(len(a) for a in alerts.values()),
        "dossier": str(job.id),
        "word": path.name,
        "pdf": path.with_suffix(".pdf").name,
    }


def benchmark(corpus, output, revision):
    cases = validate_corpus(corpus)
    if os.environ.get("PEP45_TESSERACT_BIN") != "/absent/tesseract":
        raise ValueError("Secours OCR non désactivé.")
    if (output / "pep.sqlite3").exists():
        raise ValueError("La base de recette doit être neuve.")
    command.upgrade(Config("alembic.ini"), "head")
    engine = build_engine()
    queue = JobQueue(engine)
    files = JobFiles()
    profiles = ProfileRepository(engine)
    results = []
    report = {
        "revision": revision,
        "modele": os.environ["PEP45_QWEN_MODEL"],
        "surya": "2.5",
        "libreoffice": subprocess.check_output(
            ["libreoffice", "--headless", "--version"], text=True, timeout=20
        ).strip(),
        "empreinte_corpus": hashlib.sha256(
            (corpus / "profils.json").read_bytes()
        ).hexdigest(),
        "cas": results,
    }
    for name, spec in cases.items():
        calls = Counter()
        start = time.monotonic()
        result = {"cas": name}
        try:
            settings = ProfileSettings.model_validate(spec["profile"])
            profile = profiles.create(settings)
            source = corpus / "entrees" / spec["source"]
            fmt = SourceFormat(source.suffix[1:])
            job_id = uuid4()
            files.write_source(job_id, source.read_bytes(), fmt)
            queue.enqueue(
                job_id,
                profile,
                now=time.time(),
                source_format=fmt,
                document_name=source.name,
            )
            if not process_next_job(queue, files, **readers(calls)):
                raise RuntimeError("File vide.")
            job = queue.get(job_id)
            if job.status != JobStatus.SUCCEEDED:
                raise RuntimeError(job.error)
            result.update(describe(job, files, spec))
            result["etat"] = "termine"
        except Exception as error:
            result.update(etat="echec", erreur=type(error).__name__)
            logging.exception("Adaptation en échec.")
        result.update(duree_s=round(time.monotonic() - start, 2), appels=dict(calls))
        results.append(result)
        print(name, result["etat"], result["duree_s"], flush=True)
        (output / "rapport.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2)
        )
    engine.dispose()
    report["pic_worker_kio"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    report["reussites"] = sum(c["etat"] == "termine" for c in results)
    (output / "rapport.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2)
    )
    return report["reussites"] == 10


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(not benchmark(Path("/corpus"), Path("/resultats"), sys.argv[1]))
