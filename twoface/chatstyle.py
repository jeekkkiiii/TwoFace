"""Makes chat read like real chat, whatever the model: done in code, so even the lightest model gets it right.

- Emotes: what each one means, so chat picks the one that fits (not KEKW every time), and near misses
  ("pog", "Sadge,") fixed so they still show as pictures.
- Style: no capital at the start, no full stop at the end, no "!" outside excited moods.
- Lines that sound like an AI or a cheerleader, and repeats of what chat just said, are dropped.
- What chat has overused lately, so Claude can give it a rest.
- Spam waves: a "KEKW" chat writes can be echoed by a few more viewers.
"""

from __future__ import annotations

import random
import re
from collections import Counter

# ---- Emotes ---------------------------------------------------------------------------------------

# When to use each emote, for the ones chat knows. A light model doesn't know what "Aware" or "monkaS" means,
# so without this it sticks to the one it's sure of. Names in brackets: a few words on what they mean.
EMOTE_GROUPS: list[tuple[str, list[str]]] = [
    ("something's funny", ["KEKW", "OMEGALUL", "LULW", "KEKL", "LUL", "xdd", "4Head",
                           "ICANT (can't stop laughing, or can't believe it)",
                           "PepeLaugh (laughing at someone who's about to mess up)"]),
    ("hype, a great play", ["Pog", "PogU", "POGGERS", "PogChamp", "LETSGO", "WICKED", "Clap",
                            "GIGACHAD (a bold or based move)", "peepoClap", "Kreygasm (so satisfying)"]),
    ("tense, scary", ["monkaS", "monkaW", "WutFace (horrified)", "D: (shocked)"]),
    ("it went wrong, sad", ["Sadge", "PepeHands", "FeelsBadMan", "peepoSad", "BibleThump (crying)",
                            "NotLikeThis", "FailFish (facepalm)", "Deadge (they died, it's dead)",
                            "Smadge (sad and mad)"]),
    ("happy, wholesome", ["peepoHappy", "widepeepoHappy", "FeelsGoodMan", "Gladge", "FeelsStrongMan",
                          "Okayge (it's fine, okay)", "Prayge (hoping, praying it works)", "SeemsGood", "HeyGuys (hello)",
                          "o7 (salute: respect, goodbye, rip)"]),
    ("irony, denial, seeing it coming", ["Aware (realising something grim)", "Clueless (sure it'll be fine, it won't)",
                                         "Copium (in denial)", "Susge (suspicious)", "monkaHmm (thinking, suspicious)",
                                         "Stare", "Erm", "modCheck (looking around for someone)"]),
    ("confused", ["HUH", "WAYTOODANK (too much going on)", "FeelsDankMan"]),
    ("smug, sarcastic, dumb", ["EZ", "Kappa (sarcasm)", "Keepo", "5Head (big brain)", "3Head (no brain)",
                               "Jebaited (tricked)", "CoolStoryBob (boring story)", "BatChest (overexcited fan)",
                               "KKona", "SMOrc (just attack)", "NOTED (taking notes)"]),
    ("angry, annoyed", ["Madge", "SwiftRage", "DansGame (gross)", "BabyRage (whining)", "PJSalt (salty)"]),
    ("music, vibing, chatting", ["catJAM", "ratJAM", "pepeJAM", "PepePls", "Listening", "Chatting", "AYAYA",
                                 "PopCorn (watching the drama)"]),
    ("bored, sleepy", ["Bedge", "ResidentSleeper"]),
]
# Plain-text emotes chat knows when there are no emote pictures.
DEFAULT_EMOTES = ["KEKW", "OMEGALUL", "LUL", "ICANT", "Pog", "PogU", "POGGERS", "monkaS", "Sadge", "PepeHands",
                  "Aware", "Clueless", "Copium", "EZ", "5Head", "NOTED", "Stare", "catJAM", "D:", "BatChest",
                  "WAYTOODANK", "Kappa", "o7", "HUH", "Deadge"]


def _bare(entry: str) -> str:
    return entry.split(" (", 1)[0]


GROUP_OF = {_bare(e): label for label, names in EMOTE_GROUPS for e in names}


