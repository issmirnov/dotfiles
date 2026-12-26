#!/usr/bin/env bash
DIR=$(dirname "$0"); . "$DIR/assert.sh"; S="$DIR/../ai_usage"
FX="$DIR/fixtures/gemini_agy.json"     # real `agy usage --json` output, conversation id zeroed
TMP=$(mktemp -d)

# agy gives absolute reset times, so pin them relative to now: the 5h window resets in 2h
# (+30s slack, so the countdown reads 2h0m), the weekly one in 6d12h (half a day of the
# week gone, 7% expected, so 8% used is on pace).
FIVE=$(date -u -d '+2 hours 30 seconds' +%FT%TZ)
WEEK=$(date -u -d '+6 days 12 hours' +%FT%TZ)
at() { # $1 = 5h remaining_fraction, $2 = weekly remaining_fraction; prints the fixture
  jq --arg f "$FIVE" --arg w "$WEEK" --argjson r5 "$1" --argjson rw "$2" '
      (.command.data.groups[].buckets[] | select(.id == "gemini-5h"))     |= (.remaining_fraction = $r5 | .reset_time = $f)
    | (.command.data.groups[].buckets[] | select(.id == "gemini-weekly")) |= (.remaining_fraction = $rw | .reset_time = $w)' "$FX"
}
render() { BLOCK_INSTANCE=gemini bash "$S" __render; }

# --- low: remaining 95%/92% -> used 5/8, green, weekly on pace, no countdowns (<50) ---
out=$(at 0.95 0.92 | render)
assert_eq "low full"  "GM 5h 5% wk 8% ✅" "$(sed -n 1p <<<"$out")"
assert_eq "low short" "GM 5/8"           "$(sed -n 2p <<<"$out")"
assert_eq "low color" "#00C853"          "$(sed -n 3p <<<"$out")"

# --- 5h exhausted (agy's real shape: weekly listed first, 0 remaining on 5h) -> 5h first,
#     red, countdown on the 5h window, weekly 71.3% remaining -> 29 used, 22 ahead of pace ---
out=$(at 0 0.7133381366729736 | render)
assert_eq "hit full"  "GM 5h 100% (2h0m) wk 29% ⚠️22" "$(sed -n 1p <<<"$out")"
assert_eq "hit short" "GM 100/29"                     "$(sed -n 2p <<<"$out")"
assert_eq "hit color" "#FF1744"                       "$(sed -n 3p <<<"$out")"

# --- amber band (>=70) gets a countdown too (>=50) ---
out=$(at 0.25 0.92 | render)
assert_eq "amber full"  "GM 5h 75% (2h0m) wk 8% ✅" "$(sed -n 1p <<<"$out")"
assert_eq "amber color" "#FFD600"                  "$(sed -n 3p <<<"$out")"

# --- agy's "Claude and GPT models" group is a separate quota: exhausting it changes nothing ---
out=$(at 0.95 0.92 | jq '(.command.data.groups[].buckets[] | select(.id | startswith("3p"))).remaining_fraction = 0' | render)
assert_eq "3p group ignored: text"  "GM 5h 5% wk 8% ✅" "$(sed -n 1p <<<"$out")"
assert_eq "3p group ignored: color" "#00C853"          "$(sed -n 3p <<<"$out")"

# --- a missing bucket or remaining_fraction drops that window only; no reset time -> no pace ---
out=$(at 0.95 0.92 | jq 'del(.command.data.groups[].buckets[] | select(.id == "gemini-5h"))' | render)
assert_eq "5h bucket missing" "GM wk 8% ✅" "$(sed -n 1p <<<"$out")"
out=$(at 0.95 0.92 | jq '(.command.data.groups[].buckets[] | select(.id == "gemini-weekly")) |= del(.remaining_fraction)' | render)
assert_eq "weekly fraction missing" "GM 5h 5%" "$(sed -n 1p <<<"$out")"
out=$(at 0.95 0.92 | jq '(.command.data.groups[].buckets[] | select(.id == "gemini-weekly")) |= del(.reset_time)' | render)
assert_eq "weekly reset missing -> no pace" "GM 5h 5% wk 8%" "$(sed -n 1p <<<"$out")"

# --- no Gemini group at all -> render fails, so main() falls back ---
at 0.95 0.92 | jq 'del(.command.data.groups[] | select(.name == "Gemini Models"))' | render >/dev/null
assert_eq "no gemini group -> render exit 1" "1" "$?"

