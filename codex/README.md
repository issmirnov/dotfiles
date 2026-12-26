# Codex status line

The shared status line shows hostname, directory, Git branch, model/effort,
context remaining, and five-hour/weekly usage headroom. It uses theme colors.
Hostname comes first so it stays visible in narrow terminals. Codex omits
unavailable fields.

`./install` runs the installer when Codex is on PATH. To apply it separately:

```sh
python3 codex/install-statusline.py
```

Requires Python 3.11 or newer. Verified with Codex CLI 0.167.0.
Restart Codex after installation. `/statusline` can adjust the display, but
the next dotfiles install restores the settings in `statusline.toml`.

The installer updates only `tui.status_line` and `tui.status_line_use_colors`
in `$CODEX_HOME/config.toml` (default `~/.codex/config.toml`). Other settings
and comments stay intact. The full config remains local, including model,
provider, permissions, and project settings.

Before a change, the installer saves a private `config.toml.bak-statusline-*`
backup beside the config. Repeated installs make no changes or new backups.
It supports a conventional `[tui]` table, including multiline status-line
arrays. For unsupported layouts, such as quoted keys or inline tables, copy
the two settings from `statusline.toml` manually. Validation rejects edits
that alter other settings.

To undo an installation, restore its backup after checking for later local
edits. On a fresh config, remove the two status-line keys instead.

Validation: `python3 -m unittest -v tests.test_codex_statusline`.

## Sign-ins outside the GNOME keyring

Codex keeps its own login in `~/.codex/auth.json`: `cli_auth_credentials_store`
defaults to `file` (checked on Codex CLI 0.180.0). MCP servers that sign in
with OAuth, such as Linear, default to `mcp_oauth_credentials_store = "auto"`,
which uses the GNOME keyring when it runs. That keyring can crash and come back
locked (see `pkgbuilds/gnome-keyring/README.md`). On boxes that run it, put
this key in the local `config.toml`, above its first `[table]` line:

```toml
mcp_oauth_credentials_store = "file"
```

Codex then keeps MCP tokens in `~/.codex/.credentials.json` (mode 600) and
stops reading the keyring for them. It does not move existing tokens. After the
change, `codex mcp list` shows which servers need a new sign-in, and
`codex mcp login linear` signs in to Linear again.

## OOM scores

Codex processes get OOM score 700, like the other agents, so the kernel kills
them before Orca's server. `claude/README.md` ("OOM scores for agents")
explains why and covers the other agents.

### Codex CLI: SessionStart hook

`~/.codex/hooks.json` is local, not part of the dotfiles, and Orca writes its
own entries there. On the Linux boxes that run Orca, it also has one
SessionStart entry added by hand on 2026-11-26. That entry runs the command
from the first SessionStart hook in `claude/settings.json`, which raises the
codex process's OOM score to 700. Anything codex starts before the hook runs,
such as MCP servers, keeps its old score.

The entry is the last group in `SessionStart`. Codex keys each hook's trust by
its position, for example `hooks.json:session_start:1:0`, so adding it last
leaves the keys of Orca's entries unchanged. The app server's `hooks/list`
reports a new entry as `untrusted` until `config.toml` records its hash. To
trust it, take the entry's `currentHash` from `hooks/list` and write it to
`hooks.state."<key>".trusted_hash` with `config/batchWrite`. Orca trusts its
own entries the same way. Trust the entry again after changing its command.

### Codex desktop app: systemd drop-in

On hexane the Codex desktop app runs as `codex-desktop.service`, a local user
unit (`ExecStart=/usr/bin/chatgpt`) that is not in the dotfiles. It reads no
`hooks.json`. Without the drop-in, the app runs at the user manager's default
score, 200 on hexane, and so do the `codex` app-server and exec-server it starts.
`systemd/codex-desktop.service.d/oom-score.conf` sets `OOMScoreAdjust=700`,
and `./install` links it into `~/.config/systemd/user/codex-desktop.service.d/`
on Linux. On boxes without the unit the link does nothing.

The app moves its `codex` children into an `app-org.chromium.Chromium-<pid>.scope`,
outside the service's cgroup, but they still inherit 700 from the app when it
starts them. systemd applies the score only when it starts the service, so a
new link takes effect after `systemctl --user daemon-reload` and a restart of
`codex-desktop.service`. Check it with
`systemctl --user show codex-desktop -p OOMScoreAdjust`.