def emote_guide(names: list[str] | tuple) -> str:
    """The emotes chat may use, grouped by when they fit, for the system prompt. `names` are the ones this
    chat has; names that aren't in a group are listed last (your own emotes, mostly)."""
    have = list(dict.fromkeys(names))
    present = set(have)
    lines = []
    for label, entries in EMOTE_GROUPS:
        got = [e for e in entries if _bare(e) in present]
        if got:
            lines.append(f"  {label}: " + ", ".join(got))
    others = [n for n in have if n not in GROUP_OF]
    if others:
        lines.append("  this channel's own and other emotes: " + " ".join(others))
    return "\n".join(lines)


def related(name: str, have: set[str]) -> list[str]:
    """Other emotes for the same kind of moment ("KEKW" -> OMEGALUL, LULW...), among those this chat has."""
    label = GROUP_OF.get(name)
    if not label:
        return []
    for lab, entries in EMOTE_GROUPS:
        if lab == label:
            return [_bare(e) for e in entries if _bare(e) != name and _bare(e) in have]
    return []


EDGE_PUNCT = ".,!?;:\"'"


def fix_emotes(text: str, names: set[str] | frozenset, loose: bool = False) -> str:
    """Spells emote names the way the picture is named, so a near miss still shows as a picture:
    "Pog!" -> "Pog", "POGU" -> "PogU", "kekw" -> "KEKW". A lowercase word that's also a plain word
    ("aware", "clap", "listening") only becomes an emote when it's the whole message or `loose` (emote only)."""
    if not names:
        return text
    lower = {}
    for n in sorted(names):
        lower.setdefault(n.lower(), n)
    tokens = text.split(" ")
    whole = len([t for t in tokens if t]) == 1
    out = []
    for tok in tokens:
        if not tok or tok in names:
            out.append(tok)
            continue
        core = tok.strip(EDGE_PUNCT)
        if core in names:
            out.append(core)
            continue
        canon = lower.get(core.lower())
        if canon and (loose or whole or core != core.lower() or _unwordy(canon)):
            out.append(canon)
        else:
            out.append(tok)
    return " ".join(out)


def _unwordy(name: str) -> bool:
    """True for a name nobody types as a normal word: capitals after the first letter or digits (KEKW, monkaS)."""
    return any(c.isupper() or c.isdigit() for c in name[1:]) and len(name) >= 3


# ---- Style ----------------------------------------------------------------------------------------

EXCITED_MOODS = {"cheerful", "hype", "wholesome", "empathetic"}


def tidy(text: str, keep: set[str] | frozenset, moods: list[str] = ()) -> str:
    """Real chat types lowercase, without full stops, and saves "!" for excitement.
    `keep`: words whose capitals stay (emote and viewer names). ALL CAPS messages (yelling) stay as they are."""
    text = text.strip()
    if not text:
        return text
    letters = [c for c in text if c.isalpha()]
    yelling = len(letters) >= 2 and all(c.isupper() for c in letters)
    if not text.endswith("..."):
        text = re.sub(r"(?<=[^.\s])\.$", "", text)  # "nice play." -> "nice play"
    if not yelling and not (set(moods) & EXCITED_MOODS):
        text = re.sub(r"(?<=[^!\s])!+$", "", text)  # "nice!" -> "nice", but "!" alone and "LETS GO!!" stay
    if not yelling:
        first, sep, rest = text.partition(" ")
        word = first.strip(EDGE_PUNCT)
        # One-letter words stay ("W", "L", "F"), except "I"
        if (first[:1].isupper() and first[1:] == first[1:].lower() and word not in keep
                and (len(word) > 1 or word == "I") and not first.startswith("@")):
            text = first[:1].lower() + first[1:] + sep + rest
    return text.strip()


# Lines no real viewer types: an assistant talking, or scripted cheering.
ASSISTANT = re.compile(
    r"\b(as an ai|language model|great question|happy to help|i'?d be happy to|let me know if|feel free to|"
    r"i'?m here (to|for you)|hope this helps|as a viewer)\b", re.I)
CHEERLEADER = re.compile(
    r"\b(what an? (amazing|incredible|awesome|great|impressive|fantastic) (play|move|moment|run|shot|job|stream)|"
    r"you'?ve got this|keep up the (great|good|amazing) work|i love how you|my heart is racing|"
    r"no match for you|can'?t wait to see what you|that was (so|really) (intense|impressive|amazing)|"
    r"you'?re doing (great|amazing|awesome)|well played|great job)\b", re.I)


