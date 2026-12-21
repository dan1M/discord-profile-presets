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
  python discord_presets.py save [<name>] [--no-bio] [--no-status]  save your current profile
  (save / apply / show / delete without a name ask for what's missing)
  python discord_presets.py apply <name>         apply a preset
  python discord_presets.py list | show <name> | delete <name> | open
  python discord_presets.py folder [<path> | --reset]  show / change the presets folder
"""
import argparse
import base64
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

__version__ = "1.0.3"

API = "https://discord.com/api/v9"
CDN = "https://cdn.discordapp.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
MIME = {"png": "image/png", "gif": "image/gif", "jpg": "image/jpeg",
        "jpeg": "image/jpeg", "webp": "image/webp"}
FORMAT_VERSION = 2  # 2: one folder per preset; 1: a single .json with images inside
PRESET_JSON, RAW_JSON = "preset.json", "raw.json"
IMAGE_KEYS = ("avatar", "banner")



def default_presets_dir(script=None):
    """Where presets go when no folder is chosen (--dir, env var or saved setting).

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


def config_file():
    """Settings file (only the presets folder for now, never the token)."""
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "discord-presets" / "config.json"


CONFIG_FILE = config_file()


def load_config():
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        warn(f"Ignoring unreadable settings file: {CONFIG_FILE}")
        return {}


def save_config(data):
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CONFIG_FILE)


def resolve_presets_dir(cli_dir=None):
    """--dir > $DISCORD_PRESETS_DIR > saved folder > default. Returns (path, source)."""
    for value, source in ((cli_dir, "--dir"),
                          (os.environ.get("DISCORD_PRESETS_DIR"), "$DISCORD_PRESETS_DIR"),
                          (load_config().get("presets_dir"), "saved setting")):
        if value:
            return Path(value).expanduser().resolve(), source
    return default_presets_dir(), "default"


PRESETS_DIR = default_presets_dir()
PRESETS_SOURCE = "default"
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
    status = None  # HTTP status when Discord answered with an error


class AuthError(ApiError):
    """Bad token: nothing else can work, so apply stops at once."""


class CaptchaError(ApiError):
    """Discord wants a captcha: the tool never tries to get past it."""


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

class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only to https on a Discord host, and never carries the
    token to another host (urllib would keep the Authorization header)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = urllib.parse.urlsplit(newurl)
        if new.scheme != "https" or new.hostname not in ALLOWED_HOSTS:
            raise ApiError(f"Discord answered with a redirect to {new.hostname or '?'}: refused.")
        out = super().redirect_request(req, fp, code, msg, headers, newurl)
        if out is not None and new.hostname != urllib.parse.urlsplit(req.full_url).hostname:
            out.remove_header("Authorization")
        return out


ALLOWED_HOSTS = ("discord.com", "cdn.discordapp.com", "media.discordapp.net")
_opener = urllib.request.build_opener(_SafeRedirect)


def request(method, url, token=None, body=None, raw=False):
    # Every address is built here from the fixed API / CDN roots, never read from a
    # preset or a file; and the token only ever goes to the API.
    if not url.startswith((API + "/", CDN + "/")):
        raise ApiError(f"Refused to contact {url.split('/')[2] if '//' in url else url}.")
    if token and not url.startswith(API + "/"):
        raise ApiError("Refused to send your token outside the Discord API.")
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
            with _opener.open(req, timeout=30) as r:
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
                raise AuthError("Invalid or expired token.")
            if "captcha_key" in payload or "captcha" in txt:
                raise CaptchaError("Discord wants a captcha for this change: make it by "
                                   "hand in the Discord app, or try again later.")
            detail = _first_error(payload.get("errors")) or payload.get("message") or txt[:200]
            error = ApiError(f"Discord refused ({e.code}): {detail}")
            error.status = e.code
            raise error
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

def download_image(kind, user_id, h):
    """The image as a data URI, always at full size. A picture changed a moment ago
    can answer 404 while Discord is still processing it: say so plainly (a smaller
    size would make the preset worse at every save)."""
    url, ext = cdn_url(kind, user_id, h)
    try:
        return to_data_uri(request("GET", url, raw=True), ext)
    except ApiError as e:
        if e.status != 404:
            raise
        what = "avatar" if kind == "avatars" else "banner"
        raise ApiError(f"Your {what} was changed a moment ago and Discord hasn't finished "
                       f"processing it. Try again in a few minutes.")


def cdn_url(kind, user_id, h):
    ext = "gif" if h.startswith("a_") else "png"
    return f"{CDN}/{kind}/{user_id}/{h}.{ext}?size=4096", ext


def to_data_uri(content, ext):
    return f"data:{MIME[ext]};base64," + base64.b64encode(content).decode()


def clean_name(name):
    return "".join(ch for ch in name if ch.isalnum() or ch in " _-").strip()


# --- preset storage ----------------------------------------------------------
# One folder per preset:  <presets dir>/<name>/preset.json   the profile
#                                             raw.json       the raw block
#                                             avatar.png     images as real files,
#                                             banner.gif     ready to upload by hand
# In memory a preset stays one dict with images as data URIs (what the API takes):
# read_preset() / write_preset() do the conversion. Format 1 (a single
# <name>.json, images inside) is still read, and converted on first sight.

def preset_file(name):
    """The preset's folder (converts an old single-file preset of that name first)."""
    safe = clean_name(name)
    if not safe:
        raise ApiError("Invalid name: letters, digits, spaces, _ or - only.")
    legacy = PRESETS_DIR / f"{safe}.json"
    if legacy.is_file():
        _convert_legacy(legacy)
    return PRESETS_DIR / safe


def preset_exists(folder):
    return (folder / PRESET_JSON).is_file()


def all_presets():
    if not PRESETS_DIR.exists():
        return []
    for legacy in PRESETS_DIR.glob("*.json"):
        _convert_legacy(legacy)
    return sorted((d for d in PRESETS_DIR.iterdir() if preset_exists(d)),
                  key=lambda d: d.name.lower())


def _image_files(folder, key):
    return [f for f in folder.glob(f"{key}.*") if f.suffix.lstrip(".").lower() in MIME]


MAX_IMAGE_BYTES = 64 * 1024 * 1024  # far above anything Discord accepts


def _no_controls(value):
    """Control characters out of every text (\\n and \\t kept): a preset from someone
    else can't send escape sequences to the terminal when it's shown."""
    if isinstance(value, str):
        return "".join(c for c in value if c in "\n\t" or not (ord(c) < 32 or 127 <= ord(c) < 160))
    if isinstance(value, list):
        return [_no_controls(v) for v in value]
    if isinstance(value, dict):
        return {k: _no_controls(v) for k, v in value.items()}
    return value


def _image_path(folder, name):
    """A picture named in preset.json: a plain file name, inside the preset folder,
    with an image extension. Nothing else is ever read."""
    if (not isinstance(name, str) or not name or name != Path(name).name
            or any(c in name for c in "/\\:") or name.startswith(".")
            or Path(name).suffix.lstrip(".").lower() not in MIME):
        raise ApiError(f"{folder.name}: {name!r} isn't a picture file name "
                       f"(only a file of the preset folder: avatar.png, banner.gif...).")
    img = folder / name
    if not img.is_file():  # never treat a missing picture as "remove it"
        raise ApiError(f"{folder.name}: {name} is missing from the preset folder.")
    if img.resolve().parent != folder.resolve():  # a link to somewhere else
        raise ApiError(f"{folder.name}: {name} points outside the preset folder.")
    if img.stat().st_size > MAX_IMAGE_BYTES:
        raise ApiError(f"{folder.name}: {name} is too big to be a profile picture.")
    return img


