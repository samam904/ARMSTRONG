"""Installed Steam games: read Steam's own library files, launch through steam://. No account access needed."""
import os
import re
from pathlib import Path

from armstrong.core import platform as P
from armstrong.core import store


def _steam_roots():
    roots = []
    if store.get("steam_path"):
        roots.append(Path(store.get("steam_path")))
    if P.WIN:
        try:
            import winreg
            for hive, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"), (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
                try:
                    with winreg.OpenKey(hive, key) as k:
                        v = winreg.QueryValueEx(k, "SteamPath" if hive == winreg.HKEY_CURRENT_USER else "InstallPath")[0]
                        roots.append(Path(v))
                except OSError:
                    pass
        except ImportError:
            pass
        roots.append(Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam")
    else:
        h = Path.home()
        roots += [h / ".local/share/Steam", h / ".steam/steam", h / ".var/app/com.valvesoftware.Steam/.local/share/Steam"]
    seen, out = set(), []
    for r in roots:
        try:
            rr = r.resolve()
        except OSError:
            continue
        if rr.exists() and rr not in seen:
            seen.add(rr); out.append(rr)
    return out


def _library_dirs(root):
    dirs = [root / "steamapps"]
    vdf = root / "steamapps" / "libraryfolders.vdf"
    try:
        for m in re.finditer(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="replace")):
            dirs.append(Path(m.group(1).replace("\\\\", "\\")) / "steamapps")
    except OSError:
        pass
    return dirs


SKIP = re.compile(r"(Steamworks Common|Redistributables|Proton|Steam Linux Runtime|SteamVR)", re.I)


def games():
    found = {}
    for root in _steam_roots():
        for d in _library_dirs(root):
            try:
                for acf in d.glob("appmanifest_*.acf"):
                    t = acf.read_text(encoding="utf-8", errors="replace")
                    appid = re.search(r'"appid"\s+"(\d+)"', t)
                    name = re.search(r'"name"\s+"([^"]+)"', t)
                    if appid and name and not SKIP.search(name.group(1)):
                        found[appid.group(1)] = name.group(1)
            except OSError:
                continue
    return sorted(({"appid": a, "name": n} for a, n in found.items()), key=lambda g: g["name"].lower())


def launch(game):
    ok = P.open_external(f"steam://rungameid/{game['appid']}")
    return f"Launching {game['name']}." if ok else "Couldn't hand the game to Steam. Is Steam installed?"


from functools import lru_cache
_lru_abbr = lru_cache(maxsize=4096)

# ---------------------------------------------------------------- short names: "mw2", "gta5", "cs2", or your own nicknames
_NUM = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10"}
_ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10", "xi": "11", "xii": "12"}
_SMALL = {"of", "the", "a", "an", "and", "in", "on", "for", "to"}


def norm(text):
    """Lower case, no symbols: 'Call of Duty®: Modern Warfare® II' -> 'call of duty modern warfare ii'."""
    t = re.sub(r"[®™©]", "", str(text).lower()).replace("&", " and ").replace("'", "")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def _words(name):
    out = []
    for w in norm(name).split():
        out.append(w)
    return out


