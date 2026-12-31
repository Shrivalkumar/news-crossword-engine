# First attempt, kept for the record

Five complete training rounds, stopped before any final puzzle was made. Puzzles drifted too easy: average distance from
target went 0, 0.33, 0.33, 1.0, 1.67.

Cause: the player solved famous answers (DICKENS, HARRY) from general knowledge, and the creator had no feature for that.
Of answers found only in articles a persona had not read, it solved 13 of 14 guessable ones and 14 of 30 others. Adding a `guessable`
feature cut the forecast error on held-out rounds from 0.162 to 0.128 (leave one round out, 5 rounds).

The feature was then added and training restarted from an empty playbook. This was a design change between attempts, not an edit between rounds.

## Correction after the next run

The `guessable` result did not hold up. In the following five rounds (`runs/main`) its learned weight ended near zero (-0.18), and
leaving it out made forecasts slightly better (0.215 against 0.224, leave one round out). The first test used only 40 words, rated after the fact.