def read_preset(folder):
    """preset.json + raw.json + image files -> one dict, images as data URIs."""
    try:
        p = json.loads((folder / PRESET_JSON).read_text(encoding="utf-8"))
        raw_f = folder / RAW_JSON
        if raw_f.is_file() and isinstance(p, dict):
            p["raw"] = json.loads(raw_f.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ApiError(f"{folder.name}: {PRESET_JSON} or {RAW_JSON} can't be read (broken JSON?).")
    if not isinstance(p, dict) or not isinstance(p.get("raw", {}), dict):
        raise ApiError(f"{folder.name}: {PRESET_JSON} or {RAW_JSON} isn't a preset.")
    p = _no_controls(p)
    for key in IMAGE_KEYS:
        v = p.get(key)
        if v is None:
            continue
        if isinstance(v, str) and v.startswith("data:image/") and ";base64," in v:
            continue
        img = _image_path(folder, v)
        ext = img.suffix.lstrip(".").lower()
        p[key] = to_data_uri(img.read_bytes(), "jpeg" if ext == "jpg" else ext)
    return p


def write_preset(folder, preset):
    """One dict -> preset.json, raw.json and image files (unchanged images aren't rewritten)."""
    folder.mkdir(parents=True, exist_ok=True)
    out = {k: v for k, v in preset.items() if k != "raw"}
    out["format"] = FORMAT_VERSION
    for key in IMAGE_KEYS:
        v = preset.get(key)
        keep = None
        if v and v.startswith("data:"):
            ext = {m: e for e, m in MIME.items() if e != "jpeg"}.get(v[5:v.index(";")], "png")
            keep = folder / f"{key}.{ext}"
            data = base64.b64decode(v.split(",", 1)[1])
            if not keep.is_file() or keep.read_bytes() != data:
                keep.write_bytes(data)
            out[key] = keep.name
        for old in _image_files(folder, key):
            if old != keep:
                old.unlink()
    for name, data in ((RAW_JSON, preset.get("raw")), (PRESET_JSON, out)):
        target = folder / name
        if data is None:
            if target.is_file():
                target.unlink()
            continue
        tmp = target.with_suffix(".tmp")  # atomic write
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(target)


def _convert_legacy(path):
    """Format 1 (<name>.json, images inside) -> a folder. The old file is only
    removed once the folder reads back the same."""
    folder = path.with_suffix("")
    if preset_exists(folder):
        return  # a folder of that name already exists: leave both alone
    try:
        p = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return  # not a preset we can read: don't touch it
    if not isinstance(p, dict) or "format" not in p or not isinstance(p.get("raw", {}), dict):
        return
    if any(p.get(k) is not None and not (isinstance(p[k], str) and p[k].startswith("data:image/")
                                         and ";base64," in p[k]) for k in IMAGE_KEYS):
        return  # format 1 only ever held pictures inline: not one of ours, don't touch it
    write_preset(folder, p)
    try:
        back = read_preset(folder)
    except ApiError:
        return
    if all(back.get(k) == p.get(k) for k in IMAGE_KEYS) and back.get("raw") == p.get("raw"):
        path.unlink()
        print(dim(f"  Preset \"{folder.name}\" moved to its own folder: {folder}"))


def load_preset(name):
    f = preset_file(name)
    if not preset_exists(f):
        raise ApiError(f"No preset named \"{name}\". Run `list` to see your presets.")
    return f, read_preset(f)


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

# --- keyboard: single keypresses in a terminal, Esc = back ---------------------

ENTER, ESC, BACKSPACE = "\n", "\x1b", "\b"


def keys_ok():
    """Single-key input only in a real terminal; piped input uses plain lines."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def _getch():
    """One raw keypress: ENTER, ESC, BACKSPACE, a character, or "" (arrows... ignored)."""
    if os.name == "nt":
        import msvcrt
        c = msvcrt.getwch()
        if c in ("\x00", "\xe0"):  # arrow / function key: second code follows
            msvcrt.getwch()
            return ""
    else:
        import select
        import termios
        import tty
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            b = os.read(fd, 1)
            if b == b"\x1b" and select.select([fd], [], [], 0.05)[0]:
                while select.select([fd], [], [], 0.01)[0]:  # arrow key: swallow it
                    os.read(fd, 1)
                return ""
            n = 4 if b >= b"\xf0" else 3 if b >= b"\xe0" else 2 if b >= b"\xc0" else 1
            for _ in range(n - 1):  # rest of a UTF-8 character
                b += os.read(fd, 1)
            c = b.decode("utf-8", errors="replace")
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
    if c == "\x03":
        raise KeyboardInterrupt
    if c in ("\x04", "\x1a"):
        raise EOFError
    if c in ("\r", "\n"):
        return ENTER
    if c in ("\x08", "\x7f"):
        return BACKSPACE
    return c if (c == ESC or c >= " ") else ""


def read_key(prompt):
    """Wait for one key (no Enter needed) and echo it."""
    if not keys_ok():
        try:
            ans = input(prompt).strip()
        except EOFError:  # nobody to answer (script, pipe): treat as Esc = no
            print()
            return ESC
        return ans[:1].lower() if ans else ENTER
    sys.stdout.write(prompt)
    sys.stdout.flush()
    while True:
        c = _getch()
        if c and c != BACKSPACE:
            break
    print(c if c not in (ENTER, ESC) else "")
    return c.lower() if c not in (ENTER, ESC) else c


def read_line(prompt):
    """Like input(), but Esc cancels (raises Cancel)."""
    if not keys_ok():
        return input(prompt).strip()
    sys.stdout.write(prompt)
    sys.stdout.flush()
    buf = []
    while True:
        c = _getch()
        if c == ENTER:
            print()
            return "".join(buf).strip()
        if c == ESC:
            print()
            raise Cancel()
        if c == BACKSPACE:
            if buf:
                buf.pop()
                sys.stdout.write("\b \b")
        elif c:
            buf.append(c)
            sys.stdout.write(c)
        sys.stdout.flush()


def ask_yes(question, default=False):
    hint = "Y/n" if default else "y/N"
    while True:
        k = read_key(f"  {question} [{hint}] ")
        if k == ENTER:
            return default
        if k == ESC:
            raise Cancel()
        if k in ("y", "o"):
            return True
        if k == "n":
            return False


# Customization fields copied as-is into the preset's "raw" block: a record of
# everything Discord returned about the look of the profile (nameplate, display
# name style, server tag...), including items this tool can't apply. An allow
# list, not a copy of the whole response: /users/@me also holds the e-mail,
# phone, 2FA status... and presets are meant to be shared.
RAW_USER_KEYS = ("username", "global_name", "avatar", "banner", "banner_color",
                 "accent_color", "avatar_decoration_data", "collectibles",
                 "display_name_styles", "primary_guild", "clan", "public_flags",
                 "premium_type", "typing_indicator_style")


def raw_profile(me, prof, with_bio=True):
    """Kept so nothing about the look of the profile is lost. Only the nameplate
    is read back from it on apply (see nameplate())."""
    up = dict(prof.get("user_profile") or {})
    if not with_bio:
        up.pop("bio", None)
    return {
        "user": {k: me[k] for k in RAW_USER_KEYS if k in me},
        "user_profile": up,
        "badges": prof.get("badges") or [],
    }


# --- custom status ---------------------------------------------------------
# Discord keeps the custom status in the user settings, sent as a protobuf blob
# (base64 in {"settings": ...}) on /users/@me/settings-proto/1. Only the few
# fields needed here are handled: settings field 11 = status block, in which
# field 2 = custom status {1 text, 2 emoji_id (fixed64), 3 emoji_name,
# 4 expires_at_ms, 5 created_at_ms}.
SETTINGS_URL = f"{API}/users/@me/settings-proto/1"
PB_STATUS, PB_CUSTOM_STATUS = 11, 2


def _pb_varint(n):
    out = bytearray()
    while True:
        b, n = n & 0x7F, n >> 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def pb_decode(data):
    """[(field, wire type, value)]: ints for varint/fixed, bytes for length-delimited."""
    out, i = [], 0
    while i < len(data):
        key = shift = 0
        while True:
            c = data[i]; i += 1
            key |= (c & 0x7F) << shift; shift += 7
            if c < 0x80:
                break
        field, wire = key >> 3, key & 7
        if wire == 0:
            v = shift = 0
            while True:
                c = data[i]; i += 1
                v |= (c & 0x7F) << shift; shift += 7
                if c < 0x80:
                    break
        elif wire == 1:
            v = int.from_bytes(data[i:i + 8], "little"); i += 8
        elif wire == 5:
            v = int.from_bytes(data[i:i + 4], "little"); i += 4
        elif wire == 2:
            n = shift = 0
            while True:
                c = data[i]; i += 1
                n |= (c & 0x7F) << shift; shift += 7
                if c < 0x80:
                    break
            v = data[i:i + n]; i += n
            if len(v) != n:
                raise ValueError("truncated protobuf")
        else:
            raise ValueError(f"unsupported protobuf wire type {wire}")
        out.append((field, wire, v))
    return out


def pb_encode(fields):
    out = bytearray()
    for field, wire, v in fields:
        out += _pb_varint(field << 3 | wire)
        if wire == 0:
            out += _pb_varint(v)
        elif wire == 1:
            out += v.to_bytes(8, "little")
        elif wire == 5:
            out += v.to_bytes(4, "little")
        else:
            out += _pb_varint(len(v)) + v
    return bytes(out)


def _status_block(token):
    settings = request("GET", SETTINGS_URL, token)
    data = base64.b64decode(settings["settings"])
    return next((v for f, w, v in pb_decode(data) if f == PB_STATUS and w == 2), b"")


def read_custom_status(token):
    """The current custom status as {text, emoji_id, emoji_name}, or None."""
    cs = next((v for f, w, v in pb_decode(_status_block(token))
               if f == PB_CUSTOM_STATUS and w == 2), None)
    if cs is None:
        return None
    out = {"text": "", "emoji_id": None, "emoji_name": None}
    for f, w, v in pb_decode(cs):
        if f == 1 and w == 2:
            out["text"] = v.decode("utf-8")
        elif f == 2 and w == 1 and v:
            out["emoji_id"] = str(v)
        elif f == 3 and w == 2:
            out["emoji_name"] = v.decode("utf-8")
    return out if (out["text"] or out["emoji_name"]) else None


def write_custom_status(token, status):
    """Like the official client: send the whole status block back, with only the
    custom status replaced (None removes it). No expiry: a preset is meant to last."""
    fields = [x for x in pb_decode(_status_block(token)) if x[0] != PB_CUSTOM_STATUS]
    if status:
        cs = []
        if status.get("text"):
            cs.append((1, 2, status["text"].encode("utf-8")))
        if status.get("emoji_id"):
            cs.append((2, 1, int(status["emoji_id"])))
        if status.get("emoji_name"):
            cs.append((3, 2, status["emoji_name"].encode("utf-8")))
        cs.append((5, 1, int(time.time() * 1000)))
        fields.append((PB_CUSTOM_STATUS, 2, pb_encode(cs)))
        fields.sort(key=lambda x: x[0])
    blob = pb_encode([(PB_STATUS, 2, pb_encode(fields))])
    request("PATCH", SETTINGS_URL, token, {"settings": base64.b64encode(blob).decode("ascii")})


def status_text(st):
    if not st:
        return ""
    emoji = st.get("emoji_name") or ""
    if emoji and st.get("emoji_id"):
        emoji = f":{emoji}:"
    return " ".join(x for x in (emoji, st.get("text") or "") if x)


EFFECT_TYPE = 1  # user_profile.collectibles[].type of a profile effect


def deco_url(deco):
    """Picture of an avatar decoration: Discord gives no name, only this image."""
    if not deco or not deco.get("asset"):
        return ""
    return (f"https://cdn.discordapp.com/avatar-decoration-presets/{deco['asset']}.png"
            "?size=240&passthrough=true")


def saved_collectibles(p):
    """The profile collectibles list (effect, frame...) saved in the raw block, as
    sku ids, or None for presets saved before it existed."""
    up = (p.get("raw") or {}).get("user_profile") or {}
    if "collectibles" not in up:
        return None
    return [c.get("sku_id") for c in (up.get("collectibles") or []) if c.get("sku_id")]


def _non_effect(collectibles):
    return [c.get("sku_id") for c in (collectibles or [])
            if c.get("type") != EFFECT_TYPE and c.get("sku_id")]


def effect_id(profile_effect):
    """The id in a user_profile.profile_effect object: Discord sends it as sku_id
    (older answers had id)."""
    pe = profile_effect or {}
    return pe.get("sku_id") or pe.get("id")


def preset_effect(p):
    """The preset's profile effect; presets saved before the sku_id fix only have it
    in the raw block."""
    return p.get("profile_effect_id") or effect_id(
        ((p.get("raw") or {}).get("user_profile") or {}).get("profile_effect"))


def nameplate(p):
    """The saved nameplate (from the raw block), or None."""
    return (((p.get("raw") or {}).get("user") or {}).get("collectibles") or {}).get("nameplate")


def cmd_save(name, with_bio=True, assume_yes=False, with_status=True):
    f = preset_file(name)
    if preset_exists(f) and not assume_yes:
        if not ask_yes(f"Preset \"{f.name}\" already exists. Overwrite it?"):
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
        "profile_effect_id": effect_id(up.get("profile_effect")),
        "avatar": None,
        "banner": None,
    }
    if with_bio:  # saved by default, skipped with --no-bio
        preset["bio"] = up.get("bio", me.get("bio")) or ""
    if with_status:  # saved by default, skipped with --no-status
        try:
            preset["custom_status"] = read_custom_status(token)
        except (ApiError, KeyError, ValueError, IndexError, TypeError) as e:
            warn(f"Custom status not saved ({e})")
    preset["raw"] = raw_profile(me, prof, with_bio)

    if me.get("avatar"):
        step("Downloading avatar...")
        preset["avatar"] = download_image("avatars", me["id"], me["avatar"])

    banner = up.get("banner") or me.get("banner")
    if banner:
        step("Downloading banner...")
        preset["banner"] = download_image("banners", me["id"], banner)

    PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    write_preset(f, preset)

    print()
    ok(f"Preset {bold(f.name)} saved in {f}")
    show_details(f.name, preset)


def _short(text):
    if not text:
        return dim("none")
    first = text.splitlines()[0]
    return (first[:40] + "…") if len(first) > 40 or "\n" in text else first


def _plate_name(plate):
    if not plate:
        return dim("none")
    return (plate.get("asset") or "").rstrip("/").split("/")[-1] or plate.get("sku_id") or "yes"


def _remember_new_hashes(f, p, token, me_id, avatar, banner):
    """Each upload gives the image a new Discord hash, even for the same picture:
    record it in the preset so the next apply sees it's already there."""
    raw = p.get("raw")
    if raw is None:
        return
    try:
        if avatar:
            raw.setdefault("user", {})["avatar"] = request("GET", f"{API}/users/@me", token).get("avatar")
        if banner:
            up = request("GET", f"{API}/users/{me_id}/profile", token).get("user_profile") or {}
            raw.setdefault("user_profile", {})["banner"] = up.get("banner")
        write_preset(f, p)
    except AuthError:
        raise
    except (ApiError, OSError):
        pass  # only costs one more upload next time


def _same_image(p, kind, current_hash):
    """True if the preset's avatar/banner is the one already on the profile. The
    images can't be compared, but the raw block keeps the Discord hash they had
    when saved: same hash, same image, no need to upload it again."""
    if "raw" not in p:
        return False  # older preset: no hash recorded
    if not p.get(kind):
        return not current_hash  # preset has none: same if there's none now
    raw = p["raw"]
    saved = (raw.get("user") or {}).get("avatar") if kind == "avatar" else (
        (raw.get("user_profile") or {}).get("banner") or (raw.get("user") or {}).get("banner"))
    return bool(saved) and saved == current_hash


def cmd_apply(name, no_avatar=False, no_banner=False):
    f, p = load_preset(name)
    token = get_token()
    me = request("GET", f"{API}/users/@me", token)
    try:
        up = request("GET", f"{API}/users/{me['id']}/profile", token).get("user_profile") or {}
    except AuthError:
        raise
    except ApiError:
        up = None  # unknown: everything is sent, as before
    old_status = None
    status_known = False
    if "custom_status" in p:
        try:
            old_status, status_known = read_custom_status(token), True
        except AuthError:
            raise
        except (ApiError, KeyError, ValueError, IndexError, TypeError):
            pass
    print()

    # Summary rows: [label, before, after, state, note]. state: changed / same /
    # set (sent, can't compare: images) / kept (an option said so) / todo (refused)
    rows = []
    failed = []  # labels of refused core changes: the run then exits with an error

    def item(label, before, after, same):
        row = [label, before, after, "same" if same else "pending", ""]
        rows.append(row)
        return row

    def send(group, fn, core=True):
        """Run one request for the rows in group; a refusal doesn't stop the others."""
        group = [r for r in group if r[3] == "pending"]
        if not group:
            return
        step(", ".join(r[0] for r in group).capitalize() + "...")
        try:
            fn()
        except AuthError:
            raise
        except (ApiError, KeyError, ValueError, IndexError, TypeError) as e:
            note = "captcha" if isinstance(e, CaptchaError) else str(e)
            for r in group:
                r[3], r[4] = "todo", note
                if core:
                    failed.append(r[0])
            return
        for r in group:
            r[3] = "set" if r[1] is None else "changed"

    # 1) account: display name + avatar. Only what changed is sent: any PATCH
    # /users/@me can ask for a captcha, even one that changes nothing.
    name_row = item("display name", me.get("global_name") or dim("none"),
                    p.get("global_name") or dim("none"),
                    p.get("global_name") == me.get("global_name"))
    group = [name_row]
    if no_avatar:
        rows.append(["avatar", None, None, "kept", "--no-avatar"])
    else:
        av_row = item("avatar", None, image_info(p.get("avatar")),
                      _same_image(p, "avatar", me.get("avatar")))
        group.append(av_row)
    user_patch = {}
    if name_row[3] == "pending":
        user_patch["global_name"] = p.get("global_name")
    if not no_avatar and av_row[3] == "pending":
        user_patch["avatar"] = p.get("avatar")
    send(group, lambda: request("PATCH", f"{API}/users/@me", token, user_patch))
    if not no_avatar and av_row[3] == "todo":  # to upload by hand: point at the file
        pics = _image_files(f, "avatar")
        if pics:
            av_row[4] += f"; the picture is {pics[0]}"
    avatar_sent = not no_avatar and av_row[3] == "set"

    # 2) profile: bio (if saved), pronouns, colors, banner
    cur = up or {}
    known = up is not None
    group, prof_patch = [], {}

    def prof_item(label, key, before, after, value, before_txt, after_txt):
        r = item(label, before_txt, after_txt, known and before == after)
        group.append(r)
        if r[3] == "pending":
            prof_patch[key] = value

    if "bio" in p:
        bio = p["bio"] or ""
        prof_item("bio", "bio", cur.get("bio") or "", bio, bio,
                  _short(cur.get("bio")), _short(bio))
    pron = p.get("pronouns") or ""
    prof_item("pronouns", "pronouns", cur.get("pronouns") or "", pron, pron,
              cur.get("pronouns") or dim("none"), pron or dim("none"))
    acc = p.get("accent_color")
    prof_item("accent color", "accent_color", cur.get("accent_color"), acc, acc,
              hex_color(cur.get("accent_color")), hex_color(acc))
    if p.get("theme_colors"):
        th, cth = p["theme_colors"], cur.get("theme_colors")
        prof_item("theme colors", "theme_colors", cth, th, th,
                  " → ".join(hex_color(x) for x in cth) if cth else dim("none"),
                  " → ".join(hex_color(x) for x in th))
    if no_banner:
        rows.append(["banner", None, None, "kept", "--no-banner"])
    else:
        banner_row = item("banner", None, image_info(p.get("banner")),
                          _same_image(p, "banner", cur.get("banner") or me.get("banner")))
        group.append(banner_row)
        if banner_row[3] == "pending":
            prof_patch["banner"] = p.get("banner")
    send(group, lambda: request("PATCH", f"{API}/users/@me/profile", token, prof_patch))
    banner_sent = not no_banner and banner_row[3] == "set"
    if avatar_sent or banner_sent:
        _remember_new_hashes(f, p, token, me["id"], avatar_sent, banner_sent)

    # 3) shop / Nitro extras: best effort, never fail the run
    deco = p.get("avatar_decoration")
    deco_sku = deco.get("sku_id") if deco else None
    cur_deco = (me.get("avatar_decoration_data") or {}).get("sku_id")
    r = item("avatar decoration", f"#{cur_deco}" if cur_deco else dim("none"),
             f"#{deco_sku}" if deco_sku else dim("none"), deco_sku == cur_deco)
    send([r], lambda: request("PATCH", f"{API}/users/@me", token, {
        "avatar_decoration_id": deco_sku, "avatar_decoration_sku_id": deco_sku}), core=False)
    if r[3] == "todo" and deco_url(deco):  # the id means nothing to a human: show it
        r[4] += f"; it looks like this: {deco_url(deco)}"

    if "raw" in p:  # older presets didn't record the nameplate: leave it alone
        plate = nameplate(p)
        cur_plate = (me.get("collectibles") or {}).get("nameplate")
        plate_sku = plate.get("sku_id") if plate else None
        r = item("nameplate", _plate_name(cur_plate), _plate_name(plate),
                 plate_sku == (cur_plate or {}).get("sku_id"))
        send([r], lambda: request("PATCH", f"{API}/users/@me", token,
                                  {"nameplate_sku_id": plate_sku}), core=False)

    eff = preset_effect(p)
    cur_eff = effect_id(cur.get("profile_effect"))
    r = item("profile effect", f"#{cur_eff}" if cur_eff else dim("none"),
             f"#{eff}" if eff else dim("none"), known and eff == cur_eff)
    # Discord sets the effect and the profile frame through one list, the profile's
    # collectibles (type 1 = effect, other types: frame...). Send the saved list;
    # older presets without it: the current list with only the effect swapped.
    cur_others = _non_effect(cur.get("collectibles"))
    saved = saved_collectibles(p)
    group = [r]
    if saved is None:
        target = cur_others + ([eff] if eff else [])
    else:
        raw_up = p["raw"].get("user_profile") or {}
        saved_others = _non_effect(raw_up.get("collectibles"))
        target = saved if eff in saved or not eff else saved + [eff]
        if saved_others or cur_others:
            group.append(item("profile frame",
                              ", ".join(f"#{x}" for x in cur_others) or dim("none"),
                              ", ".join(f"#{x}" for x in saved_others) or dim("none"),
                              known and sorted(saved_others) == sorted(cur_others)))
    send(group, lambda: request("PATCH", f"{API}/users/@me/profile", token,
                                {"collectibles_sku_ids": target}), core=False)

    # 4) custom status, if saved (best effort too)
    if "custom_status" in p:
        new = p["custom_status"]
        r = item("custom status", status_text(old_status) or dim("none"),
                 status_text(new) or dim("none"),
                 status_known and status_text(old_status) == status_text(new))
        send([r], lambda: write_custom_status(token, new), core=False)

    print_apply_summary(rows)
    print()
    if failed:
        raise ApiError(f"Preset {f.name} partly applied: change by hand in Discord what is "
                       f"marked above ({', '.join(failed)}), or try again later.")
    ok(f"Preset {bold(f.name)} applied. Reload Discord (Ctrl+R) if it doesn't show up.")


def print_apply_summary(rows):
    """What changed, what was already right, and what's left to change by hand."""
    print(f"\n  {bold('Your profile now')}")
    for label, before, after, state, note in rows:
        lab = label.capitalize().ljust(18)
        if state == "changed":
            line = f"{green('✓')} {lab} {before} → {after}"
        elif state == "set":
            line = f"{green('✓')} {lab} {after} {dim('(updated)')}"
        elif state == "same":
            line = f"{dim('=')} {lab} {after} {dim('(already right)')}"
        elif state == "kept":
            line = f"{dim('–')} {lab} {dim('left as is (' + note + ')')}"
        else:  # todo
            change = after if before is None else f"{before} → {after}"
            line = f"{red('✗')} {lab} {change}  {yellow('to change by hand (' + note + ')')}"
        print(f"    {line}")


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
        ("Status", dim("not saved") if "custom_status" not in p
         else status_text(p["custom_status"]) or dim("none")),
        ("Avatar", image_info(p.get("avatar"))),
        ("Banner", image_info(p.get("banner"))),
        ("Accent", hex_color(p.get("accent_color"))),
        ("Theme", " → ".join(hex_color(x) for x in theme) if theme else dim("none")),
        ("Deco", (deco_url(p["avatar_decoration"]) or "yes") if p.get("avatar_decoration")
         else dim("no")),
        ("Effect", "yes" if preset_effect(p) else dim("no")),
        ("Frame", "yes" if _non_effect(((p.get("raw") or {}).get("user_profile") or {})
                                       .get("collectibles")) else dim("no")),
    ]
    if "raw" in p:  # older presets have no raw block
        plate = nameplate(p)
        # the label is often an untranslated key: the asset folder name reads better
        plate_name = (plate.get("asset") or "").rstrip("/").split("/")[-1] if plate else ""
        rows.append(("Nameplate", (plate_name or "yes") if plate else dim("no")))
    print(f"  {dim('saved ' + fmt_date(p.get('saved_at')))}")
    for label, value in rows:
        print(f"    {dim(label.ljust(10))} {value}")


