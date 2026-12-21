#!/bin/sh
# Discord Profile Presets installer for macOS and Linux.
#
#   curl -LsSf https://raw.githubusercontent.com/dan1M/discord-profile-presets/main/install.sh | sh
#
# Installs uv (https://docs.astral.sh/uv/) if needed, then installs the
# `discord-presets` command with it. uv also fetches Python if you don't have it.
# Re-run it to update.
# Also turns on Tab completion for bash and zsh (set DPP_NO_COMPLETION=1 to skip),
# and asks where to keep your presets (Enter = default; DPP_PRESETS_DIR=<folder> to
# set it without being asked).
set -eu

REPO="dan1M/discord-profile-presets"
say() { printf '  %s\n' "$*"; }

# The latest release's tag, read from the redirect of /releases/latest (no API key,
# no rate limit). Empty if there's no release yet.
latest_tag() {
  url="https://github.com/$REPO/releases/latest"
  if command -v curl >/dev/null 2>&1; then
    headers=$(curl -fsSI -A discord-presets-installer "$url" 2>/dev/null || true)
  else
    headers=$(wget -q -S --spider --max-redirect=0 -U discord-presets-installer "$url" 2>&1 || true)
  fi
  printf '%s\n' "$headers" | tr -d '\r' \
    | sed -n 's#^ *[Ll]ocation: .*/releases/tag/\(v[0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\)$#\1#p' | head -n 1
}

# Installs the latest release (a tested, published version), not whatever is on main.
TAG=""
if [ -n "${DPP_SOURCE:-}" ]; then
  SOURCE="$DPP_SOURCE"
else
  TAG="$(latest_tag)"
  if [ -n "$TAG" ]; then
    SOURCE="discord-profile-presets @ https://github.com/$REPO/archive/refs/tags/$TAG.zip"
  else
    SOURCE="discord-profile-presets @ https://github.com/$REPO/archive/refs/heads/main.zip"
  fi
fi

say "Installing Discord Profile Presets ${TAG:-(latest code)}..."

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
BIN="$("$UV" tool dir --bin 2>/dev/null || echo "$HOME/.local/bin")"
DPP="$BIN/discord-presets"

# --- presets folder -------------------------------------------------------------
current_folder() {  # "  Presets folder: <path> (<source>)" -> <path>
  "$DPP" folder 2>/dev/null | sed -n 's/^ *Presets folder: \(.*\) ([^)]*)$/\1/p'
}

if [ -n "${DPP_PRESETS_DIR:-}" ]; then
  "$DPP" folder "$DPP_PRESETS_DIR" || say "Couldn't use $DPP_PRESETS_DIR: change it later with  discord-presets folder <path>"
elif [ -z "${CI:-}" ] && ( : </dev/tty ) 2>/dev/null; then
  # The script itself comes in on stdin (curl | sh): ask on the terminal instead.
  say ""
  say "Where should your presets be stored?"
  printf '  Press Enter to keep %s, or type another folder: ' "$(current_folder)" > /dev/tty
  answer=""
  read -r answer < /dev/tty || answer=""
  if [ -n "$answer" ]; then
    "$DPP" folder "$answer" || say "Couldn't use that folder: change it later with  discord-presets folder <path>"
  fi
fi

# --- Tab completion -------------------------------------------------------------
# The scripts go to files (refreshed on every run); the shell's rc file only loads
# them if they're there, so a new terminal doesn't have to start Python.
MARKER="# discord-presets: Tab completion (added by its installer)"
# The tool's own settings folder, so `discord-presets uninstall` finds them.
case "$(uname -s)" in
  Darwin) COMP_DIR="$HOME/Library/Application Support/discord-presets" ;;
  MINGW*|MSYS*|CYGWIN*)  # Git Bash on Windows: %APPDATA%, as a /c/... path
    if [ -n "${APPDATA:-}" ] && command -v cygpath >/dev/null 2>&1; then
      COMP_DIR="$(cygpath -u "$APPDATA")/discord-presets"
    else
      COMP_DIR="$HOME/.config/discord-presets"
    fi ;;
  *) COMP_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/discord-presets" ;;
esac

enable_completion() {  # $1 = shell, $2 = its rc file
  comp_file="$COMP_DIR/completion.$1"
  "$BIN/discord-presets" completion "$1" > "$comp_file" || return 1
  if [ -f "$2" ] && grep -qF "$MARKER" "$2"; then
    say "Tab completion: on for $1."
    return 0
  fi
  printf '\n%s\n[ -f "%s" ] && . "%s"\n' "$MARKER" "$comp_file" "$comp_file" >> "$2"
  say "Tab completion: turned on for $1, in $2"
}

if [ -n "${DPP_NO_COMPLETION:-}" ]; then
  say "Tab completion: skipped (DPP_NO_COMPLETION is set)."
else
  mkdir -p "$COMP_DIR"
  done_any=""
  want_zsh=""; want_bash=""
  case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*) ;;  # Git Bash: $SHELL is always bash.exe, even under zsh,
                              # so only the rc files that already exist are edited
    *)
      case "${SHELL:-}" in *zsh) want_zsh=1 ;; esac
      case "${SHELL:-}" in *bash) want_bash=1 ;; esac ;;
  esac
  if [ -n "$want_zsh" ] || [ -f "$HOME/.zshrc" ]; then
    enable_completion zsh "$HOME/.zshrc" && done_any=1
  fi
  if [ -n "$want_bash" ] || [ -f "$HOME/.bashrc" ]; then
    enable_completion bash "$HOME/.bashrc" && done_any=1
  fi
  [ -n "$done_any" ] || say "Tab completion: no bash or zsh found, see \"Tab completion\" in README.md."
fi

say ""
say "Done! Open a new terminal and run:  discord-presets"
say "Your presets are stored in:         $(current_folder)"
say "  (to change it later:  discord-presets folder <path>)"
say "To update:     discord-presets update   (it tells you when there's a new version)"
say "To uninstall:  discord-presets uninstall   (asks before touching your presets)"
