#!/usr/bin/env python3
"""
Discord Profile Presets
Sauvegarde ton profil Discord (pseudo, avatar, bannière, pronoms, couleurs...)
dans des presets, et réapplique-les en une commande.

Marche avec n'importe quel client (Phoenix compris) : le script parle
directement à l'API Discord. Aucune dépendance, Python 3.8+.

  python discord_presets.py                      menu interactif
  python discord_presets.py save <nom> [--bio]   sauve ton profil actuel
  python discord_presets.py apply <nom>          réapplique un preset
  python discord_presets.py list | show <nom> | delete <nom> | open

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

PRESETS_DIR = Path(__file__).resolve().with_name("presets")
_token = None


# =============================================================== affichage

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")


def _color_ok():
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return False
    if os.name == "nt":
        os.system("")  # active les couleurs ANSI dans la console Windows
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
    print(f"  {dim('Dossier : ' + str(PRESETS_DIR))}")
    print()


# =============================================================== erreurs

class ApiError(Exception):
    pass


class Cancel(Exception):
    """L'utilisateur a annulé (entrée vide, 'non'...)."""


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
                step(f"Discord demande de ralentir, j'attends {wait:.0f} s...")
                time.sleep(wait + 0.5)
                continue
            if e.code == 401:
                global _token
                _token = None
                raise ApiError("Token invalide ou expiré.")
            if "captcha_key" in payload or "captcha" in txt:
                raise ApiError("Discord demande un captcha pour ce changement. Fais un "
                               "changement à la main dans l'app, puis réessaie plus tard.")
            detail = _first_error(payload.get("errors")) or payload.get("message") or txt[:200]
            raise ApiError(f"Discord a refusé ({e.code}) : {detail}")
        except urllib.error.URLError as e:
            raise ApiError(f"Problème réseau : {e.reason}")
    raise ApiError("Trop de limites de débit d'affilée, réessaie dans quelques minutes.")


def get_token():
    """Demande le token une seule fois par session. Jamais écrit sur le disque."""
    global _token
    if _token:
        return _token
    tok = os.environ.get("DISCORD_TOKEN", "").strip()
    if not tok:
        print(dim("  Ton token sert à lire et modifier ton profil. Il n'est jamais enregistré."))
        print(dim("  Comment le trouver : voir README.md, section « Token »."))
        tok = getpass.getpass("  Token (invisible quand tu colles) : ").strip()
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
        raise ApiError("Nom invalide : lettres, chiffres, espaces, _ ou - uniquement.")
    return PRESETS_DIR / f"{safe}.json"


def all_presets():
    if not PRESETS_DIR.exists():
        return []
    return sorted(PRESETS_DIR.glob("*.json"), key=lambda f: f.stem.lower())


def load_preset(name):
    f = preset_file(name)
    if not f.exists():
        raise ApiError(f"Pas de preset « {name} ». Tape `list` pour voir ceux qui existent.")
    try:
        return f, json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        raise ApiError(f"{f.name} est illisible (JSON cassé ?).")


def image_info(uri):
    if not uri:
        return dim("aucun(e)")
    kind = uri[5:uri.index(";")].split("/")[1].upper()
    size = len(uri.split(",", 1)[1]) * 3 / 4
    label = "GIF animé" if kind == "GIF" else kind
    return f"{label} · {size / 1024 / 1024:.1f} Mo" if size > 1024 * 1024 \
        else f"{label} · {size / 1024:.0f} Ko"


def hex_color(v):
    return f"#{v:06X}" if isinstance(v, int) else dim("aucune")


def fmt_date(s):
    try:
        return datetime.fromisoformat(s).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return s or "?"


# =============================================================== actions

def ask_yes(question, default=False):
    hint = "O/n" if default else "o/N"
    ans = input(f"  {question} [{hint}] ").strip().lower()
    return default if not ans else ans in ("o", "oui", "y", "yes")