@_lru_abbr
def abbreviations(name):
    """Every short form people actually type: initials (with or without 'of/the'), numbers as digits,
    roman numerals as digits, and the initials of the subtitle ('mw2' for '... Modern Warfare 2')."""
    ws = _words(name)
    if not ws:
        return set()
    variants = set()

    def tok(w, style):
        if w.isdigit():
            return w
        if style == "digit" and w in _ROMAN:
            return _ROMAN[w]
        if style == "digit" and w in _NUM:
            return _NUM[w]
        if w in _ROMAN and style == "roman":
            return w
        return w[0]

    for style in ("digit", "roman", "plain"):
        for keep_small in (True, False):
            seq = [w for w in ws if keep_small or w not in _SMALL]
            parts = [tok(w, style) for w in seq]
            if len(parts) >= 2:
                variants.add("".join(parts))
            # subtitle / tail initials: '... modern warfare 2' -> 'mw2' (at least 2 words, and the tail must end the name)
            for i in range(1, len(parts) - 1):
                tail = parts[i:]
                if len(tail) >= 2:
                    variants.add("".join(tail))
            # any run of words in the middle or start: 'gta' (Grand Theft Auto V), 'tesv', 'r6' (Rainbow Six Siege)
            for i in range(0, len(parts)):
                for j in range(i + 2, len(parts)):
                    run = "".join(parts[i:j])
                    if len(run) >= 2 and any(c.isdigit() for c in run) or len(run) >= 3:
                        variants.add(run)
            # initials + last word: 'gmod' for "Garry's Mod"
            if len(seq) >= 2 and not seq[-1].isdigit():
                variants.add("".join(parts[:-1]) + seq[-1])
    # first word + number: 'gta 5' -> 'gta5' style is covered above; also 'doom2016'-style word+digits
    if len(ws) >= 2 and ws[-1].isdigit():
        variants.add(ws[0] + ws[-1])
    return {v for v in variants if len(v) >= 2}


# ---------------------------------------------------------------- the names a person would actually say
# Words that never help tell a game apart: editions, re-releases, "game of the year"...
_EDITION = re.compile(r"\b(special|definitive|anniversary|complete|deluxe|ultimate|enhanced|legendary|gold|premium|standard|digital|"
                      r"collectors|directors|royal|extended|expanded|goty|game of the year|remastered|remaster|remake|hd|vr|"
                      r"edition|cut|version|collection|bundle|pack|redux|reloaded|classic|legacy|enhanced edition)\b")
# Publisher or famous-name prefixes people drop: "Tom Clancy's Rainbow Six Siege" -> "rainbow six siege"
_BRAND = re.compile(r"^(tom clancys|sid meiers|marvels|disneys|disney|warhammer 40 000|warhammer 40k|warhammer|star wars|"
                    r"the legend of|lego|james camerons|clive barkers|american mcgees|frank herberts|peter jacksons|brutal|"
                    r"microsoft|ubisofts|bethesdas)(\s+|$)")
# Single words people shorten: "Battlefield 2042" -> "bf2042", "PLAYERUNKNOWN'S BATTLEGROUNDS" -> "pubg"
_COMPOUND = {"battlefield": "bf", "battlegrounds": "bg", "playerunknowns": "pu", "counterstrike": "cs", "warframe": "wf",
             "minecraft": "mc", "fortnite": "fn", "overwatch": "ow", "starcraft": "sc", "warcraft": "wc", "stardew": "sd",
             "deathloop": "dl", "titanfall": "tf", "borderlands": "bl", "battlefront": "bf", "spiderman": "sm",
             "witcher": "tw", "skyrim": "skyrim", "subnautica": "subnautica", "terraria": "terraria"}
