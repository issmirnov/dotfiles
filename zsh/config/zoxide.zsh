#!/usr/bin/env zsh
##############################################################################
# zoxide - smarter cd command (replaces z plugin)
# https://github.com/ajeetdsouza/zoxide
#
# Usage:
#   z <directory>  - jump to directory
#   zi <directory> - interactive fuzzy search with fzf
#
# Install:
#   brew install zoxide            # macOS
#   sudo pacman -S zoxide          # Arch Linux
#   sudo dnf install zoxide        # Fedora
#   sudo apk add zoxide            # Alpine
#   curl -sSfL https://raw.githubusercontent.com/ajeetdsouza/zoxide/main/install.sh | sh
#                                  # anything else, into ~/.local/bin, no sudo.
#   Debian/Ubuntu use the script: upstream says their apt package is too old.
#   RHEL/Rocky/Alma use it too: EPEL 10 has no zoxide package.
##############################################################################

if command -v zoxide >/dev/null 2>&1; then
  eval "$(zoxide init zsh)"
else
  # Print the install command for this system, not always pacman.
  () {
    local sudo= hint
    (( EUID )) && sudo='sudo '
    if [[ $OSTYPE == darwin* ]]; then
      hint='brew install zoxide'
    elif (( $+commands[pacman] )); then
      hint="${sudo}pacman -S zoxide"
    elif (( $+commands[dnf] )) && grep -q '^ID=fedora' /etc/os-release 2>/dev/null; then
      hint="${sudo}dnf install zoxide"
    elif (( $+commands[apk] )); then
      hint="${sudo}apk add zoxide"
    elif (( $+commands[brew] )); then
      hint='brew install zoxide'
    else
      hint='curl -sSfL https://raw.githubusercontent.com/ajeetdsouza/zoxide/main/install.sh | sh'
    fi
    print -ru2 -- "Warning: zoxide not installed. Install with: $hint"
    print -ru2 -- "         The 'z' command will not be available."
  }
fi
