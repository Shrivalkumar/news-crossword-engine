"""Builds web/index.html: one self-contained page to play the puzzles and replay each persona."""
import json
import sys
from pathlib import Path


def build_page(root: Path, out: Path = Path("web/index.html")) -> None:
    puzzles = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((root / "final").glob("final-*.json"))]
    if not puzzles:  # before the finals, show the training puzzles
        puzzles = [json.loads(p.read_text(encoding="utf-8"))["puzzle"] for p in sorted((root / "rounds").glob("round-*.json"))]
    if not puzzles:
        raise SystemExit("No puzzles yet. Run: python3 -m crossword train")
    data = json.dumps(puzzles, ensure_ascii=False).replace("<", "\\u003c")
    out.write_text(Path("web/template.html").read_text(encoding="utf-8").replace("__PUZZLES__", data), encoding="utf-8")
    print(f"Wrote {out}")


if __name__ == "__main__":
    build_page(Path(sys.argv[1] if len(sys.argv) > 1 else "runs/main"))