# Names everyone uses that no rule could guess
_FAMOUS = {"counter strike global offensive": ["csgo", "cs go"], "counter strike 2": ["cs", "cs2"],
           "playerunknowns battlegrounds": ["pubg"], "pubg battlegrounds": ["pubg"], "dota 2": ["dota"],
           "team fortress 2": ["tf2"], "garrys mod": ["gmod"], "grand theft auto v": ["gta", "gta5", "gtav"],
           "grand theft auto iv": ["gta4", "gtaiv"], "grand theft auto san andreas": ["san andreas", "gtasa"],
           "the elder scrolls v skyrim": ["skyrim"], "the elder scrolls online": ["eso"], "world of warships": ["wows"],
           "world of tanks": ["wot"], "rocket league": ["rl"], "dead by daylight": ["dbd"], "apex legends": ["apex"],
           "euro truck simulator 2": ["ets2"], "american truck simulator": ["ats"], "no mans sky": ["nms"],
           "red dead redemption 2": ["rdr2"], "red dead redemption": ["rdr", "rdr1"], "baldurs gate 3": ["bg3"],
           "final fantasy vii remake intergrade": ["ff7r", "ff7 remake", "ff7"],
           "final fantasy vii rebirth": ["ff7 rebirth", "rebirth"], "civilization vi": ["civ", "civ 6", "civ6"], "civilization vii": ["civ", "civ 7", "civ7"],
           "doom eternal": ["doom", "eternal"], "assassins creed valhalla": ["valhalla", "ac valhalla"], "assassins creed odyssey": ["odyssey", "ac odyssey"],
           "assassins creed origins": ["origins", "ac origins"], "assassins creed mirage": ["mirage", "ac mirage"], "assassins creed shadows": ["shadows", "ac shadows"],
           "borderlands 3": ["bl3"], "borderlands 2": ["bl2"], "spider man": ["spiderman"], "spider man 2": ["spiderman 2"], "spider man miles morales": ["miles morales"],
           "god of war": ["gow"], "god of war ragnarok": ["ragnarok", "gow ragnarok"], "the last of us part i": ["tlou", "last of us"], "the last of us part ii": ["tlou2"],
           "ghost of tsushima": ["tsushima", "got"], "horizon zero dawn": ["hzd"], "horizon forbidden west": ["hfw"], "death stranding": ["ds"],
           "hogwarts legacy": ["hogwarts"], "rainbow six siege": ["siege", "r6", "r6s"], "the witcher 3 wild hunt": ["witcher 3", "tw3"],
           "cyberpunk 2077": ["cyberpunk", "cp2077", "2077"], "elden ring": ["elden", "er"], "monster hunter world": ["mhw"],
           "monster hunter rise": ["mhr"], "final fantasy xiv online": ["ff14", "ffxiv"], "black desert": ["bdo"],
           "path of exile": ["poe"], "path of exile 2": ["poe2"], "sea of thieves": ["sot"], "the binding of isaac rebirth": ["isaac", "tboi"],
           "hollow knight silksong": ["silksong"], "left 4 dead 2": ["l4d2"], "left 4 dead": ["l4d"], "half life 2": ["hl2"],
           "half life alyx": ["alyx", "hla"], "portal 2": ["p2"], "risk of rain 2": ["ror2"], "slay the spire": ["sts"],
           "deep rock galactic": ["drg"], "lethal company": ["lc"], "helldivers 2": ["hd2"], "warhammer 40 000 space marine 2": ["space marine 2", "sm2"],
           "microsoft flight simulator": ["msfs"], "forza horizon 5": ["fh5"], "forza horizon 4": ["fh4"], "kerbal space program": ["ksp"],
           "ark survival evolved": ["ark"], "ark survival ascended": ["ark", "asa"], "fallout 4": ["fo4"], "fallout new vegas": ["new vegas", "fnv"],
           "fallout 76": ["fo76"], "the sims 4": ["sims", "sims 4", "ts4"], "stardew valley": ["stardew", "sdv"],
           "marvel rivals": ["rivals"], "call of duty": ["cod", "warzone"], "battlefield 2042": ["bf2042", "2042"], "escape from tarkov": ["tarkov", "eft"]}


def _clean(text):
    t = norm(text)
    t = _BRAND.sub("", t)
    t = _EDITION.sub(" ", t)
    return " ".join(t.split())


def _digits(t):
    return " ".join(_ROMAN.get(w, _NUM.get(w, w)) for w in t.split())


