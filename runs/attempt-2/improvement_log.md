# Improvement log

Written by `crossword/engine.py` from the saved rounds. Target: 5 or 6 of 8 for every persona.

## Round 1: news of 2026-12-24

- Solved: sports_fan 6/8, entertainment_fan 6/8, current_affairs_fan 6/8
- Creator expected: sports_fan 4.0, entertainment_fan 4.0, current_affairs_fan 4.0
- Average distance from target: 0.0. Forecast error: 0.25 (0.25 is a coin flip)
- Previous change: nothing on trial
- New change: no_change
- Evidence: All three personas solved exactly 6 of 8 words, which is within the target range.
- Prediction: No adjustments needed; future puzzles should maintain similar difficulty.
- Learned weights that moved: bias +0.00 to +0.16, current_affairs_fan +0.00 to +0.10, home_topic +0.00 to +1.10, in_headline +0.00 to +1.44, home_and_headline +0.00 to +0.31, oblique_clue +0.00 to +0.11, everyday_word +0.00 to +0.45, long_answer +0.00 to -1.40
- Playbook now v1: 0 lessons, oblique share 0.5

## Round 2: news of 2026-12-25

- Solved: sports_fan 4/8, entertainment_fan 5/8, current_affairs_fan 6/8
- Creator expected: sports_fan 5.27, entertainment_fan 5.26, current_affairs_fan 5.64
- Average distance from target: 0.33. Forecast error: 0.339 (0.25 is a coin flip)
- Previous change: nothing on trial
- New change: no_change
- Evidence: All personas solved between 4 and 6 words, matching the target difficulty.
- Prediction: Next round will maintain similar difficulty without adjustments.
- Learned weights that moved: bias +0.16 to +0.63, entertainment_fan +0.05 to +0.14, current_affairs_fan +0.10 to +0.48, home_topic +1.10 to +1.43, in_headline +1.44 to +1.17, home_and_headline +0.31 to -0.12, oblique_clue +0.11 to -0.65, everyday_word +0.45 to -1.97, long_answer -1.40 to -0.62, guessable -0.01 to +0.11
- Playbook now v2: 0 lessons, oblique share 0.5

## Round 3: news of 2026-12-26

- Solved: sports_fan 5/8, entertainment_fan 4/8, current_affairs_fan 5/8
- Creator expected: sports_fan 5.35, entertainment_fan 5.52, current_affairs_fan 5.74
- Average distance from target: 0.33. Forecast error: 0.23 (0.25 is a coin flip)
- Previous change: nothing on trial
- New change: add_lesson: For entertainment‑fan clues, include a unique keyword or context that doesn’t overlap with sports or current‑affairs terms.
- Evidence: Entertainment fan missed 1A (ASTON), 3D (TOTNES) and 8A (GOLD), indicating clues were too ambiguous with other domains.
- Prediction: Entertainment fan will solve 5‑6 of 8 words in the next round.
- Learned weights that moved: bias +0.63 to +0.29, entertainment_fan +0.14 to -0.07, current_affairs_fan +0.48 to +0.35, home_topic +1.43 to +1.54, in_headline +1.17 to +0.96, home_and_headline -0.12 to -0.47, oblique_clue -0.65 to -0.43, everyday_word -1.97 to -1.47, long_answer -0.62 to -0.38, guessable +0.11 to +0.26
- Playbook now v3: 1 lessons, oblique share 0.5

## Round 4: news of 2026-12-27

- Solved: sports_fan 8/8, entertainment_fan 8/8, current_affairs_fan 8/8
- Creator expected: sports_fan 5.35, entertainment_fan 5.11, current_affairs_fan 5.79
- Average distance from target: 2.0. Forecast error: 0.168 (0.25 is a coin flip)
- Previous change: reverted (distance 0.33 -> 2.0)
- New change: add_lesson: Avoid embedding obvious letter patterns of the answer in the clue text; keep clues more abstract.
- Evidence: All three personas solved every word (8/8), indicating clues were too revealing.
- Prediction: Future puzzles will have fewer than 8/8 solves per persona, targeting 5‑6 solves.
- Learned weights that moved: bias +0.29 to +0.34, home_topic +1.54 to +1.22, in_headline +0.96 to +1.28, home_and_headline -0.47 to -0.31, oblique_clue -0.43 to -0.31, everyday_word -1.47 to -0.89, long_answer -0.38 to +0.22, guessable +0.26 to -0.35
- Playbook now v4: 1 lessons, oblique share 0.5

## Round 5: news of 2026-12-28

- Solved: sports_fan 7/8, entertainment_fan 6/8, current_affairs_fan 6/8
- Creator expected: sports_fan 5.65, entertainment_fan 5.55, current_affairs_fan 5.9
- Average distance from target: 0.33. Forecast error: 0.21 (0.25 is a coin flip)
- Previous change: kept (distance 0.33 -> 0.33)
- New change: add_lesson: Limit clue specificity; avoid giving the answer's exact length or unique letter pattern in the clue.
- Evidence: Sports_fan solved 7/8, likely aided by overly specific clues like 1A and 5A.
- Prediction: Future puzzles will see sports_fan solving 5‑6 words, balancing difficulty.
- Learned weights that moved: bias +0.34 to +0.62, sports_fan +0.05 to +0.23, entertainment_fan -0.04 to +0.05, home_topic +1.22 to +0.95, in_headline +1.28 to +0.92, home_and_headline -0.31 to +0.07, oblique_clue -0.31 to -0.70, everyday_word -0.89 to -0.15, long_answer +0.22 to -0.14, guessable -0.35 to -0.18
- Playbook now v5: 2 lessons, oblique share 0.5