# --- popup detail: 5h + wk meters, used pct, reset seconds, pace on the weekly one only ---
mkdir -p "$TMP/c1"; at 0 0.7133381366729736 > "$TMP/c1/gemini.json"
det=$(AIUSAGE_CACHE_DIR="$TMP/c1" AIUSAGE_NO_FETCH=1 BLOCK_INSTANCE=gemini bash "$S" __detail)
assert_eq "detail title"  "Gemini"       "$(jq -r .title <<<"$det")"
assert_eq "detail labels" '["5h","wk"]'  "$(jq -c '[.windows[].label]' <<<"$det")"
assert_eq "detail pcts"   '[100,29]'     "$(jq -c '[.windows[].pct]' <<<"$det")"
assert_eq "detail paces"  '["","⚠️22"]'  "$(jq -c '[.windows[].pace]' <<<"$det")"
assert_eq "detail resets in range" "true" \
  "$(jq '.windows[0].reset_s > 7000 and .windows[0].reset_s <= 7230 and .windows[1].reset_s > 561000' <<<"$det")"

# --- fetch through a fake agy, under qs's minimal environment (no ~/.local/bin on PATH) ---
mkdir -p "$TMP/home/.local/bin" "$TMP/c2"
at 0.95 0.92 > "$TMP/agy.json"
printf '#!/bin/sh\nprintf "%%s " "$@" > "%s/agy.args"\nprintf "%%s" "$AGY_CLI_FORCE_FILE_TOKEN_STORAGE" > "%s/agy.filestore"\ncat "%s/agy.json"\n' "$TMP" "$TMP" "$TMP" > "$TMP/home/.local/bin/agy"
chmod +x "$TMP/home/.local/bin/agy"
out=$(env -i HOME="$TMP/home" PATH=/usr/local/bin:/usr/bin AIUSAGE_CACHE_DIR="$TMP/c2" BLOCK_INSTANCE=gemini bash "$S")
assert_eq "fetch: agy found in ~/.local/bin" "GM 5h 5% wk 8% ✅" "$(sed -n 1p <<<"$out")"
assert_eq "fetch: live color"                "#00C853"          "$(sed -n 3p <<<"$out")"
assert_eq "fetch: agy args (no log file)"    "--log-file /dev/null usage --json " "$(cat "$TMP/agy.args")"
assert_eq "fetch: agy told to skip keyring"  "true" "$(cat "$TMP/agy.filestore")"
assert_eq "fetch: response cached"           "true" "$(jq -e '.command.name == "usage"' "$TMP/c2/gemini.json")"

# --- signed-out / failing agy: expired cache -> gray with the text kept; no cache -> "GM ?" ---
printf '#!/bin/sh\necho "not signed in" >&2\nexit 1\n' > "$TMP/home/.local/bin/agy"
touch -d '1 hour ago' "$TMP/c2/gemini.json"
out=$(env -i HOME="$TMP/home" PATH=/usr/local/bin:/usr/bin AIUSAGE_CACHE_DIR="$TMP/c2" BLOCK_INSTANCE=gemini bash "$S")
assert_eq "agy fails, stale cache: text kept" "GM 5h 5% wk 8% ✅" "$(sed -n 1p <<<"$out")"
assert_eq "agy fails, stale cache: gray"      "#888888"          "$(sed -n 3p <<<"$out")"
mkdir -p "$TMP/c3"
out=$(env -i HOME="$TMP/home" PATH=/usr/local/bin:/usr/bin AIUSAGE_CACHE_DIR="$TMP/c3" BLOCK_INSTANCE=gemini bash "$S")
assert_eq "agy fails, no cache: full"  "GM ?"    "$(sed -n 1p <<<"$out")"
assert_eq "agy fails, no cache: color" "#888888" "$(sed -n 3p <<<"$out")"
det=$(env -i HOME="$TMP/home" PATH=/usr/local/bin:/usr/bin AIUSAGE_CACHE_DIR="$TMP/c3" BLOCK_INSTANCE=gemini bash "$S" __detail)
assert_eq "agy fails, no cache: empty detail" '{"title":"GM","windows":[]}' "$det"

# --- no agy installed anywhere -> "GM ?" without hanging ---
rm "$TMP/home/.local/bin/agy"
out=$(env -i HOME="$TMP/home" PATH=/usr/local/bin:/usr/bin AIUSAGE_CACHE_DIR="$TMP/c3" BLOCK_INSTANCE=gemini bash "$S")
assert_eq "no agy: full" "GM ?" "$(sed -n 1p <<<"$out")"

rm -rf "$TMP"
finish
