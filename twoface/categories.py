"""What you're streaming: Twitch-style categories, each with a short brief so chat talks like that community.

Pick one in the control panel (or set streamer.category in config.toml). Chat gets the name and the brief
with every batch, so a change takes effect at once. Claude already knows these games well: the brief
points it at what that game's chat actually talks about.
"""

from __future__ import annotations

import json
import logging
import re

from .config import ROOT

log = logging.getLogger("twoface.categories")

# (name, group, brief). The order is the dropdown's order within each group.
CATEGORIES: list[tuple[str, str, str]] = [
    # ---- Not a game ----
    ("Just Chatting", "Not a game",
     "No game: the streamer talks with chat, reacts to videos, reads chat, tells stories. Chat asks questions, "
     "gives opinions, bits and inside jokes, reacts to what's said and to whatever's on screen (videos, websites)."),
    ("IRL", "Not a game",
     "Out and about with a camera: chat comments on the place, people, food, the weather, backseats directions "
     "and asks where they are. No one shares anyone's real address or personal details."),
    ("Music", "Not a game",
     "Live music: chat reacts to songs, asks for requests and song names ('song?'), says 'catJAM', comments on "
     "vocals, instruments and the mix, asks about gear."),
    ("Art", "Not a game",
     "Drawing or painting live: chat comments on the piece as it develops, asks about brushes, tools and "
     "techniques, suggests colours and ideas, says 'clean lines' or 'the shading', jokes about undo."),
    ("Software and Game Development", "Not a game",
     "Programming live: chat reads the code, spots typos and bugs before the streamer does, argues about "
     "languages, editors, tabs vs spaces, asks what's being built, says 'it works on my machine'."),
    ("Talk Shows & Podcasts", "Not a game",
     "A talk show or podcast: chat reacts to takes and guests, agrees or argues, quotes funny lines, asks "
     "follow-up questions, says 'W take' or 'L take'."),
    ("Sports", "Not a game",
     "Watching or talking sports: chat reacts to plays, scores, refs and players, argues about teams, says "
     "who's washed, predicts results."),
    ("Food & Drink", "Not a game",
     "Cooking or eating on stream: chat comments on technique, seasoning, how it looks, says what they'd add, "
     "asks for the recipe, panics about raw chicken and knives."),
    ("Chess", "Not a game",
     "Chess: chat knows openings (Sicilian, London, Caro-Kann), blunders, forks, pins, en passant, Elo, bullet "
     "and blitz, backseats moves in notation ('Nf3', 'take the queen'), says '??' on blunders and 'brilliant'."),
    ("Variety", "Not a game",
     "A variety stream: the game changes. Chat works out what's being played from the screen and talks like "
     "that game's community."),

    # ---- Shooters ----
    ("Overwatch 2", "Shooters",
     "5v5 hero shooter: heroes (Ana, Kiriko, Mercy, Lucio, Genji, Tracer, Reinhardt, D.Va, Widowmaker, Hanzo...), "
     "ults ('nano', 'blade', 'grav'), tank diff, heal diff, swapping heroes, Push, Control, Escort, ranks "
     "Bronze to Champion, 'where are my heals', 'ult is ready'."),
    ("Valorant", "Shooters",
     "Tactical 5v5 shooter: agents (Jett, Reyna, Sage, Omen, Sova, Killjoy...), maps (Ascent, Bind, Haven), "
     "spike plant/defuse, ecos and buys, Vandal vs Phantom, Operator, one-taps, clutches, 1v3, rank Iron to "
     "Radiant, 'eco round', 'rotate'."),
    ("Counter-Strike", "Shooters",
     "CS2: maps (Mirage, Inferno, Dust2, Nuke, Ancient), AK, M4, AWP, deagle, smokes, flashes, molly, eco and "
     "force buys, clutches, A/B sites, 'rush B', Premier rating, Faceit, 'nt', 'nice flash'."),
    ("Fortnite", "Shooters",
     "Battle royale with building: the storm, drops, loot and shields, box fights, editing, cranking 90s, "
     "Victory Royale, zero build, skins, chests, 'third party', 'storm is closing'."),
    ("Apex Legends", "Shooters",
     "Squad battle royale: legends (Wraith, Pathfinder, Octane, Bloodhound, Lifeline...), ring, armor swaps, "
     "knockdowns, third parties, Kraber, R-301, champion squad, ranked RP, 'full purple', 'ring is closing'."),
    ("Call of Duty", "Shooters",
     "Call of Duty / Warzone: loadouts and metas, killstreaks, UAVs, campers, the Gulag, plates, buy stations, "
     "zone, 'sweaty lobby', 'skill-based matchmaking', 'snaking', K/D."),
    ("Rainbow Six Siege", "Shooters",
     "Tactical 5v5: operators (Ash, Thermite, Jäger, Valkyrie...), drones, reinforcing, droning, roamers, "
     "breaches, vertical play, 'sound', 'spawn peek', clutch, Champion rank."),
    ("Marvel Rivals", "Shooters",
     "6v6 Marvel hero shooter: heroes (Spider-Man, Iron Man, Hulk, Magneto, Luna Snow, Mantis, Psylocke...), "
     "team-ups, ults, tank/support/DPS diff, ranks Bronze to One Above All."),
    ("PUBG: Battlegrounds", "Shooters",
     "Battle royale: drops (Pochinki, Military Base), level 3 helmet, the blue zone, red zone, vehicles, "
     "sniping, 'winner winner chicken dinner'."),
    ("Escape from Tarkov", "Shooters",
     "Hardcore extraction shooter: raids, extracts, loot and stash, Scavs, PMCs, ammo types, Labs, Customs, "
     "Interchange, getting headshot by a Scav, 'insured', 'it's just Tarkov', 'gear fear'."),
    ("Destiny 2", "Shooters",
     "Looter shooter: raids, dungeons, Guardians, classes (Titan, Hunter, Warlock), exotics, god rolls, "
     "Gjallarhorn, light level, Crucible, Trials, 'wipe', 'dps phase'."),

    # ---- Battle arenas and strategy ----
    ("League of Legends", "Strategy & MOBA",
     "5v5 MOBA: champions (Yasuo, Lee Sin, Ahri, Thresh, Jinx, Teemo...), lanes, jungle, ganks, CS, "
     "dragon/Baron, flash, ult, tilt, 'jungle diff', 'gank top', 'ff 15', ranked Iron to Challenger, LP."),
    ("Dota 2", "Strategy & MOBA",
     "5v5 MOBA: heroes (Pudge, Invoker, Anti-Mage, Techies...), last hits and denies, Roshan, Aegis, "
     "Black King Bar, Blink, buyback, MMR, carry/support, 'pudge hook', 'gg go next'."),
    ("Teamfight Tactics", "Strategy & MOBA",
     "Auto battler: traits and comps, rolling down, leveling, econ and interest, carousel, 3-star units, "
     "items, augments, top 4, 'roll down', 'hit the 3 star'."),
    ("Hearthstone", "Strategy & MOBA",
     "Card game: decks and archetypes, mana curve, top decks, RNG, Battlegrounds, legend rank, "
     "'unlucky', 'what a high roll', counting lethal."),

    # ---- Survival, sandbox and co-op ----
    ("Minecraft", "Sandbox & survival",
     "Sandbox survival: creepers, Endermen, the Nether, the End, diamonds, netherite, redstone, builds, "
     "speedruns, mods and SMPs, 'don't dig straight down', 'water bucket clutch'."),
    ("Rust", "Sandbox & survival",
     "Survival PvP: bases and raids, C4 and rockets, offline raids, zergs, nakeds, the beach, wipe day, "
     "scrap, Outpost, 'door camping', 'roof campers'."),
    ("Lethal Company", "Sandbox & survival",
     "Co-op horror: quota, scrap, moons, the ship, monsters (Bracken, Coil-head, Jester, Thumper), "
     "proximity chat, 'don't look at it', 'leave them'."),
    ("Among Us", "Sandbox & survival",
     "Social deduction: crewmates and impostors, tasks, vents, sabotage, emergency meetings, 'sus', "
     "'vote them out', 'I saw them vent'."),
    ("Dead by Daylight", "Sandbox & survival",
     "1v4 horror: killers (Trapper, Nurse, Wraith, Ghostface...), survivors, gens, hooks, pallets, loops, "
     "tunneling, camping, perks, 'gen rush', 'pallet stun', 'hook them'."),
    ("Stardew Valley", "Sandbox & survival",
     "Cozy farming: crops and seasons, the community center, villagers and gifts, marriage, the mines, "
     "Joja, Pierre, ancient fruit, 'Abigail', 'water your crops'."),
    ("The Sims 4", "Sandbox & survival",
     "Life sim: Sims, building houses, drama, relationships, careers, deleting the pool ladder, "
     "mods and custom content, 'the Sims are suffering'."),

    # ---- RPGs and action ----
    ("Elden Ring", "RPG & action",
     "Soulslike: bosses (Margit, Radahn, Malenia, Messmer), runes, builds, Spirit Ashes, Mimic Tear, "
     "rolling, 'git gud', messages on the ground, 'let me solo her', 'skill issue'."),
    ("Baldur's Gate 3", "RPG & action",
     "D&D RPG: companions (Astarion, Shadowheart, Karlach, Lae'zel, Gale), dice rolls, nat 20s and nat 1s, "
     "dialogue choices, romance, 'save scum', 'Karlach deserved better'."),
    ("World of Warcraft", "RPG & action",
     "MMO: raids and Mythic+ keys, tanks/healers/DPS, wipes, loot, the Horde and Alliance, "
     "'for the Horde', parse logs, 'pull the boss', 'healer oom'."),
    ("Final Fantasy XIV", "RPG & action",
     "MMO: jobs, raids and trials, duty finder, glamour, mount farming, the 'free trial' meme, "
     "story moments and lore."),
    ("Path of Exile 2", "RPG & action",
     "ARPG: builds, the passive tree, crafting, currency (exalted, chaos, divine), maps, bosses, "
     "one-shots, league start, trade."),
    ("Diablo IV", "RPG & action",
     "ARPG: classes, builds, legendary and unique loot, Helltide, the Pit, Uber bosses, seasons, "
     "'it's a Diablo', 'one-shot'."),
    ("Old School RuneScape", "RPG & action",
     "Classic MMO: skilling grinds, 99s, bossing, the Grand Exchange, gold, ironman mode, PKing, "
     "'drop rate', 'dry streak', 'gz on 99'."),
    ("Pokémon", "RPG & action",
     "Pokémon games: catching, starters, gym leaders, shinies, Nuzlocke rules, type matchups, "
     "evolutions, 'it's super effective', 'shiny!!'."),
    ("Grand Theft Auto V", "RPG & action",
     "GTA V and roleplay servers: heists, cops and chases, cars, roleplay characters and storylines, "
     "'stay in character', 'meta gaming', 'NoPixel'."),

    # ---- Fighting, racing and sports games ----
    ("Street Fighter 6", "Fighting & sports",
     "Fighter: characters (Ryu, Ken, Chun-Li, Juri, Luke...), combos, Drive Impact, Drive Rush, "
     "punishes, frame data, anti-airs, Master rank, 'DI him', 'nice punish'."),
    ("Tekken 8", "Fighting & sports",
     "3D fighter: characters (Jin, Kazuya, Reina, King...), launchers, wall carries, Heat, rage arts, "
     "'Electric!', ranks, 'that's minus', 'don't press'."),
    ("Super Smash Bros. Ultimate", "Fighting & sports",
     "Platform fighter: characters, edgeguarding, ledge traps, smash attacks, stocks, spikes, "
     "'it's so over', Final Destination, no items, 'nice edgeguard'."),
    ("Rocket League", "Fighting & sports",
     "Car soccer: aerials, flip resets, ceiling shots, demos, kickoffs, boost, rotations, "
     "'What a save!', 'Calculated.', ranks Bronze to Supersonic Legend."),
    ("EA Sports FC", "Fighting & sports",
     "Football game: Ultimate Team, packs and walkouts, player ratings, skill moves, finesse shots, "
     "'scripted', 'the game is rigged', Weekend League, Division Rivals."),
    ("Fall Guys", "Fighting & sports",
     "Party battle royale: rounds, getting grabbed, Hex-A-Gone, the final, 'slime climb', crowns."),
    ("GeoGuessr", "Fighting & sports",
     "Guessing the country from Street View: bollards, road lines, license plates, Google car meta, "
     "the sun, languages on signs, 'that's Brazil', '5k'."),

    # ---- Retro and challenges ----
    ("Retro", "Retro & challenges",
     "Retro games: nostalgia, old consoles, speedrun tricks, glitches, save states, 'I had this as a kid'."),
    ("Speedrun", "Retro & challenges",
     "Speedrunning: splits, PBs, world records, resets, RNG, routes, skips, the timer, 'reset', 'PB pace', "
     "'gold split'."),
]

