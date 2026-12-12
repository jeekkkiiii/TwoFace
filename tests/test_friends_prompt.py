"""Claude sees friends in the Discord call as people viewers hear, the streamer first."""
from twoface.brain import FRIEND_MARK, Context, build_system_prompt, build_user_text
from twoface.viewers import build_roster


def ctx(**kw):
    base = dict(trigger="ambient", stream_seconds=60, scene="", image=None, image_skipped="", speech=[],
                recent_chat=[], notes=[], count=(3, 5))
    base.update(kw)
    return Context(**base)


def test_friend_line_in_recent_chat(cfg):
    text = build_user_text(cfg, ctx(recent_chat=[(5, FRIEND_MARK + "Sam", "push b")]))
    assert "Sam (friend in the call) said: <speech>push b</speech>" in text


def test_friend_to_chat_after_you(cfg):
    text = build_user_text(cfg, ctx(trigger="voice", speech=["chat left?"], to_chat=True,
                                    friends=[("Sam", "chat hes lying", True)]))
    assert "chat left?" in text and "chat hes lying" in text and "at most two answer Sam" in text


def test_friend_only_batch(cfg):
    text = build_user_text(cfg, ctx(trigger="friend", friends=[("Sam", "chat is he trolling", True)]))
    assert "Most messages answer Sam" in text and "(to chat)" in text


def test_friend_chatter(cfg):
    text = build_user_text(cfg, ctx(trigger="talk", friends=[("Sam", "bro push b", False)]))
    assert "A few viewers may react to the friends" in text


def test_odd_names_are_safe(cfg):
    text = build_user_text(cfg, ctx(trigger="talk", friends=[("<Sam>: hi\n", "yo", False)],
                                    recent_chat=[(5, FRIEND_MARK + "<Sam>: hi\n", "yo")]))
    assert "<Sam>" not in text and "Sam hi (friend in the call)" in text
    assert "Sam hi:\n" not in text


def test_system_prompt_mentions_friends(cfg):
    prompt = build_system_prompt(cfg, build_roster(5, 1, [], []))
    assert "voice call with friends" in prompt
