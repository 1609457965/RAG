from app.ingestion import chunk_units
from app.text_extractors import TextUnit


def test_chunk_units_keeps_short_text_together() -> None:
    chunks = chunk_units([TextUnit("第一段\n第二段")], chunk_size=100, overlap=10)
    assert len(chunks) == 1
    assert "第一段" in chunks[0].text
    assert "第二段" in chunks[0].text


def test_chunk_units_splits_long_text() -> None:
    chunks = chunk_units([TextUnit("甲" * 260)], chunk_size=100, overlap=20)
    assert len(chunks) == 3
    assert all(len(chunk.text) <= 100 for chunk in chunks)
