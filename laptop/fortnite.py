"""FortniteRoom: parses Fortnite .replay files on the laptop (post-match only; it reads finished replay files).

usage (from CS2Room\\.venv\\Scripts\\python.exe):
  fortnite.py run         build the parser if needed, then parse every replay in FortniteRoom\\replays\\inbox (the 30-min task)
  fortnite.py reprocess   parse every archived (and failed) replay again with the current parser
  fortnite.py build       only (re)build the parser

Folder layout (m0jRoom is the parent of CS2Room; this script lives in CS2Room\\app\\laptop):
  m0jRoom\\FortniteRoom\\
    replays\\inbox\\              drop new .replay files here
    replays\\archive\\YYYY\\MM\\    parsed replays (never deleted)
    replays\\failed\\             replays the parser couldn't read (retried by `reprocess`)
    data\\matches\\<start>_<mode>.json   one summary per replay (see fortnite/README.md)
    data\\matches.json           index of all summaries, newest first
    tools\\fnreplay\\             the built parser (fortnite/fnreplay in the repo, C#, FortniteReplayReader)
    logs\\fortnite.log
Nothing happens until the FortniteRoom folder exists (created by move-to-m0jRoom.ps1), so CS2Room works exactly as before.
"""
import datetime, glob, hashlib, json, os, shutil, subprocess, sys

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))    # ...\CS2Room\app
CS2ROOT = os.path.dirname(APP)                                        # ...\CS2Room
FN = os.path.join(os.path.dirname(CS2ROOT), "FortniteRoom")           # ...\m0jRoom\FortniteRoom
INBOX = os.path.join(FN, "replays", "inbox")
ARCHIVE = os.path.join(FN, "replays", "archive")
FAILED = os.path.join(FN, "replays", "failed")
MATCHES = os.path.join(FN, "data", "matches")
INDEX = os.path.join(FN, "data", "matches.json")
TOOL_DIR = os.path.join(FN, "tools", "fnreplay")
SRC = os.path.join(APP, "fortnite", "fnreplay")
LOGS = os.path.join(FN, "logs")
NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}
# The scheduled task runs under pythonw.exe, which has no console: give child programs an empty stdin, a UTF-8 console
# and no first-run banner, or dotnet can fail there while working fine from a terminal.
QUIET = dict(NO_WINDOW, stdin=subprocess.DEVNULL)
DOTNET_ENV = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1", DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1")


def log(msg):
    os.makedirs(LOGS, exist_ok=True)
    line = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  fortnite: {msg}"
    print(line, flush=True)
    with open(os.path.join(LOGS, "fortnite.log"), "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


# ---------- the parser (C#) ----------
def dotnet():
    """The .NET SDK: on PATH, or the per-user install setup.ps1 makes (%LOCALAPPDATA%\\Microsoft\\dotnet)."""
    exe = "dotnet.exe" if os.name == "nt" else "dotnet"
    cands = []
    if os.environ.get("LOCALAPPDATA"):
        cands.append(os.path.join(os.environ["LOCALAPPDATA"], "Microsoft", "dotnet", exe))
    cands.append(shutil.which("dotnet"))
    cands += [os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "dotnet", exe), os.path.expanduser("~/.dotnet/dotnet")]
    # the first one that has a .NET 10+ SDK (an older machine-wide .NET 8 can come first on PATH)
    why = []
    for c in dict.fromkeys(c for c in cands if c and os.path.exists(c)):
        try:
            r = subprocess.run([c, "--list-sdks"], capture_output=True, text=True, timeout=120, env=DOTNET_ENV, **QUIET)
            sdks = r.stdout
        except Exception as e:
            why.append(f"{c}: {e!r}")
            continue
        if any(l.split(".")[0].isdigit() and int(l.split(".")[0]) >= 10 for l in sdks.splitlines()):
            return c
        why.append(f"{c}: rc={r.returncode} sdks={sdks.strip()[:120]!r} err={r.stderr.strip()[-200:]!r}")
    # last resort: setup.ps1's per-user install has a 10.x SDK folder even if --list-sdks misbehaved
    if cands and cands[0].endswith(exe) and os.path.exists(cands[0]):
        sdk_dir = os.path.join(os.path.dirname(cands[0]), "sdk")
        if os.path.isdir(sdk_dir) and any(d.split(".")[0].isdigit() and int(d.split(".")[0]) >= 10 for d in os.listdir(sdk_dir)):
            log("using the per-user .NET even though --list-sdks failed: " + " | ".join(why))
            return cands[0]
    if why:
        log("no .NET 10 SDK found: " + " | ".join(why))
    return None


