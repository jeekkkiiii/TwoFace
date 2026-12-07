"""Emotes as pictures: Twitch, BTTV and 7TV emotes downloaded to this PC, plus your own uploads.

Everything lives in the emotes/ folder next to config.toml:
  emotes/emotes.json   which emote names exist and which file each one shows
  emotes/downloaded/   pictures fetched from Twitch, BTTV and 7TV ("Download emotes" in the control panel)
  emotes/custom/       pictures you uploaded

Chat types emote names as plain words ("KEKW"); the overlay swaps each known name for its picture.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import secrets
import time
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("twoface.emotes")

ROOT = Path(__file__).resolve().parent.parent / "emotes"

# Twitch's own global emotes: (name, id). Their pictures are at static-cdn.jtvnw.net, no login needed.
TWITCH = [
    ("Kappa", "25"), ("LUL", "425618"), ("PogChamp", "305954156"), ("Kreygasm", "41"), ("4Head", "354"),
    ("DansGame", "33"), ("ResidentSleeper", "245"), ("NotLikeThis", "58765"), ("SeemsGood", "64138"),
    ("HeyGuys", "30259"), ("BabyRage", "22639"), ("WutFace", "28087"), ("FailFish", "360"), ("SMOrc", "52"),
    ("CoolStoryBob", "123171"), ("Jebaited", "114836"), ("PJSalt", "36"), ("SwiftRage", "34"),
    ("MrDestructoid", "28"), ("Keepo", "1902"), ("BloodTrail", "69"), ("HotPokket", "357"), ("PopCorn", "724216"),
]

# The emotes Twitch chat uses most, most used first. Each is looked up on 7TV by its exact name (the most popular
# version wins). These, plus your own, are the ones chat is told about, so it uses them where they fit.
POPULAR = [
    "KEKW", "OMEGALUL", "LULW", "Pog", "PogU", "POGGERS", "monkaS", "monkaW", "Sadge", "PepeHands", "Copium",
    "Clueless", "Aware", "ICANT", "catJAM", "NOTED", "Stare", "BatChest", "5Head", "PepeLaugh", "EZ", "Clap",
    "D:", "WAYTOODANK", "peepoHappy", "peepoSad", "widepeepoHappy", "Okayge", "Prayge", "Bedge", "Madge", "HUH",
    "Susge", "xdd", "Deadge", "Chatting", "Listening", "GIGACHAD", "modCheck", "peepoClap", "KEKL", "pepeJAM",
    "ratJAM", "monkaHmm", "FeelsBadMan", "FeelsGoodMan", "FeelsStrongMan", "FeelsDankMan", "AYAYA", "KKona",
    "o7", "WICKED", "Erm", "Smadge", "BibleThump", "PepePls", "Gladge", "3Head", "LETSGO",
]

# Never downloaded, whatever the emote services list: names that read as slurs or are sexual.
SKIP = {"gayge", "trihard", "pepega", "twat", "gachigasm", "gachibass", "gachihyper", "nam"}

# 7TV emote flags that keep an emote out: private, zero-width (drawn on top of another emote),
# sexual, epilepsy warning, edgy, not allowed on Twitch.
SEVENTV_BAD_FLAGS = 1 | 256 | 65536 | 131072 | 262144 | 16777216

NAME = re.compile(r"^[A-Za-z0-9_:()!?&'\-]{1,30}$")
FILE = re.compile(r"^[A-Za-z0-9_-]{1,80}\.(png|gif|webp|jpg)$")
FORMATS = {"PNG": "png", "GIF": "gif", "WEBP": "webp", "JPEG": "jpg"}
MAX_UPLOAD = 2 * 1024 * 1024
PROMPT_LIMIT = 100  # emote names chat is told about; the rest still show as pictures when used


@dataclass
class Emote:
    name: str
    file: str      # file name inside downloaded/ or custom/
    source: str    # "twitch", "bttv", "7tv" or "custom"
    prompt: bool   # chat is told about it

    @property
    def url(self) -> str:
        return f"/emotes/{'custom' if self.source == 'custom' else 'downloaded'}/{self.file}"

    def public(self) -> dict:
        return {"name": self.name, "url": self.url, "source": self.source}


def valid_name(name: str) -> bool:
    from .brain import allowed

    return bool(NAME.match(name)) and any(c.isalnum() for c in name) and allowed(name) and name.lower() not in SKIP


class EmoteStore:
    def __init__(self, root: Path = ROOT):
        self.root = root
        self.downloaded: list[Emote] = []
        self.custom: list[Emote] = []
        self.busy = False  # a download is running
        self.progress = ""  # what the download is doing, for the control panel
        self.on_change = None  # async callback: the emote list changed
        self._names: set[str] = set()
        self.load()

    # ---- reading --------------------------------------------------------------------------------

    def load(self) -> None:
        try:
            data = json.loads((self.root / "emotes.json").read_text("utf-8"))
        except (OSError, ValueError):
            data = {}
        def read(key, folder):
            out = []
            for e in data.get(key) or []:
                try:
                    em = Emote(str(e["name"]), str(e["file"]), str(e["source"]), bool(e.get("prompt")))
                except (KeyError, TypeError):
                    continue
                if FILE.match(em.file) and (self.root / folder / em.file).is_file():
                    out.append(em)
            return out
        self.downloaded = read("downloaded", "downloaded")
        self.custom = read("custom", "custom")
        self._reindex()

    def _save(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        data = {key: [{"name": e.name, "file": e.file, "source": e.source, "prompt": e.prompt} for e in items]
                for key, items in (("downloaded", self.downloaded), ("custom", self.custom))}
        tmp = self.root / "emotes.json.tmp"
        tmp.write_text(json.dumps(data, indent=1), "utf-8")
        tmp.replace(self.root / "emotes.json")

    def _reindex(self) -> None:
        self._names = {e.name for e in self.all()}

    def all(self) -> list[Emote]:
        """Every emote, your own first. Your own win over a downloaded one with the same name."""
        mine = {e.name for e in self.custom}
        return self.custom + [e for e in self.downloaded if e.name not in mine]

    def names(self) -> set[str]:
        return self._names

    def public(self) -> list[dict]:
        return [e.public() for e in self.all()]

    def prompt_names(self) -> list[str]:
        """The emote names chat is told about: your own first, then the popular downloaded ones."""
        return [e.name for e in self.all() if e.source == "custom" or e.prompt][:PROMPT_LIMIT]

    def file_path(self, folder: str, file: str) -> Path | None:
        if folder not in ("downloaded", "custom") or not FILE.match(file):
            return None
        path = self.root / folder / file
        return path if path.is_file() else None

    # ---- your own emotes ------------------------------------------------------------------------

    async def add_custom(self, name: str, data: bytes) -> str:
        """Adds (or replaces) one of your own emotes. Returns "" when it worked, else what's wrong."""
        name = name.strip()
        if not valid_name(name):
            return ("Emote names are one word, up to 30 characters: letters, numbers and _ - : ( ) ! ? "
                    "(and nothing rude).")
        if len(data) > MAX_UPLOAD:
            return "That picture is too big: 2 MB at most."
        ext = picture_type(data)
        if not ext:
            return "That isn't a picture TwoFace can show: use PNG, GIF, WebP or JPG."
        folder = self.root / "custom"
        folder.mkdir(parents=True, exist_ok=True)
        file = f"{secrets.token_hex(8)}.{ext}"
        (folder / file).write_bytes(data)
        old = [e for e in self.custom if e.name == name]
        self.custom = [e for e in self.custom if e.name != name] + [Emote(name, file, "custom", True)]
        for e in old:
            (folder / e.file).unlink(missing_ok=True)
        self._save()
        self._reindex()
        log.info("Added your emote %s.", name)
        await self._changed()
        return ""

    async def remove(self, name: str) -> bool:
        """Removes one of your own emotes, or else a downloaded one (until the next download)."""
        for items, folder in ((self.custom, "custom"), (self.downloaded, "downloaded")):
            hit = [e for e in items if e.name == name]
            if hit:
                for e in hit:
                    items.remove(e)
                    (self.root / folder / e.file).unlink(missing_ok=True)
                self._save()
                self._reindex()
                log.info("Removed the emote %s.", name)
                await self._changed()
                return True
        return False

    async def _changed(self) -> None:
        if self.on_change:
            await self.on_change()

    # ---- downloading ----------------------------------------------------------------------------

    async def download(self) -> None:
        """Fetches Twitch's global emotes, BTTV's and 7TV's global emotes, and the popular ones from 7TV.
        Runs in the background; the control panel shows how far it got."""
        if self.busy:
            return
        self.busy = True
        try:
            await self._download()
        except Exception as e:  # never take TwoFace down over emotes
            log.warning("Couldn't download emotes: %s", e)
            self.progress = f"Download failed: {e}"
        finally:
            self.busy = False
            await self._changed()

    async def _download(self) -> None:
        import aiohttp

        self.progress = "Finding emotes..."
        await self._changed()
        timeout = aiohttp.ClientTimeout(total=30)
        # trust_env: use the PC's proxy settings, if it has any.
        async with aiohttp.ClientSession(timeout=timeout, trust_env=True,
                                         headers={"User-Agent": "TwoFace (stream chat overlay)"}) as http:
            # (name, source, id, picture URL, file extension, chat is told about it)
            wanted: list[tuple[str, str, str, str, str, bool]] = []
            popular = {n: i for i, n in enumerate(POPULAR)}

            for name, eid in TWITCH:
                wanted.append((name, "twitch", eid,
                               f"https://static-cdn.jtvnw.net/emoticons/v2/{eid}/default/dark/2.0", "png", True))
            try:
                for e in await _json(http, "https://api.betterttv.net/3/cached/emotes/global"):
                    if e.get("modifier"):
                        continue
                    wanted.append((str(e["code"]), "bttv", str(e["id"]),
                                   f"https://cdn.betterttv.net/emote/{e['id']}/2x.webp", "webp", e["code"] in popular))
            except Exception as e:
                log.warning("Couldn't get BTTV's emote list (%s); skipping BTTV.", e)
            try:
                data = await _json(http, "https://7tv.io/v3/emote-sets/global")
                for e in data.get("emotes") or []:
                    d = e.get("data") or {}
                    if (e.get("flags", 0) | d.get("flags", 0)) & SEVENTV_BAD_FLAGS or not d.get("listed", True):
                        continue
                    if e.get("name") in popular:
                        continue  # 7TV's global set changes with the seasons: popular ones come from the search below
                    wanted.append((str(e["name"]), "7tv", str(e["id"]),
                                   f"https://cdn.7tv.app/emote/{e['id']}/2x.webp", "webp", e["name"] in popular))
            except Exception as e:
                log.warning("Couldn't get 7TV's global emotes (%s); skipping them.", e)

            have = {w[0] for w in wanted}
            missing = [n for n in POPULAR if n not in have]
            sem = asyncio.Semaphore(4)

            async def find(name: str):
                async with sem:
                    try:
                        return name, await _seventv_search(http, name)
                    except Exception as e:
                        log.info("7TV search for %s failed: %s", name, e)
                        return name, None
            for name, eid in await asyncio.gather(*(find(n) for n in missing)):
                if eid:
                    wanted.append((name, "7tv", eid, f"https://cdn.7tv.app/emote/{eid}/2x.webp", "webp", True))

            # One picture per name: the first source wins (Twitch, then BTTV, then 7TV).
            seen: set[str] = set()
            todo = []
            for w in wanted:
                if w[0] in seen or not valid_name(w[0]):
                    continue
                seen.add(w[0])
                todo.append(w)

            folder = self.root / "downloaded"
            folder.mkdir(parents=True, exist_ok=True)
            done: list[Emote] = []
            count = 0
            fetch_sem = asyncio.Semaphore(8)

            async def fetch(w):
                nonlocal count
                name, source, eid, url, ext, prompt = w
                file = f"{source}_{re.sub(r'[^A-Za-z0-9_-]', '', eid)}.{ext}"
                path = folder / file
                async with fetch_sem:
                    if not path.is_file():
                        try:
                            async with http.get(url) as r:
                                r.raise_for_status()
                                data = await r.read()
                        except Exception as e:
                            log.info("Couldn't download the emote %s: %s", name, e)
                            return None
                        if len(data) > MAX_UPLOAD * 2 or not picture_type(data):
                            return None
                        path.write_bytes(data)
                    count += 1
                    if count % 20 == 0:
                        self.progress = f"Downloading pictures... {count} of {len(todo)}"
                        await self._changed()
                    return Emote(name, file, source, prompt)
            for em in await asyncio.gather(*(fetch(w) for w in todo)):
                if em:
                    done.append(em)

        if not done:
            # Offline, or the emote services changed: keep what was there.
            self.progress = "Couldn't download any emotes. Check your internet connection and try again."
            log.warning("Emotes: %s", self.progress)
            return
        # Popular ones in POPULAR's order first, so the most used are the ones chat is told about.
        done.sort(key=lambda e: (popular.get(e.name, 999) if e.prompt else 1000))
        keep = {e.file for e in done}
        for f in folder.iterdir():
            if f.is_file() and f.name not in keep:
                f.unlink(missing_ok=True)
        self.downloaded = done
        self._save()
        self._reindex()
        self.progress = f"{len(done)} emotes downloaded ({time.strftime('%Y-%m-%d %H:%M')})."
        log.info("Emotes: %s", self.progress)


async def _json(http, url: str, **kw):
    async with http.request(kw.pop("method", "GET"), url, **kw) as r:
        r.raise_for_status()
        return await r.json(content_type=None)


SEVENTV_SEARCH = ("query($q:String!){emotes(query:$q,page:1,limit:10,filter:{exact_match:true},"
                  "sort:{value:\"popularity\",order:DESCENDING}){items{id name flags listed}}}")


async def _seventv_search(http, name: str) -> str | None:
    """The id of the most popular 7TV emote called exactly `name` (capitals matter), or None."""
    data = await _json(http, "https://7tv.io/v3/gql", method="POST",
                       json={"query": SEVENTV_SEARCH, "variables": {"q": name}})
    for e in ((data.get("data") or {}).get("emotes") or {}).get("items") or []:
        if e.get("name") == name and e.get("listed") and not (e.get("flags") or 0) & SEVENTV_BAD_FLAGS:
            return str(e["id"])
    return None


def picture_type(data: bytes) -> str:
    """"png", "gif", "webp" or "jpg" for a picture TwoFace can show, else ""."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as img:
            fmt = img.format
            img.verify()
    except Exception:
        return ""
    return FORMATS.get(fmt or "", "")