def cmd_show(name):
    f, p = load_preset(name)
    print(f"\n  {bold(f.name)}  {dim(str(f))}")
    show_details(f.name, p)


def cmd_list(numbered=False):
    files = all_presets()
    if not files:
        print(f"  {dim('No presets yet in ' + str(PRESETS_DIR) + '.')}")
        return []
    names = []
    for i, f in enumerate(files, 1):
        try:
            p = _no_controls(json.loads((f / PRESET_JSON).read_text(encoding="utf-8")))
            info = f"{str(p.get('global_name') or '')[:18]:18} {dim(fmt_date(p.get('saved_at')))}"
        except (ValueError, UnicodeDecodeError, AttributeError):
            info = red("unreadable file")
        prefix = f"{blurple(str(i).rjust(2))}. " if numbered else "  • "
        print(f"  {prefix}{bold(f.name.ljust(18))} {info}")
        names.append(f.name)
    return names


def cmd_delete(name, assume_yes=False):
    f = preset_file(name)
    if not preset_exists(f):
        raise ApiError(f"No preset named \"{name}\".")
    if not assume_yes:
        if not ask_yes(f"Delete \"{f.name}\" for good?"):
            raise Cancel()
    _delete_preset_files(f)
    ok(f"Preset {bold(f.name)} deleted.")


