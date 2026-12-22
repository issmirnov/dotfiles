# i3blocks blocklets

Scripts that render segments in the i3 bar via [i3blocks](https://github.com/vivien/i3blocks).
The bar's `status_command` sets `SCRIPT_DIR=~/.dotfiles/i3/blocklets`, so each `[name]`
block in [`../i3blocks.conf`](../i3blocks.conf) runs the matching script in this folder.
Each script prints the i3blocks 3-line protocol — `full_text`, `short_text`, `color`
(`#RRGGBB`); `markup=none` is set globally.

Most files here are stock [i3blocks-contrib](https://github.com/vivien/i3blocks-contrib)
scripts (`battery`, `cpu_usage`, `disk`, `memory`, `volume`, `iface`, `wifi`, …). The four
documented below — `ai_usage`, `network`, `worldclock`, and `claude_peak` — are custom.

> **Reload:** i3blocks only re-reads its config when the bar (re)starts. After editing
> `i3blocks.conf`, run **`i3-msg restart`** (in-place; windows/workspaces preserved). A
> plain `i3-msg reload` is *not* enough.

## `ai_usage` — Claude Code, Codex & Gemini usage

One script, one provider per `instance` (`claude`, `codex` or `gemini`). The i3 bar runs
the first two; the Quickshell bar runs all three:

```ini
[claude_usage]
command=$SCRIPT_DIR/ai_usage
instance=claude
interval=1200

[codex_usage]
command=$SCRIPT_DIR/ai_usage
instance=codex
interval=1200
```

Shows the rolling **5-hour** and **weekly** usage windows for each provider, verbose with
reset countdowns and a weekly pace indicator:

```
CC 5h 10% 7d 67% ⚠️13 (3d4h)
CX 5h 3%  wk 11% ✅
GM 5h 100% (2h13m) wk 29% ⚠️13
```

### Data source

Claude comes from better-ccflare, which tracks every account in its pool; Codex reads the
same private endpoint its official UI uses (`/status`); Gemini asks the Google Antigravity
CLI (`agy`) for its own quota report:

| Provider | Endpoint | Token (read at runtime) |
|----------|----------|-------------------------|
| Claude | `GET $CCFLARE_BASE/api/accounts` on better-ccflare (default `http://10.3.39.6:8080`): usage for every Anthropic account in the pool | Bearer token in `~/.config/ccflare/token` (`CCFLARE_TOKEN_FILE`) |
| Codex  | `GET https://chatgpt.com/backend-api/wham/usage` | `~/.codex/auth.json` → `.tokens.access_token` (+ `.account_id`) |
| Gemini | `agy --log-file /dev/null usage --json`, run from `~/.local/bin/agy` (`AGY_BIN` overrides) | none: agy uses its own sign-in |

**No secrets live in this repo.** Tokens are read from `$HOME` at call time and never
written here; the response is cached in `~/.cache/i3blocks-aiusage/<provider>.json`. The
script **never refreshes** the OAuth token (read-only, so it can't race a live CLI
session) and always exits 0 so a failure can't break the bar. On error / expiry it shows
the last cached value dimmed gray, or `CC ?` / `CX ?` / `GM ?` if there's nothing cached.

Claude's numbers come from better-ccflare, which polls Anthropic itself, so the Claude
cache TTL is only 60s; Codex's and Gemini's are 120s. These floors hold regardless of the
configured `interval`.

`agy usage` reports two quota groups, each with a 5h and a weekly bucket. The chip shows
only the Gemini group (bucket ids `gemini-*`). agy's separate "Claude and GPT models"
group stays off it. agy reports the fraction *remaining*. The chip shows 100 minus that,
so its colors and pace use the same used-percent scale as CC and CX.

Two agy details matter for a poll:

1. Without `--log-file`, every call leaves a new file in `~/.gemini/antigravity-cli/log`,
   and agy never prunes them. `--log-file` is a global flag and must come before `usage`.
2. qs runs blocklets with `PATH=/usr/local/bin:/usr/bin`, which misses agy in
   `~/.local/bin`. The script runs `~/.local/bin/agy` by full path.

An account whose 5h limit is disabled gets `five_hour: null`. Its chip shows only the
weekly number (`CC va 14` instead of `CC va 0/14`), and its popup only the weekly row. An
idle account that still has the limit gets a zero window and keeps `0/14`. A fetch counts
as valid when any Anthropic account has a 5h or weekly number, so a fleet with no 5h
limits still refreshes.

### `__pool`: the ccflare fleet for Quickshell

`BLOCK_INSTANCE=claude ai_usage __pool` prints one JSON array that
`quickshell/ClaudePool.qml` turns into one chip per Anthropic account. It's sorted by
ccflare `priority` (lower first, ties by name); each object carries:

| Field | Meaning |
|-------|---------|
| `primary` | the account the next request goes to: ccflare's `isPrimary`, or the next routable account when that one is usage-capped (see below) |
| `blocked` | `reauth` / `paused` / `limited` / `exhausted`, first match, mirroring ccflare's availability check; never set on the primary |
| `text`, `color` | the per-account chip text (🔑 / ⏸ / ⏳ / 🪫 after the tag when blocked) and its pct color |
| `worst` | max of the 5h and 7d utilization; drives the primary chip's fill |
| `status` | popup line, e.g. `primary · priority 1`, `paused (manual) · priority 11` |
| `stale` | the cache had expired and the fetch failed: `primary` forced off, color gray |

`exhausted` means ccflare's `rateLimitStatus` starts with `usage_exhausted`: a usage window
is at 100% until it resets. ccflare's router drops those accounts before it picks one.
`/api/accounts` computes `isPrimary` without that check (v3.5.105 to v3.6.4). When the
top-priority account hits its cap, ccflare still flags it `isPrimary`. Requests go to the
next routable account, so `__pool` marks that account primary. The upstream fix is
[tombii/better-ccflare#545](https://github.com/tombii/better-ccflare/pull/545). Once
ccflare ships it, `isPrimary` never lands on a capped account and this override stays idle.

`ai_usage __poolrender [1]` renders JSON from stdin (`1` = stale); the tests use it.

### Weekly pace indicator

Goal: consume ~100% of the weekly quota evenly (≈1/7 per day) without running out early or
leaving tokens unused. The block compares your actual weekly usage to where even pacing
would put you right now (`expected = elapsed/window × 100`) and appends:

| Token | Meaning |
|-------|---------|
| `⚠️N` | N points **ahead** of pace — burning hot, ease off or you'll run out early |
| `🦥N` | N points **behind** — under-using, speed up |
| `✅`  | on pace (within ±5 points) |

Only the **weekly** window gets a pace token; the 5-hour window is a short rolling limit,
not a consume-to-100% goal.

### Color

The segment color reflects the **worst window's raw utilization**: green `<70`, yellow
`70–89`, red `≥90`. Color signals proximity to the hard limit; the emoji signals pace.

## `network` — adaptive network indicator

Single block (`[network]`, `interval=10`). Keys off the **default route**, so it ignores
the host's many docker / veth / bridge interfaces:

| State | Renders | Color |
|-------|---------|-------|
| Wired (preferred) | `LAN` | green |
| Wi-Fi | `<SSID> <signal>%` | yellow (orange if signal `<40`) |
| VPN (`tun*` / `wg*` / `tap*`) | `VPN` | cyan |
| No default route | `no net` | red (urgent — exit 33) |

SSID and signal come from `nmcli` (falling back to `iw`).

## `worldclock` — London / Zagreb / Prague / Amsterdam / Kyiv

Single block (`[worldclock]`, `interval=30`). Live time in five cities, collapsing those
that currently share a clock:

```
LON 20:03  ZAG·PRG·AMS 21:03  KYV 22:03
```

Zagreb, Prague and Amsterdam all use Central European Time, so they always show the same
clock. London is one hour behind (GMT/BST). Kyiv is one hour ahead (Eastern European Time).
The UK, the EU and Ukraine change their clocks at the same instant, so both gaps hold all
year. The script groups cities by the times it *actually* renders, so the grouping follows
DST. If two cities' clocks ever diverge, they split into separate labels. `full_text` shows
the labelled groups; `short_text` drops the labels (`20:03 21:03 22:03`). The Quickshell bar
shows this block in the center of its bottom row.

Pure `date`/`TZ` — no network, no secrets, always exits 0. The `WORLDCLOCK_NOW=<epoch>` seam
pins "now" so the summer/winter tests assert exact strings across a DST boundary.

## `claude_peak` — Claude peak hours

Claude's weekday peak hours: Monday to Friday, 05:00–11:00 `America/Los_Angeles`, the
window that [claude-peak-time.pages.dev](https://claude-peak-time.pages.dev/) shows. The
Quickshell bar no longer shows it, and `i3blocks.conf` has no block for it.

| When (Pacific, Mon–Fri) | Renders | Color |
|-------------------------|---------|-------|
| 05:00–11:00 | `⚡ peak 49m` (time left) | amber `#f0c489` |
| 04:00–05:00 | `peak in 45m` | none (bar default) |
| any other time | nothing (block hidden) | |

The start is inclusive and the end is exclusive. The script follows Pacific time, not
ccflare's `peakHours.active`: ccflare hard-codes 13:00–19:00 UTC, one hour late during PDT.
Since 2026-05-06 the peak-hour cut no longer applies to Claude Code on Pro and Max
([Anthropic](https://www.anthropic.com/news/higher-limits-spacex)).

`bin/claude-peak` holds the only definition of the window. This blocklet runs
`claude-peak --i3blocks` and always exits 0. Without the flag, `claude-peak` answers agents and Orca automations, and
`default.conf.yaml` links it as `~/.local/bin/claude-peak`:

```sh
$ claude-peak    # during peak: exit 0
peak until 2026-11-30T11:00:00-08:00
$ claude-peak    # off peak: exit 1 (2 on an error, like grep -q)
off-peak, next peak 2026-12-01T05:00:00-08:00
```

An Orca precheck of `! claude-peak` skips scheduled runs during peak. The printed time works
as `orca automations create --by <time>`.

Pure `date`/`TZ`: no network, no secrets. The `CLAUDE_PEAK_NOW=<epoch>` seam pins "now" so
the tests cover both window edges in PDT and PST: `tests/test_claude_peak.sh` for the chip,
`../../tests/test_claude_peak.py` for the command.

## Tests

Dependency-free bash harness (no `bats`/`shellcheck` required). All four custom scripts
expose env-var seams (`AIUSAGE_CACHE_DIR`, `AIUSAGE_NO_FETCH`, `AIUSAGE_ROLLOUT_FILE`,
`NET_TEST_IF`/`NET_TEST_WIRELESS`/`NET_TEST_SSID`/`NET_TEST_SIGNAL`, `WORLDCLOCK_NOW`,
`CLAUDE_PEAK_NOW`) and hidden dispatch verbs (`__color`, `__reset`, `__pace`, `__render`,
`__maprollout`) so every branch — thresholds, pace math, parsing, caching, fallbacks, all
network states, world-clock DST collapse, peak-hour edges — is testable offline against
synthetic fixtures (no live network or tokens needed).

```sh
bash tests/run.sh        # runs every tests/test_*.sh (skips on macOS)
```

## See also

Design notes and rationale (exact endpoints, verified response shapes, alternatives
considered): [`../docs/2026-05-31-usage-and-network-blocklets-design.md`](../docs/2026-05-31-usage-and-network-blocklets-design.md).
