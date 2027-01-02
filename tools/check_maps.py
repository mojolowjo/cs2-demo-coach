"""Check the awpy map data (radar images + wall geometry) and repair it when it is old or broken.

usage: python check_maps.py [MAP ...] [--no-update]
  MAP          maps to test (default: every map in the installed release)
  --no-update  only report; don't download anything

Steps: 1) if a newer awpy-data release exists, download it; 2) load the wall check for each map; 3) if any map fails,
download the release again (--force) and test once more. Prints one JSON line:
  {"version": "...", "latest": "...", "updated": bool, "ok": [maps], "broken": {map: error}}
Used by the laptop (`cs2room.py maps`, once a day) so a half-downloaded or stale map file doesn't silently turn off fights.
"""
import argparse, json, subprocess, sys


def test_maps(maps):
    """Load each map's wall check in a fresh process (awpy caches loaded meshes). Returns {map: error or None}."""
    code = ("import json,sys\nfrom awpy import VisibilityChecker\nout={}\n"
            "for m in sys.argv[1:]:\n"
            "    try:\n        VisibilityChecker(m); out[m]=None\n"
            "    except Exception as e:\n        out[m]=(type(e).__name__+': '+str(e))[:300]\n"
            "print(json.dumps(out))")
    p = subprocess.run([sys.executable, "-I", "-c", code, *maps], capture_output=True, text=True, timeout=1800)
    try: return json.loads(p.stdout.strip().splitlines()[-1])
    except Exception: return {m: f"test crashed: {(p.stderr or p.stdout)[-200:]}" for m in maps}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("maps", nargs="*"); ap.add_argument("--no-update", action="store_true")
    a = ap.parse_args()
    from awpy import data
    res = {"version": None, "latest": None, "updated": False, "ok": [], "broken": {}}
    try: res["latest"] = data.latest_version()
    except Exception as e: res["latestError"] = str(e)[:200]
    local = data.local_versions()
    if res["latest"] and res["latest"] not in local and not a.no_update:
        data.update(int(res["latest"])); res["updated"] = True
    res["version"] = data.resolve_version()
    maps = a.maps or data.available_maps()
    r = test_maps(maps)
    if any(r.values()) and not a.no_update:
        data.update(int(res["version"]), force=True); res["updated"] = True
        r = test_maps(maps)
    res["ok"] = sorted(m for m, e in r.items() if not e)
    res["broken"] = {m: e for m, e in r.items() if e}
    print(json.dumps(res))


if __name__ == "__main__":
    main()