def _delete_preset_files(f):
    """Only the tool's own files: anything you added to the folder stays."""
    for x in [f / PRESET_JSON, f / RAW_JSON] + [i for k in IMAGE_KEYS for i in _image_files(f, k)]:
        if x.is_file():
            x.unlink()
    try:
        f.rmdir()
    except OSError:
        print(dim(f"  Other files were left in {f}."))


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


def cmd_folder(path=None, reset=False):
    """Show the presets folder, or save a new one used by every later run."""
    global PRESETS_DIR, PRESETS_SOURCE
    if not path and not reset:
        print(f"  Presets folder: {bold(str(PRESETS_DIR))} {dim('(' + PRESETS_SOURCE + ')')}")
        return
    old = PRESETS_DIR
    cfg = load_config()
    if reset:
        cfg.pop("presets_dir", None)
        new = default_presets_dir()
    else:
        new = Path(path).expanduser().resolve()
        try:
            new.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise ApiError(f"Can't use {new}: {e.strerror or e}")
        cfg["presets_dir"] = str(new)
    save_config(cfg)
    ok(f"Presets folder set to {bold(str(new))}" + (" (default)." if reset else "."))
    if os.environ.get("DISCORD_PRESETS_DIR"):
        warn("$DISCORD_PRESETS_DIR is set and takes priority over this setting.")
    if PRESETS_SOURCE in ("default", "saved setting"):
        PRESETS_DIR, PRESETS_SOURCE = new, ("default" if reset else "saved setting")
    if old != new and old.exists() and (any(old.glob("*.json")) or any(old.glob("*/" + PRESET_JSON))):
        print(dim(f"  Presets already in {old} were not moved: copy them over if you want them."))


