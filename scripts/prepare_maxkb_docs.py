import argparse
import shutil
from pathlib import Path


def copy_markdown_files(source: Path, target: Path) -> int:
    if not source.exists():
        raise FileNotFoundError(f"MaxKB docs directory not found: {source}")
    target.mkdir(parents=True, exist_ok=True)
    count = 0
    for path in source.rglob("*.md"):
        relative = path.relative_to(source)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
        count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="Copy MaxKB-docs Markdown files into the local RAG source directory.")
    parser.add_argument("--source", default="external/MaxKB-docs/docs", help="Path to MaxKB-docs docs directory.")
    parser.add_argument("--target", default="data/documents/maxkb-docs", help="Target directory under data/documents.")
    args = parser.parse_args()

    count = copy_markdown_files(Path(args.source), Path(args.target))
    print(f"Copied {count} MaxKB Markdown files to {args.target}")


if __name__ == "__main__":
    main()
