from dataclasses import dataclass
from pathlib import Path

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer, CrossEncoder

from app.config import get_settings
from app.db import connect


@dataclass
class SearchResult:
    chunk_id: int
    document_id: int
    source: str
    text: str
    score: float
    page: str | None = None
    section: str | None = None


_embedding_model: SentenceTransformer | None = None
_reranker: CrossEncoder | None = None
_index: faiss.Index | None = None
_chunk_ids: list[int] | None = None


def _index_paths() -> tuple[Path, Path, Path]:
    settings = get_settings()
    return (
        settings.index_dir / "faiss.index",
        settings.index_dir / "chunk_ids.npy",
        settings.index_dir / "model_ready.sentinel",
    )


def _get_embedding_model() -> SentenceTransformer:
    global _embedding_model
    if _embedding_model is None:
        settings = get_settings()
        device = settings.embedding_device
        try:
            import torch
            if device == "cuda" and not torch.cuda.is_available():
                device = "cpu"
        except Exception:
            device = "cpu"
        _embedding_model = SentenceTransformer(settings.embedding_model, device=device, local_files_only=True)
    return _embedding_model


_QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："

_LISTING_PATTERNS = ["有哪些人", "有哪些", "哪些是", "列出", "所有"]


def _keyword_pattern(query: str) -> str | None:
    """Extract a keyword for SQL LIKE search for listing-type queries."""
    import re
    # "姓X的" → surname
    m = re.search(r"姓\s*(\w{1,4})\s*的", query)
    if m:
        return m.group(1)
    # "会X的有哪些人" / "懂X的有哪些人" → skill listing (before generic)
    m = re.search(r"[会懂]([\w一-鿿]{1,10})的有哪些人", query)
    if m:
        return m.group(1)
    # "X有哪些人" → extract X (specific subject)
    m = re.search(r"(\S{1,8})有哪些人", query)
    if m and m.group(1) not in {"哪些", "什么", "怎么"}:
        return m.group(1)
    # Generic listing pattern
    for pat in _LISTING_PATTERNS:
        if pat in query:
            prefix = query[: query.index(pat)]
            if prefix:
                words = re.findall(r"[\w一-鿿]{1,8}", prefix)
                if words:
                    return words[-1]
            return None
    return None


def _get_reranker() -> CrossEncoder:
    global _reranker
    if _reranker is None:
        _reranker = CrossEncoder("BAAI/bge-reranker-base", device="cpu", local_files_only=True)
    return _reranker


def build_index() -> int:
    global _index, _chunk_ids
    index_path, chunk_ids_path, sentinel_path = _index_paths()

    with connect() as conn:
        rows = conn.execute("SELECT id, text FROM chunks ORDER BY id ASC").fetchall()

    if not rows:
        for path in [index_path, chunk_ids_path, sentinel_path]:
            if path.exists():
                path.unlink()
        return 0

    model = _get_embedding_model()
    texts = [row["text"] for row in rows]
    ids = [row["id"] for row in rows]

    embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=True)
    embeddings = np.asarray(embeddings, dtype=np.float32)

    dim = embeddings.shape[1]
    index = faiss.IndexFlatIP(dim)
    index.add(embeddings)

    index_path.parent.mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, str(index_path))
    np.save(chunk_ids_path, np.array(ids, dtype=np.int64))
    sentinel_path.touch()

    _index = index
    _chunk_ids = ids
    return len(ids)


def _load_index() -> tuple[faiss.Index, list[int]]:
    global _index, _chunk_ids
    if _index is not None and _chunk_ids is not None:
        return _index, _chunk_ids

    index_path, chunk_ids_path, sentinel_path = _index_paths()
    if not sentinel_path.exists():
        build_index()

    if not index_path.exists():
        return _fallback_search_index()

    _index = faiss.read_index(str(index_path))
    _chunk_ids = np.load(chunk_ids_path).tolist()
    return _index, _chunk_ids


def _fallback_search_index() -> tuple[faiss.Index, list[int]]:
    with connect() as conn:
        rows = conn.execute("SELECT id FROM chunks ORDER BY id ASC").fetchall()
    idx = faiss.IndexFlatIP(1)
    return idx, [row["id"] for row in rows]


def _looks_like_person(text: str) -> bool:
    """Check if chunk text appears to contain personal information."""
    import re as _re3
    return bool(
        _re3.search(r"[一-鿿]{2,4}[：:]\s*\d{11}", text)
        or _re3.search(r"[\w.-]+@[\w-]+\.(?:com|cn|net|org|edu|qq|163|gmail|hotmail)", text)
        or _re3.search(r"##\s*(求职|教育|实习|项目|技能)", text)
        or _re3.search(r"\d{4}\.\d{2}\s*[-–]\s*\d{4}\.\d{2}", text)
    )


def _doc_has_person_data(chunk_id: int) -> bool:
    """Check if any chunk in the same document looks like personal data."""
    with connect() as conn:
        row = conn.execute("SELECT document_id FROM chunks WHERE id = ?", (chunk_id,)).fetchone()
        if not row:
            return False
        doc_chunks = conn.execute(
            "SELECT text FROM chunks WHERE document_id = ? LIMIT 20",
            (row["document_id"],),
        ).fetchall()
    for c in doc_chunks:
        if _looks_like_person(c["text"]):
            return True
    return False