# =============================================================== menu

def pick_preset(question):
    names = cmd_list(numbered=True)
    if not names:
        raise Cancel()
    if len(names) <= 9:  # one key is enough
        while True:
            k = read_key(f"\n  {question} (number, Esc to go back) ")
            if k in (ENTER, ESC):
                raise Cancel()
            if k.isdigit() and 1 <= int(k) <= len(names):
                return names[int(k) - 1]
    ans = read_line(f"\n  {question} (number or name, Esc to go back) ")
    if not ans:
        raise Cancel()
    if ans.isdigit() and 1 <= int(ans) <= len(names):
        return names[int(ans) - 1]
    return ans


def ask_name():
    while True:
        name = read_line("  Preset name (Esc to go back): ")
        if not name:
            raise Cancel()
        if clean_name(name):
            return clean_name(name)
        err("Letters, digits, spaces, _ or - only.")


def flow_save(name=None, with_bio=None, with_status=None, assume_yes=False):
    """Guided save: asks for whatever wasn't given."""
    name = name or ask_name()
    if with_bio is None:
        with_bio = ask_yes("Save your bio too?", True)
    if with_status is None:
        with_status = ask_yes("Save your custom status too?", True)
    cmd_save(name, with_bio, assume_yes, with_status=with_status)


def flow_apply(name=None, no_avatar=None, no_banner=None):
    """Guided apply: pick, preview, then confirm."""
    name = name or pick_preset("Which one?")
    cmd_show(name)
    print()
    if no_avatar is None:
        no_avatar = not ask_yes("Change avatar?", True)
    if no_banner is None:
        no_banner = not ask_yes("Change banner?", True)
    if not ask_yes("Apply it?", True):
        raise Cancel()
    cmd_apply(name, no_avatar, no_banner)


