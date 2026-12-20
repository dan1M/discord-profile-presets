# CLAUDE.md

Context for Claude Code working on this repo.

## What this is

Discord Profile Presets: a CLI that saves a Discord user's profile (display name,
avatar, banner, pronouns, colors, optional bio) into preset files and re-applies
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
install.sh / install.ps1        one-line installers: install uv if missing, then `uv tool install`
                                (DPP_SOURCE env var overrides the source, used by CI and for local testing)
.github/workflows/tests.yml     tests on Windows/macOS/Linux x Python 3.8/3.13 + installer runs
.github/workflows/release.yml   tag v* -> checks + GitHub release with zip
README.md, LICENSE (MIT), .gitignore
```

## Code map (discord_presets.py)

- `request()`: single HTTP helper (urllib). Handles 429 retry_after, 401 (resets
  the cached token), captcha detection, and Discord's nested error messages.
  Raises `ApiError`. Tests replace this function with a fake.
- `get_token()`: asks once per session, caches in `_token`.
- `cmd_save / cmd_apply / cmd_show / cmd_list / cmd_delete / cmd_open`: one function
  per command, shared by the CLI and the interactive menu.
- `interactive()`: the numbered menu shown when run with no arguments.
- `Cancel`: raised when the user backs out; caught by the menu and `main()`.
- Output helpers `step / ok / warn / err` + color lambdas; colors are off when
  `NO_COLOR` is set or stdout isn't a TTY.

## Preset format

One JSON file per preset: `<presets dir>/<name>.json`, `"format": 1`.
Images are embedded as data URIs (`data:image/png|gif;base64,...`), which is also
the format the API expects on PATCH. Colors are RGB ints (API format).
`null` means "remove this item" on apply. The `bio` key exists only if saved with
`--bio`; if absent, apply must not touch the user's bio.

If you change the format in a way old files can't be read, bump `FORMAT_VERSION`
and keep reading the old format.

Presets dir: `--dir` > `$DISCORD_PRESETS_DIR` > `default_presets_dir()`, which gives
`presets/` next to the script for a portable copy, `~/discord-presets` when installed
(script inside site-packages), and next to the executable when frozen.

## Discord API notes (undocumented, may change)

- `GET /users/@me`, `GET /users/{id}/profile`: read.
- `PATCH /users/@me`: `global_name`, `avatar`, `avatar_decoration_id` / `_sku_id`.
- `PATCH /users/@me/profile`: `bio`, `pronouns`, `accent_color`, `theme_colors`,
  `banner`, `profile_effect_id`.
- Avatar decoration and profile effect are best effort: failures only warn.
- Avatar changes are rate limited and can trigger a captcha; never loop.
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
2. `git tag vX.Y.Z && git push origin main --tags`
3. The workflow checks tag == `__version__`, runs the tests, and publishes the
   release with `discord-profile-presets-vX.Y.Z.zip` (script + README + LICENSE).

The repo slug `dan1M/discord-profile-presets` is hardcoded in install.sh, install.ps1,
pyproject.toml and README.md: change all of them together if the repo moves.
The installers install from the `main` branch archive (no git needed on the user's side).

Ideas parked for later: `.exe` builds with PyInstaller in GitHub Actions
(`default_presets_dir()` already handles `sys.frozen`), server profiles.
Don't document `uv run <raw GitHub URL>`: it runs from a temp cache, so presets
saved next to the script would be lost.
