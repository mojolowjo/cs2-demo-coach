// fnreplay: Fortnite .replay -> JSON on stdout.
//   fnreplay <file.replay>
// Times: "t_ms" is milliseconds since the replay recording started (replay_start_local, the gaming PC's clock).
// Post-match only: it reads finished replay files, nothing live.
using System.Text.Json;
using System.Text.Json.Nodes;
using FortniteReplayReader;
using Unreal.Core.Models.Enums;

if (args.Length != 1) { Console.Error.WriteLine("usage: fnreplay <file.replay>"); return 2; }

FortniteReplayReader.Models.FortniteReplay replay;
try { replay = new ReplayReader(null, ParseMode.Normal).ReadReplay(args[0]); }
catch (Exception ex) { Console.Error.WriteLine($"{ex.GetType().Name}: {ex.Message}"); return 1; }

static string? Iso(DateTime? d, bool utc = true) => d is null || d.Value.Year < 2000 ? null
    : d.Value.ToString(utc ? "yyyy-MM-ddTHH:mm:ss.fffZ" : "yyyy-MM-ddTHH:mm:ss.fff", System.Globalization.CultureInfo.InvariantCulture);
static uint? Ms(string? t)
{
    // "mm:ss" style labels from the event chunk; the event's StartTime is the exact value, this is only a fallback
    if (string.IsNullOrEmpty(t)) return null;
    var p = t.Split(':');
    return p.Length == 2 && uint.TryParse(p[0], out var m) && uint.TryParse(p[1], out var s) ? (m * 60 + s) * 1000 : null;
}

var players = (replay.PlayerData ?? Enumerable.Empty<FortniteReplayReader.Models.PlayerData>()).ToList();
var owner = players.FirstOrDefault(p => p.IsReplayOwner);
string? Name(string? id)
{
    if (id is null) return null;
    var p = players.FirstOrDefault(x => string.Equals(x.PlayerId, id, StringComparison.OrdinalIgnoreCase));
    return p?.PlayerName ?? p?.StreamerModeName;
}

var elims = new JsonArray();
foreach (var e in replay.Eliminations.OrderBy(e => e.Info?.StartTime ?? 0))
{
    var by = e.Eliminator; var victim = e.Eliminated;
    elims.Add(new JsonObject
    {
        ["t_ms"] = e.Info?.StartTime ?? Ms(e.Time),
        ["time_label"] = e.Time,
        ["knock"] = e.Knocked,
        ["eliminator_id"] = by,
        ["eliminator"] = Name(by),
        ["eliminator_bot"] = e.EliminatorInfo?.IsBot,
        ["eliminated_id"] = victim,
        ["eliminated"] = Name(victim),
        ["eliminated_bot"] = e.EliminatedInfo?.IsBot,
        ["by_me"] = owner?.PlayerId is string o1 && string.Equals(by, o1, StringComparison.OrdinalIgnoreCase),
        ["on_me"] = owner?.PlayerId is string o2 && string.Equals(victim, o2, StringComparison.OrdinalIgnoreCase),
        ["self"] = e.IsSelfElimination,
        ["gun_type"] = e.GunType,
        ["distance_cm"] = e.Distance,
    });
}

var g = replay.GameData;
var s = replay.Stats;
var ts = replay.TeamStats;
var outp = new JsonObject
{
    ["game"] = "fortnite",
    ["parser"] = "FortniteReplayReader 3.2.0",
    // the replay header stores the recording PC's local clock (no time zone); laptop/fortnite.py works out the UTC offset
    ["replay_start_local"] = Iso(replay.Info.Timestamp, utc: false),
    ["length_ms"] = replay.Info.LengthInMs,
    ["is_live"] = replay.Info.IsLive,   // true while Fortnite is still recording (a partly synced copy)
    ["friendly_name"] = replay.Info.FriendlyName,
    ["branch"] = replay.Header?.Branch,
    ["engine_network_version"] = replay.Info.NetworkVersion,
    ["match_start_utc"] = Iso(g?.UtcTimeStartedMatch),
    ["playlist"] = g?.CurrentPlaylist,
    ["map"] = g?.MapInfo,
    ["session_id"] = g?.GameSessionId,
    ["max_players"] = g?.MaxPlayers,
    ["team_size"] = g?.TeamSize,
    ["total_bots"] = g?.TotalBots,
    ["me"] = owner is null ? null : new JsonObject
    {
        ["id"] = owner.PlayerId, ["name"] = owner.PlayerName, ["team"] = owner.TeamIndex,
        ["placement"] = owner.Placement ?? (ts is null ? null : (int?)ts.Position),
        ["kills"] = owner.Kills,
    },
    ["stats"] = s is null ? null : new JsonObject
    {
        ["eliminations"] = s.Eliminations, ["assists"] = s.Assists, ["accuracy"] = s.Accuracy,
        ["damage_to_players"] = s.DamageToPlayers, ["damage_taken"] = s.DamageTaken, ["revives"] = s.Revives,
        ["damage_to_structures"] = s.DamageToStructures, ["materials_gathered"] = s.MaterialsGathered,
        ["materials_used"] = s.MaterialsUsed, ["distance_traveled_cm"] = s.TotalTraveled,
    },
    ["placement"] = ts is null ? null : (int?)ts.Position,
    ["total_players"] = ts is null ? null : (int?)ts.TotalPlayers,
    ["players"] = players.Count,
    ["eliminations"] = elims,
};
Console.WriteLine(outp.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
return 0;