def interactive():
    header()
    menu = [
        ("1", "Save my current profile"),
        ("2", "Apply a preset"),
        ("3", "View a preset"),
        ("4", "Delete a preset"),
        ("5", "Open the presets folder"),
        ("6", "Change the presets folder"),
        ("0", "Quit"),
    ]
    while True:
        for key, label in menu:
            print(f"  {blurple(key)}  {label}")
        print(dim("\n  Press a number · Esc to go back or quit"))
        choice = read_key(f"  {blurple('›')} ")
        print()
        try:
            if choice == "1":
                flow_save()
            elif choice == "2":
                flow_apply()
            elif choice == "3":
                cmd_show(pick_preset("Which one?"))
            elif choice == "4":
                cmd_delete(pick_preset("Which one?"))
            elif choice == "5":
                cmd_open()
            elif choice == "6":
                cmd_folder()
                ans = read_line("  New folder (\"default\" to reset, Esc to go back): ")
                if not ans:
                    raise Cancel()
                if ans.lower() == "default":
                    cmd_folder(reset=True)
                else:
                    cmd_folder(ans.strip('"'))
            elif choice in ("0", "q", ESC):
                print(dim("  Bye!\n"))
                return
            elif choice != ENTER:
                warn("Unknown choice.")
        except Cancel:
            print(dim("  Cancelled."))
        except ApiError as e:
            err(str(e))
        print()


# =============================================================== main

# --- Tab completion -----------------------------------------------------------
# `completion <shell>` prints a small script for the user's shell profile. On Tab,
# that script runs `discord-presets __complete <shell> <words...>` and offers what
# it prints, one per line. All the logic lives here, in Python; the shell scripts
# only pass words in and results out. Each word arrives prefixed with "_" because
# Windows PowerShell 5 drops empty arguments (the word being typed is often empty).

SHELLS = ("powershell", "bash", "zsh")
NAMED_COMMANDS = ("save", "apply", "show", "delete")

COMPLETION_SCRIPTS = {
    "powershell": r"""# discord-presets Tab completion (PowerShell)
Register-ArgumentCompleter -Native -CommandName discord-presets, discord-presets.exe -ScriptBlock {
    param($wordToComplete, $commandAst, $cursorPosition)
    $words = @($commandAst.CommandElements | Select-Object -Skip 1 |
        Where-Object { $_.Extent.EndOffset -lt $cursorPosition } |
        ForEach-Object {
            if ($_ -is [System.Management.Automation.Language.StringConstantExpressionAst]) { $_.Value }
            else { $_.Extent.Text }
        })
    $words += "$wordToComplete"
    $enc = [Console]::OutputEncoding
    try {
        [Console]::OutputEncoding = [Text.Encoding]::UTF8
        $out = & discord-presets __complete powershell @($words | ForEach-Object { "_$_" })
    } finally { [Console]::OutputEncoding = $enc }
    foreach ($c in $out) {
        if (-not $c) { continue }
        $text = if ($c -match '[\s''"`$&;(){}@,|<>#]') { "'" + ($c -replace "'", "''") + "'" } else { $c }
        [System.Management.Automation.CompletionResult]::new($text, $c, 'ParameterValue', $c)
    }
}
""",
    "bash": r"""# discord-presets Tab completion (bash)
_discord_presets() {
    local IFS=$'
'
    local words=("${COMP_WORDS[@]:1:COMP_CWORD}")
    COMPREPLY=($(discord-presets __complete bash "${words[@]/#/_}" 2>/dev/null))
}
complete -o default -F _discord_presets discord-presets discord-presets.exe
""",
    "zsh": r"""# discord-presets Tab completion (zsh)
_discord_presets() {
    local -a c
    c=(${(f)"$(discord-presets __complete zsh "${(@)words[2,CURRENT]/#/_}" 2>/dev/null)"})
    if (( ${#c} )); then compadd -a c; else _files; fi
}
(( $+functions[compdef] )) || { autoload -Uz compinit && compinit; }
compdef _discord_presets discord-presets discord-presets.exe  # .exe: Git Bash on Windows
""",
}


def preset_names(cli_dir=None):
    """Preset names for Tab completion: read-only (converts nothing, prints nothing)."""
    folder, _ = resolve_presets_dir(cli_dir)
    if not folder.is_dir():
        return []
    names = {d.name for d in folder.iterdir() if preset_exists(d)}
    names |= {f.stem for f in folder.glob("*.json")}  # old presets, converted on use
    return [n for n in names if n and clean_name(n) == n]


def complete(words, shell="bash"):
    """What can follow, for the last of `words` (the words after the program name,
    the last one being the word under the cursor, maybe empty)."""
    *done, cur = words or [""]
    if shell == "bash":
        cur = re.sub(r"\\(.)", r"\1", cur)
    cur = cur.lstrip("'\"")
    ap = build_parser()
    subs = next(a.choices for a in ap._actions if isinstance(a, argparse._SubParsersAction))
    cmd, cli_dir, positional = None, None, 0
    i = 0
    while i < len(done):
        w = done[i]
        if w == "--dir" and cmd is None:
            i += 1
            cli_dir = done[i] if i < len(done) else None
        elif w.startswith("--dir=") and cmd is None:
            cli_dir = w[len("--dir="):]
        elif w.startswith("-"):
            pass
        elif cmd is None:
            cmd = w
        else:
            positional += 1
        i += 1
    if done and done[-1] == "--dir":
        return []  # a folder: the shell completes paths
    if cmd is None:
        pool = ([o for a in ap._actions for o in a.option_strings] if cur.startswith("-")
                else [c for c in subs])
    elif cmd not in subs:
        return []
    elif cur.startswith("-"):
        used = set(done)
        pool = [o for a in subs[cmd]._actions for o in a.option_strings
                if not used & set(a.option_strings)]
    elif positional:
        return []
    elif cmd == "completion":
        pool = list(SHELLS)
    elif cmd in NAMED_COMMANDS:
        pool = preset_names(cli_dir)
    else:
        return []  # folder <path>: the shell completes paths
    out = sorted({c for c in pool if c.lower().startswith(cur.lower())}, key=str.lower)
    if shell == "bash":  # bash inserts the text as is
        out = [re.sub(r"([^\w./-])", r"\\\1", c) for c in out]
    return out


# --- updates -------------------------------------------------------------------
# Like npm: once a day, in the background, ask GitHub for the latest release
# (only github.com, at a fixed address, nothing sent but a plain request). If it's
# newer, a one-line notice says so with the command to run; up to date: nothing.
# `update` does the update. Opt out with DISCORD_PRESETS_NO_UPDATE_CHECK=1.

REPO = "dan1M/discord-profile-presets"
RELEASES_URL = f"https://github.com/{REPO}/releases"
UPDATE_EVERY = 24 * 3600  # seconds between two checks


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # the redirect itself is the answer: /releases/tag/vX.Y.Z


def latest_release(timeout=3):
    """The latest release's version ("1.2.0"), or None if unknown."""
    req = urllib.request.Request(RELEASES_URL + "/latest", method="HEAD",
                                 headers={"User-Agent": "discord-presets"})
    try:
        urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout).close()
        return None
    except urllib.error.HTTPError as e:
        location = e.headers.get("Location") or ""
    except Exception:
        return None
    m = re.search(r"/releases/tag/v(\d+\.\d+\.\d+)$", location)
    return m.group(1) if m else None


def _version_tuple(v):
    try:
        return tuple(int(x) for x in v.split("."))
    except (AttributeError, ValueError):
        return (0,)