def sounds_scripted(text: str, glaze: bool, moods: list[str] = ()) -> bool:
    """True for a line that sounds like an AI or a scripted cheerleader, not a viewer. Cheering is fine
    when glazing is on or chat is in a cheerful mood."""
    if ASSISTANT.search(text):
        return True
    if glaze or set(moods) & EXCITED_MOODS:
        return False
    return bool(CHEERLEADER.search(text))


# ---- Repeats and overused bits -------------------------------------------------------------------

STOP = {"the", "a", "an", "is", "it", "to", "of", "and", "i", "you", "he", "she", "they", "this", "that", "in",
        "on", "for", "at", "be", "so", "im", "its", "was", "are", "just", "my", "me", "we", "do", "what", "chat"}


def norm(text: str) -> str:
    """For comparing messages: lowercase, no punctuation, single spaces."""
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def is_repeat(text: str, recent: list[str]) -> bool:
    """True when a message of three or more words says the same as one chat posted lately.
    Short ones ("W", "real", "KEKW KEKW") may repeat: that's how chat talks, and how spam waves look."""
    n = norm(text)
    if len(n.split()) < 3:
        return False
    return n in {norm(r) for r in recent}


SCORE = re.compile(r"^[+-]\d+$")  # "-2", "+2": norm() would strip the sign, so they're counted by themselves


def overused(recent: list[str], emote_names: set[str] | frozenset) -> list[str]:
    """Emotes and phrases chat has leaned on lately, to tell Claude to give them a rest.
    A score bit ("-2") in 3 or more recent messages, an emote in a quarter or more (at least 4),
    or a two-word phrase in 3 or more."""
    if len(recent) < 8:
        return []
    emote_count: Counter = Counter()
    scores: Counter = Counter()
    pairs: Counter = Counter()
    triples: Counter = Counter()
    for msg in recent:
        words = msg.split()
        emote_count.update({w for w in words if w in emote_names or w in GROUP_OF})
        scores.update({w for w in words if SCORE.match(w)})
        low = norm(msg).split()
        pairs.update({f"{a} {b}" for a, b in zip(low, low[1:]) if not (a in STOP and b in STOP)})
        triples.update({f"{a} {b} {c}" for a, b, c in zip(low, low[1:], low[2:])
                        if sum(w in STOP for w in (a, b, c)) < 2})
    limit = max(4, len(recent) // 4)
    out = [s for s, k in scores.most_common() if k >= 3]  # "-2" gets old fast
    out += [e for e, k in emote_count.most_common() if k >= limit]
    long = [p for p, k in triples.most_common() if k >= 3]
    # "bro is cooked", not also "bro is" and "is cooked"
    short = [p for p, k in pairs.most_common() if k >= 3 and not any(p in t for t in long)]
    out += [f'"{p}"' for p in long + short]
    return out[:6]


# ---- Spam waves -----------------------------------------------------------------------------------

WAVE_WORD = re.compile(r"^(W+|L+|\?+|!+|o7|\+2|-2|F)$", re.I)


def wave_token(text: str, emote_names: set[str] | frozenset) -> str:
    """The emote or bit a spam wave is made of ("KEKW", "W", "?"), or "" when the message isn't one.
    A wave message is one or two of the same short thing, like "KEKW" or "W W"."""
    words = text.split()
    if not 1 <= len(words) <= 3 or len(set(words)) != 1:
        return ""
    w = words[0]
    if w in emote_names or w in GROUP_OF or WAVE_WORD.match(w):
        return w
    return ""


def wave_echo(token: str, have: set[str]) -> str:
    """One more viewer joining a wave: the same thing, typed a bit differently, or a related emote."""
    if re.fullmatch(r"W+", token, re.I):
        return random.choice(["W", "WW", "WWWW", "W W W", "W"])
    if re.fullmatch(r"L+", token, re.I):
        return random.choice(["L", "LL", "L L L", "L"])
    if re.fullmatch(r"\?+", token):
        return "?" * random.randint(1, 6)
    if re.fullmatch(r"!+", token):
        return "!" * random.randint(1, 4)
    others = related(token, have)
    roll = random.random()
    if others and roll < 0.35:
        return random.choice(others)
    if roll < 0.7:
        return token
    return " ".join([token] * random.randint(2, 3))
