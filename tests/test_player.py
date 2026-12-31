"""Player and referee tests. The LLM is always a fake; nothing here goes online."""
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

import check_puzzle
from crossword.models import MISS_LIMIT, PERSONAS, Article
from crossword.player import PUZZLE_HEADING, SYSTEM_PROMPT, Move, Player, reading
from crossword.referee import PuzzleWord, Referee, normalise

SAMPLE = json.loads((Path(__file__).parent.parent / "sample_puzzle.json").read_text())
ANSWERS = {w["id"]: w["answer"] for w in SAMPLE["words"]}
IDS = list(ANSWERS)


def words():
    return [PuzzleWord(**w) for w in SAMPLE["words"]]


def article(n, topic, title, body):
    return Article(id=f"art-{n}", title=title, url=f"https://news.test/{n}",
                   published_date="2026-12-30", topic=topic, body=body)


# No answer from the sample puzzle appears anywhere in this news.
CLEAN_NEWS = [
    article(1, "sports", "Sprint final thrills crowd", "SPORTSBODY a photo finish"),
    article(2, "entertainment", "Festival opens tonight", "FILMBODY queues all day"),
    article(3, "current_affairs", "Parliament sits late", "POLITICSBODY a long vote"),
    article(4, "other", "Comet visible this week", "SCIENCEBODY look east"),
]


class FakeLLM:
    """Replies from a script or a function, and keeps every prompt."""

    def __init__(self, replies):
        self.replies, self.prompts, self.temperatures = replies, [], []

    def json(self, system, user, schema, temperature):
        self.prompts.append((system, user))
        self.temperatures.append(temperature)
        if callable(self.replies):
            reply = self.replies(user)
        else:
            reply = self.replies[len(self.prompts) - 1]
        if isinstance(reply, Exception):
            raise reply
        return schema(word=reply[0], guess=reply[1], why="test")


def outcome_script(pattern):
    """'101' -> right, blank, right, on the sample's words in order."""
    return [(i, ANSWERS[i] if hit == "1" else "") for i, hit in zip(IDS, pattern)]


def puzzle_part(user):
    assert user.count(PUZZLE_HEADING) == 1
    return user.split(PUZZLE_HEADING)[1]


# --- answer secrecy ---------------------------------------------------------------

def test_no_prompt_carries_an_unsolved_answer_or_a_source():
    # Covers right, blank, wrong, and rejected (corrected) guesses.
    replies = [("2D", "WICKET"), ("5D", ""), ("3A", "TOOLONG"), ("3A", "QQQQQ"),
               ("9Z", "X"), ("1D", "TRAILER"), ("4D", "BUDGET"), ("6D", "MERGER"),
               ("7A", "ACTOR"), ("8A", "SINGER")]
    llm = FakeLLM(replies)
    play = Player(llm).play("entertainment_fan", words(), CLEAN_NEWS)
    assert play.words_solved == 6 and len(llm.prompts) == len(replies)

    solved = set()
    for (system, user), (word, guess) in zip(llm.prompts, replies):
        for word_id, answer in ANSWERS.items():
            if word_id not in solved:
                assert answer not in (system + user).upper(), (word_id, user)
        for w in SAMPLE["words"]:
            assert w["source"]["title"] not in system + user
            assert w["source"]["url"] not in system + user
        for a in CLEAN_NEWS:
            assert a.id not in user and a.url not in user
            assert user.count(a.title) == 1 and a.title not in puzzle_part(user)
        if ANSWERS.get(word) == guess:
            solved.add(word)


def test_answers_in_the_news_text_are_not_repeated_in_the_puzzle_part():
    news = [article(n, w["topic"], w["source"]["title"], f"It was the {w['answer']}.")
            for n, w in enumerate(SAMPLE["words"])]
    llm = FakeLLM([(i, "") for i in IDS])
    Player(llm).play("current_affairs_fan", words(), news)
    for _, user in llm.prompts:
        puzzle = puzzle_part(user)
        assert not any(a in puzzle.upper() for a in ANSWERS.values())
        assert not any(a.title in puzzle for a in news)