def newer(v):
    return bool(v) and _version_tuple(v) > _version_tuple(__version__)


def update_checks_on():
    return (not os.environ.get("DISCORD_PRESETS_NO_UPDATE_CHECK")
            and sys.stdout.isatty() and sys.stdin.isatty())


def start_update_check():
    """Refreshes the known latest version in the background, at most once a day.
    Never slows the command down and never fails: the notice uses what's known."""
    cfg = load_config()
    if time.time() - float(cfg.get("update_checked_at") or 0) < UPDATE_EVERY:
        return None

    def run():
        latest = latest_release()
        try:
            data = load_config()
            data["update_checked_at"] = int(time.time())
            if latest:
                data["latest_version"] = latest
            save_config(data)
        except Exception:
            pass
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def install_kind():
    """How this copy was installed: uv, portable, git, frozen or other."""
    if getattr(sys, "frozen", False):
        return "frozen"
    if (Path(sys.prefix) / "uv-receipt.toml").is_file():
        return "uv"
    here = Path(__file__).resolve()
    if any(part in ("site-packages", "dist-packages") for part in here.parts):
        return "other"
    if (here.parent / ".git").exists():
        return "git"
    return "portable"


def update_command():
    if install_kind() in ("portable", "git"):
        return f"python {Path(sys.argv[0]).name} update"
    return "discord-presets update"


def print_update_notice():
    latest = load_config().get("latest_version")
    if newer(latest):
        print(f"\n  {yellow('Update available:')} {__version__} → {bold(latest)}. "
              f"Run {bold(update_command())}")


def _find_uv():
    found = shutil.which("uv")
    if found:
        return found
    exe = "uv.exe" if os.name == "nt" else "uv"
    for d in (Path.home() / ".local" / "bin", Path.home() / ".cargo" / "bin"):
        if (d / exe).is_file():
            return str(d / exe)
    return None


def _ps_quote(text):
    return "'" + str(text).replace("'", "''") + "'"


def cmd_update():
    step("Looking for the latest version...")
    latest = latest_release(timeout=10)
    if not latest:
        raise ApiError(f"No release found (or GitHub can't be reached right now): {RELEASES_URL}")
    data = load_config()
    data.update(latest_version=latest, update_checked_at=int(time.time()))
    try:
        save_config(data)
    except OSError:
        pass
    if not newer(latest):
        ok(f"You have the latest version ({__version__}).")
        return
    kind = install_kind()
    print(f"  {__version__} → {bold(latest)}  {dim(RELEASES_URL + '/tag/v' + latest)}")
    if kind == "uv":
        uv = _find_uv()
        source = f"discord-profile-presets @ https://github.com/{REPO}/archive/refs/tags/v{latest}.zip"
        if not uv:
            raise ApiError("uv not found: run the install command from README.md again.")
        if _run_uv([uv, "tool", "install", "--force", source], f"Updating Discord Profile "
                   f"Presets to {latest}", f"Done: discord-presets is now {latest}."):
            ok(f"Updated to {latest}.")
    elif kind == "portable":
        _update_portable(latest)
    elif kind == "git":
        print(f"  This copy is a git checkout: update it with {bold('git pull')}.")
    else:
        print(f"  Download it from {RELEASES_URL}/latest, or reinstall with the command in README.md.")


def _run_uv(cmd, doing, done):
    """Runs a uv command that replaces or removes this tool. Windows can't do that
    while the tool runs (and a failed try leaves it broken): there, a new window
    waits for this one to close, then runs it. Returns True if it ran here."""
    if os.name == "nt":
        script = (f"Write-Host {_ps_quote(doing + '...')}; "
                  f"Wait-Process -Id {os.getpid()},{os.getppid()} -ErrorAction SilentlyContinue; "
                  f"& {' '.join(_ps_quote(c) for c in cmd)}; "
                  f"if ($LASTEXITCODE -eq 0) {{ Write-Host {_ps_quote(done)} }} "
                  f"else {{ Write-Host 'It failed (see above).' }}; "
                  f"Read-Host 'Press Enter to close'")
        subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                          "-Command", script],
                         creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        ok("It runs in a new window, as soon as this one is done.")
        return False
    if subprocess.run(cmd).returncode != 0:
        raise ApiError("It failed (see above).")
    return True


# --- uninstall ---------------------------------------------------------------

COMPLETION_MARKER = "# discord-presets: Tab completion (added by its installer)"  # = installers
MANUAL_COMPLETION_LINES = (  # the lines README.md gives to turn completion on by hand
    "discord-presets completion powershell | Out-String | Invoke-Expression",
    'eval "$(discord-presets completion bash)"',
    'eval "$(discord-presets completion zsh)"',
)
CONFIG_FILES = ("config.json", "config.tmp", "completion.ps1", "completion.bash", "completion.zsh")


def shell_profiles():
    """The shell startup files that may hold the completion lines: ~/.bashrc and
    ~/.zshrc everywhere (Git Bash on Windows too), plus PowerShell's on Windows."""
    found = [f for f in (Path.home() / ".bashrc", Path.home() / ".zshrc") if f.is_file()]
    if os.name != "nt":
        return found
    for exe in ("powershell", "pwsh"):
        if not shutil.which(exe):
            continue
        try:
            out = subprocess.run([exe, "-NoProfile", "-Command", "$PROFILE"], capture_output=True,
                                 text=True, timeout=30).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            continue
        if out and Path(out).is_file():
            found.append(Path(out))
    return found


