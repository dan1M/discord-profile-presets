# CLAUDE.md

Context for Claude Code working on this repo.

## What this is

Discord Profile Presets: a CLI that saves a Discord user's profile (display name,
avatar, banner, pronouns, colors, bio unless `--no-bio`) into preset files and re-applies
them through the Discord HTTP API with the user's own token.

It exists because Discord's new Rust/GPUI "Phoenix" client can't run JS client mods
(Vencord, BetterDiscord), so profile-preset plugins no longer work there. Talking
to the API directly works with any client.

## Hard rules

- **One file, standard library only.** Everything lives in `discord_presets.py`.
  No third-party packages (no `requests`, `rich`, `click`...). Must run on
  Python 3.8+ on Windows, macOS and Linux. Keep the PEP 723 `# /// script` header
  at the top (lets `uv run` work) with `dependencies = []`.
- **All user-facing text is in English** (CLI messages, README, comments).
- **The token only goes to the Discord API.** `request()` refuses any URL not built
  from `API` / `CDN`, refuses a token on anything but `API`, and `_SafeRedirect`
  refuses redirects off Discord hosts and drops `Authorization` on a host change.
  Never build a request URL from preset, config or response *text* (ids from
  `/users/@me` in the path are fine). Preset files are untrusted input: picture names
  go through `_image_path()` (plain file name, in the folder, image extension, no link
  out), text through `_no_controls()`; malformed files are `ApiError`s, never crashes.
- **Never write the token to disk**, never log or print it, never add a
  "remember my token" option that stores it in a file. Only the `DISCORD_TOKEN`
  env var or the hidden `getpass` prompt.
- **Never commit presets or secrets.** `presets/`, `.env`, `*.token` are gitignored;
  keep it that way. Don't put a real token in tests, examples or docs.
- **Talk to the real API only when the user asks for it.** Tests mock it. Don't run
  `save`/`apply` against a real account unless the user explicitly asks and
  provides the token themselves.
- Keep the ToS / unofficial-API disclaimer in the README (top warning + Disclaimer
  section) whenever the README is edited.

## Layout

```
discord_presets.py              the whole tool
tests/test_presets.py           offline unittest suite (mocked API)
pyproject.toml                  hatchling packaging: `discord-presets` command, version read from __version__
install.sh / install.ps1        one-line installers: install uv if missing, `uv tool install` the latest release,
                                ask for the presets folder (`folder`; Enter = keep; DPP_PRESETS_DIR answers it;
                                never asked without a terminal or with $CI), turn on completion
                                (DPP_SOURCE env var overrides the source, used by CI and for local testing)
.github/workflows/tests.yml     tests on Windows/macOS/Linux x Python 3.8 and newest (3.x) + installer runs
.github/workflows/release.yml   tag v* -> checks + GitHub release with zip
README.md, LICENSE (MIT), .gitignore
```

## Code map (discord_presets.py)

- `request()`: single HTTP helper (urllib). Handles 429 retry_after, 401 (resets
  the cached token), captcha detection, and Discord's nested error messages.
  Raises `ApiError`. Tests replace this function with a fake.
- `get_token()`: asks once per session, caches in `_token`.
- `cmd_save / cmd_apply / cmd_show / cmd_list / cmd_delete / cmd_open / cmd_folder`: one function
  per command, shared by the CLI and the interactive menu.
- `cmd_apply()` reads the current profile first, sends only what differs (images: same
  Discord hash in `raw` as now = same image, see `_same_image()`; each upload gets a new
  hash, so `_remember_new_hashes()` writes it back into the preset), and ends with
  `print_apply_summary()`: per item, changed / already right / left as is / to change by hand.
- `interactive()`: the numbered menu shown when run with no arguments. Input goes through
  `read_key()` (one key, no Enter) / `read_line()` / `ask_yes()`, built on `_getch()`
  (`msvcrt` on Windows, `termios` raw mode elsewhere); Esc raises `Cancel` (= back).
  Not a terminal (`keys_ok()` false): plain `input()` lines. `flow_save` / `flow_apply`
  are the guided versions, shared by the menu and name-less `save` / `apply`.