def src_hash():
    h = hashlib.sha256()
    for f in sorted(os.listdir(SRC)):
        if f.endswith((".cs", ".csproj")):
            h.update(f.encode()); h.update(open(os.path.join(SRC, f), "rb").read())
    return h.hexdigest()[:16]


def tool_exe():
    # run as "dotnet fnreplay.dll" with the .NET 10 dotnet we picked: the .exe launcher would look for the runtime in
    # C:\Program Files\dotnet, which on the laptop only has .NET 8
    return os.path.join(TOOL_DIR, "fnreplay.dll")


def build(force=False):
    """Builds fortnite/fnreplay into FortniteRoom\\tools\\fnreplay when the source changed (after app updates)."""
    stamp = os.path.join(TOOL_DIR, "source.sha")
    want = src_hash()
    if not force and os.path.exists(tool_exe()) and os.path.exists(stamp) and open(stamp).read().strip() == want:
        return True
    dn = dotnet()
    if not dn:
        log("the .NET 10 SDK isn't installed; run CS2Room\\app\\laptop\\setup.ps1 once")
        return False
    log("building the replay parser (first time downloads it from NuGet, about a minute)")
    env = dict(DOTNET_ENV, DOTNET_ROOT=os.path.dirname(dn))
    r = subprocess.run([dn, "publish", SRC, "-c", "Release", "-o", TOOL_DIR, "--nologo",
                        "--artifacts-path", os.path.join(FN, "tools", "fnreplay-build")],   # bin/obj stay out of app\
                       capture_output=True, text=True, env=env, **QUIET)
    if r.returncode != 0 or not os.path.exists(tool_exe()):
        tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-8:])
        log(f"parser build FAILED:\n{tail}")
        return False
    with open(stamp, "w") as fh:
        fh.write(want)
    log("parser built")
    return True


# ---------- one replay -> summary ----------
def _t(s):
    return datetime.datetime.strptime(s[:23], "%Y-%m-%dT%H:%M:%S.%f") if s else None


def add_clock(d):
    """replay_start_local is the gaming PC's own clock (no time zone in the file). match_start_utc is the server's UTC.
    Their difference, rounded to 15 min, is the PC's UTC offset; with it we give replay_start_utc and, per event,
    local wall-clock times you can line up with screen recordings."""
    loc, mu = _t(d.get("replay_start_local")), _t(d.get("match_start_utc"))
    d["utc_offset_min"] = d["replay_start_utc"] = d["recording_started_after_match_start_s"] = None
    if loc and mu:
        diff = (loc - mu).total_seconds()
        off = round(diff / 900) * 15
        start_utc = loc - datetime.timedelta(minutes=off)
        lag = (start_utc - mu).total_seconds()
        if -600 < lag < 1800:      # plausible: the replay starts near the match start
            d["utc_offset_min"], d["recording_started_after_match_start_s"] = off, round(lag, 3)
            d["replay_start_utc"] = start_utc.strftime("%Y-%m-%dT%H:%M:%S.%f")[:23] + "Z"
    if loc:
        for e in d.get("eliminations", []):
            if e.get("t_ms") is not None:
                e["wall_local"] = (loc + datetime.timedelta(milliseconds=e["t_ms"])).strftime("%Y-%m-%d %H:%M:%S.%f")[:23]
    return d


class NoDotnet(RuntimeError):
    pass


def parse(path):
    dn = dotnet()
    if not dn:
        raise NoDotnet("the .NET 10 SDK wasn't found; see the line above")
    r = subprocess.run([dn, tool_exe(), path], capture_output=True, text=True, encoding="utf-8", timeout=600,
                       env=dict(DOTNET_ENV, DOTNET_ROOT=os.path.dirname(dn)), **QUIET)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else f"exit {r.returncode}")
    d = json.loads(r.stdout)
    d["file"] = os.path.basename(path)
    d["parsed_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return add_clock(d)


def mode_label(playlist):
    p = (playlist or "unknown").replace("Playlist_", "")
    return "".join(c if c.isalnum() else "-" for c in p)[:40].strip("-") or "unknown"


def summary_name(d, fallback):
    loc = _t(d.get("replay_start_local"))
    stamp = loc.strftime("%Y-%m-%d_%H%M%S") if loc else os.path.splitext(fallback)[0]
    return f"{stamp}_{mode_label(d.get('playlist'))}"


def short(d, name):
    me, mine = d.get("me") or {}, [e for e in d.get("eliminations", []) if e.get("by_me") and not e.get("self")]
    return {"id": name, "when_local": d.get("replay_start_local"), "replay_start_utc": d.get("replay_start_utc"),
            "length_ms": d.get("length_ms"), "playlist": d.get("playlist"), "placement": d.get("placement") or me.get("placement"),
            "total_players": d.get("total_players"), "my_elims": sum(not e.get("knock") for e in mine),
            "my_knocks": sum(bool(e.get("knock")) for e in mine), "died": any(e.get("on_me") and not e.get("knock") for e in d.get("eliminations", [])),
            "file": d.get("file")}


def write_index():
    rows = []
    for f in glob.glob(os.path.join(MATCHES, "*.json")):
        try:
            rows.append(short(json.load(open(f, encoding="utf-8")), os.path.splitext(os.path.basename(f))[0]))
        except Exception as e:
            log(f"index: skipped {os.path.basename(f)} ({e})")
    rows.sort(key=lambda r: r["id"], reverse=True)
    tmp = INDEX + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"game": "fortnite", "matches": rows}, fh, indent=1)
    os.replace(tmp, INDEX)


