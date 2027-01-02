"""Which versions produced a demo's results, and which map data matches the game version the demo was recorded on.

A demo's header names the server's game folder, e.g. /opt/srcds/cs2/csgo_v2000950/csgo: 2000950 is the CS2 ClientVersion.
awpy-data publishes map geometry per ClientVersion (tags like 2000951), so re-parsing an old demo should use the newest
release that is not newer than the demo. That keeps the wall check right even after Valve changes a map.
"""
import datetime, glob, hashlib, json, os, re, urllib.request

TOOLS = os.path.dirname(os.path.abspath(__file__))
_remote_tags = None


def demo_client_version(header):
    m = re.search(r"csgo_v(\d+)", str((header or {}).get("game_directory", "")))
    return int(m.group(1)) if m else None


def remote_tags():
    """awpy-data release tags from GitHub (cached per process). Empty when offline or blocked."""
    global _remote_tags
    if _remote_tags is None:
        _remote_tags = []
        if os.environ.get("CS2COACH_OFFLINE"): return _remote_tags
        try:
            req = urllib.request.Request("https://api.github.com/repos/pnxenopoulos/awpy-data/tags?per_page=100",
                                         headers={"User-Agent": "cs2-demo-coach", "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                _remote_tags = [int(t["name"]) for t in json.load(r) if str(t.get("name", "")).isdigit()]
        except Exception:
            _remote_tags = []
    return _remote_tags


def pick_map_data(client_version):
    """(tag, exact) of the awpy-data release to use for a demo: the newest one <= the demo's ClientVersion, downloading it
    if needed. Falls back to the newest installed release (exact=False) when nothing matches or the download fails."""
    from awpy import data
    local = [int(v) for v in data.local_versions() if v.isdigit()]
    newest_local = str(max(local)) if local else None
    if client_version is None:
        return newest_local, False
    candidates = sorted({*local, *remote_tags()})
    fit = [v for v in candidates if v <= client_version]
    if not fit:
        return newest_local, False
    tag = max(fit)
    if tag not in local:
        try: data.update(tag)
        except Exception as e:
            print(f"(map data {tag} unavailable: {e})")
            older = [v for v in local if v <= client_version]
            return (str(max(older)), False) if older else (newest_local, False)
    # "exact" = no release between this one and the demo's version that we failed to see
    return str(tag), bool(remote_tags()) or tag == client_version


def tools_hash():
    h = hashlib.sha1()
    for f in sorted(glob.glob(os.path.join(TOOLS, "*.py"))):
        h.update(os.path.basename(f).encode()); h.update(open(f, "rb").read())
    return h.hexdigest()[:10]


def stamp(header, map_tag, map_exact):
    """Provenance stored with every result."""
    from importlib import metadata
    def ver(p):
        try: return metadata.version(p)
        except Exception: return None
    return {"processedAt": datetime.datetime.now().isoformat(timespec="seconds"),
            "tools": tools_hash(), "awpy": ver("awpy"), "demoparser2": ver("demoparser2"),
            "mapData": map_tag, "mapDataMatchesDemo": map_exact,
            "demoClientVersion": demo_client_version(header), "demoBuild": (header or {}).get("build_num")}
