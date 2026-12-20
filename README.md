# Discord Profile Presets

Save your Discord profile (display name, avatar, banner, pronouns, colors…) as **presets**, and switch between them with a single command.

The script talks directly to the Discord API, so it works **with any client**, including the new Rust-based Phoenix client, where client mods such as Vencord or BetterDiscord can't run.

> [!WARNING]
> **This script drives your account through the API, which goes against Discord's Terms of Service.** Your account could be limited or suspended, although this is unlikely with occasional use. It also relies on undocumented endpoints that may change without notice. Read the [Disclaimer](#disclaimer) before using it.

- A single Python file, **no dependencies** (Python 3.8+)
- An interactive menu, plus commands for scripts and shortcuts
- **One `.json` file per preset**, images included: easy to copy, rename or back up
- Your token is **never saved** to disk

```
  Discord Profile Presets v1.0.0
  Folder: C:\Users\you\discord-profile-presets\presets

  1  Save my current profile
  2  Apply a preset
  3  View a preset
  4  Delete a preset
  5  Open the presets folder
  0  Quit
```

## Installation

1. Install [Python 3.8+](https://www.python.org/downloads/). On Windows, tick "Add Python to PATH".
2. Download `discord_presets.py` (**Code → Download ZIP**, or `git clone`).
3. Run it:

```
python discord_presets.py
```

### Alternative: with uv (no Python install needed)

[uv](https://docs.astral.sh/uv/) downloads a suitable Python by itself if you don't have one:

```
uv run discord_presets.py
```

Every command works the same way, e.g. `uv run discord_presets.py apply gaming`.

## Usage

### Interactive menu

Run the script with no arguments and follow the prompts. You'll be asked for your token once per session.

### Commands

```
python discord_presets.py save gaming            # save your current profile
python discord_presets.py save gaming --bio      # ... including your bio
python discord_presets.py apply gaming           # apply the preset
python discord_presets.py apply gaming --no-avatar --no-banner
python discord_presets.py list                   # list presets
python discord_presets.py show gaming            # show a preset's details
python discord_presets.py delete gaming
python discord_presets.py open                   # open the presets folder
```

| Option | Effect |
|---|---|
| `save --bio` | Also saves your bio. It's off by default, and `apply` then leaves your current bio untouched. |
| `save -y` / `delete -y` | Skip the confirmation |
| `apply --no-avatar` | Keeps your current avatar (handy, since Discord limits how often you can change it) |
| `apply --no-banner` | Keeps your current banner |
| `--dir FOLDER` | Uses another presets folder (put it before the command) |

## What gets saved

| Item | Saved | Notes |
|---|---|---|
| Display name | ✅ | |
| Avatar | ✅ | PNG, or GIF if animated |
| Banner | ✅ | PNG or GIF |
| Pronouns | ✅ | |
| Accent color, theme colors | ✅ | Theme colors require Nitro |
| Bio | ⚙️ | Only with `--bio` |
| Avatar decoration, profile effect | ⚠️ | Best effort: only if you still own them |
| Server profiles | ❌ | Not yet |

## Token

The script needs your token to read and edit your profile. It asks for it each session (input is hidden) and never writes it anywhere.

To find it:

1. Open [discord.com/app](https://discord.com/app) in your browser and log in.
2. Press **F12** and go to the **Network** tab.
3. Filter on `api`, click any request, and copy the value of the **`Authorization`** request header.

> [!CAUTION]
> **Your token gives full access to your account.** Never share it, never put it in a file inside this repo, and never give it to anyone who asks for it "to help you". If you think it leaked, change your password: that revokes it.

To avoid pasting it every time, you can set it in the `DISCORD_TOKEN` environment variable for your session.

## Where are presets stored?

By default, in a `presets/` folder next to the script, wherever you run it from. To use another folder:

- for one command: `python discord_presets.py --dir "D:\Discord\presets" list`;
- permanently: with the `DISCORD_PRESETS_DIR` environment variable.

Windows: `setx DISCORD_PRESETS_DIR "D:\Discord\presets"`
macOS/Linux: `export DISCORD_PRESETS_DIR=~/Discord/presets` in your `.bashrc` or `.zshrc`

Tip: a folder inside OneDrive, Google Drive or Dropbox gives you your presets on all your computers.

### Preset format

```json
{
  "format": 1,
  "saved_at": "2026-12-20T19:40:00",
  "global_name": "YourName",
  "pronouns": "he/him",
  "accent_color": 16711680,
  "theme_colors": [1234567, 7654321],
  "avatar": "data:image/gif;base64,R0lGODlh...",
  "banner": "data:image/png;base64,iVBORw0..."
}
```

- Colors are RGB integers, as in the Discord API (`16711680` = `#FF0000`).
- Images are stored as base64 inside the file.
- `null` means "nothing": applying a preset with `"banner": null` removes your banner.
- The `bio` key only appears if the preset was saved with `--bio`.

## Troubleshooting

- **"Invalid or expired token"**: get a new token. It changes when you change your password or log out of all devices.
- **"Discord wants a captcha"**: Discord wants a verification for this change. Make a change by hand in the app, then try again later.
- **The script is waiting on its own**: that's Discord's rate limit. It waits, then carries on.
- **The profile doesn't update on screen**: reload Discord (Ctrl+R), or wait a few seconds.

## Disclaimer

This project is **not affiliated with, endorsed by or supported by Discord Inc.** "Discord" is a trademark of Discord Inc., mentioned here only to describe what the tool does.

- **Terms of Service.** Using a user account through the API, outside the official client, is forbidden by [Discord's Terms of Service](https://discord.com/terms) (this is known as "self-botting"). Discord may limit, lock or **permanently suspend** accounts that do it. If your account matters a lot to you, don't take the risk.
- **Unofficial API.** The profile endpoints used here are not publicly documented by Discord. They can change or disappear at any time, and the script will then stop working, partly or entirely. Before relying on it, `save` a preset and `apply` it straight back to check that your profile comes back identical.
- **Reasonable use.** The script does nothing more than what you'd do by hand in your settings, but Discord watches for repeated changes (rate limits, captchas). Switch presets now and then, never in a loop, and don't run it on several accounts.
- **No warranty.** The software is provided "as is", without warranty of any kind (see the [MIT license](LICENSE)). You use it entirely at your own risk. The author is not responsible for anything that may happen to your account or your data.

## License

[MIT](LICENSE)
