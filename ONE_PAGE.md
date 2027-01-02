# Crossword engine: one page

**Shrival Kumar** | github.com/Shrivalkumar/news-crossword-engine

**Result.** On three unseen days, the trained creator put 6 of 9 persona scores on target (5 or 6 solves); an untrained copy put 4 of 9. Average distance from target: 0.44 trained, 0.78 untrained. The trained creator was closer on two days and tied on the third. That is encouraging, not proof: three days is a small test.

**Key choices**
- **Code does what can be checked.** Models write clues and play. Code builds the grid, marks guesses, counts misses and confirms each answer is in its article.
- **Two kinds of learning.** A small Bayesian logistic regression learns which words each persona solves. A model also writes one clue-writing lesson at a time, and code undoes it if the next round is clearly worse.
- **The player never receives answers.** Its input type has no answer field. Player and creator use different models (Gemini 3.5 Flash-Lite, gpt-oss-120b on Groq).
- **Warm-up, then 5 rounds.** The statistics first learn from 10 rounds saved by my earlier attempts. Then come 5 automatic rounds on new days.

**What I rejected**
- Asking a model to place letters in a grid; picking 8 words first and then fitting them (most sets do not fit).
- Test-playing puzzles and keeping the best. That would be filtering, not learning.
- Judging success by round 1 against round 5. The news changes, so I compared with an untrained creator on the same days.
- My own second version. It used 11 difficulty signals and lost to the untrained creator, 2 of 9 against 7 of 9. I kept the two signals that predicted unseen days best, and fixed the new final days before training. All attempts are in the repo.

**What the creator learned.** Reading decides almost everything. In the finals and their untrained copies, personas solved 97% of words whose story or headline they had read, and 30% of the rest. So it balances words each persona has read against words it has not. Its forecast error on its final puzzles was 0.17, against 0.27 for always guessing the average.

**Did it improve?** Within the 5 rounds, there is no clear trend: average distance was 0.33, 0, 1.33, 0.67, 0.33. The evidence is the comparison above. By its own estimate, each score has only about a 60% chance of landing on target, so some misses are expected.

**Clue quality.** Clues are published as the creator wrote them. Known flaws: COOPER is called a podcaster but was a podcast guest; NDA, MCG, NPC and IPPR are abbreviations, which the prompt forbids but code does not block; WESTERN and SCREEN are vague. A model fact-check reads every final clue, but misses some errors.

**Where the player is unlike a person.** It knows far more than a normal reader, remembers every line it reads, never gets bored, gets one try per word, and learns at once if it is right. Every "sports fan" is the same sports fan.

**Next.** Block abbreviations in code, test on many more days, play each puzzle several times to measure luck, then refit on real readers.

I used AI coding tools to plan, build and review this project.
