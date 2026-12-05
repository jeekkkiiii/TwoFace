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
        "warm and kind: encouraging, nice to the streamer and each other, no teasing at all",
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


# ---- Glazing: how much chat flatters the streamer. Off by default; a button in the control panel. ----

# Free lines (demo mode, or while stopped) when glazing is on.
GLAZE_LINES = [
    "best streamer on the platform fr", "how are you this good??", "GOATED streamer 🐐", "the skill is unreal",
    "you make it look so easy", "carrying the whole stream", "literally my favourite streamer", "cracked 🔥",
    "certified legend", "every play is genius", "we don't deserve you 😭", "nobody does it like you",
]
GLAZE_ANSWERS = ["whatever you pick will be genius", "you can't lose, you're too good", "you always pick right 🐐",
                 "either, you'll carry anyway", "trust yourself, you're the goat"]
# Free lines that flatter the streamer: left out while glazing is off.
FLATTERY = {
    "you got this", "better now that you're live", "you're doing amazing!!", "best stream ever honestly",
    "this is the content i'm here for 💛", "you got this!! 🎉", "GOATED", "you're so nice to chat 🥹", "proud of you fr",
    "you always make my day better", "love how kind you are with everyone", "you deserve more viewers honestly",
    "you're doing better than you think", "proud of you for pushing through", "whatever you pick will be great 😊",
    "trust yourself!", "you can't go wrong", "go with your gut, you know best",
}


def glaze_text(on: bool, who: str, mood: bool = False) -> str:
    """What Claude is told about flattering the streamer. Sent with every batch, so the button works at once."""
    if on:
        return (f"Glazing is on: chat glazes {who} hard. Lots of over-the-top praise and compliments: every play is "
                'genius, "best streamer ever", "so talented", "goated", "carrying". Most viewers join in, in their own voice.')
    return (f"Glazing is off: viewers don't flatter {who}. No compliments about their skill, looks, voice or "
            "personality, no \"you're so good\", \"best streamer\", \"goated\" or \"legend\", no thanking them for "
            "streaming. A good play gets a quick \"nice\" or \"W\" at most; mistakes get teased or ignored. Chat talks "
            f"about what's happening and with each other, not about how great {who} is."
            + (" This beats the mood." if mood else ""))


# ---- Emote only: like Twitch's emote-only chat, every message is just emotes. A button in the control panel. ----

# Emote names chat may use, written exactly like this (they're case-sensitive), plus any emoji. They show as text
# in the overlay, like in chat apps that don't show emote pictures.
EMOTES = [
    "KEKW", "LUL", "LULW", "OMEGALUL", "ICANT", "PepeLaugh", "Kappa", "4Head", "xdd",
    "Pog", "PogChamp", "PogU", "POGGERS", "LETSGO", "Kreygasm", "SeemsGood", "Clap", "EZ", "GIGACHAD", "5Head",
    "monkaS", "monkaW", "monkaHmm", "WutFace", "D:", "HUH", "Stare", "Aware", "Clueless", "Copium",
    "Sadge", "PepeHands", "BibleThump", "FeelsBadMan", "NotLikeThis", "PJSalt", "ResidentSleeper",
    "FeelsGoodMan", "FeelsStrongMan", "peepoHappy", "widepeepoHappy", "catJAM", "VoHiYo", "HeyGuys", "<3", "o7",
    "NODDERS", "NOPERS", "Jebaited", "CoolStoryBob",
]
_EMOTE_SET = set(EMOTES)

# Free lines (demo mode, or while stopped) while emote only is on.
EMOTE_LINES = [
    "KEKW", "KEKW KEKW KEKW", "LUL", "OMEGALUL", "Pog", "PogU PogU", "POGGERS", "LETSGO LETSGO", "Clap Clap Clap",
    "monkaS", "monkaW", "HUH", "Stare", "Sadge", "PepeHands", "catJAM catJAM", "EZ Clap", "GIGACHAD", "ICANT",
    "😂😂😂", "💀", "🔥🔥", "PepeLaugh", "Kappa", "D:", "NotLikeThis", "Aware", "Copium", "<3 <3", "o7", "😭",
]
EMOTE_GREETINGS = ["HeyGuys", "VoHiYo", "peepoHappy", "HeyGuys <3", "widepeepoHappy", "👋 peepoHappy", "o7"]
EMOTE_ANSWERS = ["NODDERS", "NOPERS", "NODDERS NODDERS", "monkaHmm", "Clueless", "👍", "👎", "NOPERS KEKW", "Pog"]


def emote_text(who: str) -> str:
    """What Claude is told while emote only is on. Sent with every batch, so the button works at once."""
    return ("Emote only is on, like Twitch's emote-only chat: every message is only emotes and emoji, nothing else. "
            "No words, names, @mentions or punctuation. Use emote names from this list, written exactly like this "
            "(they're case-sensitive), and any emoji:\n" + " ".join(EMOTES) + "\n"
            "One to six per message, and repeats are welcome, like real chat spam (\"KEKW KEKW KEKW\", \"Clap Clap\"). "
            "Pick emotes that fit what just happened: KEKW or LUL when something's funny, Pog or LETSGO for a great "
            "play, monkaS when it's tense, Sadge or PepeHands when it goes wrong, HUH when it makes no sense. "
            f"To answer {who}: NODDERS for yes, NOPERS for no, monkaHmm or Clueless when unsure. "
            "Chat's mood and glazing only change which emotes viewers pick.")


def emotes_only(text: str) -> str:
    """Just the emotes and emoji in a message ("" if there are none), for emote only. Claude now and then
    slips a word in ("KEKW lol"): that word is left out."""
    kept = []
    for t in text.split():
        if t not in _EMOTE_SET and t.rstrip("!?.,") in _EMOTE_SET:
            t = t.rstrip("!?.,")  # "Pog!" is still Pog
        if t in _EMOTE_SET or _is_emoji(t):
            kept.append(t)
    return " ".join(kept)


def _is_emoji(token: str) -> bool:
    """Emoji (and other pictures), but not letters, digits or plain punctuation like "???"."""
    return not any(c.isalnum() for c in token) and any(ord(c) > 0x2000 for c in token)