def cmd_save(name, with_bio=False, assume_yes=False):
    f = preset_file(name)
    if f.exists() and not assume_yes and sys.stdin.isatty():
        if not ask_yes(f"Le preset « {f.stem} » existe déjà. L'écraser ?"):
            raise Cancel()

    token = get_token()
    step("Lecture de ton profil...")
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
    if with_bio:  # pas sauvée par défaut
        preset["bio"] = up.get("bio", me.get("bio")) or ""

    if me.get("avatar"):
        step("Téléchargement de l'avatar...")
        url, ext = cdn_url("avatars", me["id"], me["avatar"])
        preset["avatar"] = to_data_uri(request("GET", url, raw=True), ext)

    banner = up.get("banner") or me.get("banner")
    if banner:
        step("Téléchargement de la bannière...")
        url, ext = cdn_url("banners", me["id"], banner)
        preset["banner"] = to_data_uri(request("GET", url, raw=True), ext)

    PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")  # écriture atomique
    tmp.write_text(json.dumps(preset, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)

    print()
    ok(f"Preset {bold(f.stem)} sauvé.")
    show_details(f.stem, preset)


def cmd_apply(name, no_avatar=False, no_banner=False):
    f, p = load_preset(name)
    token = get_token()
    print()

    # 1) compte : pseudo + avatar
    user_patch = {"global_name": p.get("global_name")}
    if not no_avatar:
        user_patch["avatar"] = p.get("avatar")
    step("Pseudo" + ("" if no_avatar else " et avatar") + "...")
    request("PATCH", f"{API}/users/@me", token, user_patch)

    # 2) profil : pronoms, couleurs, bannière, bio (si sauvée)
    prof_patch = {"pronouns": p.get("pronouns") or "", "accent_color": p.get("accent_color")}
    has_bio = "bio" in p
    if has_bio:
        prof_patch["bio"] = p["bio"] or ""
    if p.get("theme_colors"):
        prof_patch["theme_colors"] = p["theme_colors"]
    if not no_banner:
        prof_patch["banner"] = p.get("banner")
    parts = (["bio"] if has_bio else []) + ["pronoms", "couleurs"] + ([] if no_banner else ["bannière"])
    step(", ".join(parts).capitalize() + "...")
    request("PATCH", f"{API}/users/@me/profile", token, prof_patch)

    # 3) extras boutique / Nitro : au mieux, sans bloquer le reste
    deco = p.get("avatar_decoration")
    try:
        request("PATCH", f"{API}/users/@me", token, {
            "avatar_decoration_id": deco.get("sku_id") if deco else None,
            "avatar_decoration_sku_id": deco.get("sku_id") if deco else None,
        })
    except ApiError as e:
        warn(f"Déco d'avatar non appliquée ({e})")
    try:
        request("PATCH", f"{API}/users/@me/profile", token,
                {"profile_effect_id": p.get("profile_effect_id")})
    except ApiError as e:
        warn(f"Effet de profil non appliqué ({e})")

    print()
    ok(f"Preset {bold(f.stem)} appliqué. Rafraîchis Discord (Ctrl+R) si ça tarde.")


def show_details(name, p):
    bio = p.get("bio")
    if bio is None:
        bio_txt = dim("non sauvée")
    else:
        first = bio.splitlines()[0] if bio else ""
        bio_txt = (first[:40] + "…") if len(first) > 40 or "\n" in bio else (first or dim("vide"))
    theme = p.get("theme_colors")
    rows = [
        ("Pseudo", p.get("global_name") or dim("aucun")),
        ("Pronoms", p.get("pronouns") or dim("aucun")),
        ("Bio", bio_txt),
        ("Avatar", image_info(p.get("avatar"))),
        ("Bannière", image_info(p.get("banner"))),
        ("Accent", hex_color(p.get("accent_color"))),
        ("Thème", " → ".join(hex_color(x) for x in theme) if theme else dim("aucun")),
        ("Déco", "oui" if p.get("avatar_decoration") else dim("non")),
        ("Effet", "oui" if p.get("profile_effect_id") else dim("non")),
    ]
    print(f"  {dim('sauvé le ' + fmt_date(p.get('saved_at')))}")
    for label, value in rows:
        print(f"    {dim(label.ljust(9))} {value}")


def cmd_show(name):
    f, p = load_preset(name)
    print(f"\n  {bold(f.stem)}")
    show_details(f.stem, p)


def cmd_list(numbered=False):
    files = all_presets()
    if not files:
        print(f"  {dim('Aucun preset pour l’instant.')}")
        return []
    names = []
    for i, f in enumerate(files, 1):
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
            info = f"{(p.get('global_name') or '')[:18]:18} {dim(fmt_date(p.get('saved_at')))}"
        except ValueError:
            info = red("fichier illisible")
        prefix = f"{blurple(str(i).rjust(2))}. " if numbered else "  • "
        print(f"  {prefix}{bold(f.stem.ljust(18))} {info}")
        names.append(f.stem)
    return names


def cmd_delete(name, assume_yes=False):
    f = preset_file(name)
    if not f.exists():
        raise ApiError(f"Pas de preset « {name} ».")
    if not assume_yes and sys.stdin.isatty():
        if not ask_yes(f"Supprimer « {f.stem} » pour de bon ?"):
            raise Cancel()
    f.unlink()
    ok(f"Preset {bold(f.stem)} supprimé.")


def cmd_open():
    PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        if os.name == "nt":
            os.startfile(PRESETS_DIR)  # noqa
        elif sys.platform == "darwin":
            subprocess.run(["open", str(PRESETS_DIR)], check=True)
        else:
            subprocess.run(["xdg-open", str(PRESETS_DIR)], check=True)
        ok("Dossier ouvert.")
    except Exception:
        warn(f"Impossible de l'ouvrir automatiquement : {PRESETS_DIR}")


# =============================================================== menu

def pick_preset(question):
    names = cmd_list(numbered=True)
    if not names:
        raise Cancel()
    ans = input(f"\n  {question} (numéro ou nom, Entrée pour annuler) ").strip()
    if not ans:
        raise Cancel()
    if ans.isdigit() and 1 <= int(ans) <= len(names):
        return names[int(ans) - 1]
    return ans


def ask_name():
    while True:
        name = input("  Nom du preset (Entrée pour annuler) : ").strip()
        if not name:
            raise Cancel()
        if clean_name(name):
            return clean_name(name)
        err("Lettres, chiffres, espaces, _ ou - uniquement.")


def interactive():
    header()
    menu = [
        ("1", "Sauvegarder mon profil actuel"),
        ("2", "Appliquer un preset"),
        ("3", "Voir un preset"),
        ("4", "Supprimer un preset"),
        ("5", "Ouvrir le dossier des presets"),
        ("0", "Quitter"),
    ]
    while True:
        for key, label in menu:
            print(f"  {blurple(key)}  {label}")
        choice = input(f"\n  {blurple('›')} ").strip().lower()
        print()
        try:
            if choice == "1":
                name = ask_name()
                with_bio = ask_yes("Sauver aussi la bio ?")
                cmd_save(name, with_bio)
            elif choice == "2":
                name = pick_preset("Lequel appliquer ?")
                cmd_show(name)
                print()
                change_avatar = ask_yes("Changer l'avatar ?", True)
                change_banner = ask_yes("Changer la bannière ?", True)
                if not ask_yes("On applique ?", True):
                    raise Cancel()
                cmd_apply(name, not change_avatar, not change_banner)
            elif choice == "3":
                cmd_show(pick_preset("Lequel voir ?"))
            elif choice == "4":
                cmd_delete(pick_preset("Lequel supprimer ?"))
            elif choice == "5":
                cmd_open()
            elif choice in ("0", "q", "quit", "exit"):
                print(dim("  À plus !\n"))
                return
            else:
                warn("Choix inconnu.")
        except Cancel:
            print(dim("  Annulé."))
        except ApiError as e:
            err(str(e))
        print()


# =============================================================== main

def main():
    global PRESETS_DIR
    ap = argparse.ArgumentParser(
        prog="discord_presets",
        description="Sauvegarde et réapplique des presets de profil Discord. "
                    "Sans commande : menu interactif.")
    ap.add_argument("--dir", metavar="DOSSIER",
                    help="dossier des presets (sinon $DISCORD_PRESETS_DIR, sinon ./presets)")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = ap.add_subparsers(dest="cmd")

    s = sub.add_parser("save", help="sauve ton profil actuel")
    s.add_argument("name")
    s.add_argument("--bio", action="store_true", help="sauve aussi la bio (non par défaut)")
    s.add_argument("-y", "--yes", action="store_true", help="écrase sans demander")

    a = sub.add_parser("apply", help="applique un preset")
    a.add_argument("name")
    a.add_argument("--no-avatar", action="store_true", help="ne touche pas à l'avatar")
    a.add_argument("--no-banner", action="store_true", help="ne touche pas à la bannière")

    sub.add_parser("list", help="liste les presets")
    sh = sub.add_parser("show", help="détails d'un preset")
    sh.add_argument("name")
    d = sub.add_parser("delete", help="supprime un preset")
    d.add_argument("name")
    d.add_argument("-y", "--yes", action="store_true", help="supprime sans demander")
    sub.add_parser("open", help="ouvre le dossier des presets")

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
        print(dim("  Annulé."))
    except ApiError as e:
        err(str(e))
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        print(dim("\n  À plus !"))


if __name__ == "__main__":
    main()
