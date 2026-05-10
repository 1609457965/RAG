import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import init_db
from app.ingestion import ingest_source_folder


def main() -> None:
    init_db()
    results = ingest_source_folder(rebuild=True)
    for result in results:
        if result.error:
            print(f"[失败] {result.filename}: {result.error}")
        elif result.skipped:
            print(f"[跳过] {result.filename}: 已存在或不支持")
        else:
            print(f"[完成] {result.filename}: {result.chunks_count} 个片段")


if __name__ == "__main__":
    main()