def human_names(name):
    """Short names a person would use for this game, best first.
    'The Elder Scrolls III: Morrowind GOTY Edition' -> ['morrowind', 'elder scrolls 3', 'tes3', ...]"""
    full = norm(name)
    raw = re.sub(r"[®™©]", "", str(name))
    # split on the subtitle: 'Main: Subtitle', 'Main - Subtitle'
    halves = re.split(r"\s*(?::|\s[-\u2013\u2014]\s)\s*", raw, maxsplit=1)
    main = _clean(halves[0])
    sub = _clean(halves[1]) if len(halves) > 1 else ""
    core = _clean(raw)
    out = []

    def add(x):
        x = " ".join(str(x).split())
        if len(x.replace(" ", "")) >= 2 and x not in out and x != full:
            out.append(x)

    for key in ((full, core, _digits(core)) if sub else (full, core, _digits(core), main, _digits(main))):
        for f in _FAMOUS.get(key, []):
            add(f)
    if sub:
        sub_d = _digits(sub)
        # the subtitle on its own is how people name most sequels: 'morrowind', 'black ops 3', 'wild hunt'
        if len(sub.replace(" ", "")) >= 4 and not sub.isdigit():
            add(sub_d)
        sw = sub_d.split()
        if len(sw) >= 2:
            add("".join(w if w.isdigit() else w[0] for w in sw))                     # 'bo3', 'mw2'
    main_nothe = re.sub(r"^the\s+", "", main)
    md = _digits(main_nothe)
    # with a subtitle, the series name alone ('fallout', 'call of duty') fits the whole series, so only use it with a number
    series_ok = not sub or any(w.isdigit() for w in md.split())
    if md and md != full and series_ok:
        add(md)                                                                     # 'witcher 3', 'elder scrolls 3'
    if not sub and core and core != full:
        add(_digits(re.sub(r"^the\s+", "", core)))                                 # 'skyrim' (no "special edition")
    # initials of the series, with its number: 'tes3', 'gta5', 'ds3', 'ff7'
    mw = md.split() if series_ok else []
    if len(mw) >= 2:
        ini = "".join(w if w.isdigit() else w[0] for w in mw)
        if re.sub(r"^the\s+", "", main) != main:
            add("t" + ini)                                                          # 'the elder scrolls' -> 'tes'
        add(ini)
    elif len(mw) == 1:
        w = mw[0]
        for comp, short in _COMPOUND.items():
            if comp in w and short != w:
                add(w.replace(comp, short))
    # no subtitle: the distinctive last word ('valhalla') and series initials + that word ('ac valhalla')
    cw = _digits(re.sub(r"^the\s+", "", core)).split()
    if not sub and len(cw) >= 2 and not cw[-1].isdigit():
        last = cw[-1]
        if len(last) >= 5 and last not in _GENERIC:
            add(last)
        lead = [w for w in cw[:-1] if w not in _SMALL]
        if len(lead) >= 2:
            add("".join(w if w.isdigit() else w[0] for w in lead) + " " + last)
    return out


_GENERIC = {"online", "world", "worlds", "simulator", "simulation", "legends", "eternal", "story", "stories", "tactics", "wars", "souls",
            "games", "party", "heroes", "league", "company", "valley", "survival", "evolved", "arena", "battle", "royale", "rising",
            "reborn", "returns", "revolution", "adventure", "adventures", "kingdom", "kingdoms", "chronicles", "remake", "racing",
            "football", "soccer", "manager", "tycoon", "builder", "galactic", "dungeons", "dungeon", "knight", "hunter", "fighter",
            "thieves", "legacy"}


from functools import lru_cache as _lru


@_lru(maxsize=4096)
def _human(name):
    return frozenset(human_names(name))


@_lru(maxsize=4096)
def _human_sq(name):
    return frozenset(x.replace(" ", "") for x in human_names(name))


def short_names_for(glist):
    """{appid: [short names that point to that game alone]} for showing in the game list."""
    owners = {}
    for g in glist:
        owners.setdefault(norm(g["name"]).replace(" ", ""), set()).add("full:" + g["appid"])   # a game's real name beats anyone's short name
    for g in glist:
        for h in human_names(g["name"]):
            owners.setdefault(h.replace(" ", ""), set()).add(g["appid"])
    out = {}
    for g in glist:
        out[g["appid"]] = [h for h in human_names(g["name"]) if owners[h.replace(" ", "")] == {g["appid"]}][:3]
    return out


def nicknames():
    """{nick: {"appid", "name"}}. Saved as a list (so removing one really removes it)."""
    raw = store.get("game_nicknames", []) or []
    if isinstance(raw, dict):
        return dict(raw)
    return {x["nick"]: {"appid": x["appid"], "name": x["name"]} for x in raw if isinstance(x, dict) and x.get("nick")}


def _save_nicks(nn):
    store.save({"game_nicknames": [{"nick": k, **v} for k, v in sorted(nn.items())]})


def set_nickname(nick, game):
    nick = norm(nick).replace(" ", "")
    nn = nicknames()
    nn[nick] = {"appid": game["appid"], "name": game["name"]}
    _save_nicks(nn)
    return nick


