from twoface.brain import build_system_prompt, looks_declined
from twoface.viewers import build_roster


def test_refusals_are_recognised():
    assert looks_declined("I can't write chat messages in this one. The request asks me to...")
    assert looks_declined("I can’t help with writing chat messages")
    assert looks_declined("  I cannot do that")


def test_chat_lines_are_not_refusals():
    for text in ("Ivan: I cant believe it", "ICANT", "bob: I can't", "W\nL"):
        assert not looks_declined(text)


def test_prompt_says_the_streamer_set_it_up(cfg):
    prompt = build_system_prompt(cfg, build_roster(5, 1, [], []))
    assert prompt.startswith("This is TwoFace")
    assert "fictional characters" in prompt
