from src.orchestrator.actions import ImageAction, PollAction, ReactAction, SayAction
from src.orchestrator.response_composer import compose

ALL = ("text", "embed", "poll", "image", "reaction", "mention", "thread")


def test_plain_text_becomes_say():
    actions = compose("hello there", ALL)
    assert actions == [SayAction("hello there")]


def test_poll_directive_parsed_and_stripped():
    text = "Let's vote!\n[[poll: Pizza night? | Friday | Saturday | Never]]"
    actions = compose(text, ALL)
    assert isinstance(actions[0], SayAction) and actions[0].text == "Let's vote!"
    polls = [a for a in actions if isinstance(a, PollAction)]
    assert len(polls) == 1
    assert polls[0].question == "Pizza night?"
    assert polls[0].answers == ["Friday", "Saturday", "Never"]
    assert polls[0].multi is False


def test_poll_multi():
    actions = compose("[[poll-multi: Toppings? | ham | pineapple | olives]]", ALL)
    assert isinstance(actions[0], PollAction) and actions[0].multi is True


def test_poll_degrades_without_capability():
    actions = compose("[[poll: Q? | a | b]]", ("text",))
    assert len(actions) == 1
    assert isinstance(actions[0], SayAction)
    assert "1. a" in actions[0].text and "2. b" in actions[0].text


def test_invalid_poll_ignored():
    actions = compose("[[poll: only a question]]", ALL)
    assert actions == []


def test_image_react_thread():
    text = "here you go\n[[image: a goth gym in vaporwave style]]\n[[react: 👍]]"
    actions = compose(text, ALL)
    kinds = {type(a) for a in actions}
    assert kinds == {SayAction, ImageAction, ReactAction}


def test_directive_only_no_empty_say():
    actions = compose("[[react: 🔥]]", ALL)
    assert len(actions) == 1 and isinstance(actions[0], ReactAction)


def test_blank_lines_collapsed_to_single_spacing():
    text = "First line.\n\nSecond line.\n\n\nThird line.   \n\nFourth."
    actions = compose(text, ALL)
    assert isinstance(actions[0], SayAction)
    out = actions[0].text
    assert "\n\n" not in out                       # no blank lines
    assert out == "First line.\nSecond line.\nThird line.\nFourth."


def test_single_newlines_preserved():
    actions = compose("a\nb\nc", ALL)
    assert actions[0].text == "a\nb\nc"             # intentional single breaks kept


def test_tidy_runs_before_directives_removed():
    text = "Vote now:\n\n[[poll: Pick | a | b]]\n\nThanks."
    actions = compose(text, ALL)
    say = next(a for a in actions if isinstance(a, SayAction))
    assert "\n\n" not in say.text
    assert any(isinstance(a, PollAction) for a in actions)