def remove_completion_lines(path):
    """Takes the completion lines out of a shell startup file, keeping its encoding
    and everything else. True if something was removed."""
    data = path.read_bytes()
    for bom, enc in ((b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"), (b"\xef\xbb\xbf", "utf-8")):
        if data.startswith(bom):
            break
    else:
        bom, enc = b"", "utf-8"
    try:
        text = data[len(bom):].decode(enc)
    except UnicodeDecodeError:
        enc = "latin-1"  # an ANSI file: latin-1 gives back the exact same bytes
        text = data.decode(enc)
    out, after_marker, changed = [], False, False
    for line in text.splitlines(keepends=True):
        bare = line.strip()
        if after_marker:
            after_marker = False
            if "discord-presets" in bare:  # the loader line under the marker
                continue
        if bare == COMPLETION_MARKER:
            if out and not out[-1].strip():  # the blank line the installer put before it
                out.pop()
            after_marker = changed = True
            continue
        if bare in MANUAL_COMPLETION_LINES:
            changed = True
            continue
        out.append(line)
    if changed:
        tmp = path.with_name(path.name + ".dpp-tmp")
        tmp.write_bytes(bom + "".join(out).encode(enc))
        tmp.replace(path)
    return changed


def cmd_uninstall(assume_yes=False):
    kind = install_kind()
    presets = all_presets()
    print(f"\n  This removes Discord Profile Presets: "
          f"{'the command, ' if kind == 'uv' else ''}its Tab completion and its settings.")
    if not assume_yes and not ask_yes("Uninstall?"):
        raise Cancel()
    drop_presets = False
    if presets and not assume_yes:
        drop_presets = ask_yes(f"Also delete your {len(presets)} preset(s) in {PRESETS_DIR}? "
                               f"(they can't be brought back)")

    for f in shell_profiles():
        try:
            if remove_completion_lines(f):
                ok(f"Tab completion removed from {f}")
        except OSError as e:
            warn(f"Couldn't edit {f} ({e}): remove the discord-presets lines yourself.")

    folders = [CONFIG_FILE.parent]
    if os.name == "nt":  # install.sh 1.0.0 run from Git Bash put its files there
        folders.append(Path.home() / ".config" / "discord-presets")
    for conf in folders:
        for name in CONFIG_FILES:
            try:
                (conf / name).unlink()
            except FileNotFoundError:
                pass
            except OSError as e:
                warn(f"Couldn't remove {conf / name} ({e}).")
        try:
            conf.rmdir()
            ok(f"Settings removed ({conf})")
        except FileNotFoundError:
            pass
        except OSError:
            print(dim(f"  Other files were left in {conf}."))

    if drop_presets:
        for f in presets:
            _delete_preset_files(f)
        try:
            PRESETS_DIR.rmdir()
        except OSError:
            pass
        ok("Presets deleted.")
    elif presets:
        print(f"  Your presets stay in {PRESETS_DIR}")
        if PRESETS_SOURCE == "saved setting":  # that setting is gone with the rest
            print(f"  After a reinstall, point the tool back to them with:\n"
                  f"    discord-presets folder \"{PRESETS_DIR}\"")
    else:
        print(f"  No presets in {PRESETS_DIR}")

    if kind == "uv":
        uv = _find_uv()
        if not uv:
            raise ApiError("uv not found: run `uv tool uninstall discord-profile-presets` yourself.")
        if _run_uv([uv, "tool", "uninstall", "discord-profile-presets"],
                   "Removing Discord Profile Presets", "Done: discord-presets is uninstalled."):
            ok("discord-presets is uninstalled.")
    elif kind in ("portable", "git"):
        print(f"  This copy is just a file: delete {Path(__file__).resolve()} to finish.")
    elif kind == "frozen":
        print(f"  Delete {sys.executable} to finish.")
    else:
        print("  To finish: pip uninstall discord-profile-presets (or pipx uninstall).")


def _update_portable(latest):
    """Replaces this file with the release's discord_presets.py (checked first)."""
    here = Path(__file__).resolve()
    url = f"{RELEASES_URL}/download/v{latest}/discord_presets.py"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "discord-presets"})
        with urllib.request.urlopen(req, timeout=30) as r:
            if urllib.parse.urlsplit(r.geturl()).scheme != "https":
                raise ApiError("Refused a non-https download.")
            code = r.read()
    except (urllib.error.URLError, OSError) as e:
        raise ApiError(f"Couldn't download the new version: {e}")
    try:
        text = code.decode("utf-8")
        compile(text, str(here), "exec")
    except (UnicodeDecodeError, SyntaxError, ValueError):
        raise ApiError("The downloaded file isn't valid: nothing changed.")
    if f'__version__ = "{latest}"' not in text:
        raise ApiError("The downloaded file isn't the expected version: nothing changed.")
    tmp = here.with_name(here.name + ".new")
    tmp.write_bytes(code)
    tmp.replace(here)
    ok(f"Updated to {latest}: {here}")


def build_parser():
    ap = argparse.ArgumentParser(
        prog="discord-presets",
        description="Save and apply Discord profile presets. "
                    "No command: interactive menu.")
    ap.add_argument("--dir", metavar="FOLDER",
                    help="presets folder for this run only (to change it for good: folder <path>)")
    ap.add_argument("-v", "--version", action="version", version=f"%(prog)s {__version__}")
    sub = ap.add_subparsers(dest="cmd")

    s = sub.add_parser("save", help="save your current profile (no name: guided)")
    s.add_argument("name", nargs="?")
    s.add_argument("--no-bio", dest="bio", action="store_false", default=None,
                   help="don't save your bio (apply will then leave it as is)")
    s.add_argument("--no-status", dest="status", action="store_false", default=None,
                   help="don't save your custom status (apply will then leave it as is)")
    s.add_argument("-y", "--yes", action="store_true", help="overwrite without asking")

    a = sub.add_parser("apply", help="apply a preset (no name: pick one)")
    a.add_argument("name", nargs="?")
    a.add_argument("--no-avatar", action="store_true", default=None, help="leave your avatar as is")
    a.add_argument("--no-banner", action="store_true", default=None, help="leave your banner as is")

    sub.add_parser("list", help="list presets")
    sh = sub.add_parser("show", help="show a preset's details (no name: pick one)")
    sh.add_argument("name", nargs="?")
    d = sub.add_parser("delete", help="delete a preset (no name: pick one)")
    d.add_argument("name", nargs="?")
    d.add_argument("-y", "--yes", action="store_true", help="delete without asking")
    sub.add_parser("open", help="open the presets folder")
    fo = sub.add_parser("folder", help="show or change the presets folder (kept for next runs)")
    fo.add_argument("path", nargs="?", help="new presets folder")
    fo.add_argument("--reset", action="store_true", help="go back to the default folder")
    sub.add_parser("update", help="update the tool to the latest version")
    un = sub.add_parser("uninstall", help="remove the tool, its completion and settings "
                                          "(asks before touching your presets)")
    un.add_argument("-y", "--yes", action="store_true",
                    help="don't ask (your presets are then kept)")
    co = sub.add_parser("completion", help="print the Tab-completion script for your shell")
    co.add_argument("shell", choices=SHELLS)
    return ap


def main():
    global PRESETS_DIR, PRESETS_SOURCE
    if sys.argv[1:2] == ["__complete"]:  # called by the completion scripts on Tab
        shell = sys.argv[2] if len(sys.argv) > 2 else "bash"
        try:
            out = complete([w[1:] for w in sys.argv[3:]], shell)
        except Exception:
            out = []  # never print an error in the middle of someone's command line
        sys.stdout.buffer.write("".join(c + "\n" for c in out).encode("utf-8"))
        return
    ap = build_parser()
    args = ap.parse_args()
    PRESETS_DIR, PRESETS_SOURCE = resolve_presets_dir(args.dir)
    if args.cmd in ("save", "apply", "show", "delete") and not args.name \
            and not sys.stdin.isatty():
        ap.error(f"{args.cmd}: give a preset name (or run it in a terminal to be asked)")

    checks = args.cmd not in ("completion", "update", "uninstall") and update_checks_on()
    if checks:
        try:
            start_update_check()
        except Exception:
            pass

    try:
        if args.cmd is None:
            if not sys.stdin.isatty():
                ap.print_help()
                return
            if checks:
                print_update_notice()
            interactive()
        elif args.cmd == "save":
            if args.name:  # a name given: no questions, save everything not opted out
                cmd_save(args.name, args.bio is not False, args.yes,
                         with_status=args.status is not False)
            else:
                flow_save(None, args.bio, args.status, args.yes)
        elif args.cmd == "apply":
            if args.name:
                cmd_apply(args.name, bool(args.no_avatar), bool(args.no_banner))
            else:
                flow_apply(None, args.no_avatar, args.no_banner)
        elif args.cmd == "list":
            cmd_list()
        elif args.cmd == "show":
            cmd_show(args.name or pick_preset("Which one?"))
        elif args.cmd == "delete":
            cmd_delete(args.name or pick_preset("Which one?"), args.yes)
        elif args.cmd == "open":
            cmd_open()
        elif args.cmd == "update":
            cmd_update()
        elif args.cmd == "uninstall":
            cmd_uninstall(args.yes)
        elif args.cmd == "completion":
            sys.stdout.flush()  # plain \n line ends, even on Windows (zsh rejects \r)
            sys.stdout.buffer.write(COMPLETION_SCRIPTS[args.shell].encode("utf-8"))
        elif args.cmd == "folder":
            if args.path and args.reset:
                ap.error("folder: give a path or --reset, not both")
            cmd_folder(args.path, args.reset)
    except Cancel:
        print(dim("  Cancelled."))
    except ApiError as e:
        err(str(e))
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        print(dim("\n  Bye!"))
    if checks and args.cmd is not None:
        print_update_notice()


if __name__ == "__main__":
    main()
