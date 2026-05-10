import hashlib
import shutil
from dataclasses import dataclass
from pathlib import Path

from app.config import get_settings
from app.db import connect
from app.retrieval import build_index
from app.text_extractors import SUPPORTED_EXTENSIONS, TextUnit, extract_text_units


@dataclass
class IngestResult:
    filename: str
    document_id: int | None
    chunks_count: int
    skipped: bool = False
    error: str | None = None


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def chunk_units(units: list[TextUnit], chunk_size: int, overlap: int) -> list[TextUnit]:
    chunks: list[TextUnit] = []
    for unit in units:
        paragraphs = [part.strip() for part in unit.text.replace("\r\n", "\n").split("\n") if part.strip()]
        buffer = ""
        for paragraph in paragraphs:
            candidate = f"{buffer}\n{paragraph}".strip() if buffer else paragraph
            if len(candidate) <= chunk_size:
                buffer = candidate
                continue
            if buffer:
                chunks.extend(_split_long_text(buffer, chunk_size, overlap, unit))
            buffer = paragraph
        if buffer:
            chunks.extend(_split_long_text(buffer, chunk_size, overlap, unit))
    return [chunk for chunk in chunks if chunk.text.strip()]


def _split_long_text(text: str, chunk_size: int, overlap: int, unit: TextUnit) -> list[TextUnit]:
    if len(text) <= chunk_size:
        return [TextUnit(text=text, page=unit.page, section=unit.section)]
    chunks: list[TextUnit] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunks.append(TextUnit(text=text[start:end].strip(), page=unit.page, section=unit.section))
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def ingest_file(path: Path, copy_to_uploads: bool = False, rebuild: bool = True) -> IngestResult:
    settings = get_settings()
    path = path.resolve()
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return IngestResult(filename=path.name, document_id=None, chunks_count=0, skipped=True, error="不支持的文件类型")

    digest = file_hash(path)
    with connect() as conn:
        existing = conn.execute("SELECT id, chunks_count FROM documents WHERE content_hash = ?", (digest,)).fetchone()
        if existing:
            return IngestResult(filename=path.name, document_id=existing["id"], chunks_count=existing["chunks_count"], skipped=True)

    try:
        stored_path = path
        if copy_to_uploads:
            target = _unique_path(settings.upload_dir / path.name)
            shutil.copy2(path, target)
            stored_path = target

        units = extract_text_units(stored_path)
        chunks = chunk_units(units, settings.chunk_size, settings.chunk_overlap)
        if not chunks:
            raise ValueError("没有解析到可入库文本")

        with connect() as conn:
            cursor = conn.execute(
                "INSERT INTO documents (filename, stored_path, content_hash, status, chunks_count) VALUES (?, ?, ?, ?, ?)",
                (path.name, str(stored_path), digest, "ready", len(chunks)),
            )
            document_id = int(cursor.lastrowid)
            conn.executemany(
                """
                INSERT INTO chunks (document_id, chunk_index, text, source, page, section)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (document_id, index, chunk.text, path.name, chunk.page, chunk.section)
                    for index, chunk in enumerate(chunks)
                ],
            )
            conn.commit()
        if rebuild:
            build_index()
        return IngestResult(filename=path.name, document_id=document_id, chunks_count=len(chunks))
    except Exception as exc:  # noqa: BLE001
        return IngestResult(filename=path.name, document_id=None, chunks_count=0, error=str(exc))


def ingest_source_folder(rebuild: bool = True) -> list[IngestResult]:
    settings = get_settings()
    results: list[IngestResult] = []
    for path in sorted(settings.source_dir.rglob("*")):
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
            results.append(ingest_file(path, copy_to_uploads=False, rebuild=False))
    if rebuild:
        build_index()
    return results


def _unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    counter = 1
    while True:
        candidate = path.with_name(f"{stem}_{counter}{suffix}")
        if not candidate.exists():
            return candidate
        counter += 1
