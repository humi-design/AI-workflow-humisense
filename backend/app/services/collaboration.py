"""Conversation, document and knowledge services."""

from __future__ import annotations

import hashlib
import html
import io
import re
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_ROOT, Settings, get_settings
from app.core.errors import (
    BadRequestError,
    NotFoundError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)
from app.models.collaboration import Conversation, Document, KnowledgeRecord, Message
from app.models.enums import DocumentStatus
from app.repositories.base import utcnow
from app.repositories.collaboration import (
    ConversationRepository,
    DocumentRepository,
    KnowledgeRecordRepository,
    MessageRepository,
)
from app.schemas.collaboration import (
    ConversationCreate,
    DocumentCreate,
    DocumentUpdate,
    KnowledgeRecordCreate,
    KnowledgeRecordUpdate,
    MessageCreate,
)
from app.services.validation import (
    require_document,
    require_employee,
    require_task,
    require_user,
    require_work_item,
)

_COMPANION_SURFACE = "companion"


class ConversationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = ConversationRepository(session)
        self.messages = MessageRepository(session)

    async def create(
        self,
        *,
        organization_id: str,
        payload: ConversationCreate,
        created_by_user_id: str,
        allow_companion: bool = False,
    ) -> Conversation:
        if payload.metadata_json.get("surface") == _COMPANION_SURFACE and not allow_companion:
            raise BadRequestError("Use the companion API to create a companion conversation.")
        await require_user(
            self.session, organization_id=organization_id, user_id=created_by_user_id
        )
        await require_task(self.session, organization_id=organization_id, task_id=payload.task_id)
        await require_employee(
            self.session,
            organization_id=organization_id,
            employee_id=payload.employee_id,
        )
        return await self.repo.add(
            Conversation(
                organization_id=organization_id,
                created_by_user_id=created_by_user_id,
                **payload.model_dump(),
            )
        )

    async def list(
        self, *, organization_id: str, limit: int = 50, offset: int = 0
    ) -> list[Conversation]:
        return await self.repo.list_non_companion(
            organization_id=organization_id, limit=limit, offset=offset
        )

    async def _get(
        self,
        *,
        organization_id: str,
        conversation_id: str,
        allow_companion: bool = False,
    ) -> Conversation:
        conversation = await self.repo.get(
            organization_id=organization_id, entity_id=conversation_id
        )
        if conversation is None:
            raise NotFoundError("The conversation was not found.")
        surface = (conversation.metadata_json or {}).get("surface")
        if surface == _COMPANION_SURFACE and not allow_companion:
            raise NotFoundError("The conversation was not found.")
        return conversation

    async def get_or_404(self, *, organization_id: str, conversation_id: str) -> Conversation:
        return await self._get(organization_id=organization_id, conversation_id=conversation_id)

    async def add_message(
        self,
        *,
        organization_id: str,
        conversation_id: str,
        payload: MessageCreate,
        sender_user_id: str | None,
        allow_companion: bool = False,
    ) -> Message:
        conversation = await self._get(
            organization_id=organization_id,
            conversation_id=conversation_id,
            allow_companion=allow_companion,
        )
        if sender_user_id is not None:
            await require_user(
                self.session, organization_id=organization_id, user_id=sender_user_id
            )
        sequence = await self.messages.next_sequence(
            organization_id=organization_id, conversation_id=conversation_id
        )
        message = await self.messages.add(
            Message(
                organization_id=organization_id,
                conversation_id=conversation_id,
                sender_user_id=sender_user_id,
                sequence=sequence,
                role=payload.role,
                content=payload.content,
                token_count=payload.token_count,
                metadata_json=payload.metadata_json,
            )
        )
        conversation.last_message_at = utcnow()
        await self.session.flush()
        await self.session.refresh(conversation)
        return message

    async def list_messages(
        self,
        *,
        organization_id: str,
        conversation_id: str,
        allow_companion: bool = False,
    ) -> list[Message]:
        await self._get(
            organization_id=organization_id,
            conversation_id=conversation_id,
            allow_companion=allow_companion,
        )
        return await self.messages.list_for_conversation(
            organization_id=organization_id, conversation_id=conversation_id
        )


_DOCUMENT_TYPES: dict[str, tuple[str, str | None]] = {
    "application/pdf": (".pdf", "pdf"),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": (
        ".docx",
        "zip",
    ),
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": (
        ".xlsx",
        "zip",
    ),
    "text/csv": (".csv", "text"),
    "text/plain": (".txt", "text"),
    "image/png": (".png", "png"),
    "image/jpeg": (".jpg", "jpeg"),
}