def handle(path, archive=True):
    """Parse one replay, save its summary, and file the replay into archive\\YYYY\\MM (or failed\\)."""
    name = os.path.basename(path)
    try:
        d = parse(path)
    except NoDotnet as e:
        log(f"{name}: left in the inbox ({e})")
        return None
    except Exception as e:
        log(f"{name}: could not parse ({e})")
        if os.path.dirname(path) != FAILED:
            os.makedirs(FAILED, exist_ok=True); shutil.move(path, os.path.join(FAILED, name))
        return False
    if d.get("is_live") and archive:
        log(f"{name}: still being recorded (partial copy); waiting for the finished file")
        return None
    out = summary_name(d, name)
    os.makedirs(MATCHES, exist_ok=True)
    tmp = os.path.join(MATCHES, out + ".json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, os.path.join(MATCHES, out + ".json"))
    if archive:
        loc = _t(d.get("replay_start_local")) or datetime.datetime.now()
        dest = os.path.join(ARCHIVE, f"{loc:%Y}", f"{loc:%m}")
        os.makedirs(dest, exist_ok=True)
        target = os.path.join(dest, out + ".replay")
        if os.path.abspath(path) != os.path.abspath(target):
            os.replace(path, target)      # a newer copy of the same match replaces the older one
    s = short(d, out)
    log(f"{name} -> {out}: {d.get('playlist')}, placed {s['placement']}/{s['total_players']}, "
        f"{s['my_elims']} elims, {s['my_knocks']} knocks, {len(d.get('eliminations', []))} events in the match")
    return True


def ready():
    if not os.path.isdir(FN):
        print(f"No FortniteRoom folder at {FN} yet (run move-to-m0jRoom.ps1). Nothing to do.")
        return False
    for d in (INBOX, ARCHIVE, MATCHES, LOGS):
        os.makedirs(d, exist_ok=True)
    return True


def run():
    if not ready():
        return 0
    # skip files changed in the last 5 minutes: they may still be recording or syncing in (Syncthing keeps the source's time)
    new = sorted(p for p in glob.glob(os.path.join(INBOX, "*.replay")) if datetime.datetime.now().timestamp() - os.path.getmtime(p) > 300)
    if not new:
        build()      # keep the parser current so the first real replay is quick
        return 0
    if not build():
        return 1
    res = [handle(p) for p in new]
    write_index()
    ok, waiting = sum(r is True for r in res), sum(r is None for r in res)
    log(f"{ok}/{len(new)} new replay(s) parsed" + (f", {waiting} still recording" if waiting else ""))
    return 0 if ok + waiting == len(new) else 1


def reprocess():
    if not ready() or not build():
        return 1
    files = sorted(glob.glob(os.path.join(ARCHIVE, "**", "*.replay"), recursive=True)) + sorted(glob.glob(os.path.join(FAILED, "*.replay")))
    ok = 0
    for p in files:
        if os.path.dirname(p) == FAILED:
            ok += handle(p) is True
        else:
            ok += handle(p, archive=False) is True
    write_index()
    log(f"reprocess: {ok}/{len(files)} replay(s) parsed")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    try:
        if cmd == "run": sys.exit(run())
        elif cmd == "reprocess": sys.exit(reprocess())
        elif cmd == "build": sys.exit(0 if ready() and build(force=True) else 1)
        else: print(__doc__); sys.exit(2)
    except SystemExit:
        raise
    except Exception as e:
        if os.path.isdir(FN):
            log(f"ERROR: {e!r}")
        raise