def remove_nickname(nick):
    nn = nicknames()
    key = norm(nick).replace(" ", "")
    if key in nn:
        del nn[key]
        _save_nicks(nn)
        return True
    return False


def matches(q, glist=None):
    """All games that fit what was typed, best first. Each item: (score, game)."""
    glist = glist if glist is not None else games()
    raw = str(q).strip()
    s = norm(raw)
    if not s:
        return []
    if s.isdigit() and 1 <= int(s) <= len(glist):
        return [(100, glist[int(s) - 1])]
    squashed = s.replace(" ", "")
    nick = nicknames().get(squashed)
    if nick:
        g = next((g for g in glist if g["appid"] == nick["appid"]), None)
        if g:
            return [(100, g)]
    # a number typed must be in the game's name: 'bo2' never launches Black Ops III, 'gta4' never GTA V
    qnums = set(re.findall(r"\d+", _digits(s).replace(" ", "")) or re.findall(r"\d+", squashed))
    scored = []
    for g in glist:
        n = norm(g["name"])
        if qnums and not qnums <= set(re.findall(r"\d+", _digits(n))):
            continue
        nsq = n.replace(" ", "")
        if n == s or nsq == squashed:
            sc = 95
        elif s in _human(g["name"]) or squashed in _human_sq(g["name"]):
            sc = 90
        elif squashed in abbreviations(g["name"]):
            sc = 85
        elif re.search(r"\b" + re.escape(s) + r"\b", n):
            sc = 75                                  # a whole word or phrase of the name: 'skyrim', 'modern warfare'
        elif len(squashed) >= 3 and (s in n or squashed in nsq):
            sc = 60
        elif all(w in n.split() or any(x.startswith(w) for x in n.split()) for w in s.split()):
            sc = 50                                  # every word typed starts a word of the name: 'call duty mod'
        elif len(s.split()) >= 2 and all(w in n.split() or w in abbreviations(g["name"]) for w in s.split()):
            sc = 65                                  # words mixed with short forms: 'halo mcc'
        else:
            import difflib
            r = difflib.SequenceMatcher(None, s, n).ratio()
            if len(s) >= 4:                           # a typo in one word of the name: 'skyirm', 'minecarft'
                r = max([r] + [difflib.SequenceMatcher(None, s, w).ratio() for w in n.split() if len(w) >= 4])
            sc = int(r * 45) if r >= 0.8 else 0
        if sc:
            scored.append((sc, g))
    scored.sort(key=lambda x: (-x[0], len(x[1]["name"])))
    return scored


def find(q, glist=None):
    """The one game meant, or None (also None when two games fit equally well: use matches() to ask)."""
    m = matches(q, glist)
    if not m:
        return None
    if len(m) > 1 and m[1][0] == m[0][0] and m[0][0] < 95:
        return None
    return m[0][1]


