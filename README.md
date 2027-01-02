# A news crossword engine that learns

Two agents. The **creator** turns a day of news into a 9x9 crossword with 8 connected words. The **player** solves it as three
different readers. After each round the creator studies how they played and changes itself, with no human step in between.

## Run it
Needs Python 3.12 and three free keys (links are in `.env.example`).

```
python3 -m pip install -r requirements.txt
cp .env.example .env                 # then paste in your keys
python3 -m crossword train           # all 5 learning rounds
python3 -m crossword all             # training, finals, untrained comparison
python3 check_puzzle.py runs/main/final/*.json
python3 -m crossword.web             # builds web/index.html, a playable page
python3 -m pytest                    # tests; no keys or network needed
```

If a free daily quota runs out, run the same command again after it resets. Finished rounds are kept.
`--submit-date YYYY-MM-DD` picks the days: finals use the 3 days before it.

The submitted run in `runs/main` was made with this command. Warm-up teaches only the difficulty statistics, from rounds saved by
earlier attempts. Add `--root runs/new` to run it again without touching the saved one.
```
python3 -m crossword all --warm-up runs/attempt-1 runs/attempt-2 \
  --train-days 2026-12-15 2026-12-16 2026-12-17 2026-12-18 2026-12-19 \
  --final-days 2026-12-20 2026-12-22 2027-01-01
```

## How it works
| Step | File | Done by |
|---|---|---|
| Get one day's articles | `news.py` | Guardian API, saved to disk |
| Suggest answers and clues, edit and fact-check them | `creator.py` | Language model, checked by code |
| Choose 8 words and fit the grid | `learner.py`, `grid.py` | Code |
| Play as each persona | `player.py` | A different language model |
| Mark guesses, count misses | `referee.py` | Code; the only place that holds the answers during play |
| Learn and change the playbook | `creator.py`, `learner.py` | Statistics plus one model-written change |
| Rounds, saving, log | `engine.py` | Code |

## How it learns
1. **Which words to pick.** A small Bayesian logistic regression predicts whether each persona solves a word. It starts with
   no opinion. It uses two facts: did the persona read the story, and is the answer in a headline? The grid search then looks for 8 words that make 5 or 6 solves likely for everyone.
2. **How to write.** A model reads the wrong and blank guesses and makes one small change to its lessons, with evidence and a
   prediction. If the next round lands further from the target, code reverts it.

The creator learns only from finished plays. It never test-plays a puzzle before publishing it.

## Result
On three unseen days the trained creator put 6 of 9 scores on target and the untrained one 4 of 9 (average distance 0.44 against 0.78).
Three days is a small test, so this is encouraging rather than proven. `ONE_PAGE.md` has the details.

## Where to look
`runs/main/improvement_log.md`, `runs/main/final/`, `runs/main/comparison.json` (trained against untrained on the same days),
`runs/main/playbooks/` (the creator after every round),
`runs/attempt-1/` (drifted too easy) and `runs/attempt-2/` (too many signals; lost to the untrained creator).