def search(query: str, top_k: int = 5, min_score: float = 0.0) -> list[SearchResult]:
    model = _get_embedding_model()
    index, chunk_ids = _load_index()

    if not chunk_ids:
        return []

    query_with_instr = f"{_QUERY_INSTRUCTION}{query}"
    query_embedding = model.encode([query_with_instr], normalize_embeddings=True, show_progress_bar=False)
    query_embedding = np.asarray(query_embedding, dtype=np.float32)

    # Detect listing query
    kw_pattern = _keyword_pattern(query)
    is_listing_query = bool(kw_pattern)

    # Stage 1: recall candidates
    if is_listing_query:
        import re as _re
        _surname_re = _re.compile(rf"(?:^|[\s,，、。；;：:#\-—]){kw_pattern}[一-鿿]{{1,2}}")
        candidate_ids = []
        seen = set()
        with connect() as conn:
            kw_rows = conn.execute(
                "SELECT id, text FROM chunks WHERE text LIKE ?",
                (f"%{kw_pattern}%",),
            ).fetchall()
            surname = [(r["id"], r["text"]) for r in kw_rows if _surname_re.search(r["text"])]
            other = [(r["id"], r["text"]) for r in kw_rows if not _surname_re.search(r["text"])]
            for cid, _ in surname + other:
                if cid not in seen:
                    seen.add(cid)
                    candidate_ids.append(cid)
        # Supplement with FAISS top 50
        scores, indices = index.search(query_embedding, min(50, len(chunk_ids)))
        for score, idx in zip(scores[0], indices[0]):
            cid = int(chunk_ids[idx])
            if cid not in seen:
                seen.add(cid)
                candidate_ids.append(cid)
    else:
        recall_k = min(80, len(chunk_ids))
        scores, indices = index.search(query_embedding, recall_k)
        candidate_ids = []
        seen = set()
        for score, idx in zip(scores[0], indices[0]):
            cid = int(chunk_ids[idx])
            if cid not in seen:
                seen.add(cid)
                candidate_ids.append(cid)
        if kw_pattern:
            with connect() as conn:
                kw_rows = conn.execute(
                    "SELECT id FROM chunks WHERE text LIKE ?",
                    (f"%{kw_pattern}%",),
                ).fetchall()
                for row in kw_rows:
                    if row["id"] not in seen:
                        seen.add(row["id"])
                        candidate_ids.append(row["id"])

    if not candidate_ids:
        return []

    candidate_ids = candidate_ids[:500]

    # Fetch candidate texts
    placeholders = ",".join("?" for _ in candidate_ids)
    with connect() as conn:
        rows = conn.execute(
            f"""
            SELECT chunks.id, chunks.document_id, chunks.text, chunks.source, chunks.page, chunks.section
            FROM chunks
            WHERE chunks.id IN ({placeholders})
            """,
            candidate_ids,
        ).fetchall()
    row_by_id = {row["id"]: row for row in rows}

    # Stage 2: Rank candidates
    if is_listing_query:
        # Listing query: keyword match primary, FAISS as tiebreaker
        import re as _re2
        _faiss_map: dict[int, float] = {}
        _scores, _indices = index.search(query_embedding, min(200, len(chunk_ids)))
        for _s, _i in zip(_scores[0], _indices[0]):
            _faiss_map[int(chunk_ids[_i])] = float(_s)
        scored = []
        for cid in candidate_ids:
            row = row_by_id.get(cid)
            if not row:
                continue
            txt = row["text"]
            keyword_hits = txt.count(kw_pattern) if kw_pattern else 0
            faiss_s = _faiss_map.get(cid, 0.0)
            if keyword_hits > 0:
                score = 0.78 + faiss_s * 0.30 + min(keyword_hits - 1, 5) * 0.008
                # For "people" queries, boost chunks from personal documents
                if any(pat in query for pat in ("人", "谁")) and _doc_has_person_data(cid):
                    score += 0.12
            else:
                score = 0.40 + faiss_s * 0.30
            scored.append((cid, min(score, 0.999)))
        scored.sort(key=lambda x: x[1], reverse=True)
    else:
        # Normal: Cross-encoder rerank
        reranker = _get_reranker()
        pairs = [(query, row_by_id[cid]["text"]) for cid in candidate_ids if cid in row_by_id]
        valid_ids = [cid for cid in candidate_ids if cid in row_by_id]
        if pairs:
            raw = reranker.predict(pairs)
            if hasattr(raw, "tolist"):
                raw = raw.tolist()
            if not isinstance(raw, list):
                raw = [raw]
            scored = sorted(zip(valid_ids, [float(s) for s in raw]), key=lambda x: x[1], reverse=True)
        else:
            scored = []

    results: list[SearchResult] = []
    for chunk_id, score in scored:
        if score < min_score:
            continue
        row = row_by_id.get(chunk_id)
        if not row:
            continue
        results.append(
            SearchResult(
                chunk_id=chunk_id,
                document_id=row["document_id"],
                source=row["source"],
                text=row["text"],
                page=row["page"],
                section=row["section"],
                score=round(score, 4),
            )
        )
        if len(results) >= top_k:
            break

    return results