def test_game_loop_needs_nothing_but_clue_views_and_marks():
    """The loop runs against an object that exposes no answers at all."""
    real = Referee("sports_fan", words())

    class Window:
        finished = property(lambda self: real.finished)
        open_clues = staticmethod(real.open_clues)
        mark = staticmethod(real.mark)
        play = staticmethod(real.play)

    play = Player(FakeLLM(outcome_script("1" * 8)))._play_game(Window(), "news", 0)
    assert play.words_solved == 8


def test_clue_view_and_reprs_have_no_answer():
    ref = Referee("sports_fan", words())
    for view in ref.open_clues():
        assert set(view.model_dump()) == {"id", "direction", "length", "clue", "pattern"}
        assert set(view.pattern) == {"_"} and len(view.pattern) == len(ANSWERS[view.id])
    assert not any(a in repr(ref) + repr(words()) for a in ANSWERS.values())


# --- what each persona has read ---------------------------------------------------

@pytest.mark.parametrize("persona, body", [
    ("sports_fan", "SPORTSBODY"),
    ("entertainment_fan", "FILMBODY"),
    ("current_affairs_fan", "POLITICSBODY"),
])
def test_full_text_only_for_home_topic(persona, body):
    text = reading(persona, CLEAN_NEWS)
    assert all(a.title in text for a in CLEAN_NEWS)
    bodies = {"SPORTSBODY", "FILMBODY", "POLITICSBODY", "SCIENCEBODY"}
    assert {b for b in bodies if b in text} == {body}
    assert reading(persona, CLEAN_NEWS[::-1]) == text  # creator's order cannot hint


# --- game rules -------------------------------------------------------------------

@pytest.mark.parametrize("persona", PERSONAS)
def test_streak_ends_the_game_at_the_limit(persona):
    limit = MISS_LIMIT[persona]
    play = Player(FakeLLM(outcome_script("0" * 8))).play(persona, words(), CLEAN_NEWS)
    assert play.gave_up and play.words_solved == 0 and len(play.attempts) == limit


@pytest.mark.parametrize("persona", PERSONAS)
def test_a_solve_resets_the_streak(persona):
    limit = MISS_LIMIT[persona]
    script = ("0" * (limit - 1) + "1").ljust(8, "0")
    play = Player(FakeLLM(outcome_script(script))).play(persona, words(), CLEAN_NEWS)
    assert play.words_solved == 1
    assert len(play.attempts) == min(8, 2 * limit)
    assert play.gave_up == (2 * limit <= 8)


@pytest.mark.parametrize("persona", PERSONAS)
def test_limit_reached_on_the_last_word_is_giving_up(persona):
    limit = MISS_LIMIT[persona]
    script = "1" * (8 - limit) + "0" * limit
    play = Player(FakeLLM(outcome_script(script))).play(persona, words(), CLEAN_NEWS)
    assert len(play.attempts) == 8 and play.gave_up


def test_pattern_shows_solved_crossings_only():
    ref = Referee("sports_fan", words())
    patterns = lambda: {c.id: c.pattern for c in ref.open_clues()}
    assert not ref.mark("3A", "ALARM")  # wrong: nothing is written in
    assert all(set(p) == {"_"} for p in patterns().values())
    assert ref.mark("1D", "trailer")
    assert ref.mark("5D", "Medal")
    assert patterns()["7A"] == "A____"
    assert patterns()["2D"] == "______"
    assert ref.mark("2D", "WICKET")
    assert patterns()["7A"] == "A_T__"


def test_referee_rejects_illegal_moves_and_bad_grids():
    ref = Referee("sports_fan", words())
    ref.mark("3A", "")
    with pytest.raises(ValueError, match="already"):
        ref.mark("3A", "ALBUM")
    with pytest.raises(ValueError, match="no such word"):
        ref.mark("99A", "ALBUM")
    with pytest.raises(ValueError, match="not finished"):
        ref.play()
    ref.mark("1D", "")
    ref.mark("2D", "")
    with pytest.raises(ValueError, match="over"):
        ref.mark("4D", "BUDGET")
    clash = words()
    clash[2] = clash[2].model_copy(update={"answer": "XLBUM"})
    with pytest.raises(ValueError, match="disagrees"):
        Referee("sports_fan", clash)
    with pytest.raises(ValueError, match="unique"):
        Referee("sports_fan", words() + words()[:1])


