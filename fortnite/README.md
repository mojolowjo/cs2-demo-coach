# Fortnite replays (FortniteRoom)

`fnreplay/` is a small C# program on top of [FortniteReplayReader](https://github.com/Shiqan/FortniteReplayDecompressor)
(NuGet `FortniteReplayReader` 3.2.0, Nov 2026, the maintained parser; the Node `fortnite-replay-parser` hasn't been
published since 2023). `laptop/fortnite.py` builds it and runs it on every replay in `m0jRoom\FortniteRoom\replays\inbox`.
Post-match only: it reads finished `.replay` files.

Where Fortnite saves replays (Settings > Game > Replays > "Record Replays" on): `%LOCALAPPDATA%\FortniteGame\Saved\Demos\*.replay`
on the PC that runs the game. Cloud play (GeForce NOW, Xbox Cloud) saves them on the cloud machine, so there is no file to collect.

## Summary format (`FortniteRoom\data\matches\<start>_<mode>.json`)
| field | meaning |
|---|---|
| `replay_start_local` | when the replay recording started, by the **gaming PC's own clock** (the file has no time zone) |
| `match_start_utc` | the server's match start (UTC) |
| `utc_offset_min`, `replay_start_utc` | the PC's UTC offset, found from the two above (rounded to 15 min); null if they don't agree |
| `recording_started_after_match_start_s` | how long after the server's match start the recording began |
| `length_ms`, `playlist`, `session_id`, `branch` | replay length, mode, match id, Fortnite version |
| `me` | the replay owner: name, team, placement, kills |
| `stats` | the end-of-match stats card: elims, assists, accuracy, damage dealt/taken, materials, distance |
| `placement`, `total_players` | team placement |
| `eliminations[]` | every knock and elimination in the match (see below) |

Each event: `t_ms` (ms since the recording started, from the event chunk, millisecond precision), `wall_local`
(= `replay_start_local` + `t_ms`), `knock` (true = knocked, false = eliminated), `eliminator` / `eliminated` (names and ids, `_bot` flags),
`by_me` / `on_me`, `self` (storm, fall), `gun_type` (Fortnite's weapon-type code), `distance_cm` (only when the game sent positions;
tiny values like 1.875 mean "no position").

## Lining up with screen recordings
A video frame's wall-clock time minus `replay_start_local` gives the replay time to compare with `t_ms`, as long as both use the same
PC clock. Check it on the first match: pick a kill you can see in the video and compare. A constant gap means the recording or replay
started at a different moment than its timestamp says. Subtract it once for that recording.

## Checked
Sample replays from the library's test set (Chapter 1 S11/S12, Chapter 2 S6, Chapter 5 S5): all parse. In solos the owner's
eliminations in the event list match the game's kill count exactly (3/3, 7/7); in a squads match 7 of 8 showed up (Fortnite
credits some kills differently from who finished), so treat `stats.eliminations` as the official count, and the UTC offset comes out as a whole time zone. **Not yet checked on a current-season replay:**
the first one m0j records is the real test. If Epic changes the format, the parse fails, the replay goes to `replays\failed`, and an
update to the NuGet package (bump the version in `fnreplay.csproj`) plus `fortnite.py reprocess` fixes it.

## Getting replays from the Bazzite PC (Syncthing, m0j's choice Dec 2026)
- Laptop: `winget install BillStewart.SyncthingWindowsSetup` (starts at logon). Bazzite: `brew install syncthing` then
  `brew services start syncthing`. Both have a web page at http://127.0.0.1:8384.
- m0j's Bazzite replay folder (Fortnite under Proton):
  `/home/bazzite/.local/share/com.epicgames.eglv2/compat/compatdata/Fortnite/pfx/drive_c/users/steamuser/AppData/Local/FortniteGame/Saved/Demos`
- Share that folder as **Send Only**; on the laptop accept it into
  `m0jRoom\FortniteRoom\replays\inbox` as **Receive Only**. `fortnite.py` moves parsed replays out of the inbox; the laptop's
  Syncthing then shows them as "locally deleted", which is fine: don't press "Revert local changes" (that would copy them all again).
- Syncthing can copy a replay while Fortnite is still writing it. `fortnite.py` waits until a file hasn't changed for 5 minutes and
  skips replays still marked live; if a newer copy of a parsed match arrives, it's parsed again and replaces the older summary.
