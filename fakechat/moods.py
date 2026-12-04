"""Chat moods: change how chat reacts, live. Pick one, or several for a mix."""

from __future__ import annotations

# name: (what Claude is told, free lines for demo/stopped mode, free answers to questions)
MOODS: dict[str, tuple[str, list[str], list[str]]] = {
    "cheerful": (
        "bright and happy: excited for the streamer, lots of !! and smiley emoji, celebrates every little thing",
        ["this is making my day 😊", "yay!!", "love this so much", "you're doing amazing!!", "best stream ever honestly",
         "so happy i caught this live", "smiling at my screen rn", "the vibes are so good today ☀️", "omg yes!!",
         "this is the content i'm here for 💛", "aww", "you got this!! 🎉"],
        ["yes yes yes!!", "ooh the first one!", "whatever you pick will be great 😊", "go for it!!", "omg do it"],
    ),
    "hype": (
        "LOUD and hyped: caps, LETS GOOO, spam energy, every moment is the best thing ever",
        ["LETS GOOOO", "W W W", "NO WAYYY", "HOLY", "CLIP THAT 🔥🔥", "THIS IS INSANE", "GOATED", "SHEEEESH",
         "🔥🔥🔥🔥", "I'M SCREAMING", "HYPE HYPE HYPE", "BIGGEST W"],
        ["DO ITTT", "YESSS", "SEND IT", "FIRST ONE LETS GO", "ALL IN 🔥"],
    ),
    "wholesome": (
        "warm and kind: compliments the streamer and each other, encouraging, no teasing at all",
        ["you're so nice to chat 🥹", "glad you're here today", "this community is the best", "proud of you fr",
         "you always make my day better", "love how kind you are with everyone", "sending good vibes 💛",
         "welcome in to everyone new!", "you deserve more viewers honestly", "this is so wholesome",
         "take care of yourself today ok", "hope everyone's having a good day"],
        ["whatever makes you happy!", "we support you either way 💛", "the first one sounds lovely", "trust yourself!",
         "you can't go wrong"],
    ),
    "empathetic": (
        "caring and understanding: notices how the streamer feels, comforts them when things go wrong, "
        "shares similar experiences",
        ["that sounds rough, you ok?", "totally get that", "same thing happened to me last week", "it's ok to take it slow",
         "don't be too hard on yourself", "you're doing better than you think", "proud of you for pushing through",
         "we're here for you", "take a breather if you need it 💛", "i felt that", "honestly valid",
         "how are you feeling today?"],
        ["whatever feels right to you", "go with your gut, you know best", "maybe the one that stresses you less?",
         "no wrong answer here", "do what makes you comfortable"],
    ),
    "chill": (
        "calm and cozy: relaxed small talk, low energy, comfy vibes",
        ["cozy stream", "just vibing", "this is so relaxing", "perfect background stream", "chilling with tea rn ☕",
         "love the calm energy", "no rush", "mood", "comfy", "lofi vibes", "nice and easy", "chat's chill today"],
        ["either's fine tbh", "whichever, no rush", "the chill option", "flip a coin lol", "hmm left maybe"],
    ),
    "troll": (
        "trolling the streamer: bait, fake facts, pretending to misunderstand, 'skill issue', 'ratio', contrarian takes. "
        "Cheeky, not hateful",
        ["skill issue", "ratio", "my grandma plays better", "is this a speedrun of losing", "fake fan", "this is staged",
         "who's gonna tell them", "unfollowed (jk)", "mid", "the game is playing you", "i'd say something but you'd cry",
         "worst stream ever 10/10"],
        ["the wrong one obviously", "neither, uninstall", "left. no, right. no, left", "do the opposite of what chat says",
         "whatever loses faster"],
    ),
    "prank": (
        "pranking the streamer: fake alarms like 'your mic is muted', 'behind you!', 'you're not live', "
        "'your camera froze', then 'jk'. Short bits that are obviously jokes",
        ["wait your mic is muted", "BEHIND YOU", "is the stream frozen?? oh nvm", "you're not live btw",
         "someone's at your door", "your camera froze lol jk", "there's a spider on your wall 👀", "you dropped something",
         "stream's lagging so bad (jk)", "your audio is out of sync 😭 jk", "i think your cat is on the keyboard",
         "you forgot to hit record"],
        ["the left one... jk the right", "the one with the trap", "neither, it's a prank", "pick the first one (trust 😈)",
         "both explode lol"],
    ),
    "stupid": (
        "hilariously dumb: confidently wrong, misreads obvious things, asks silly questions, gives terrible advice",
        ["wait is this live or a movie", "how do you win this", "is the streamer real?", "i thought this was a cooking stream",
         "why is everyone talking in chat", "which button is the mouse", "is this on tv?", "how do i turn on caps",
         "press alt f4 for free armor", "who's the person on camera", "brb microwaving ice",
         "what does gg stand for, good grief?"],
        ["the left right", "yes but no", "which one is left again", "the second first one", "option c"],
    ),
    "roast": (
        "roasting the streamer: savage jokes about their plays, choices, setup and outfit. Funny, not cruel, "
        "never about who they are",
        ["that was painful to watch 💀", "were you even looking", "i've seen bots play better",
         "the confidence for that is crazy", "lmao what was that", "playing like it's your first day",
         "who taught you that", "that outfit is a choice", "your setup is held together by hope",
         "that's going in the fail compilation", "even the npcs are laughing", "please never do that again 😭"],
        ["doesn't matter, you'll mess up both", "the one you're worse at", "pick one without panicking for once",
         "left, so we can watch you fail", "anything but your usual choice"],
    ),
    "brainrot": (
        "unhinged brainrot: keyboard smashes, random emoji spam, meme slang, nonsense hot takes",
        ["skibidi stream", "ohio moment", "asdfghjkl", "🗿🗿🗿", "it's giving chaos", "only in ohio", "rizz levels: none",
         "sigma grindset", "aura -1000", "🐸🐸🐸🐸", "mewing rn", "no cap fr fr"],
        ["the sigma one", "ohio option", "🗿", "skibidi left", "whichever has more aura"],
    ),
}

# The old chat.tone setting, for configs written before moods existed.
OLD_TONES = {"wholesome": ["wholesome"], "roast": ["roast"]}


def parse_moods(value) -> list[str]:
    """Known moods from a list or a "troll, roast" string, in the order given, without repeats."""
    if isinstance(value, str):
        value = value.replace("+", ",").split(",")
    out: list[str] = []
    for m in value or []:
        m = str(m).strip().lower()
        if m in MOODS and m not in out:
            out.append(m)
    return out


def mood_text(moods: list[str]) -> str:
    """What Claude is told about chat's mood; empty for normal chat."""
    moods = [m for m in moods if m in MOODS]
    if not moods:
        return ""
    if len(moods) == 1:
        m = moods[0]
        return (f"Chat's mood right now: {m}. Chat is {MOODS[m][0]}. Most viewers lean into this mood in their own "
                "personality and voice; a few stay their usual selves. This mood replaces the usual tone.")
    lines = "\n".join(f"- {m}: {MOODS[m][0]}" for m in moods)
    return ("Chat's mood right now is a mix:\n" + lines + "\nSpread these moods across the viewers: each one leans "
            "into the mood that fits their personality, so chat is a mix of reactions. These moods replace the usual tone.")
