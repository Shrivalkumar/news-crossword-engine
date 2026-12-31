"""Builds web/index.html: one self-contained page to play the finals and replay each persona."""
import json
import sys
from pathlib import Path


def build_page(root: Path, out: Path = Path("web/index.html")) -> None:
    puzzles = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((root / "final").glob("final-*.json"))]
    if not puzzles:
        raise SystemExit("No final puzzles yet. Run: python3 -m crossword final")
    data = json.dumps(puzzles, ensure_ascii=False).replace("<", "\\u003c")
    out.write_text(Path("web/template.html").read_text(encoding="utf-8").replace("__PUZZLES__", data), encoding="utf-8")
    print(f"Wrote {out}")


if __name__ == "__main__":
    build_page(Path(sys.argv[1] if len(sys.argv) > 1 else "runs/main"))
