# Attempt 2: eleven signals

Trained on 24-28 December, with finals on 29-31 December. The untrained creator beat it: 7 of 9 scores on target against 2 of 9.

**Why it failed.** The difficulty model had 11 signals and 120 outcomes that were mostly noise.

**What changed next.**
- The model keeps two signals: did the persona read the story, and is the answer in a headline? Leaving out one day at a time
  over all 16 puzzles in `attempt-1` and `attempt-2`, forecast error was 0.155, against 0.166 for all signals and 0.191 for guessing the average.
- A separate fact-check now reads the final wording of every clue. It catches KYIV (wrong day) from these finals, but not PRICE (wrong age).
- The next run warms up on the 10 training rounds saved in `attempt-1` and `attempt-2`, then trains on five days never used before (15-19 December).
- Its final days were fixed before training began: 20 December, 22 December and 1 January. None had been fetched or played.

The plays here shaped the new design, so these finals cannot be used to judge it.