def test_normalise():
    assert normalise(" Beyoncé's co-op ") == "BEYONCESCOOP"
    assert normalise("?") == ""


# --- invalid model output ---------------------------------------------------------

def test_one_correction_is_allowed():
    replies = [("3A", "ALBUMS"), ("3 across", "album")] + [(i, "") for i in IDS if i != "3A"]
    llm = FakeLLM(replies)
    play = Player(llm).play("sports_fan", words(), CLEAN_NEWS)
    assert (play.attempts[0].word, play.attempts[0].guess) == ("3A", "ALBUM")
    assert "needs 5 letters" in llm.prompts[1][1]
    assert "could not be used" not in llm.prompts[2][1]


def test_guess_that_breaks_known_letters_is_corrected():
    llm = FakeLLM([("1D", "TRAILER"), ("3A", "OPERA"), ("3A", "ALBUM")]
                  + [(i, "") for i in IDS if i not in ("1D", "3A")])
    play = Player(llm).play("sports_fan", words(), CLEAN_NEWS)
    assert play.words_solved == 2
    assert "known letters A____" in llm.prompts[2][1]


@pytest.mark.parametrize("bad", [
    lambda user: ("99A", "ALBUM"),
    lambda user: ("", ""),
    lambda user: (_ for _ in ()).throw(validation_error()),
])
def test_repeated_nonsense_becomes_blanks_and_still_ends(bad):
    llm = FakeLLM(bad)
    play = Player(llm).play("sports_fan", words(), CLEAN_NEWS)
    assert [a.guess for a in play.attempts] == ["", "", ""] and play.gave_up
    assert len(llm.prompts) == 6
    assert play.attempts[0].word == "1D"  # longest word with nothing filled in


def test_blank_goes_to_the_word_the_model_named():
    llm = FakeLLM(lambda user: ("8A", "NOPE") if "8A (" in user else ("99A", ""))
    play = Player(llm).play("sports_fan", words(), CLEAN_NEWS)
    assert (play.attempts[0].word, play.attempts[0].guess) == ("8A", "")


def validation_error():
    try:
        Move.model_validate({})
    except ValidationError as error:
        return error


def test_quota_errors_propagate():
    class Quota(RuntimeError):
        pass

    with pytest.raises(Quota):
        Player(FakeLLM([Quota()])).play("sports_fan", words(), CLEAN_NEWS)


# --- a fixed, memoryless player ---------------------------------------------------

def test_games_share_no_state_and_the_system_prompt_is_fixed():
    llm = FakeLLM(outcome_script("1" * 8) * 2)
    player = Player(llm)
    before = dict(vars(player))
    first = player.play("sports_fan", words(), CLEAN_NEWS)
    second = player.play("sports_fan", words(), CLEAN_NEWS)
    assert first == second and vars(player) == before
    assert llm.prompts[:8] == llm.prompts[8:]
    assert {system for system, _ in llm.prompts} == {SYSTEM_PROMPT}
    assert max(llm.temperatures) <= 0.3


def test_replay_changes_only_the_cache_salt():
    class SaltedLLM(FakeLLM):
        salts = []

        def json(self, system, user, schema, temperature, cache_salt=""):
            self.salts.append(cache_salt)
            return super().json(system, user, schema, temperature)

    a, b = SaltedLLM(outcome_script("1" * 8)), SaltedLLM(outcome_script("1" * 8))
    Player(a).play("sports_fan", words(), CLEAN_NEWS)
    Player(b).play("sports_fan", words(), CLEAN_NEWS, replay=1)
    assert a.prompts == b.prompts
    assert len(set(SaltedLLM.salts[:8])) == 1 and len(set(SaltedLLM.salts[8:])) == 1
    assert SaltedLLM.salts[0] != SaltedLLM.salts[8]


# --- the real checker -------------------------------------------------------------

@pytest.mark.parametrize("script", [
    "11111111", "00000000", "11111000", "11110000", "11000000", "00100100", "10101010",
])
def test_plays_pass_the_official_checker(script):
    plays = [Player(FakeLLM(outcome_script(script))).play(p, words(), CLEAN_NEWS)
             for p in PERSONAS]
    puzzle = {**SAMPLE, "plays": [p.model_dump() for p in plays]}
    assert check_puzzle.check(json.loads(json.dumps(puzzle))) == []
