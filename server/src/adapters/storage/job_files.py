import json
import os
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from time import time
from typing import BinaryIO
from uuid import UUID

from src.domain.jobs import SourceFormat

PREVIEW_LIFETIME = 30 * 60


class JobFiles:
    def __init__(self, root: Path | None = None) -> None:
        default = Path(__file__).resolve().parents[4] / "storage"
        self.root = root or Path(os.getenv("PEP45_STORAGE_DIR", str(default)))

    def source_path(
        self, job_id: UUID, source_format: SourceFormat = SourceFormat.DOCX
    ) -> Path:
        return self.root / str(job_id) / f"source.{source_format}"

    def result_path(self, job_id: UUID, claim_id: UUID) -> Path:
        return self.root / str(job_id) / f"{claim_id}.docx"

    def write_source(
        self,
        job_id: UUID,
        content: bytes | BinaryIO,
        source_format: SourceFormat = SourceFormat.DOCX,
    ) -> None:
        self._write(self.source_path(job_id, source_format), content)

    def write_result(self, job_id: UUID, claim_id: UUID, content: bytes) -> None:
        self._write(self.result_path(job_id, claim_id), content)

    def preview_path(self, preview_id: UUID) -> Path:
        return self.root / "previews" / f"{preview_id}.pdf"

    def write_preview(self, preview_id: UUID, source: BinaryIO) -> None:
        self.expire_previews()
        self._write(self.preview_path(preview_id), source)

    def expire_previews(self) -> None:
        cutoff = time() - PREVIEW_LIFETIME
        for path in (self.root / "previews").glob("*.pdf"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink(missing_ok=True)
            except FileNotFoundError:
                continue

    def write_progress(self, job_id, claim_id, stage, page=None, **details):
        path = self.result_path(job_id, claim_id).with_suffix(".progress.json")
        self._write(
            path, json.dumps({"stage": stage, "page": page, **details}).encode()
        )

    def read_progress(self, job_id, claim_id):
        if claim_id is None:
            return None
        path = self.result_path(job_id, claim_id).with_suffix(".progress.json")
        return json.loads(path.read_bytes()) if path.is_file() else None

    def duration_seconds(self, job_id, claim_id):
        progress = self.read_progress(job_id, claim_id)
        if (
            not progress
            or "finished_at" not in progress
            or "started_at" not in progress
        ):
            return None
        return max(0, int(progress["finished_at"] - progress["started_at"]))

    def write_review_alerts(
        self, job_id: UUID, claim_id: UUID, alerts: tuple[str, ...]
    ) -> None:
        path = self.result_path(job_id, claim_id).with_suffix(".alerts.json")
        self._write(path, json.dumps(alerts, ensure_ascii=False).encode())

    def read_review_alerts(self, job_id: UUID, claim_id: UUID) -> tuple[str, ...]:
        path = self.result_path(job_id, claim_id).with_suffix(".alerts.json")
        return tuple(json.loads(path.read_bytes())) if path.is_file() else ()

    @staticmethod
    def _write(path: Path, content: bytes | BinaryIO) -> None:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary_path = None
        try:
            with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
                temporary_path = Path(temporary.name)
                if isinstance(content, bytes):
                    temporary.write(content)
                else:
                    copyfileobj(content, temporary, length=1024 * 1024)
            temporary_path.replace(path)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
