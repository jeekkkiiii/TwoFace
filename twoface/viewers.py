"""The cast of fake viewers: usernames, colours, badges and personalities."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

ADJECTIVES = [
    "sleepy", "cosmic", "salty", "tiny", "spicy", "fuzzy", "lucky", "sneaky", "chill",
    "grumpy", "turbo", "mellow", "crispy", "silent", "wobbly", "brave", "lazy", "neon",
    "frosty", "humble", "rusty", "witty", "soggy", "feral", "cozy", "velvet", "rapid",
    "quiet", "lunar", "pixel", "retro", "golden", "midnight", "electric", "dusty", "jolly",
]
NOUNS = [
    "mango", "otter", "pancake", "goblin", "cactus", "noodle", "falcon", "pickle", "wizard",
    "toast", "panda", "comet", "badger", "waffle", "kraken", "biscuit", "fern", "llama",
    "turnip", "raven", "dumpling", "yeti", "pigeon", "taco", "moth", "sprout", "gecko",
    "nugget", "walrus", "beetle", "muffin", "lynx", "potato", "squid", "bean", "hamster",
]

# Described by how each viewer types in chat, not as movie characters: that keeps messages short and real.
PERSONALITIES = [
    "spammer: mostly emotes and one-word reactions (an emote, W, ????), joins every spam wave",
    "backseater: short commands about what the streamer should do ('use the shield', 'go left', 'why didnt you heal')",
    "regular: here every stream, inside jokes, brings up earlier moments, dry humour",
    "deadpan: one-line sarcastic takes ('this is going great', 'masterclass', 'speedrun to death'), never uses '!'",
    "lurker: almost never talks; when they do it's a single emote or 'lol'",
    "newcomer: asks things like 'what game is this' or 'how long have they been live', gets 'first time?' back",
    "lore nerd: drops one-line facts about the game, 'actually' energy, gets called a nerd",
    "playful hater: 'L', 'washed', '-2', 'unfollowed', roasts every mistake, never actually leaves",
    "copycat: copies the funniest message in chat word for word, starts spam waves",
    "clipper: 'CLIP IT', 'clip that', 'thats going in the compilation' at big moments",
    "doomer: 'its over', 'were cooked', Sadge, Copium; expects every attempt to fail, 'we're so back' when it doesn't",
    "hype goblin: ALL CAPS when something good happens ('LETS GOOO', 'POGGERS'), otherwise quiet",
    "question spammer: random short questions ('rank?', 'sens?', 'song?', 'what keyboard is that')",
    "predictor: calls what happens next in a few words ('dying here', 'called it' when right, 'Clueless' when wrong)",
    "gambler: bets channel points on everything ('all in on fail', 'ez points', 'i lost 10k points')",
    "night owl: it's 3am where they are, half asleep, typos everywhere",
    "chaos gremlin: always votes for the worst possible choice ('do it', 'press it', 'do it coward')",
    "chatter: talks to other viewers more than the streamer ('@name true', '@name nah ur wrong')",
]


# Bright colours that read well on a dark, see-through background.
COLORS = [
    "#FF6B6B", "#FFA94D", "#FFD43B", "#A9E34B", "#69DB7C", "#38D9A9", "#3BC9DB",
    "#4DABF7", "#748FFC", "#9775FA", "#DA77F2", "#F783AC", "#FF8787", "#63E6BE",
    "#74C0FC", "#B197FC", "#FFC078", "#8CE99A",
]


@dataclass
class Viewer:
    name: str
    color: str
    personality: str
    badges: list[str] = field(default_factory=list)
    chatty: str = ""  # mods only: "rarely", "sometimes" or "often"

    def public(self) -> dict:
        return {"name": self.name, "color": self.color, "badges": self.badges}


def _make_name(rng: random.Random, taken: set[str]) -> str:
    for _ in range(200):
        a, n = rng.choice(ADJECTIVES), rng.choice(NOUNS)
        style = rng.random()
        if style < 0.22:
            name = f"{a.capitalize()}{n.capitalize()}"
        elif style < 0.40:
            name = f"{a}_{n}"
        elif style < 0.55:
            name = f"{n}{rng.randint(2, 999)}"
        elif style < 0.68:
            name = f"{a}{n}{rng.choice(['', '_', ''])}{rng.choice(['', 'tv', 'gg', 'x', ''])}"
        elif style < 0.78:
            name = f"the{n}{rng.choice(['', 'man', 'lord', 'queen', 'king'])}"
        elif style < 0.86:
            name = f"{n.capitalize()}{rng.choice(NOUNS).capitalize()}"
        elif style < 0.93:
            name = f"x{a.capitalize()}{n.capitalize()}x"
        else:
            name = f"{a}{rng.choice(['_', ''])}{n}{rng.randint(1, 99)}"
        if name.lower() not in taken and 3 <= len(name) <= 25:
            taken.add(name.lower())
            return name
    raise RuntimeError("could not generate a unique username")


LINE_WORDS = {"note", "memory"}  # Claude's own reply lines, "NOTE: ..." and "MEMORY: ...", not viewers


def build_roster(count: int, seed: int, regulars: list[dict], mods=()) -> list[Viewer]:
    """Your regulars, then generated viewers up to `count`, then your mods (on top of `count`)."""
    from .mods import mod_viewer

    rng = random.Random(seed if seed else None)
    roster: list[Viewer] = []
    mod_names = {str(m.get("name", "")).lower() for m in mods}
    taken: set[str] = set(mod_names) | LINE_WORDS  # a viewer called "Note" would read as a NOTE: line

    for i, reg in enumerate(regulars):
        name = str(reg.get("name", "")).strip()
        if not name or name.lower() in taken:
            continue
        taken.add(name.lower())
        roster.append(
            Viewer(
                name=name,
                color=str(reg.get("color") or COLORS[i % len(COLORS)]),
                personality=str(reg.get("personality") or rng.choice(PERSONALITIES)),
                badges=[b for b in reg.get("badges", []) if b in ("mod", "vip", "sub")],
            )
        )

    personalities = PERSONALITIES[:]
    rng.shuffle(personalities)
    generated = max(0, count - len(roster))
    for i in range(generated):
        roster.append(
            Viewer(
                name=_make_name(rng, taken),
                color=rng.choice(COLORS),
                personality=personalities[i % len(personalities)],
            )
        )

    # Hand out badges among generated viewers: a VIP and some subscribers. Mods are yours (Settings > Mods).
    gen = roster[len(roster) - generated:]
    others = [v for v in gen if not v.badges]
    if others:
        others[0].badges.append("vip")
    for v in others[1:]:
        if rng.random() < 0.35:
            v.badges.append("sub")
    roster += [mod_viewer(m) for m in mods]
    return roster


# How often each kind of viewer talks: lurkers hardly ever, spammers and regulars all the time.
TALKATIVE = {
    "spammer": 3.0, "copycat": 2.5, "regular": 2.5, "chatter": 2.5, "deadpan": 2.0, "backseater": 2.0,
    "playful hater": 2.0, "chaos gremlin": 1.6, "doomer": 1.5, "predictor": 1.5, "question spammer": 1.5,
    "lore nerd": 1.2, "gambler": 1.2, "clipper": 1.0, "hype goblin": 1.0, "night owl": 1.0, "newcomer": 1.0,
    "moderator": 0.7, "lurker": 0.25,
}
# The kinds who pile into spam waves.
WAVERS = {"spammer", "copycat", "hype goblin", "regular", "chaos gremlin", "clipper", "playful hater", "chatter"}


def kind(v: Viewer) -> str:
    """The viewer's type, like "backseater", from their personality."""
    return v.personality.split(":", 1)[0].strip()[:40]


