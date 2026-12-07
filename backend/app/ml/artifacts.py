"""Controlled model artifact storage with SHA-256 verification."""

from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path
from typing import Any

import joblib

from app.core.config import Settings
from app.core.errors import BadRequestError, NotFoundError
from app.ml.contracts import ModelArtifact

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_segment(value: str) -> str:
    cleaned = _SAFE.sub("-", value).strip(".-")
    if not cleaned:
        raise BadRequestError("The artifact name is invalid.")
    return cleaned[:120]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class ArtifactStore:
    def __init__(self, settings: Settings) -> None:
        self.base = Path(settings.ml_artifact_path).resolve()
        self.base.mkdir(parents=True, exist_ok=True)

    def _path(self, relative_path: str) -> Path:
        candidate = (self.base / relative_path).resolve()
        if candidate != self.base and self.base not in candidate.parents:
            raise BadRequestError("The artifact path is outside the configured storage root.")
        return candidate

    def save_bytes(
        self,
        *,
        organization_id: str,
        model_name: str,
        version: str,
        data: bytes,
        extension: str = ".joblib",
    ) -> ModelArtifact:
        relative = (
            Path(_safe_segment(organization_id))
            / _safe_segment(model_name)
            / f"{_safe_segment(version)}{extension}"
        )
        path = self._path(str(relative))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        checksum = sha256_bytes(data)
        return ModelArtifact(path=str(relative), checksum_sha256=checksum, size_bytes=len(data))

    def save_joblib(
        self,
        *,
        organization_id: str,
        model_name: str,
        version: str,
        payload: Any,
    ) -> ModelArtifact:
        buffer = io.BytesIO()
        joblib.dump(payload, buffer)
        return self.save_bytes(
            organization_id=organization_id,
            model_name=model_name,
            version=version,
            data=buffer.getvalue(),
        )

    def verify(self, relative_path: str, expected_checksum: str) -> Path:
        path = self._path(relative_path)
        if not path.is_file():
            raise NotFoundError("The model artifact was not found.")
        actual = sha256_file(path)
        if not expected_checksum or actual != expected_checksum:
            raise BadRequestError("The model artifact checksum does not match the registry.")
        return path

    def load_joblib(self, relative_path: str, expected_checksum: str) -> Any:
        path = self.verify(relative_path, expected_checksum)
        return joblib.load(path)

    def delete(self, relative_path: str) -> None:
        path = self._path(relative_path)
        if path.is_file():
            path.unlink()
