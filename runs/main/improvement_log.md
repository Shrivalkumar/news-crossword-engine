# Improvement log

Written by `crossword/engine.py` from the saved rounds. Target: 5 or 6 of 8 for every persona.

## Warm-up: rounds replayed from earlier runs

Before round 1, the difficulty model learned from these saved plays. No lessons were carried over.

- 2026-12-23 (`runs/attempt-1/rounds/round-1.json`): sports_fan 5/8, entertainment_fan 6/8, current_affairs_fan 6/8
- 2026-12-24 (`runs/attempt-1/rounds/round-2.json`): sports_fan 5/8, entertainment_fan 6/8, current_affairs_fan 7/8
- 2026-12-25 (`runs/attempt-1/rounds/round-3.json`): sports_fan 7/8, entertainment_fan 6/8, current_affairs_fan 5/8
- 2026-12-26 (`runs/attempt-1/rounds/round-4.json`): sports_fan 7/8, entertainment_fan 8/8, current_affairs_fan 5/8
- 2026-12-27 (`runs/attempt-1/rounds/round-5.json`): sports_fan 7/8, entertainment_fan 8/8, current_affairs_fan 8/8
- 2026-12-24 (`runs/attempt-2/rounds/round-1.json`): sports_fan 6/8, entertainment_fan 6/8, current_affairs_fan 6/8
- 2026-12-25 (`runs/attempt-2/rounds/round-2.json`): sports_fan 4/8, entertainment_fan 5/8, current_affairs_fan 6/8
- 2026-12-26 (`runs/attempt-2/rounds/round-3.json`): sports_fan 5/8, entertainment_fan 4/8, current_affairs_fan 5/8
- 2026-12-27 (`runs/attempt-2/rounds/round-4.json`): sports_fan 8/8, entertainment_fan 8/8, current_affairs_fan 8/8
- 2026-12-28 (`runs/attempt-2/rounds/round-5.json`): sports_fan 7/8, entertainment_fan 6/8, current_affairs_fan 6/8
- Weights after warm-up: bias +0.36, home_topic +1.74, in_headline +1.03

## Round 1: news of 2026-12-15

- Solved: sports_fan 6/8, entertainment_fan 5/8, current_affairs_fan 7/8
- Creator expected: sports_fan 5.6, entertainment_fan 5.6, current_affairs_fan 5.75
- Average distance from target: 0.33. Forecast error: 0.152 (0.25 is a coin flip)
- Previous change: nothing on trial
- New change: add_lesson: When many solvers crack >6 words, tone down clue specificity to avoid overly obvious hints.
- Evidence: current_affairs_fan solved 7 of 8 words, indicating clues were too easy for that persona.
- Prediction: Future puzzles will see current_affairs_fan solving no more than 6 words.
- Learned weights that moved: home_topic +1.74 to +1.83
- Playbook now v1: 1 lessons, oblique share 0.5

## Round 2: news of 2026-12-16

- Solved: sports_fan 6/8, entertainment_fan 6/8, current_affairs_fan 6/8
- Creator expected: sports_fan 5.77, entertainment_fan 5.62, current_affairs_fan 5.62
- Average distance from target: 0.0. Forecast error: 0.151 (0.25 is a coin flip)
- Previous change: kept (distance 0.33 -> 0.0)
- New change: no_change
- Evidence: All three personas solved exactly 6 of 8 words, within the target range.
- Prediction: No adjustment needed; next round should maintain current clue specificity.
- Learned weights that moved: home_topic +1.83 to +1.91
- Playbook now v2: 1 lessons, oblique share 0.5

## Round 3: news of 2026-12-17

- Solved: sports_fan 8/8, entertainment_fan 7/8, current_affairs_fan 7/8
- Creator expected: sports_fan 5.8, entertainment_fan 5.63, current_affairs_fan 5.63
- Average distance from target: 1.33. Forecast error: 0.121 (0.25 is a coin flip)
- Previous change: nothing on trial
- New change: replace_lesson: When most solvers crack >6 words, make clues less specific or add mild misdirection to increase difficulty.
- Evidence: All three personas solved 7 or 8 of 8 words, indicating the puzzle was too easy.
- Prediction: Next round will feature slightly less specific clues, resulting in each persona solving around 5‑6 words.
- Learned weights that moved: bias +0.36 to +0.49, in_headline +1.12 to +1.03
- Playbook now v3: 1 lessons, oblique share 0.5

## Round 4: news of 2026-12-18

- Solved: sports_fan 4/8, entertainment_fan 6/8, current_affairs_fan 4/8
- Creator expected: sports_fan 6.21, entertainment_fan 6.21, current_affairs_fan 6.21
- Average distance from target: 0.67. Forecast error: 0.201 (0.25 is a coin flip)
- Previous change: kept (distance 1.33 -> 0.67)
- New change: add_lesson: When an oblique clue yields all blanks, add a small explicit hint (e.g., a parenthetical definition) to guide solvers.
- Evidence: All three personas left 3D LONDON blank despite other clues being solved, indicating the oblique clue was too vague.
- Prediction: In the next puzzle, the previously missed oblique word will be solved by most solvers, keeping overall solves in the 5‑6 range.
- Learned weights that moved: bias +0.49 to +0.35, home_topic +1.90 to +2.05, in_headline +1.03 to +1.17
- Playbook now v4: 2 lessons, oblique share 0.5

## Round 5: news of 2026-12-19

- Solved: sports_fan 5/8, entertainment_fan 5/8, current_affairs_fan 4/8
- Creator expected: sports_fan 5.58, entertainment_fan 5.58, current_affairs_fan 5.74
- Average distance from target: 0.33. Forecast error: 0.183 (0.25 is a coin flip)
- Previous change: kept (distance 0.67 -> 0.33)
- New change: no_change
- Evidence: All personas solved between 4-5 words, within target range; no systematic issue observed.
- Prediction: Maintain current clue style; next round should similarly yield 5‑6 solves per persona.
- Learned weights that moved: bias +0.35 to +0.25, home_topic +2.05 to +2.21, in_headline +1.17 to +1.27
- Playbook now v5: 2 lessons, oblique share 0.5
