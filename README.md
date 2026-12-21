# Discord Profile Presets

Save your Discord profile (display name, avatar, banner, pronouns, colors…) as **presets**, and switch between them with a single command.

The script talks directly to the Discord API, so it works **with any client**, including the new Rust-based Phoenix client, where client mods such as Vencord or BetterDiscord can't run.

> [!WARNING]
> **This script drives your account through the API, which goes against Discord's Terms of Service.** Your account could be limited or suspended, although this is unlikely with occasional use. It also relies on undocumented endpoints that may change without notice. Read the [Disclaimer](#disclaimer) before using it.

- A single Python file, **no dependencies** (Python 3.8+, or just [uv](https://docs.astral.sh/uv/))
- An interactive menu, plus commands for scripts and shortcuts
- **One folder per preset**, with your avatar and banner as real image files: easy to copy, back up, or upload by hand
- Your token is **never saved** to disk

```
  Discord Profile Presets v1.0.0
  Folder: C:\Users\you\discord-profile-presets\presets

  1  Save my current profile
  2  Apply a preset
  3  View a preset
  4  Delete a preset
  5  Open the presets folder
  6  Change the presets folder
  0  Quit
```

## Installation

### Quick install (recommended)

One command, nothing else to install first: it sets up [uv](https://docs.astral.sh/uv/) and Python if needed, then adds a `discord-presets` command.

**macOS / Linux**
```
curl -LsSf https://raw.githubusercontent.com/dan1M/discord-profile-presets/main/install.sh | sh
```

**Windows** (PowerShell)
```
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/dan1M/discord-profile-presets/main/install.ps1 | iex"
```

Then open a new terminal and run:
```
discord-presets
```

Your presets are stored in a `discord-presets` folder in your home folder (`~/discord-presets`, or `C:\Users\you\discord-presets`). The installer installs the latest release, and asks where to keep your presets: press Enter for the default, or type a folder (a OneDrive/Dropbox folder works well). To answer in advance, set `DPP_PRESETS_DIR` before running it. To update: `discord-presets update` (see [Updates](#updates)). To uninstall: `discord-presets uninstall` (see [Uninstall](#uninstall)).

> Prefer to read before you run? The installers are short: [`install.sh`](install.sh), [`install.ps1`](install.ps1).

If you already use uv or pipx, you can also install directly:
```
uv tool install git+https://github.com/dan1M/discord-profile-presets
pipx install git+https://github.com/dan1M/discord-profile-presets
```

### Portable (no install)

1. Download the zip of the latest version from the [**Releases**](../../releases/latest) page and unzip it wherever you like. Your presets will be stored in a `presets/` folder next to the script.
2. Run it with **one** of these:

| You have… | Command |
|---|---|
| [uv](https://docs.astral.sh/uv/getting-started/installation/) (easiest: it fetches Python for you) | `uv run discord_presets.py` |
| [Python 3.8+](https://www.python.org/downloads/) (on Windows, tick "Add Python to PATH") | `python discord_presets.py` |

If you installed the command, replace `python discord_presets.py` with `discord-presets` in the examples below. Otherwise every command works the same way with uv or Python, e.g. `uv run discord_presets.py apply gaming`.

Works on **Windows, macOS and Linux**. Depending on your system, the Python command may have another name:

- **macOS / Linux:** use `python3` instead of `python`.
- **Windows:** if `python` isn't found, try `py`.
- **macOS with Python from python.org:** run **Install Certificates.command** once (in Applications → Python 3.x), otherwise HTTPS requests fail with a certificate error.

To update: `python discord_presets.py update` replaces the script with the latest release's (see [Updates](#updates)). Your `presets/` folder stays as is.

## Usage

### Interactive menu

Run the script with no arguments and follow the prompts. You'll be asked for your token once per session.

Menu choices and yes/no questions take a single key, no Enter needed. **Esc** goes back to the menu from any question, and quits from the menu itself.

### Commands

```
python discord_presets.py save gaming            # save your current profile
python discord_presets.py save gaming --no-bio   # ... without your bio
python discord_presets.py save gaming --no-status  # ... without your custom status
python discord_presets.py apply gaming           # apply the preset
python discord_presets.py apply gaming --no-avatar --no-banner
python discord_presets.py list                   # list presets
python discord_presets.py show gaming            # show a preset's details
python discord_presets.py delete gaming
python discord_presets.py open                   # open the presets folder
python discord_presets.py save                   # no name: asks for it (and bio / status)
python discord_presets.py apply                  # no name: pick a preset from the list
python discord_presets.py folder "D:\Discord\presets"   # use another folder from now on
python discord_presets.py update                 # update the tool to the latest release
python discord_presets.py uninstall              # remove the tool (asks about your presets)
```

| Option | Effect |
|---|---|
| `save --no-bio` | Doesn't save your bio: `apply` then leaves your current bio untouched. |
| `save --no-status` | Doesn't save your custom status: `apply` then leaves it untouched. |
| `save -y` / `delete -y` | Skip the confirmation. Without it, overwriting or deleting always asks first; in a script with no answer piped in, the answer is no |
| `apply --no-avatar` | Keeps your current avatar (handy, since Discord limits how often you can change it) |
| `apply --no-banner` | Keeps your current banner |
| `folder [PATH]` | Shows the presets folder, or changes it for every later run (`folder --reset` goes back to the default) |
| `--dir FOLDER` | Uses another presets folder for this command only (put it before the command) |

## What gets saved

| Item | Saved | Notes |
|---|---|---|
| Display name | ✅ | |
| Avatar | ✅ | PNG, or GIF if animated |
| Banner | ✅ | PNG or GIF |
| Pronouns | ✅ | |
| Accent color, theme colors | ✅ | Theme colors require Nitro |
| Bio | ✅ | Unless saved with `--no-bio` |
| Custom status (text + emoji) | ✅ | Unless saved with `--no-status`. Applied without an expiry date; a server emoji needs Nitro |
| Avatar decoration, profile effect, profile frame, nameplate | ⚠️ | Best effort: only if you still own them |
| Display name style, server tag, typing indicator, badges | 📦 | Kept in the preset as a record, not applied |
| Server profiles | ❌ | Not yet |

### Tab completion

With the quick install, Tab completes commands, options and your preset names (`discord-presets apply b` + Tab → `backup`): the installer turns it on in your PowerShell profile, or in `~/.bashrc` / `~/.zshrc`, and says where. Open a new terminal for it to work. To install without it, set `DPP_NO_COMPLETION=1` first; `discord-presets uninstall` removes it, or delete the 2 `discord-presets` lines yourself.

To turn it on by hand (or if the installer couldn't), add one line to your shell's startup file:

| Shell | File | Line |
|---|---|---|
| PowerShell | `$PROFILE` (`notepad $PROFILE`) | `discord-presets completion powershell \| Out-String \| Invoke-Expression` |
| bash | `~/.bashrc` | `eval "$(discord-presets completion bash)"` |
| zsh | `~/.zshrc` | `eval "$(discord-presets completion zsh)"` |

On Windows, if PowerShell says running scripts is disabled, your profile can't run at all: that's the execution policy, `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` allows it for your account (your call). Completion only exists for the installed `discord-presets` command, not `python discord_presets.py`.

## Updates

Once a day, in the background, the tool asks GitHub for the latest release. When there's a newer one, a line at the end tells you so:

```
  Update available: 1.0.0 → 1.1.0. Run discord-presets update
```

Up to date: it shows nothing, and it never slows a command down. `update` then does it:

- installed with the installer: it installs the new release with uv. On Windows that happens in a new window, once the tool has closed (Windows can't replace a program while it runs);
- portable copy: it downloads the release's `discord_presets.py`, checks it, and replaces the script;
- git checkout: it tells you to `git pull`.

The check only contacts `github.com` (a plain request for the latest release page: nothing about you or your presets) and only runs in a terminal. To turn it off, set `DISCORD_PRESETS_NO_UPDATE_CHECK=1`.

## Uninstall

```
discord-presets uninstall
```

It removes the command, the Tab-completion lines the installer added to your shell profile (nothing else in that file changes), and its settings folder. It then asks whether to delete your presets too: the answer is **no** unless you say yes, and files you added to a preset folder yourself always stay. `uninstall -y` asks nothing and keeps your presets. On Windows the command itself is removed in a new window, once the tool has closed.

Portable copy: `python discord_presets.py uninstall` does the same cleanup, then you delete the script.

By hand: `uv tool uninstall discord-profile-presets`, then remove the 2 `discord-presets` lines from your PowerShell profile or `~/.bashrc` / `~/.zshrc`, and the `discord-presets` settings folder (`%APPDATA%\discord-presets`, `~/Library/Application Support/discord-presets` or `~/.config/discord-presets`).

## Token

The script needs your token to read and edit your profile. It asks for it each session (input is hidden) and never writes it anywhere.

To find it:

1. Open [discord.com/app](https://discord.com/app) in your browser and log in.
2. Press **F12** and go to the **Network** tab.
3. Filter on `api`, click any request, and copy the value of the **`Authorization`** request header.

> [!CAUTION]
> **Your token gives full access to your account.** Never share it, never put it in a file inside this repo, and never give it to anyone who asks for it "to help you". If you think it leaked, change your password: that revokes it.

To avoid pasting it every time, you can set it in the `DISCORD_TOKEN` environment variable for your session.

Where it goes: the tool only ever contacts `discord.com` and `cdn.discordapp.com`, at addresses written in the code (never one read from a preset or a file), and the token is only sent to the Discord API, never to the image server, never across a redirect.

**Presets from someone else** are safe to look at and apply: the tool reads only the files of the preset folder (a picture name like `../something` or a link to another place is refused), and text that would mess with your terminal is filtered out. Applying one still changes your profile to theirs, of course.

## Where are presets stored?

By default:

- installed as a command: in `~/discord-presets` (your home folder);
- portable copy: in a `presets/` folder next to the script, wherever you run it from.

To use another folder:

- from now on: `python discord_presets.py folder "D:\Discord\presets"` (or option 6 in the menu). It's remembered for every later run; `folder` alone shows the current one, `folder --reset` goes back to the default. Existing presets aren't moved: copy them over yourself.
- for one command: `python discord_presets.py --dir "D:\Discord\presets" list`;
- or with the `DISCORD_PRESETS_DIR` environment variable, e.g. `setx DISCORD_PRESETS_DIR "D:\Discord\presets"` on Windows, `export DISCORD_PRESETS_DIR=~/Discord/presets` in your `.bashrc` or `.zshrc` on macOS/Linux.

If several are set, `--dir` wins, then `DISCORD_PRESETS_DIR`, then the saved folder. The saved folder lives in a small settings file (`%APPDATA%\discord-presets\config.json` on Windows, `~/Library/Application Support/discord-presets/config.json` on macOS, `~/.config/discord-presets/config.json` on Linux) that holds nothing else: never your token.

Tip: a folder inside OneDrive, Google Drive or Dropbox gives you your presets on all your computers.

### Preset format

Each preset is a folder:

```
gaming/
  preset.json   your profile
  raw.json      everything else Discord returned about your profile's look
  avatar.gif    your avatar, as saved
  banner.png    your banner, as saved
```

```json
{
  "format": 2,
  "saved_at": "2026-12-20T19:40:00",
  "global_name": "YourName",
  "pronouns": "he/him",
  "accent_color": 16711680,
  "theme_colors": [1234567, 7654321],
  "avatar": "avatar.gif",
  "banner": "banner.png"
}
```

- Colors are RGB integers, as in the Discord API (`16711680` = `#FF0000`).
- `avatar` / `banner` name an image file in the folder. To use another picture, drop it in the folder and change the name (PNG, GIF, JPG or WEBP). If a named file is missing, `apply` stops instead of removing your picture.
- Presets from older versions (a single `<name>.json` with the images inside) are moved to a folder automatically the first time the tool sees them; the old file is only removed once the folder reads back the same.
- `null` means "nothing": applying a preset with `"banner": null` removes your banner.
- The `bio` key is missing if the preset was saved with `--no-bio`, and `custom_status` if saved with `--no-status`.
- `raw.json` keeps the customization fields exactly as Discord returned them (nameplate, display name style, server tag, badges...), so nothing about the look of your profile is lost even when the tool can't apply it yet. The nameplate, profile effect and frame are applied from it, and it's how `apply` sees that your avatar and banner are already the right ones. It never contains your token, e-mail, phone or other account details, and no bio when saved with `--no-bio`.

## Troubleshooting

- **"SSL certificate check failed"**: your Python can't verify HTTPS certificates. On macOS, run **Install Certificates.command** (Applications → Python 3.x), or use uv.
- **The token prompt shows what you type, or doesn't accept pasting** (Git Bash / mintty on Windows): use Windows Terminal, PowerShell or cmd instead, or set the `DISCORD_TOKEN` environment variable.
- **"Invalid or expired token"**: get a new token. It changes when you change your password or log out of all devices.
- **"Discord hasn't finished processing it"** (on `save`): you changed your avatar or banner a moment ago, and Discord's image server doesn't have it in full size yet. Try again in a few minutes. Images are always saved at full size.
- **"Discord wants a captcha"**: Discord wants a verification for this change, usually a new display name or avatar. `apply` still applies everything else, then shows your profile item by item (✓ changed, = already right, ✗ to change by hand, with the value to set): make that change by hand in the Discord app (the captcha shows up there), or try again later. Only what differs from your current profile is sent, so items that are already right never trigger one. Use `--no-avatar` when the avatar doesn't change.
- **The script is waiting on its own**: that's Discord's rate limit. It waits, then carries on.
- **The profile doesn't update on screen**: reload Discord (Ctrl+R), or wait a few seconds.

## Development

```
git clone https://github.com/dan1M/discord-profile-presets
cd discord-profile-presets
python -m unittest discover tests     # offline tests, the API is mocked
```

Rules of the project: everything stays in `discord_presets.py`, standard library only, English only. Run the tests after any change. The tests never touch a real account. See [`CLAUDE.md`](CLAUDE.md) for the code map and the API notes.

### Releasing

Bump `__version__` in `discord_presets.py`, commit, and push to `main` (directly or by merging a branch).

The [release workflow](.github/workflows/release.yml) sees the new version, runs the tests, creates the `vX.Y.Z` tag and publishes the release (marked Latest) with its zip. A version that is already released, or lower than the last one, publishes nothing.

## Disclaimer

This project is **not affiliated with, endorsed by or supported by Discord Inc.** "Discord" is a trademark of Discord Inc., mentioned here only to describe what the tool does.

- **Terms of Service.** Using a user account through the API, outside the official client, is forbidden by [Discord's Terms of Service](https://discord.com/terms) (this is known as "self-botting"). Discord may limit, lock or **permanently suspend** accounts that do it. If your account matters a lot to you, don't take the risk.
- **Unofficial API.** The profile endpoints used here are not publicly documented by Discord. They can change or disappear at any time, and the script will then stop working, partly or entirely. Before relying on it, `save` a preset and `apply` it straight back to check that your profile comes back identical.
- **Reasonable use.** The script does nothing more than what you'd do by hand in your settings, but Discord watches for repeated changes (rate limits, captchas). Switch presets now and then, never in a loop, and don't run it on several accounts.
- **No warranty.** The software is provided "as is", without warranty of any kind (see the [MIT license](LICENSE)). You use it entirely at your own risk. The author is not responsible for anything that may happen to your account or your data.

## License

[MIT](LICENSE)
