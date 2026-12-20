#!/bin/sh
# Discord Profile Presets installer for macOS and Linux.
#
#   curl -LsSf https://raw.githubusercontent.com/dan1M/discord-profile-presets/main/install.sh | sh
#
# Installs uv (https://docs.astral.sh/uv/) if needed, then installs the
# `discord-presets` command with it. uv also fetches Python if you don't have it.
# Re-run it to update.
set -eu

REPO="dan1M/discord-profile-presets"
SOURCE="${DPP_SOURCE:-discord-profile-presets @ https://github.com/$REPO/archive/refs/heads/main.zip}"

say() { printf '  %s\n' "$*"; }

say "Installing Discord Profile Presets..."

if command -v uv >/dev/null 2>&1; then
  UV="uv"
else
  for candidate in "${XDG_BIN_HOME:-}/uv" "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
    if [ -x "$candidate" ]; then UV="$candidate"; break; fi
  done
  if [ -z "${UV:-}" ]; then
    say "uv not found, installing it first..."
    if command -v curl >/dev/null 2>&1; then
      curl -LsSf https://astral.sh/uv/install.sh | sh
    else
      wget -qO- https://astral.sh/uv/install.sh | sh
    fi
    for candidate in "${XDG_BIN_HOME:-}/uv" "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
      if [ -x "$candidate" ]; then UV="$candidate"; break; fi
    done
  fi
fi

if [ -z "${UV:-}" ]; then
  say "Couldn't find uv after installing it. Open a new terminal and run this again."
  exit 1
fi

"$UV" tool install --force --quiet "$SOURCE"
"$UV" tool update-shell >/dev/null 2>&1 || true

say ""
say "Done! Open a new terminal and run:  discord-presets"
say "Your presets will be stored in:     ~/discord-presets"
say "To update, run the install command again."
say "To uninstall:  uv tool uninstall discord-profile-presets"