# ---------------------------------------------------------------- games you don't have installed: find and install
# short names people use for games that aren't installed (so there's no local name to work them out from)
EXPANSIONS = {
    "bo1": "Call of Duty: Black Ops", "bo": "Call of Duty: Black Ops", "bo2": "Call of Duty: Black Ops II",
    "bo3": "Call of Duty: Black Ops III", "bo4": "Call of Duty: Black Ops 4", "bo6": "Call of Duty: Black Ops 6",
    "bo7": "Call of Duty: Black Ops 7", "mw": "Call of Duty: Modern Warfare", "mw2": "Call of Duty: Modern Warfare II",
    "mw3": "Call of Duty: Modern Warfare III", "mw2019": "Call of Duty: Modern Warfare 2019", "waw": "Call of Duty: World at War",
    "cod": "Call of Duty", "codww2": "Call of Duty: WWII", "ww2": "Call of Duty: WWII", "aw": "Call of Duty: Advanced Warfare",
    "iw": "Call of Duty: Infinite Warfare", "gta5": "Grand Theft Auto V", "gtav": "Grand Theft Auto V", "gta4": "Grand Theft Auto IV",
    "gtaiv": "Grand Theft Auto IV", "gtasa": "Grand Theft Auto: San Andreas", "rdr2": "Red Dead Redemption 2", "rdr": "Red Dead Redemption",
    "cs2": "Counter-Strike 2", "csgo": "Counter-Strike 2", "tf2": "Team Fortress 2", "l4d2": "Left 4 Dead 2", "l4d": "Left 4 Dead",
    "hl2": "Half-Life 2", "hla": "Half-Life: Alyx", "gmod": "Garry's Mod", "pubg": "PUBG: BATTLEGROUNDS", "bg3": "Baldur's Gate 3",
    "r6": "Tom Clancy's Rainbow Six Siege", "r6s": "Tom Clancy's Rainbow Six Siege", "siege": "Tom Clancy's Rainbow Six Siege",
    "tes5": "The Elder Scrolls V: Skyrim Special Edition", "skyrim": "The Elder Scrolls V: Skyrim Special Edition",
    "eso": "The Elder Scrolls Online", "fo4": "Fallout 4", "fnv": "Fallout: New Vegas", "fo76": "Fallout 76", "ds3": "DARK SOULS III",
    "er": "ELDEN RING", "cp2077": "Cyberpunk 2077", "tw3": "The Witcher 3: Wild Hunt", "dbd": "Dead by Daylight", "rl": "Rocket League",
    "ets2": "Euro Truck Simulator 2", "ats": "American Truck Simulator", "nms": "No Man's Sky", "sot": "Sea of Thieves",
    "drg": "Deep Rock Galactic", "ror2": "Risk of Rain 2", "poe": "Path of Exile", "poe2": "Path of Exile 2", "hd2": "HELLDIVERS 2",
    "fh5": "Forza Horizon 5", "fh4": "Forza Horizon 4", "ksp": "Kerbal Space Program", "mhw": "Monster Hunter: World",
    "mhr": "Monster Hunter Rise", "sdv": "Stardew Valley", "bf2042": "Battlefield 2042", "bf1": "Battlefield 1", "bfv": "Battlefield V",
    "bf4": "Battlefield 4", "apex": "Apex Legends", "dota": "Dota 2", "ff7": "FINAL FANTASY VII REMAKE INTERGRADE", "tlou": "The Last of Us Part I",
    "gow": "God of War", "hzd": "Horizon Zero Dawn", "eft": "Escape from Tarkov",
}


def store_lookup(query, timeout=8):
    """Find a game on the Steam store by name or common short name. Returns {"appid", "name"} or None."""
    import json
    import urllib.parse
    import urllib.request
    q = str(query).strip()
    term = EXPANSIONS.get(norm(q).replace(" ", ""), q)
    url = "https://store.steampowered.com/api/storesearch/?" + urllib.parse.urlencode({"term": term, "l": "english", "cc": "GB"})
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 ARMSTRONG"})
        items = json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode()).get("items") or []
    except Exception:
        # the store couldn't be reached: Steam itself can still search for it
        return {"appid": "", "name": term, "search": True} if term != q or len(q) > 3 else None
    if not items:
        return None
    want = norm(term)
    # prefer an exact name match (the store also lists soundtracks, DLC and bundles with similar names)
    best = next((i for i in items if norm(i.get("name", "")) == want), None) or items[0]
    return {"appid": str(best["id"]), "name": best["name"]}


def install(game):
    """Hand the game to Steam's own install window (Steam checks you own it and asks where to put it)."""
    if game.get("search") or not game.get("appid"):
        import urllib.parse
        ok = P.open_external("steam://openurl/https://store.steampowered.com/search/?term=" + urllib.parse.quote(game["name"]))
        return (f"Opening Steam's store at {game['name']}: pick it and press Install (or Play if you own it)."
                if ok else "Couldn't hand the game to Steam. Is Steam installed?")
    ok = P.open_external(f"steam://install/{game['appid']}")
    return (f"Opening Steam to install {game['name']}. Steam's install window will appear: check the drive and press Install."
            if ok else "Couldn't hand the game to Steam. Is Steam installed?")
