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

PERSONALITIES = [
    "hype machine: big energy, celebrates every small win, sometimes ALL CAPS",
    "backseater: gives unsolicited tips on what the streamer should do",
    "chill regular: friendly small talk, remembers things the streamer said earlier",
    "jokester: puns and silly jokes about whatever is on screen",
    "lurker: rarely talks; when they do it's tiny, like 'lol' or one emoji",
    "curious newcomer: just found the stream, asks simple questions",
    "lore nerd: knows trivia and details about the game or topic",
    "friendly roaster: teases the streamer when they mess up, never mean",
    "wholesome supporter: encouraging, compliments the streamer and other chatters",
    "emoji enthusiast: reacts mostly with emoji combos",
    "question asker: asks the streamer about themselves, their setup, their opinions",
    "storyteller: relates what happens on stream to their own life",
    "strategist: analyses decisions and predicts what happens next",
    "vibes person: comments on the music, the mood, the colours, the setup",
    "chaos gremlin: always votes for the funniest or worst possible choice",
    "night owl: mentions it's late where they are, half asleep but loyal",
    "competitive one: says they would have done it better, bets on outcomes",
    "snack person: always eating something, asks what the streamer is drinking",
]

MOD_PERSONALITY = "moderator: welcomes people, keeps chat friendly, reminds the streamer to hydrate"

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


def build_roster(count: int, seed: int, regulars: list[dict]) -> list[Viewer]:
    rng = random.Random(seed if seed else None)
    roster: list[Viewer] = []
    taken: set[str] = set()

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

    # Hand out badges among generated viewers: a mod or two, a VIP, some subscribers.
    gen = roster[len(roster) - generated:]
    if gen and not any("mod" in v.badges for v in roster):
        mods = gen[: max(1, len(gen) // 15)]
        for v in mods:
            v.badges.append("mod")
            v.personality = MOD_PERSONALITY
    others = [v for v in gen if not v.badges]
    if others:
        others[0].badges.append("vip")
    for v in others[1:]:
        if rng.random() < 0.35:
            v.badges.append("sub")
    return roster