class Crowd:
    """Who's watching right now and who's typing in each batch. Picked in code, not by Claude: a light model
    left to choose keeps using the same few names, and lurkers end up talking as much as anyone.
    Viewers drift in and out over the stream, and someone who just arrived may say hi."""

    def __init__(self, roster: list[Viewer], seed: int | None = None):
        self.roster = roster
        self.rng = random.Random(seed)
        start = max(1, int(len(roster) * 0.6))
        self.here: set[str] = {v.name for v in self.rng.sample(roster, k=min(start, len(roster)))}
        self.arrived: list[str] = []  # joined since the last batch

    def drift(self) -> None:
        """Between batches: now and then someone leaves, and someone new comes in."""
        self.arrived = []
        if len(self.roster) < 4:
            self.here = {v.name for v in self.roster}
            return
        for v in self.roster:
            if v.name in self.here:
                if self.rng.random() < 0.015 and len(self.here) > len(self.roster) // 3:
                    self.here.discard(v.name)
            elif self.rng.random() < 0.03:
                self.here.add(v.name)
                self.arrived.append(v.name)

    def weight(self, v: Viewer, moods: list[str]) -> float:
        from .mods import CHATTY

        w = CHATTY.get(v.chatty) or TALKATIVE.get(kind(v), 1.2)
        if kind(v) == "hype goblin" and "hype" in moods:
            w = 3.0
        if v.name in self.arrived:
            w += 1.5  # just got here: likely to say hi
        return w

    def pick(self, count: tuple[int, int], moods: list[str] = ()) -> list[Viewer]:
        """The viewers typing in the next batch: a few more than the messages asked for, so it doesn't
        read like a roll call, weighted by how talkative each kind is."""
        here = [v for v in self.roster if v.name in self.here] or list(self.roster)
        want = min(len(here), max(2, count[1] + 2))
        chosen: list[Viewer] = []
        pool = here[:]
        while pool and len(chosen) < want:
            weights = [self.weight(v, list(moods)) for v in pool]
            v = self.rng.choices(pool, weights=weights, k=1)[0]
            chosen.append(v)
            pool.remove(v)
        return chosen

    def wavers(self, exclude: set[str]) -> list[Viewer]:
        """Viewers who'd join a spam wave right now."""
        return [v for v in self.roster if v.name in self.here and kind(v) in WAVERS and v.name not in exclude]
