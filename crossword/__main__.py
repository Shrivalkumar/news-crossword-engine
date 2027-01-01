"""python3 -m crossword train | final | untrained | compare | all"""
import argparse
from datetime import date
from pathlib import Path

from . import engine
from .llm import LLM, LLMError, LLMQuotaExhausted
from .news import NewsError
from .player import Player


def main() -> None:
    ap = argparse.ArgumentParser(prog="crossword", description="A news crossword engine that learns from its player.")
    ap.add_argument("command", choices=["train", "final", "untrained", "compare", "all"])
    ap.add_argument("--submit-date", type=date.fromisoformat, default=date.today(),
                    help="finals use the 3 days before this; training uses the 5 days before those")
    ap.add_argument("--train-days", nargs="+", metavar="DAY", help="use these training days instead")
    ap.add_argument("--final-days", nargs="+", metavar="DAY", help="use these final days instead; never days seen in training")
    ap.add_argument("--warm-up", nargs="+", type=Path, default=[], metavar="RUN", help="first learn from rounds saved by earlier runs")
    ap.add_argument("--root", type=Path, default=Path("runs/main"))
    a = ap.parse_args()
    train_days, final_days = a.train_days or engine.training_days(a.submit_date), a.final_days or engine.final_days(a.submit_date)
    try:
        if a.command != "compare":
            creator, player = LLM("creator"), Player(LLM("player"))
        if a.command in ("train", "all"):
            engine.train(a.root, train_days, creator, player, warm_runs=a.warm_up)
        if a.command in ("final", "all"):
            engine.finals(a.root, final_days, creator, player, trained=True)
        if a.command in ("untrained", "all"):
            engine.finals(a.root, final_days, creator, player, trained=False)
        if a.command in ("compare", "all"):
            engine.compare(a.root)
    except LLMQuotaExhausted as e:
        raise SystemExit(f"Stopped: {e}\nProgress is saved. Run the same command again after the quota resets.")
    except (LLMError, NewsError, RuntimeError) as e:
        raise SystemExit(f"Stopped: {e}\nFinished rounds are saved.")


if __name__ == "__main__":
    main()
