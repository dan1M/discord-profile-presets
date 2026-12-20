#!/usr/bin/env python3
# /// script
# requires-python = ">=3.8"
# dependencies = []
# ///
"""
Discord Profile Presets
Save your Discord profile (display name, avatar, banner, pronouns, colors...)
as presets, and switch between them with a single command.

Works with any client (Phoenix included): the script talks directly to the
Discord API. No dependencies, Python 3.8+.

  discord-presets / python discord_presets.py    interactive menu
  python discord_presets.py save <name> [--bio]  save your current profile
  python discord_presets.py apply <name>         apply a preset
  python discord_presets.py list | show <name> | delete <name> | open
"""
import argparse
import base64
import getpass
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

__version__ = "1.0.0"

API = "https://discord.com/api/v9"
CDN = "https://cdn.discordapp.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
MIME = {"png": "image/png", "gif": "image/gif", "jpg": "image/jpeg",
        "jpeg": "image/jpeg", "webp": "image/webp"}
FORMAT_VERSION = 1



def default_presets_dir(script=None):
    """Where presets go when neither --dir nor $DISCORD_PRESETS_DIR is set.

    - run from a downloaded copy: a `presets/` folder next to the script
    - installed as a command (uv tool / pipx): ~/discord-presets, since the script
      itself then lives hidden inside Python's files
    - frozen executable (future .exe builds): next to the executable
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().with_name("presets")
    script = Path(script or __file__).resolve()
    if any(part in ("site-packages", "dist-packages") for part in script.parts):
        return Path.home() / "discord-presets"
    return script.with_name("presets")


PRESETS_DIR = default_presets_dir()
_token = None


# =============================================================== output

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")


def _color_ok():
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return False
    if os.name == "nt":
        os.system("")  # enables ANSI colors in the Windows console
    return True


COLOR = _color_ok()


def _c(code):
    return lambda t: f"\033[{code}m{t}\033[0m" if COLOR else str(t)


bold, dim, red, green, yellow, blurple = (
    _c("1"), _c("2"), _c("31"), _c("32"), _c("33"), _c("38;5;105"))


def step(msg):
    print(f"  {dim('>')} {msg}")


def ok(msg):
    print(f"  {green('✓')} {msg}")


def warn(msg):
    print(f"  {yellow('!')} {msg}")


def err(msg):
    print(f"  {red('✗')} {msg}")


def header():
    print()
    print(f"  {blurple(bold('Discord Profile Presets'))} {dim('v' + __version__)}")
    print(f"  {dim('Folder: ' + str(PRESETS_DIR))}")
    print()


# =============================================================== errors

class ApiError(Exception):
    pass


class Cancel(Exception):
    """The user cancelled (empty input, 'no'...)."""


def _first_error(errors):
    if isinstance(errors, dict):
        if errors.get("_errors"):
            return errors["_errors"][0].get("message")
        for v in errors.values():
            m = _first_error(v)
            if m:
                return m
    return None


# =============================================================== HTTP

def request(method, url, token=None, body=None, raw=False):
    headers = {"User-Agent": UA}
    if token:
        headers["Authorization"] = token
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"

    for _ in range(4):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                content = r.read()
                if raw:
                    return content
                return json.loads(content) if content else {}
        except urllib.error.HTTPError as e:
            txt = e.read().decode(errors="replace")
            try:
                payload = json.loads(txt)
            except ValueError:
                payload = {}
            if e.code == 429:
                wait = float(payload.get("retry_after", 5))
                step(f"Rate limited by Discord, waiting {wait:.0f}s...")
                time.sleep(wait + 0.5)
                continue
            if e.code == 401:
                global _token
                _token = None
                raise ApiError("Invalid or expired token.")
            if "captcha_key" in payload or "captcha" in txt:
                raise ApiError("Discord wants a captcha for this change. Make a change "
                               "by hand in the app, then try again later.")
            detail = _first_error(payload.get("errors")) or payload.get("message") or txt[:200]
            raise ApiError(f"Discord refused ({e.code}): {detail}")
        except urllib.error.URLError as e:
            if "CERTIFICATE_VERIFY_FAILED" in str(e.reason):
                fix = ("run \"Install Certificates.command\" from your Python folder in "
                       "Applications" if sys.platform == "darwin"
                       else "update your system's CA certificates")
                raise ApiError(f"SSL certificate check failed. Your Python can't verify "
                               f"HTTPS certificates: {fix}, or use uv instead.")
            raise ApiError(f"Network error: {e.reason}")
    raise ApiError("Rate limited too many times in a row, try again in a few minutes.")


def get_token():
    """Asks for the token once per session. Never written to disk."""
    global _token
    if _token:
        return _token
    tok = os.environ.get("DISCORD_TOKEN", "").strip()
    if not tok:
        print(dim("  Your token is used to read and edit your profile. It is never saved."))
        print(dim("  How to find it: see the \"Token\" section of README.md."))
        tok = getpass.getpass("  Token (hidden while you paste): ").strip()
    tok = tok.strip('"').strip()
    if not tok:
        raise Cancel()
    _token = tok
    return tok


# =============================================================== presets

def cdn_url(kind, user_id, h):
    ext = "gif" if h.startswith("a_") else "png"
    return f"{CDN}/{kind}/{user_id}/{h}.{ext}?size=4096", ext


def to_data_uri(content, ext):
    return f"data:{MIME[ext]};base64," + base64.b64encode(content).decode()


def clean_name(name):
    return "".join(ch for ch in name if ch.isalnum() or ch in " _-").strip()


def preset_file(name):
    safe = clean_name(name)
    if not safe:
        raise ApiError("Invalid name: letters, digits, spaces, _ or - only.")
    return PRESETS_DIR / f"{safe}.json"


def all_presets():
    if not PRESETS_DIR.exists():
        return []
    return sorted(PRESETS_DIR.glob("*.json"), key=lambda f: f.stem.lower())


def load_preset(name):
    f = preset_file(name)
    if not f.exists():
        raise ApiError(f"No preset named \"{name}\". Run `list` to see your presets.")
    try:
        return f, json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        raise ApiError(f"{f.name} can't be read (broken JSON?).")


def image_info(uri):
    if not uri:
        return dim("none")
    kind = uri[5:uri.index(";")].split("/")[1].upper()
    size = len(uri.split(",", 1)[1]) * 3 / 4
    label = "animated GIF" if kind == "GIF" else kind
    return f"{label} · {size / 1024 / 1024:.1f} MB" if size > 1024 * 1024 \
        else f"{label} · {size / 1024:.0f} KB"


def hex_color(v):
    return f"#{v:06X}" if isinstance(v, int) else dim("none")


def fmt_date(s):
    try:
        return datetime.fromisoformat(s).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return s or "?"


# =============================================================== actions

def ask_yes(question, default=False):
    hint = "Y/n" if default else "y/N"
    ans = input(f"  {question} [{hint}] ").strip().lower()
    return default if not ans else ans in ("y", "yes")


def cmd_save(name, with_bio=False, assume_yes=False):
    f = preset_file(name)
    if f.exists() and not assume_yes and sys.stdin.isatty():
        if not ask_yes(f"Preset \"{f.stem}\" already exists. Overwrite it?"):
            raise Cancel()

    token = get_token()
    step("Reading your profile...")
    me = request("GET", f"{API}/users/@me", token)
    prof = request("GET", f"{API}/users/{me['id']}/profile", token)
    up = prof.get("user_profile") or {}

    preset = {
        "format": FORMAT_VERSION,
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "username": me.get("username"),
        "global_name": me.get("global_name"),
        "pronouns": up.get("pronouns") or "",
        "accent_color": up.get("accent_color", me.get("accent_color")),
        "theme_colors": up.get("theme_colors"),
        "avatar_decoration": me.get("avatar_decoration_data") or None,
        "profile_effect_id": (up.get("profile_effect") or {}).get("id"),
        "avatar": None,
        "banner": None,
    }
    if with_bio:  # not saved by default
        preset["bio"] = up.get("bio", me.get("bio")) or ""

    if me.get("avatar"):
        step("Downloading avatar...")
        url, ext = cdn_url("avatars", me["id"], me["avatar"])
        preset["avatar"] = to_data_uri(request("GET", url, raw=True), ext)

    banner = up.get("banner") or me.get("banner")
    if banner:
        step("Downloading banner...")
        url, ext = cdn_url("banners", me["id"], banner)
        preset["banner"] = to_data_uri(request("GET", url, raw=True), ext)

    PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")  # atomic write
    tmp.write_text(json.dumps(preset, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)

    print()
    ok(f"Preset {bold(f.stem)} saved.")
    show_details(f.stem, preset)


def cmd_apply(name, no_avatar=False, no_banner=False):
    f, p = load_preset(name)
    token = get_token()
    print()

    # 1) account: display name + avatar
    user_patch = {"global_name": p.get("global_name")}
    if not no_avatar:
        user_patch["avatar"] = p.get("avatar")
    step("Display name" + ("" if no_avatar else " and avatar") + "...")
    request("PATCH", f"{API}/users/@me", token, user_patch)

    # 2) profile: pronouns, colors, banner, bio (if saved)
    prof_patch = {"pronouns": p.get("pronouns") or "", "accent_color": p.get("accent_color")}
    has_bio = "bio" in p
    if has_bio:
        prof_patch["bio"] = p["bio"] or ""
    if p.get("theme_colors"):
        prof_patch["theme_colors"] = p["theme_colors"]
    if not no_banner:
        prof_patch["banner"] = p.get("banner")
    parts = (["bio"] if has_bio else []) + ["pronouns", "colors"] + ([] if no_banner else ["banner"])
    step(", ".join(parts).capitalize() + "...")
    request("PATCH", f"{API}/users/@me/profile", token, prof_patch)

    # 3) shop / Nitro extras: best effort, never blocks the rest
    deco = p.get("avatar_decoration")
    try:
        request("PATCH", f"{API}/users/@me", token, {
            "avatar_decoration_id": deco.get("sku_id") if deco else None,
            "avatar_decoration_sku_id": deco.get("sku_id") if deco else None,
        })
    except ApiError as e:
        warn(f"Avatar decoration not applied ({e})")
    try:
        request("PATCH", f"{API}/users/@me/profile", token,
                {"profile_effect_id": p.get("profile_effect_id")})
    except ApiError as e:
        warn(f"Profile effect not applied ({e})")

    print()
    ok(f"Preset {bold(f.stem)} applied. Reload Discord (Ctrl+R) if it doesn't show up.")


def show_details(name, p):
    bio = p.get("bio")
    if bio is None:
        bio_txt = dim("not saved")
    else:
        first = bio.splitlines()[0] if bio else ""
        bio_txt = (first[:40] + "…") if len(first) > 40 or "\n" in bio else (first or dim("empty"))
    theme = p.get("theme_colors")
    rows = [
        ("Name", p.get("global_name") or dim("none")),
        ("Pronouns", p.get("pronouns") or dim("none")),
        ("Bio", bio_txt),
        ("Avatar", image_info(p.get("avatar"))),
        ("Banner", image_info(p.get("banner"))),
        ("Accent", hex_color(p.get("accent_color"))),
        ("Theme", " → ".join(hex_color(x) for x in theme) if theme else dim("none")),
        ("Deco", "yes" if p.get("avatar_decoration") else dim("no")),
        ("Effect", "yes" if p.get("profile_effect_id") else dim("no")),
    ]
    print(f"  {dim('saved ' + fmt_date(p.get('saved_at')))}")
    for label, value in rows:
        print(f"    {dim(label.ljust(9))} {value}")


def cmd_show(name):
    f, p = load_preset(name)
    print(f"\n  {bold(f.stem)}")
    show_details(f.stem, p)


def cmd_list(numbered=False):
    files = all_presets()
    if not files:
        print(f"  {dim('No presets yet.')}")
        return []
    names = []
    for i, f in enumerate(files, 1):
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
            info = f"{(p.get('global_name') or '')[:18]:18} {dim(fmt_date(p.get('saved_at')))}"
        except ValueError:
            info = red("unreadable file")
        prefix = f"{blurple(str(i).rjust(2))}. " if numbered else "  • "
        print(f"  {prefix}{bold(f.stem.ljust(18))} {info}")
        names.append(f.stem)
    return names


def cmd_delete(name, assume_yes=False):
    f = preset_file(name)
    if not f.exists():
        raise ApiError(f"No preset named \"{name}\".")
    if not assume_yes and sys.stdin.isatty():
        if not ask_yes(f"Delete \"{f.stem}\" for good?"):
            raise Cancel()
    f.unlink()
    ok(f"Preset {bold(f.stem)} deleted.")


def cmd_open():
    PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        if os.name == "nt":
            os.startfile(PRESETS_DIR)  # noqa
        elif sys.platform == "darwin":
            subprocess.run(["open", str(PRESETS_DIR)], check=True)
        else:
            subprocess.run(["xdg-open", str(PRESETS_DIR)], check=True)
        ok("Folder opened.")
    except Exception:
        warn(f"Couldn't open it automatically: {PRESETS_DIR}")


# =============================================================== menu

def pick_preset(question):
    names = cmd_list(numbered=True)
    if not names:
        raise Cancel()
    ans = input(f"\n  {question} (number or name, Enter to cancel) ").strip()
    if not ans:
        raise Cancel()
    if ans.isdigit() and 1 <= int(ans) <= len(names):
        return names[int(ans) - 1]
    return ans


def ask_name():
    while True:
        name = input("  Preset name (Enter to cancel): ").strip()
        if not name:
            raise Cancel()
        if clean_name(name):
            return clean_name(name)
        err("Letters, digits, spaces, _ or - only.")


def interactive():
    header()
    menu = [
        ("1", "Save my current profile"),
        ("2", "Apply a preset"),
        ("3", "View a preset"),
        ("4", "Delete a preset"),
        ("5", "Open the presets folder"),
        ("0", "Quit"),
    ]
    while True:
        for key, label in menu:
            print(f"  {blurple(key)}  {label}")
        choice = input(f"\n  {blurple('›')} ").strip().lower()
        print()
        try:
            if choice == "1":
                name = ask_name()
                with_bio = ask_yes("Save your bio too?")
                cmd_save(name, with_bio)
            elif choice == "2":
                name = pick_preset("Which one?")
                cmd_show(name)
                print()
                change_avatar = ask_yes("Change avatar?", True)
                change_banner = ask_yes("Change banner?", True)
                if not ask_yes("Apply it?", True):
                    raise Cancel()
                cmd_apply(name, not change_avatar, not change_banner)
            elif choice == "3":
                cmd_show(pick_preset("Which one?"))
            elif choice == "4":
                cmd_delete(pick_preset("Which one?"))
            elif choice == "5":
                cmd_open()
            elif choice in ("0", "q", "quit", "exit"):
                print(dim("  Bye!\n"))
                return
            else:
                warn("Unknown choice.")
        except Cancel:
            print(dim("  Cancelled."))
        except ApiError as e:
            err(str(e))
        print()


# =============================================================== main

def main():
    global PRESETS_DIR
    ap = argparse.ArgumentParser(
        prog="discord-presets",
        description="Save and apply Discord profile presets. "
                    "No command: interactive menu.")
    ap.add_argument("--dir", metavar="FOLDER",
                    help="presets folder (default: $DISCORD_PRESETS_DIR, else see README)")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = ap.add_subparsers(dest="cmd")

    s = sub.add_parser("save", help="save your current profile")
    s.add_argument("name")
    s.add_argument("--bio", action="store_true", help="also save your bio (off by default)")
    s.add_argument("-y", "--yes", action="store_true", help="overwrite without asking")

    a = sub.add_parser("apply", help="apply a preset")
    a.add_argument("name")
    a.add_argument("--no-avatar", action="store_true", help="leave your avatar as is")
    a.add_argument("--no-banner", action="store_true", help="leave your banner as is")

    sub.add_parser("list", help="list presets")
    sh = sub.add_parser("show", help="show a preset's details")
    sh.add_argument("name")
    d = sub.add_parser("delete", help="delete a preset")
    d.add_argument("name")
    d.add_argument("-y", "--yes", action="store_true", help="delete without asking")
    sub.add_parser("open", help="open the presets folder")

    args = ap.parse_args()
    chosen = args.dir or os.environ.get("DISCORD_PRESETS_DIR")
    if chosen:
        PRESETS_DIR = Path(chosen).expanduser().resolve()

    try:
        if args.cmd is None:
            if not sys.stdin.isatty():
                ap.print_help()
                return
            interactive()
        elif args.cmd == "save":
            cmd_save(args.name, args.bio, args.yes)
        elif args.cmd == "apply":
            cmd_apply(args.name, args.no_avatar, args.no_banner)
        elif args.cmd == "list":
            cmd_list()
        elif args.cmd == "show":
            cmd_show(args.name)
        elif args.cmd == "delete":
            cmd_delete(args.name, args.yes)
        elif args.cmd == "open":
            cmd_open()
    except Cancel:
        print(dim("  Cancelled."))
    except ApiError as e:
        err(str(e))
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        print(dim("\n  Bye!"))


if __name__ == "__main__":
    main()
