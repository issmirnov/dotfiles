# gnome-keyring with the upstream crash fixes (Arch)

This directory builds Arch's gnome-keyring 1:51.1-1 with two upstream fixes
that are not in a release yet, as 1:51.1-1.1. Without them,
gnome-keyring-daemon 51.1 with glib2 2.90 aborts (SIGABRT) when a Secret
Service client calls before the daemon has its client record, or reads a
property after the client has gone. systemd restarts it with the login keyring
locked, and every tool that keeps a token there stalls until someone unlocks
it. hexane crashed this way on 2026-11-23, 2026-12-23 and twice on 2026-12-26.

To see whether it still happens:

```sh
journalctl --user -u gnome-keyring-daemon.service | grep code=dumped
```

## Contents

- `PKGBUILD`: Arch's at tag `1-51.1-1`, with pkgrel 1.1 and the two extra
  patches. Its header says why it exists and when to drop it.
- `0001-...`: Arch's own patch (Cinnamon autostart).
- `0002-mr112-...`: [MR !112](https://gitlab.gnome.org/GNOME/gnome-keyring/-/merge_requests/112),
  two commits by Kacper Paczos: OpenSession no longer aborts, and the client
  record is created on demand (issue #190).
- `0003-mr121-...`: [MR !121](https://gitlab.gnome.org/GNOME/gnome-keyring/-/merge_requests/121)
  by Joshua Freedman: a property read by a client that has gone returns an
  error instead of aborting (issues #195, #203).
- `keys/pgp/`: the release key the PKGBUILD checks the 51.1 tag against.

Each patch file starts with its MR link; the commits below that header are
unchanged from GitLab. MR !119 is an alternative to !112, so don't add it on
top. The !121 author has run !121 and !112 together since 2026-11-29 without
an abort.

The pair has one known cost. When a client disconnects while its property
read is still queued, !112 re-creates the client record after the disconnect
cleanup has run, so that record and its PKCS#11 session stay until the daemon
restarts. It happens only in the rare race that used to abort the daemon, so a
small leak replaces the crash.

## Build

makepkg checks the tag signature, so it needs the key. A scratch GnuPG home
keeps it out of your own keyring:

```sh
export GNUPGHOME=$(mktemp -d)
gpg --import keys/pgp/*.asc
makepkg
```

Checked on 2026-12-26: the three patches apply cleanly to the 51.1 tag, it
builds, and all 62 tests pass (the PKGBUILD's `meson test`, run with HOME and
the XDG directories pointed at a scratch directory).

## Install

```sh
sudo pacman -U gnome-keyring-1:51.1-1.1-x86_64.pkg.tar.zst
```

Then add `gnome-keyring` to the `IgnorePkg` line in `/etc/pacman.conf`.
Otherwise the next Arch rebuild replaces this package on a routine upgrade.

The running daemon keeps the old code until it restarts:

```sh
systemctl --user restart gnome-keyring-daemon.service
```

The restart locks the login keyring until you unlock it once, through the
first unlock prompt or Seahorse. Logging out and back in also restarts it, and
the login unlocks it.

## When to drop it

Once a release after 51.1 contains both fixes and Arch ships it: remove
`gnome-keyring` from `IgnorePkg`, run `sudo pacman -Syu`, and delete this
directory.

## Command-line tools kept out of the keyring

With fewer tools depending on the keyring, a crash or a locked keyring stalls
less work.

- gh keeps its login in `~/.config/gh/hosts.yml` (moved on 2026-12-26 with
  `gh auth login --insecure-storage`). git uses `gh auth git-credential` for
  github.com, so git needs no keyring either.
- agy reads `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=true`. `zsh/config/paths.zsh`
  exports it for every zsh, which also covers Orca's agents (Orca takes their
  environment from zsh). `hypr/hyprland.lua` sets it for what Hyprland starts
  directly, such as qs and Orca. The bar's `i3/blocklets/ai_usage` passes it
  on its own `agy usage` polls. In this mode agy 1.6.4 ignores the token its
  keyring fallback wrote, so sign in once with the variable set:
  `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=true agy`.
- Codex keeps its login in `~/.codex/auth.json` already. Its MCP OAuth tokens
  need one local setting; see `codex/README.md`.

Chrome and the Electron apps (Slack, Orca) also read a key from the keyring
when they start. Switching them to `--password-store=basic` would lose their
saved logins and cookies, so they stay as they are.
