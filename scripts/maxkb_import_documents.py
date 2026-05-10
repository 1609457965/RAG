import argparse
import sys
from pathlib import Path

import httpx


SUPPORTED = {".md", ".txt", ".pdf", ".docx", ".html", ".xls", ".xlsx", ".csv", ".zip"}


def login(base_url: str, username: str, password: str) -> str:
    response = httpx.post(
        f"{base_url}/admin/api/user/login",
        json={"username": username, "password": password},
        timeout=30,
    )
    response.raise_for_status()
    data = response.json()
    if data.get("code") != 200:
        raise RuntimeError(data)
    return data["data"]["token"]


def iter_files(source: Path, limit: int | None = None) -> list[Path]:
    files = [path for path in sorted(source.rglob("*")) if path.is_file() and path.suffix.lower() in SUPPORTED]
    return files[:limit] if limit else files


def chunks(items: list[Path], size: int):
    for index in range(0, len(items), size):
        yield items[index : index + size]


def split_files(base_url: str, token: str, knowledge_id: str, files: list[Path], limit: int, with_filter: bool):
    multipart = []
    handles = []
    try:
        for path in files:
            handle = path.open("rb")
            handles.append(handle)
            multipart.append(("file", (path.name, handle, "application/octet-stream")))
        data = {"limit": str(limit), "with_filter": str(with_filter).lower()}
        response = httpx.post(
            f"{base_url}/admin/api/workspace/default/knowledge/{knowledge_id}/document/split",
            headers={"AUTHORIZATION": f"Bearer {token}"},
            files=multipart,
            data=data,
            timeout=60 * 60,
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") != 200:
            raise RuntimeError(payload)
        return payload["data"]
    finally:
        for handle in handles:
            handle.close()


def create_documents(base_url: str, token: str, knowledge_id: str, documents: list[dict]):
    documents = [
        {
            **document,
            "paragraphs": document.get("paragraphs", document.get("content", [])),
        }
        for document in documents
    ]
    for document in documents:
        document.pop("content", None)
    response = httpx.put(
        f"{base_url}/admin/api/workspace/default/knowledge/{knowledge_id}/document/batch_create",
        headers={"AUTHORIZATION": f"Bearer {token}"},
        json=documents,
        timeout=60 * 10,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("code") != 200:
        raise RuntimeError(payload)
    return payload["data"]


def import_documents(
    base_url: str,
    token: str,
    knowledge_id: str,
    source: Path,
    batch_size: int,
    limit: int,
    chunk_limit: int,
    with_filter: bool,
) -> int:
    files = iter_files(source, limit)
    total = 0
    for batch_no, batch in enumerate(chunks(files, batch_size), start=1):
        print(f"Batch {batch_no}: splitting {len(batch)} files...")
        documents = split_files(base_url, token, knowledge_id, batch, chunk_limit, with_filter)
        print(f"Batch {batch_no}: creating {len(documents)} documents...")
        create_documents(base_url, token, knowledge_id, documents)
        total += len(documents)
        print(f"Batch {batch_no}: imported, total {total}")
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description="Import local documents into a MaxKB knowledge base.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default="MaxKB@123..")
    parser.add_argument("--knowledge-id", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--limit", type=int, default=0, help="Maximum files to import. 0 means all.")
    parser.add_argument("--chunk-limit", type=int, default=4096, help="MaxKB segment length.")
    parser.add_argument("--no-filter", action="store_true")
    args = parser.parse_args()

    token = login(args.base_url.rstrip("/"), args.username, args.password)
    count = import_documents(
        args.base_url.rstrip("/"),
        token,
        args.knowledge_id,
        Path(args.source),
        args.batch_size,
        args.limit or None,
        args.chunk_limit,
        not args.no_filter,
    )
    print(f"Imported {count} documents.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