def _validate_upload(
    data: bytes, filename: str, content_type: str | None, settings: Settings
) -> tuple[str, str]:
    if not data:
        raise BadRequestError("The uploaded document is empty.")
    if len(data) > settings.document_max_bytes:
        raise PayloadTooLargeError(
            f"The document exceeds the {settings.document_max_bytes} byte limit."
        )
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime not in settings.document_allowed_mime_types or mime not in _DOCUMENT_TYPES:
        raise UnsupportedMediaTypeError("This document type is not allowed.")
    extension, magic = _DOCUMENT_TYPES[mime]
    if not filename.lower().endswith(extension):
        raise BadRequestError(f"The filename must use the {extension} extension.")
    if magic == "pdf" and not data.startswith(b"%PDF"):
        raise BadRequestError("The file is not a valid PDF.")
    if magic == "zip" and not data.startswith(b"PK"):
        raise BadRequestError("The file is not a valid Office document.")
    if magic == "png" and not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise BadRequestError("The file is not a valid PNG image.")
    if magic == "jpeg" and not data.startswith(b"\xff\xd8\xff"):
        raise BadRequestError("The file is not a valid JPEG image.")
    if magic == "text" and b"\x00" in data[:4096]:
        raise BadRequestError("The file does not look like text.")
    return mime, extension


def _extract_text(data: bytes, mime: str) -> tuple[str | None, str]:
    if mime in {"text/csv", "text/plain"}:
        try:
            return data.decode("utf-8-sig")[:200_000], "extracted"
        except UnicodeDecodeError:
            return None, "failed"
    if mime == "application/pdf":
        try:
            from pypdf import PdfReader
        except ImportError:  # pragma: no cover - dependency is declared
            return None, "dependency_missing"
        try:
            reader = PdfReader(io.BytesIO(data))
            pages = [(page.extract_text() or "").strip() for page in reader.pages[:200]]
            text = "\n\n".join(
                f"[page {index + 1}]\n{page}" for index, page in enumerate(pages) if page
            )
            return text[:200_000] or None, "extracted" if text else "empty"
        except Exception:  # noqa: BLE001 - malformed documents must not break upload
            return None, "failed"
    if mime == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                raw = archive.read("word/document.xml").decode("utf-8", errors="ignore")
            text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
            text = re.sub(r"\s+", " ", text).strip()
            return text[:200_000] or None, "extracted" if text else "empty"
        except (KeyError, zipfile.BadZipFile, OSError):
            return None, "failed"
    if mime == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
        try:
            namespace = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                shared: list[str] = []
                if "xl/sharedStrings.xml" in archive.namelist():
                    root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
                    for item in root.findall(f"{namespace}si"):
                        shared.append(
                            "".join(node.text or "" for node in item.iter(f"{namespace}t"))
                        )
                sheet_names = [
                    name for name in archive.namelist() if name.startswith("xl/worksheets/sheet")
                ]
                lines: list[str] = []
                for sheet_name in sorted(sheet_names)[:20]:
                    root = ElementTree.fromstring(archive.read(sheet_name))
                    for row in root.iter(f"{namespace}row"):
                        values: list[str] = []
                        for cell in row.findall(f"{namespace}c"):
                            kind = cell.get("t")
                            value_node = cell.find(f"{namespace}v")
                            inline = cell.find(f"{namespace}is")
                            value = ""
                            if kind == "s" and value_node is not None and value_node.text:
                                index = int(value_node.text)
                                value = shared[index] if index < len(shared) else ""
                            elif kind == "inlineStr" and inline is not None:
                                value = "".join(
                                    node.text or "" for node in inline.iter(f"{namespace}t")
                                )
                            elif value_node is not None and value_node.text:
                                value = value_node.text
                            values.append(value)
                        if any(values):
                            lines.append("\t".join(values))
                text = "\n".join(lines).strip()
            return text[:200_000] or None, "extracted" if text else "empty"
        except (KeyError, ValueError, zipfile.BadZipFile, OSError, ElementTree.ParseError):
            return None, "failed"
    return None, "not_extracted"


