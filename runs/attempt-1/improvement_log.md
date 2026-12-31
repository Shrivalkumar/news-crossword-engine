# Improvement log

Written by `crossword/engine.py` from the saved rounds. Target: 5 or 6 of 8 for every persona.

## Round 1: news of 2026-12-23

- Solved: sports_fan 5/8, entertainment_fan 6/8, current_affairs_fan 6/8
- Creator expected: sports_fan 4.0, entertainment_fan 4.0, current_affairs_fan 4.0
- Average distance from target: 0.0. Forecast error: 0.25 (0.25 is a coin flip)
- Previous change: nothing on trial
- New change: add_lesson: When using oblique clues for body answers, include a distinctive hint to avoid blanks.
- Evidence: Both sports_fan and current_affairs_fan left 1A blank, indicating the oblique body clue was too vague.
- Prediction: Future puzzles will see fewer blanks on oblique body clues.
- Learned weights that moved: bias +0.00 to -0.31, sports_fan +0.00 to -0.35, entertainment_fan +0.00 to -0.11, current_affairs_fan +0.00 to +0.15, home_topic +0.00 to +1.58, in_headline +0.00 to +1.07, home_and_headline +0.00 to +0.48, oblique_clue +0.00 to +0.75, everyday_word +0.00 to +0.11
- Playbook now v1: 1 lessons, oblique share 0.5

## Round 2: news of 2026-12-24

- Solved: sports_fan 5/8, entertainment_fan 6/8, current_affairs_fan 7/8
- Creator expected: sports_fan 5.42, entertainment_fan 5.58, current_affairs_fan 5.91
- Average distance from target: 0.33. Forecast error: 0.159 (0.25 is a coin flip)
- Previous change: kept (distance 0.0 -> 0.33)
- New change: add_lesson: When crafting oblique clues for headline answers, omit overly specific phrasing that directly hints at the answer.
- Evidence: current_affairs_fan solved 7 of 8, exceeding target; the 8A WINTERING clue was very explicit, leading to an easy solve.
- Prediction: Future puzzles will keep current_affairs_fan solves at 5‑6 by making headline oblique clues less revealing.
- Learned weights that moved: bias -0.31 to -0.01, sports_fan -0.35 to -0.43, current_affairs_fan +0.15 to +0.48, home_topic +1.58 to +2.06, in_headline +1.07 to +0.88, home_and_headline +0.48 to +0.56, oblique_clue +0.75 to -0.11, everyday_word +0.11 to -0.55, long_answer +0.00 to +0.56
- Playbook now v2: 2 lessons, oblique share 0.5

## Round 3: news of 2026-12-25

- Solved: sports_fan 7/8, entertainment_fan 6/8, current_affairs_fan 5/8
- Creator expected: sports_fan 5.13, entertainment_fan 5.23, current_affairs_fan 5.78
- Average distance from target: 0.33. Forecast error: 0.173 (0.25 is a coin flip)
- Previous change: kept (distance 0.33 -> 0.33)
- New change: replace_lesson: When writing headline clues, avoid phrasing that directly mirrors the headline wording; use more indirect references.
- Evidence: Sports_fan solved 7 of 8, likely aided by the overly direct headline clue for 1D TRIBE.
- Prediction: Future puzzles will have slightly fewer solves for the sports_fan, bringing them closer to the target range.
- Change rejected by code: false evidence: sports_fan 4D was not solved
- Learned weights that moved: bias -0.01 to -0.15, sports_fan -0.43 to -0.21, current_affairs_fan +0.48 to +0.13, home_topic +2.06 to +2.38, in_headline +0.88 to +1.04, oblique_clue -0.11 to +0.36, everyday_word -0.55 to -0.33, long_answer +0.56 to +0.29
- Playbook now v3: 2 lessons, oblique share 0.5

## Round 4: news of 2026-12-26

- Solved: sports_fan 7/8, entertainment_fan 8/8, current_affairs_fan 5/8
- Creator expected: sports_fan 5.55, entertainment_fan 5.52, current_affairs_fan 5.68
- Average distance from target: 1.0. Forecast error: 0.141 (0.25 is a coin flip)
- Previous change: nothing on trial
- New change: replace_lesson: When crafting headline clues, avoid phrasing that directly names or strongly alludes to the answer.
- Evidence: Entertainment fan solved all 8 words, likely aided by the overly specific headline clue for SUCHET.
- Prediction: Future headline clues will be less explicit, reducing the number of solves for the entertainment fan to 6‑7.
- Learned weights that moved: entertainment_fan -0.07 to +0.20, current_affairs_fan +0.13 to -0.21, home_topic +2.38 to +2.44, in_headline +1.04 to +1.20, oblique_clue +0.36 to +0.67, everyday_word -0.33 to -0.02, long_answer +0.29 to +0.13
- Playbook now v4: 2 lessons, oblique share 0.5

## Round 5: news of 2026-12-27

- Solved: sports_fan 7/8, entertainment_fan 8/8, current_affairs_fan 8/8
- Creator expected: sports_fan 5.59, entertainment_fan 5.85, current_affairs_fan 5.46
- Average distance from target: 1.67. Forecast error: 0.129 (0.25 is a coin flip)
- Previous change: reverted (distance 1.0 -> 1.67)
- New change: replace_lesson: When writing oblique clues for headline answers, use broader references and avoid wording that directly points to the answer.
- Evidence: All three personas solved 7‑8 words, indicating clues were too revealing, especially the oblique headline clues.
- Prediction: Future puzzles will see each persona solving 5‑6 words, balancing difficulty.
- Learned weights that moved: bias -0.18 to +0.26, entertainment_fan +0.20 to +0.40, current_affairs_fan -0.21 to -0.01, home_topic +2.44 to +2.35, in_headline +1.20 to +0.90, oblique_clue +0.67 to +0.36, everyday_word -0.02 to -0.10, long_answer +0.13 to +0.22
- Playbook now v5: 2 lessons, oblique share 0.5