- Updates (npm-style): `start_update_check()` refreshes `latest_version` in the config at
  most once a day in a daemon thread (`latest_release()`: HEAD on github.com
  `/releases/latest`, version read from the redirect, no API); `print_update_notice()`
  prints one line if it's newer, nothing otherwise. Only in a terminal, never for
  `completion`, off with `DISCORD_PRESETS_NO_UPDATE_CHECK`. `cmd_update()` by
  `install_kind()`: uv → `uv tool install --force` the release tag zip (on Windows in a new
  PowerShell window that waits for this process and its launcher: a running tool can't be
  replaced, a failed attempt leaves it broken); portable → `_update_portable()` replaces the
  file with the release's `discord_presets.py` after checking it compiles and has the
  version; git → `git pull`. The installers install the latest release tag too (main if none).
- `cmd_uninstall()`: removes the completion lines from `shell_profiles()`
  (`remove_completion_lines()`: marker + loader line, or the README's manual lines;
  keeps the file's encoding, UTF-16 profiles included), the tool's own files in the
  config dir, presets only if the user says yes (`_delete_preset_files()`, own files
  only; `-y` keeps them), then `uv tool uninstall` through `_run_uv()` (shared with
  `update`: on Windows a new window that waits for this process to exit).
- Tab completion: `completion <shell>` prints a script (`COMPLETION_SCRIPTS`, PowerShell /
  bash / zsh); on Tab it calls the hidden `__complete <shell> _word...` (each word prefixed
  with `_`: Windows PowerShell 5 drops empty arguments), answered by `complete()` from the
  argparse tree (`build_parser()`) + `preset_names()` (read-only, converts nothing). Must never
  print an error. Script output is written as bytes (`\n` only: zsh rejects `\r`). The
  installers write the script to a file in the config dir and add a 2-line, marker-guarded
  loader to the shell profile (skipped with `DPP_NO_COMPLETION`, or when PowerShell's
  execution policy can't run a profile).
- `Cancel`: raised when the user backs out; caught by the menu and `main()`.
- Output helpers `step / ok / warn / err` + color lambdas; colors are off when
  `NO_COLOR` is set or stdout isn't a TTY.

## Preset format

One folder per preset, `"format": 2`: `<presets dir>/<name>/preset.json` + `raw.json`
(the `raw` block) + `avatar.<ext>` / `banner.<ext>` (`preset.json` names the file).
In memory a preset is still one dict with `raw` inside and images as data URIs
(`data:image/png|gif;base64,...`, what the API expects on PATCH): only
`read_preset()` / `write_preset()` know the layout. A named image file that's missing
is an error, never "remove it". Format 1 (a single `<name>.json`, images inside) is
converted by `_convert_legacy()` from `preset_file()` / `all_presets()`, old file
deleted only after the folder reads back identical. `delete` removes only the tool's
own files. Colors are RGB ints (API format).
`null` means "remove this item" on apply. The `bio` key is absent if saved with
`--no-bio`; if absent, apply must not touch the user's bio.
`raw` (`raw_profile()`): customization fields copied as-is, filtered by the
`RAW_USER_KEYS` allow list (never copy the whole `/users/@me` response: it holds the
e-mail, phone, and a PATCH response even holds the token). Apply only reads the
nameplate from it; presets without `raw` (older ones) leave the nameplate alone.
`custom_status`: `{text, emoji_id, emoji_name}` or `null` (no status); absent if saved
with `--no-status`, and then apply must not touch the status.

If you change the format in a way old files can't be read, bump `FORMAT_VERSION`
and keep reading the old format.

Presets dir (`resolve_presets_dir()`): `--dir` > `$DISCORD_PRESETS_DIR` > saved
setting (`folder <path>` writes `presets_dir` to `CONFIG_FILE`: `%APPDATA%`, `~/Library/Application Support`
or `$XDG_CONFIG_HOME`/`~/.config`, then `discord-presets/config.json`; never put the token there) >
`default_presets_dir()`, which gives
`presets/` next to the script for a portable copy, `~/discord-presets` when installed
(script inside site-packages), and next to the executable when frozen.

## Discord API notes (undocumented, may change)

- `GET /users/@me`, `GET /users/{id}/profile`: read.
- `PATCH /users/@me`: `global_name`, `avatar`, `avatar_decoration_id` / `_sku_id`,
  `nameplate_sku_id` (read back from `collectibles.nameplate.sku_id`).
- `PATCH /users/@me/profile`: `bio`, `pronouns`, `accent_color`, `theme_colors`,
  `banner`, and the profile effect as `collectibles_sku_ids: [sku, ...]` (the whole
  `user_profile.collectibles` list, `type` 1 = effect, other types = profile frame...:
  apply sends the list saved in `raw`, or for older presets the current list with the
  effect swapped). Frames going through this list is inferred from the UI, not verified.
  `profile_effect_id` is accepted but ignored. Read back from
  `user_profile.profile_effect.sku_id` (no `id` key); see `effect_id()` / `preset_effect()`.
  The preset still stores it as `profile_effect_id`.
- Custom status: `GET`/`PATCH /users/@me/settings-proto/1`, body `{"settings": base64 protobuf}`.
  Settings field 11 = status block; its field 2 = custom status {1 text, 2 emoji_id fixed64,
  3 emoji_name, 4 expires_at_ms, 5 created_at_ms}. Like the official client, apply sends the
  whole status block back (presence etc. kept) with only field 2 replaced. Hand-written
  protobuf codec (`pb_decode`/`pb_encode`), no dependency.
- Avatar decoration, nameplate, profile effect and custom status are best effort: failures only warn.
- Avatar and display name changes are rate limited and can trigger a captcha; never loop,
  never try to solve or bypass it. `CaptchaError` / `AuthError` subclass `ApiError`: apply
  skips a captcha'd step and goes on (then exits 1 listing what was skipped), but stops at
  once on `AuthError`. Display name, decoration and nameplate are only sent when they differ from
  `GET /users/@me` (any PATCH there can ask for a captcha, even a no-op one).
- Images: `cdn.discordapp.com/{avatars|banners}/{id}/{hash}.{png|gif}?size=4096`
  (`a_` hash prefix = animated).

## Commands

```
python discord_presets.py                 # interactive menu
uv run discord_presets.py                 # same, via uv (PEP 723 header at the top of the file)
DPP_SOURCE="$PWD" sh install.sh           # test the installer against this checkout
python -m unittest discover tests         # run tests (offline)
python -m py_compile discord_presets.py   # quick syntax check
```

Run the tests after any change to `discord_presets.py`, and add a test for new
behavior.

## Releasing

1. Bump `__version__` in `discord_presets.py` (semver: fix = patch, feature = minor,
   incompatible preset format = major) and commit.
2. Push to `main`. Nothing else: no manual tag.
3. The release workflow runs on pushes to `main` touching `discord_presets.py`: if
   `__version__` (X.Y.Z) is higher than every `v*` tag, it runs the tests, creates
   tag `vX.Y.Z` on that commit and the release (Latest) with
   `discord_presets.py`, `discord-profile-presets-vX.Y.Z.zip` (script + README + LICENSE)
   and `SHA256SUMS` (`update` downloads the `.py` for portable copies). Same or lower
   version: nothing. `workflow_dispatch` retries a failed one. The `v*` tag ruleset
   must let GitHub Actions create tags.

The repo slug `dan1M/discord-profile-presets` is hardcoded in install.sh, install.ps1,
pyproject.toml and README.md: change all of them together if the repo moves.
The installers install from the `main` branch archive (no git needed on the user's side).

Ideas parked for later: `.exe` builds with PyInstaller in GitHub Actions
(`default_presets_dir()` already handles `sys.frozen`), server profiles.
Don't document `uv run <raw GitHub URL>`: it runs from a temp cache, so presets
saved next to the script would be lost.
