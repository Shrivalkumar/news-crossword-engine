# Crossword engine: one page

**Shrival Kumar** | github.com/Shrivalkumar/news-crossword-engine

**Result.** The system runs by itself and every puzzle passes the checker, but the training did not make puzzles better. On the same three unseen days, the untrained creator put 7 of 9 persona scores on target (5 or 6 solves). The trained creator managed 2 of 9. Average distance from target: 0.22 untrained, 0.89 trained.

**Key choices**
- **Code does what can be checked.** Models write clues and play. Code builds the grid, marks guesses, counts misses and confirms each answer is in its article.
- **Two kinds of learning.** A small Bayesian logistic regression learns which words each persona solves. A model also writes one clue-writing lesson at a time, and code undoes it if the next round is clearly worse.
- **The player never receives answers.** Its input type has no answer field. Player and creator use different models (Gemini 3.5 Flash-Lite, gpt-oss-120b on Groq).
- **Guardian API**, for exact dates and full articles.

**What I rejected**
- Asking a model to place letters in a grid; picking 8 words first and then fitting them (most sets do not fit).
- Test-playing puzzles and keeping the best. That would be filtering, not learning.
- Judging success by round 1 against round 5. The news changes, so I compared with an untrained creator instead.

**What the creator learned.** Reading matters most. In training, personas solved nearly every word from stories they had read, most headline words, and about half of the rest. On the three final days its forecasts beat always guessing the average solve rate (error 0.14 against 0.18; lower is better).

**Why that did not give better puzzles.** It expected about 5.6 solves each time. Two puzzles came out too easy (6 to 8 solves) and one too hard (4 to 5). Eleven signals are too many for 24 results a round, and three days is a small test, so part of the gap may be luck. An earlier attempt also drifted too easy. My fix for it looked good on five rounds and failed on the next five. Both runs are in the repo.

**Clue quality.** Clues are published as the creator wrote them. Known flaws: KYIV gives the wrong day for the sirens, PRICE gives the wrong year for a 100th birthday, HOODIES is clued as a single item, and some clues, such as TREE, are vague. The model fact-check is not strict enough.

**Where the player is unlike a person.** It knows far more than a normal reader, remembers every line it reads, never gets bored, gets one try per word, and learns at once if it is right. Every "sports fan" is the same sports fan.

**Next.** Use only the reading signals, check clues more strictly, play each puzzle several times to measure luck, then refit on real readers.

I used AI coding tools to plan, build and review this project.
