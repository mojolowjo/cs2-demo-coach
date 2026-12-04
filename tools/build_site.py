"""Assemble m0j's CS2 ROOM as a plain static site (used by the laptop and by GitHub Pages).

usage: python build_site.py APP_DIR OUT_DIR [--demos STORE] [--steam FILE]
  APP_DIR  a copy of this repo (the page lives in replay/index.html)
  OUT_DIR  site folder: index.html, matches.json, demo/<id>.json, steam.json, radar_*.png
  --demos  data store (see tools/store.py; default APP_DIR/replay; the laptop uses CS2Room/data)
  --steam  Steam stats file (default APP_DIR/data/steam/latest.json)
"""
import argparse, glob, json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from store import load_summaries, migrate

HEAD = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<style>body{margin:0}img{max-width:100%}</style></head><body>
"""
TAIL = "\n</body></html>\n"

FIGHT_COLUMNS = ["date", "time", "map", "match", "round", "round_time_s", "player", "enemy", "who_peeked", "result",
                 "my_ping_ms", "his_ping_ms", "my_screen_delay_ms", "his_screen_delay_ms", "head_start_ms",
                 "my_place", "his_place", "my_x", "my_y", "my_z", "his_x", "his_y", "his_z", "distance", "bearing_deg", "height_diff",
                 "my_cover_left", "my_cover_right", "his_cover_left", "his_cover_right", "my_speed", "his_speed",
                 "crosshair_off_deg", "shot_kind", "reaction_ms"]

def write_fights_csv(store, summaries, path):
    """One row per detected fight in every match: ping, who peeked, result, map, both positions and callouts, angle and cover.
    Cover = sideways units a player could step before the line of sight breaks (blank = open past 160u). Older demos
    processed before these fields existed have blanks until `cs2room.py reprocess`."""
    import csv
    rows = []
    for m in summaries:
        if m.get("type") != "match": continue
        try: dd = json.load(open(os.path.join(store, "demos", m["id"] + ".json"), encoding="utf-8"))
        except Exception: continue
        for sg in dd.get("segments", []):
            for d in sg.get("duels", []):
                cov = d.get("cover") or {}
                mc, hc = cov.get("me") or [None, None], cov.get("him") or [None, None]
                me_p, him_p = d.get("me") or [None] * 3, d.get("him") or [None] * 3
                rows.append([m["date"], m["time"], m["map"], m["id"], sg["label"], round((d["tick"] - sg["fe"]) / 64, 1),
                             dd.get("me"), d["enemy"], d["peek"], d["result"], d.get("myPing"), d.get("hisPing"),
                             d.get("myDelay"), d.get("hisDelay"), d.get("edge"), d.get("myPlace"), d.get("hisPlace"),
                             *me_p, *him_p, d.get("dist"), d.get("bearing"), d.get("height"), *mc, *hc,
                             d.get("mySpeed"), d.get("hisSpeed"), d.get("offset"), d.get("kind"), d.get("reaction")])
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(FIGHT_COLUMNS); w.writerows(["" if v is None else v for v in r] for r in rows)
    os.replace(tmp, path)

def build(app, out, store=None, steam=None):
    store = store or os.path.join(app, "replay")
    steam = steam or os.path.join(app, "data", "steam", "latest.json")
    migrate(store)                                   # old single demos.json -> per-demo files (no-op afterwards)
    os.makedirs(os.path.join(out, "demo"), exist_ok=True)
    page = open(os.path.join(app, "replay", "index.html"), encoding="utf-8").read()
    # replay/index.html is written for claude.ai artifacts, which add the document skeleton; add it here.
    tmp = os.path.join(out, "index.html.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(HEAD + page + TAIL)
    os.replace(tmp, os.path.join(out, "index.html"))

    summaries = load_summaries(store)
    keep = set()
    for m in summaries:
        src = os.path.join(store, "demos", m["id"] + ".json")
        dst = os.path.join(out, "demo", m["id"] + ".json")
        keep.add(m["id"] + ".json")
        if not os.path.exists(dst) or os.path.getmtime(dst) < os.path.getmtime(src):
            shutil.copy(src, dst)
    for f in os.listdir(os.path.join(out, "demo")):  # drop demos removed from the store
        if f not in keep: os.remove(os.path.join(out, "demo", f))
    # whose matches are these? (laptop: data/owners.json {file: [SteamID64]}); m0j -> "m0j", friends -> hub id hash; no IDs published
    import hashlib
    try: owners = json.load(open(os.path.join(store, "owners.json")))
    except Exception: owners = {}
    try: my_sid = str(json.load(open(steam, encoding="utf-8")).get("steamid"))
    except Exception: my_sid = None
    for m in summaries:
        o = owners.get(m.get("file"))
        if o: m["who"] = ["m0j" if sid == my_sid else hashlib.sha1(sid.encode()).hexdigest()[:5] for sid in o]
    write_fights_csv(store, summaries, os.path.join(out, "fights.csv"))
    tmp = os.path.join(out, "matches.json.tmp")
    json.dump({"matches": summaries}, open(tmp, "w"), separators=(",", ":"))
    os.replace(tmp, os.path.join(out, "matches.json"))
    for png in glob.glob(os.path.join(store, "radar_*.png")):
        shutil.copy(png, out)
    if os.path.exists(steam):
        st = json.load(open(steam, encoding="utf-8"))
        st.pop("steamid", None)                      # the site can be reached from outside: keep the account ID off it
        json.dump(st, open(os.path.join(out, "steam.json"), "w"), separators=(",", ":"))
    # friends (laptop: data/steam/players/<steamid>.json from config/players.json): name + public stats, no Steam IDs on the site
    pdir = os.path.join(os.path.dirname(steam), "players")
    players = []
    os.makedirs(os.path.join(out, "players"), exist_ok=True)
    try: order = json.load(open(os.path.join(pdir, "_order.json")))["order"]
    except Exception: order = []
    import hashlib, re
    for sid in order:
        try: p = json.load(open(os.path.join(pdir, sid + ".json"), encoding="utf-8"))
        except Exception: continue
        slug = (re.sub(r"[^a-z0-9]+", "-", p["name"].lower()).strip("-") or "player") + "-" + hashlib.sha1(sid.encode()).hexdigest()[:5]
        p.pop("steamid", None)
        json.dump(p, open(os.path.join(out, "players", slug + ".json"), "w"), separators=(",", ":"))
        players.append({"slug": slug, "name": p["name"], "avatar": p.get("avatar"), "hasStats": bool(p.get("stats"))})
    json.dump({"players": players}, open(os.path.join(out, "players.json"), "w"), separators=(",", ":"))
    old = os.path.join(out, "demos.json")
    if os.path.exists(old): os.remove(old)
    open(os.path.join(out, ".nojekyll"), "w").close()
    print("built", out, f"{len(summaries)} demos")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("app"); ap.add_argument("out"); ap.add_argument("--demos"); ap.add_argument("--steam")
    a = ap.parse_args()
    build(a.app, a.out, a.demos, a.steam)