class DocumentService:
    def __init__(self, session: AsyncSession, *, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.repo = DocumentRepository(session)
        root = Path(self.settings.document_storage_path)
        self.storage_root = (root if root.is_absolute() else BACKEND_ROOT / root).resolve()
        self.storage_root.mkdir(parents=True, exist_ok=True)

    def _write(
        self,
        *,
        organization_id: str,
        document_id: str,
        version: int,
        data: bytes,
        extension: str,
    ) -> str:
        relative = f"{organization_id}/{document_id}/v{version}{extension}"
        target = (self.storage_root / relative).resolve()
        if self.storage_root not in target.parents:
            raise BadRequestError("The document storage path is invalid.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return relative

    def _version_entry(
        self,
        *,
        version: int,
        storage_key: str,
        checksum: str,
        data: bytes,
        mime: str,
        filename: str,
        uploaded_by_user_id: str | None,
    ) -> dict[str, object]:
        return {
            "version": version,
            "storage_key": storage_key,
            "checksum": checksum,
            "size_bytes": len(data),
            "mime_type": mime,
            "original_filename": filename,
            "uploaded_at": datetime.now(UTC).isoformat(),
            "uploaded_by_user_id": uploaded_by_user_id,
        }

    async def upload(
        self,
        *,
        organization_id: str,
        data: bytes,
        filename: str,
        content_type: str | None,
        title: str | None,
        document_type: str,
        work_item_id: str | None,
        task_id: str | None,
        uploaded_by_user_id: str,
    ) -> Document:
        mime, extension = _validate_upload(data, filename, content_type, self.settings)
        await require_work_item(
            self.session, organization_id=organization_id, work_item_id=work_item_id
        )
        await require_task(self.session, organization_id=organization_id, task_id=task_id)
        document_id = str(uuid.uuid4())
        checksum = hashlib.sha256(data).hexdigest()
        storage_key = self._write(
            organization_id=organization_id,
            document_id=document_id,
            version=1,
            data=data,
            extension=extension,
        )
        extracted_text, extraction_status = _extract_text(data, mime)
        version = self._version_entry(
            version=1,
            storage_key=storage_key,
            checksum=checksum,
            data=data,
            mime=mime,
            filename=filename,
            uploaded_by_user_id=uploaded_by_user_id,
        )
        document = Document(
            id=document_id,
            organization_id=organization_id,
            title=title or Path(filename).stem[:255],
            document_type=document_type,
            source="upload",
            source_record_id=f"upload-{document_id}",
            mime_type=mime,
            storage_key=storage_key,
            checksum=checksum,
            size_bytes=len(data),
            status=DocumentStatus.AVAILABLE,
            work_item_id=work_item_id,
            task_id=task_id,
            metadata_json={
                "version": 1,
                "original_filename": filename,
                "versions": [version],
                "extraction_status": extraction_status,
                "searchable": extracted_text is not None,
                "extracted_text": extracted_text,
                "simulated": False,
            },
        )
        return await self.repo.add(document)

    async def upload_version(
        self,
        *,
        organization_id: str,
        document_id: str,
        data: bytes,
        filename: str,
        content_type: str | None,
        uploaded_by_user_id: str,
    ) -> Document:
        document = await self.get_or_404(organization_id=organization_id, document_id=document_id)
        mime, extension = _validate_upload(data, filename, content_type, self.settings)
        metadata = dict(document.metadata_json or {})
        versions = list(metadata.get("versions") or [])
        next_version = int(metadata.get("version") or 1) + 1
        checksum = hashlib.sha256(data).hexdigest()
        storage_key = self._write(
            organization_id=organization_id,
            document_id=document_id,
            version=next_version,
            data=data,
            extension=extension,
        )
        extracted_text, extraction_status = _extract_text(data, mime)
        versions.append(
            self._version_entry(
                version=next_version,
                storage_key=storage_key,
                checksum=checksum,
                data=data,
                mime=mime,
                filename=filename,
                uploaded_by_user_id=uploaded_by_user_id,
            )
        )
        metadata.update(
            {
                "version": next_version,
                "original_filename": filename,
                "versions": versions,
                "extraction_status": extraction_status,
                "searchable": extracted_text is not None,
                "extracted_text": extracted_text,
            }
        )
        return await self.repo.update(
            document,
            {
                "mime_type": mime,
                "storage_key": storage_key,
                "checksum": checksum,
                "size_bytes": len(data),
                "status": DocumentStatus.AVAILABLE,
                "metadata_json": metadata,
            },
        )

    def resolve_download(
        self, document: Document, *, version: int | None = None
    ) -> tuple[Path, str, str]:
        metadata = document.metadata_json or {}
        versions = metadata.get("versions") or []
        selected = None
        if version is not None:
            selected = next(
                (item for item in versions if int(item.get("version", 0)) == version),
                None,
            )
            if selected is None:
                raise NotFoundError("The document version was not found.")
        storage_key = selected.get("storage_key") if selected else document.storage_key
        if not storage_key:
            raise NotFoundError("The document has no stored file.")
        target = (self.storage_root / storage_key).resolve()
        if self.storage_root not in target.parents or not target.is_file():
            raise NotFoundError("The document file was not found.")
        media_type = (
            selected.get("mime_type")
            if selected
            else document.mime_type or "application/octet-stream"
        )
        return (
            target,
            str(media_type),
            str(
                selected.get("original_filename")
                if selected
                else metadata.get("original_filename") or document.title
            ),
        )

    async def update(
        self,
        *,
        organization_id: str,
        document_id: str,
        payload: DocumentUpdate,
    ) -> Document:
        document = await self.get_or_404(organization_id=organization_id, document_id=document_id)
        await require_work_item(
            self.session,
            organization_id=organization_id,
            work_item_id=payload.work_item_id,
        )
        await require_task(self.session, organization_id=organization_id, task_id=payload.task_id)
        values = payload.model_dump(exclude_unset=True)
        if "metadata_json" in values and values["metadata_json"] is not None:
            values["metadata_json"] = {
                **(document.metadata_json or {}),
                **values["metadata_json"],
            }
        return await self.repo.update(document, values)

    async def delete(self, *, organization_id: str, document_id: str) -> None:
        document = await self.get_or_404(organization_id=organization_id, document_id=document_id)
        await self.repo.soft_delete(document)

    async def create(self, *, organization_id: str, payload: DocumentCreate) -> Document:
        await require_work_item(
            self.session,
            organization_id=organization_id,
            work_item_id=payload.work_item_id,
        )
        await require_task(self.session, organization_id=organization_id, task_id=payload.task_id)
        return await self.repo.add(
            Document(organization_id=organization_id, **payload.model_dump())
        )

    async def list(
        self,
        *,
        organization_id: str,
        query: str | None = None,
        document_type: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Document]:
        return await self.repo.search(
            organization_id=organization_id,
            query=query,
            document_type=document_type,
            status=status,
            limit=limit,
            offset=offset,
        )

    async def get_or_404(self, *, organization_id: str, document_id: str) -> Document:
        document = await self.repo.get(organization_id=organization_id, entity_id=document_id)
        if document is None:
            raise NotFoundError("The document was not found.")
        return document


class KnowledgeService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = KnowledgeRecordRepository(session)

    async def create(
        self, *, organization_id: str, payload: KnowledgeRecordCreate
    ) -> KnowledgeRecord:
        await require_document(
            self.session,
            organization_id=organization_id,
            document_id=payload.document_id,
        )
        await require_work_item(
            self.session,
            organization_id=organization_id,
            work_item_id=payload.work_item_id,
        )
        await require_task(self.session, organization_id=organization_id, task_id=payload.task_id)
        return await self.repo.add(
            KnowledgeRecord(organization_id=organization_id, **payload.model_dump())
        )

    async def list(
        self,
        *,
        organization_id: str,
        query: str | None = None,
        knowledge_type: str | None = None,
        status: str | None = None,
        tag: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[KnowledgeRecord]:
        return await self.repo.search(
            organization_id=organization_id,
            query=query,
            knowledge_type=knowledge_type,
            status=status,
            tag=tag,
            limit=limit,
            offset=offset,
        )

    async def update(
        self,
        *,
        organization_id: str,
        record_id: str,
        payload: KnowledgeRecordUpdate,
    ) -> KnowledgeRecord:
        record = await self.get_or_404(organization_id=organization_id, record_id=record_id)
        await require_document(
            self.session,
            organization_id=organization_id,
            document_id=payload.document_id,
        )
        await require_work_item(
            self.session,
            organization_id=organization_id,
            work_item_id=payload.work_item_id,
        )
        await require_task(self.session, organization_id=organization_id, task_id=payload.task_id)
        values = payload.model_dump(exclude_unset=True)
        if values.get("content") is not None or values.get("title") is not None:
            values["version"] = record.version + 1
        return await self.repo.update(record, values)

    async def delete(self, *, organization_id: str, record_id: str) -> None:
        record = await self.get_or_404(organization_id=organization_id, record_id=record_id)
        await self.repo.soft_delete(record)

    async def get_or_404(self, *, organization_id: str, record_id: str) -> KnowledgeRecord:
        record = await self.repo.get(organization_id=organization_id, entity_id=record_id)
        if record is None:
            raise NotFoundError("The knowledge record was not found.")
        return record
