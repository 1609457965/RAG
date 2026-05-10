import argparse
import re
import time
from pathlib import Path

import httpx


DATASET_ID = "0xDing/wikipedia-cn-20230720-filtered"
ROWS_API = "https://datasets-server.huggingface.co/rows"


def safe_title(text: str, row_idx: int) -> str:
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    first_line = re.sub(r"[\\/:*?\"<>|]+", "_", first_line)
    first_line = re.sub(r"\s+", "_", first_line).strip("._")
    if not first_line:
        first_line = "article"
    return f"wiki_{row_idx:06d}_{first_line[:48]}.md"


def write_article(target: Path, row_idx: int, completion: str, source: str) -> Path:
    filename = safe_title(completion, row_idx)
    output = target / filename
    body = completion.strip()
    first_line = next((line.strip() for line in body.splitlines() if line.strip()), f"条目 {row_idx}")
    output.write_text(
        f"# {first_line}\n\n"
        f"来源数据集：{DATASET_ID}\n\n"
        f"原始来源：{source}\n\n"
        f"行号：{row_idx}\n\n"
        f"---\n\n"
        f"{body}\n",
        encoding="utf-8",
    )
    return output


def fetch_rows(offset: int, length: int, retries: int = 5) -> dict:
    params = {
        "dataset": DATASET_ID,
        "config": "default",
        "split": "train",
        "offset": offset,
        "length": length,
    }
    with httpx.Client(timeout=60) as client:
        for attempt in range(1, retries + 1):
            try:
                response = client.get(ROWS_API, params=params)
                response.raise_for_status()
                return response.json()
            except httpx.HTTPError:
                if attempt == retries:
                    raise
                time.sleep(2 * attempt)
    raise RuntimeError("unreachable")


def download_subset(target: Path, limit: int, offset: int, batch_size: int) -> int:
    target.mkdir(parents=True, exist_ok=True)
    written = 0
    current = offset
    while written < limit:
        length = min(batch_size, limit - written)
        data = fetch_rows(current, length)
        rows = data.get("rows", [])
        if not rows:
            break
        for item in rows:
            row_idx = int(item["row_idx"])
            row = item["row"]
            completion = str(row.get("completion", "")).strip()
            source = str(row.get("source", "")).strip()
            if completion:
                write_article(target, row_idx, completion, source)
                written += 1
        current += len(rows)
        print(f"Downloaded {written}/{limit} articles...")
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description="Download a subset of 0xDing/wikipedia-cn-20230720-filtered as Markdown.")
    parser.add_argument("--target", default="data/documents/wikipedia-cn-20230720-filtered", help="Output directory.")
    parser.add_argument("--limit", type=int, default=1000, help="Number of rows to download.")
    parser.add_argument("--offset", type=int, default=0, help="Dataset row offset.")
    parser.add_argument("--batch-size", type=int, default=100, help="Rows per API request.")
    args = parser.parse_args()

    count = download_subset(Path(args.target), args.limit, args.offset, args.batch_size)
    print(f"Saved {count} articles to {args.target}")


if __name__ == "__main__":
    main()