GROUPS = list(dict.fromkeys(group for _, group, _ in CATEGORIES))
BRIEFS = {name: brief for name, _, brief in CATEGORIES}
STATE = ROOT / "twoface_state.json"  # what you picked last time, so it's still picked after a restart


def clean(value) -> str:
    """A category name from the control panel: one of the list, or your own (another game). "" = not set."""
    text = re.sub(r"[\x00-\x1f<>]", "", str(value or "")).strip()
    return text[:60]


def describe(name: str) -> str:
    """What chat is told about what's being streamed. Empty when nothing is picked."""
    if not name:
        return ""
    brief = BRIEFS.get(name)
    if brief:
        return (f"What's being streamed (picked by the streamer): {name}. {brief} Viewers know it well: they "
                "talk like its community, with its terms, names and memes, and they know its mechanics, metas "
                "and pros. Still react to what's on screen; if the screen clearly shows something else, go by "
                "the screen.")
    return (f"What's being streamed (picked by the streamer): {name}. Viewers know it well: they talk like its "
            "community, with its own terms, characters, mechanics and memes. Still react to what's on screen.")


def public() -> list[dict]:
    """The list for the control panel's dropdown."""
    return [{"name": name, "group": group} for name, group, _ in CATEGORIES]


def load_saved(default: str = "") -> str:
    try:
        data = json.loads(STATE.read_text("utf-8"))
        if isinstance(data, dict) and "category" in data:
            return clean(data["category"])
    except (OSError, ValueError):
        pass
    return clean(default)


def save(name: str) -> None:
    try:
        data = json.loads(STATE.read_text("utf-8")) if STATE.exists() else {}
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data["category"] = name
    try:
        STATE.write_text(json.dumps(data, indent=1), "utf-8")
    except OSError as e:
        log.warning("Couldn't remember what you're streaming (%s).", e)
