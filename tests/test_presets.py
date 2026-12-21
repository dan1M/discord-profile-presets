"""
Offline tests: the Discord API is mocked, no token or network needed.
Run with:  python -m unittest discover tests
"""
import io
import shutil
import json
import os
import sys
import tempfile
import unittest
import urllib.error
import time
import urllib.request
from contextlib import redirect_stdout
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import discord_presets as dp  # noqa: E402

ME = {"id": "1", "username": "user", "global_name": "Dan", "avatar": "a_abc", "bio": "old",
      "email": "private@example.com", "phone": "+00000000", "mfa_enabled": True,
      "token": "not-a-real-token",
      "collectibles": {"nameplate": {"sku_id": "42", "asset": "nameplates/x/", "label": "Plate"}}}
PROFILE = {"user_profile": {"bio": "my bio", "pronouns": "he/him", "banner": "bn",
                            "accent_color": 16711680, "theme_colors": [1234567, 7654321]}}


def settings_blob(custom=True):
    """A settings-proto answer: presence "online", custom status "hi" + :wave:."""
    pb = dp.pb_encode
    status = [(1, 2, pb([(1, 2, b"online")]))]
    if custom:
        status.append((2, 2, pb([(1, 2, b"hi"), (2, 1, 123), (3, 2, b"wave"),
                                 (4, 1, 1700000000000)])))
    status.append((3, 2, b""))
    data = pb([(6, 2, b"\x08\x01"), (11, 2, pb(status))])
    return {"settings": dp.base64.b64encode(data).decode()}


def sent_status(body):
    """The status block fields of a settings-proto PATCH body."""
    top = dp.pb_decode(dp.base64.b64decode(body["settings"]))
    assert [f for f, _, _ in top] == [11], "only the status block may be sent"
    return dp.pb_decode(top[0][2])


class FakeApi:
    def __init__(self):
        self.calls = []
        self.me = ME  # what GET /users/@me answers: the "current" account
        self.profile = PROFILE  # same for GET /users/{id}/profile
        self.settings = settings_blob()
        self.fail = lambda method, path, body: None  # return an exception to raise

    def __call__(self, method, url, token=None, body=None, raw=False):
        path = url.replace(dp.API, "")
        self.calls.append((method, path, body))
        error = self.fail(method, path, body)
        if error:
            raise error
        # like Discord: every upload gives the image a new hash
        if method == "PATCH" and path == "/users/@me" and body and body.get("avatar"):
            self.me = dict(self.me, avatar="new-av")
        if method == "PATCH" and path == "/users/@me/profile" and body and body.get("banner"):
            self.profile = {"user_profile": dict(self.profile["user_profile"], banner="new-bn")}
        if raw:
            return b"GIF89a" + b"x" * 100
        if method == "GET" and path == "/users/@me":
            return self.me
        if method == "GET" and path.endswith("/profile"):
            return self.profile
        if method == "GET" and path == "/users/@me/settings-proto/1":
            return self.settings
        return {}

    def patches(self, path):
        return [body for m, p, body in self.calls if m == "PATCH" and p == path]


class PresetTests(unittest.TestCase):
    def setUp(self):
        self.api = FakeApi()
        self._orig = (dp.request, dp.PRESETS_DIR, dp.PRESETS_SOURCE, dp._token, dp.CONFIG_FILE)
        self._env = os.environ.pop("DISCORD_PRESETS_DIR", None)
        dp.request = self.api
        dp._token = "fake-token"
        dp.PRESETS_DIR = Path(tempfile.mkdtemp())
        dp.PRESETS_SOURCE = "default"
        dp.CONFIG_FILE = Path(tempfile.mkdtemp()) / "discord-presets" / "config.json"

    def tearDown(self):
        dp.request, dp.PRESETS_DIR, dp.PRESETS_SOURCE, dp._token, dp.CONFIG_FILE = self._orig
        if self._env is not None:
            os.environ["DISCORD_PRESETS_DIR"] = self._env

    def load(self, name):
        return dp.read_preset(dp.PRESETS_DIR / name)

    def test_save_with_bio_by_default(self):
        dp.cmd_save("gaming", assume_yes=True)
        p = self.load("gaming")
        self.assertEqual(p["bio"], "my bio")
        self.assertEqual(p["global_name"], "Dan")
        self.assertEqual(p["format"], dp.FORMAT_VERSION)
        self.assertTrue(p["avatar"].startswith("data:image/gif;base64,"))
        self.assertTrue(p["banner"].startswith("data:image/png;base64,"))

    def test_save_no_bio(self):
        dp.cmd_save("gaming", with_bio=False, assume_yes=True)
        self.assertNotIn("bio", self.load("gaming"))

    def test_apply_leaves_bio_alone_when_not_saved(self):
        dp.cmd_save("chill", with_bio=False, assume_yes=True)
        self.api.profile = {"user_profile": {"bio": "changed by hand", "pronouns": "x"}}
        self.api.calls.clear()
        dp.cmd_apply("chill")
        body = self.api.patches("/users/@me/profile")[0]
        self.assertNotIn("bio", body)
        self.assertEqual(body["pronouns"], "he/him")

    def test_apply_sets_bio_when_saved(self):
        dp.cmd_save("chill", assume_yes=True)
        self.api.profile = {"user_profile": {"bio": "changed by hand", "pronouns": "x"}}
        self.api.calls.clear()
        dp.cmd_apply("chill")
        self.assertEqual(self.api.patches("/users/@me/profile")[0]["bio"], "my bio")

    def test_apply_no_avatar_no_banner(self):
        dp.cmd_save("chill", assume_yes=True)
        self.api.calls.clear()
        dp.cmd_apply("chill", no_avatar=True, no_banner=True)
        self.assertNotIn('"avatar"', json.dumps(self.api.patches("/users/@me")))
        self.assertNotIn("banner", json.dumps(self.api.patches("/users/@me/profile")))

    def test_preset_name_is_sanitized(self):
        self.assertEqual(dp.preset_file("../my preset!").name, "my preset")
        with self.assertRaises(dp.ApiError):
            dp.preset_file("../!!")

    def test_missing_preset(self):
        with self.assertRaises(dp.ApiError):
            dp.cmd_apply("nope")

    def test_default_dir_next_to_script(self):
        d = dp.default_presets_dir("/home/me/tools/discord_presets.py")
        self.assertEqual(d.name, "presets")
        self.assertEqual(d.parent.name, "tools")

    def test_default_dir_when_installed(self):
        d = dp.default_presets_dir("/x/lib/python3.12/site-packages/discord_presets.py")
        self.assertEqual(d, Path.home() / "discord-presets")

    def test_delete(self):
        dp.cmd_save("old", assume_yes=True)
        dp.cmd_delete("old", assume_yes=True)
        self.assertEqual(dp.all_presets(), [])

    def test_folder_setting_is_kept_for_next_runs(self):
        new = Path(tempfile.mkdtemp()) / "my presets"
        dp.cmd_folder(str(new))
        self.assertTrue(new.is_dir())
        self.assertEqual(dp.PRESETS_DIR, new.resolve())
        # a later run reads it back
        self.assertEqual(dp.resolve_presets_dir(), (new.resolve(), "saved setting"))
        dp.cmd_save("kept", assume_yes=True)
        self.assertTrue((new / "kept" / "preset.json").exists())

    def test_folder_priority_and_reset(self):
        saved = Path(tempfile.mkdtemp())
        dp.cmd_folder(str(saved))
        env = Path(tempfile.mkdtemp())
        os.environ["DISCORD_PRESETS_DIR"] = str(env)
        try:
            self.assertEqual(dp.resolve_presets_dir()[0], env.resolve())
            cli = Path(tempfile.mkdtemp())
            self.assertEqual(dp.resolve_presets_dir(str(cli)), (cli.resolve(), "--dir"))
        finally:
            del os.environ["DISCORD_PRESETS_DIR"]
        dp.cmd_folder(reset=True)
        self.assertEqual(dp.resolve_presets_dir(), (dp.default_presets_dir(), "default"))

    def test_raw_block_keeps_customization_only(self):
        dp.cmd_save("full", with_bio=False, assume_yes=True)
        raw = self.load("full")["raw"]
        self.assertEqual(raw["user"]["collectibles"]["nameplate"]["sku_id"], "42")
        for private in ("email", "phone", "mfa_enabled", "id", "token"):
            self.assertNotIn(private, raw["user"])
        self.assertNotIn("bio", raw["user_profile"])  # saved with --no-bio
        self.assertEqual(raw["user_profile"]["pronouns"], "he/him")
        self.assertEqual(dp.nameplate(self.load("full"))["label"], "Plate")

    def test_raw_block_has_bio_by_default(self):
        dp.cmd_save("full", assume_yes=True)
        self.assertEqual(self.load("full")["raw"]["user_profile"]["bio"], "my bio")

    def test_apply_sends_nameplate_and_nothing_else_from_raw(self):
        dp.cmd_save("full", assume_yes=True)
        self.api.me = dict(ME, collectibles={})  # nameplate removed since the save
        self.api.calls.clear()
        dp.cmd_apply("full")
        self.assertIn({"nameplate_sku_id": "42"}, self.api.patches("/users/@me"))
        sent = json.dumps([body for _, _, body in self.api.calls])
        self.assertNotIn("collectibles", sent)
        self.assertNotIn("display_name_styles", sent)

    def test_apply_removes_nameplate_when_preset_has_none(self):
        dp.cmd_save("plain", assume_yes=True)
        f = dp.PRESETS_DIR / "plain"
        p = dp.read_preset(f)
        del p["raw"]["user"]["collectibles"]
        dp.write_preset(f, p)
        self.api.calls.clear()
        dp.cmd_apply("plain")
        self.assertIn({"nameplate_sku_id": None}, self.api.patches("/users/@me"))

    def test_apply_old_preset_leaves_nameplate_alone(self):
        dp.cmd_save("old", assume_yes=True)
        f = dp.PRESETS_DIR / "old"
        p = dp.read_preset(f)
        del p["raw"]
        dp.write_preset(f, p)
        self.api.calls.clear()
        dp.cmd_apply("old")
        self.assertNotIn("nameplate", json.dumps(self.api.patches("/users/@me")))

    def test_cli_no_bio_flag(self):
        for argv, expected in ((["save", "x"], True), (["save", "x", "--no-bio"], False)):
            with mock.patch.object(sys, "argv", ["discord-presets"] + argv), \
                    mock.patch.object(dp, "cmd_save") as save:
                dp.main()
            self.assertEqual(save.call_args[0][1], expected)
        with mock.patch.object(sys, "argv", ["discord-presets", "save", "x", "--no-status"]), \
                mock.patch.object(dp, "cmd_save") as save:
            dp.main()
        self.assertFalse(save.call_args[1]["with_status"])

    def test_protobuf_round_trip(self):
        data = dp.base64.b64decode(settings_blob()["settings"])
        self.assertEqual(dp.pb_encode(dp.pb_decode(data)), data)

    def test_save_custom_status_by_default(self):
        dp.cmd_save("st", assume_yes=True)
        self.assertEqual(self.load("st")["custom_status"],
                         {"text": "hi", "emoji_id": "123", "emoji_name": "wave"})

    def test_save_no_status(self):
        dp.cmd_save("st", assume_yes=True, with_status=False)
        self.assertNotIn("custom_status", self.load("st"))
        self.assertNotIn("/users/@me/settings-proto/1", [p for _, p, _ in self.api.calls])

    def test_save_without_custom_status(self):
        self.api.settings = settings_blob(custom=False)
        dp.cmd_save("st", assume_yes=True)
        self.assertIsNone(self.load("st")["custom_status"])

    def test_save_status_failure_only_warns(self):
        self.api.settings = {"unexpected": True}
        with redirect_stdout(io.StringIO()):
            dp.cmd_save("st", assume_yes=True)
        self.assertNotIn("custom_status", self.load("st"))  # apply will leave it alone

    def test_apply_custom_status_keeps_rest_of_status_block(self):
        dp.cmd_save("st", assume_yes=True)
        p = self.load("st")
        p["custom_status"] = {"text": "new", "emoji_id": None, "emoji_name": "🙂"}
        dp.write_preset(dp.PRESETS_DIR / "st", p)
        self.api.calls.clear()
        dp.cmd_apply("st")
        bodies = self.api.patches("/users/@me/settings-proto/1")
        self.assertEqual(len(bodies), 1)
        status = sent_status(bodies[0])
        self.assertEqual([f for f, _, _ in status], [1, 2, 3])  # presence kept, in order
        self.assertEqual(dp.pb_decode(status[0][2]), [(1, 2, b"online")])
        cs = {f: v for f, _, v in dp.pb_decode(status[1][2])}
        self.assertEqual(cs[1], b"new")
        self.assertEqual(cs[3], "🙂".encode())
        self.assertNotIn(2, cs)  # no emoji id for a unicode emoji
        self.assertNotIn(4, cs)  # no expiry

    def test_apply_removes_custom_status_when_preset_has_none(self):
        self.api.settings = settings_blob(custom=False)
        dp.cmd_save("st", assume_yes=True)
        self.api.settings = settings_blob()
        self.api.calls.clear()
        dp.cmd_apply("st")
        status = sent_status(self.api.patches("/users/@me/settings-proto/1")[0])
        self.assertEqual([f for f, _, _ in status], [1, 3])

    def test_apply_leaves_status_alone_when_not_saved(self):
        dp.cmd_save("st", assume_yes=True, with_status=False)
        self.api.calls.clear()
        dp.cmd_apply("st")
        self.assertEqual(self.api.patches("/users/@me/settings-proto/1"), [])

    def test_status_text(self):
        self.assertEqual(dp.status_text({"text": "hi", "emoji_id": "1", "emoji_name": "wave"}),
                         ":wave: hi")
        self.assertEqual(dp.status_text({"text": "", "emoji_id": None, "emoji_name": "🙂"}), "🙂")

    def renamed_preset(self, name):
        dp.cmd_save(name, assume_yes=True)
        f = dp.PRESETS_DIR / f"{name}"
        p = dp.read_preset(f)
        p["global_name"] = "Other"
        dp.write_preset(f, p)
        self.api.calls.clear()

    def test_apply_skips_unchanged_display_name(self):
        dp.cmd_save("same", assume_yes=True)
        self.api.calls.clear()
        dp.cmd_apply("same", no_avatar=True)
        self.assertNotIn("global_name", json.dumps(self.api.patches("/users/@me")))

    def test_apply_sends_changed_display_name(self):
        self.renamed_preset("renamed")
        dp.cmd_apply("renamed", no_avatar=True)
        self.assertEqual(self.api.patches("/users/@me")[0], {"global_name": "Other"})

    def test_captcha_on_display_name_doesnt_stop_the_rest(self):
        self.renamed_preset("renamed")
        self.api.profile = {"user_profile": {"bio": "changed by hand", "pronouns": "x"}}
        self.api.fail = lambda m, path, body: (
            dp.CaptchaError("captcha") if body and "global_name" in body else None)
        out = io.StringIO()
        with redirect_stdout(out):
            with self.assertRaises(dp.ApiError) as ctx:
                dp.cmd_apply("renamed", no_avatar=True)
        self.assertIn("display name", str(ctx.exception))
        summary = out.getvalue()
        self.assertRegex(summary, r"Display name +Dan → Other +to change by hand \(captcha\)")
        self.assertRegex(summary, r"Bio +changed by hand → my bio")
        self.assertRegex(summary, r"Avatar +left as is \(--no-avatar\)")
        self.assertNotIn("bio", str(ctx.exception))
        self.assertEqual(self.api.patches("/users/@me/profile")[0]["bio"], "my bio")
        self.assertRegex(summary, r"Custom status +:wave: hi \(already right\)")

    def test_apply_skips_unchanged_decoration_and_nameplate(self):
        dp.cmd_save("same", assume_yes=True)
        self.api.calls.clear()
        dp.cmd_apply("same", no_avatar=True)
        self.assertEqual(self.api.patches("/users/@me"), [])  # no account PATCH at all

    def test_decoration_to_set_by_hand_shows_its_picture(self):
        self.api.me = dict(ME, avatar_decoration_data={"sku_id": "7", "asset": "a_deco"})
        dp.cmd_save("deco", assume_yes=True)
        self.api.me = ME  # removed since; putting it back asks for a captcha
        self.api.fail = lambda m, path, body: (
            dp.CaptchaError("c") if body and "avatar_decoration_id" in body else None)
        out = io.StringIO()
        with redirect_stdout(out):
            dp.cmd_apply("deco", no_avatar=True)
        self.assertIn("avatar-decoration-presets/a_deco.png", out.getvalue())

    def test_apply_removes_decoration_added_since(self):
        dp.cmd_save("plain", assume_yes=True)
        self.api.me = dict(ME, avatar_decoration_data={"sku_id": "7", "asset": "x"})
        self.api.calls.clear()
        dp.cmd_apply("plain", no_avatar=True)
        self.assertEqual(self.api.patches("/users/@me"),
                         [{"avatar_decoration_id": None, "avatar_decoration_sku_id": None}])

    def test_summary_marks_what_was_already_right(self):
        dp.cmd_save("same", assume_yes=True)
        self.api.calls.clear()
        out = io.StringIO()
        with redirect_stdout(out):
            dp.cmd_apply("same", no_avatar=True, no_banner=True)
        self.assertRegex(out.getvalue(), r"Display name +Dan \(already right\)")
        self.assertRegex(out.getvalue(), r"Pronouns +he/him \(already right\)")
        self.assertEqual([c for c in self.api.calls if c[0] == "PATCH"], [])  # nothing to send

    def test_apply_skips_images_already_on_profile(self):
        dp.cmd_save("same", assume_yes=True)
        self.api.calls.clear()
        out = io.StringIO()
        with redirect_stdout(out):
            dp.cmd_apply("same")
        self.assertEqual([c for c in self.api.calls if c[0] == "PATCH"], [])
        self.assertRegex(out.getvalue(), r"Avatar +animated GIF .*\(already right\)")
        self.assertRegex(out.getvalue(), r"Banner +PNG .*\(already right\)")

    def test_apply_sends_images_changed_since(self):
        dp.cmd_save("pics", assume_yes=True)
        self.api.me = dict(ME, avatar="other")
        self.api.profile = {"user_profile": dict(PROFILE["user_profile"], banner="other")}
        self.api.calls.clear()
        dp.cmd_apply("pics")
        self.assertTrue(self.api.patches("/users/@me")[0]["avatar"].startswith("data:image/gif"))
        self.assertIn("banner", self.api.patches("/users/@me/profile")[0])

    def test_uploaded_images_are_not_sent_again(self):
        dp.cmd_save("pics", assume_yes=True)
        self.api.me = dict(ME, avatar="other")
        self.api.profile = {"user_profile": dict(PROFILE["user_profile"], banner="other")}
        dp.cmd_apply("pics")  # uploads both: they get new hashes
        raw = self.load("pics")["raw"]
        self.assertEqual(raw["user"]["avatar"], "new-av")
        self.assertEqual(raw["user_profile"]["banner"], "new-bn")
        self.api.calls.clear()
        dp.cmd_apply("pics")
        self.assertEqual([c for c in self.api.calls if c[0] == "PATCH"], [])

    def test_apply_old_preset_without_raw_sends_images(self):
        dp.cmd_save("old", assume_yes=True)
        f = dp.PRESETS_DIR / "old"
        p = dp.read_preset(f)
        del p["raw"]
        dp.write_preset(f, p)
        self.api.calls.clear()
        dp.cmd_apply("old")
        self.assertIn("avatar", self.api.patches("/users/@me")[0])
        self.assertIn("banner", self.api.patches("/users/@me/profile")[0])

    def test_bad_token_stops_apply_at_once(self):
        self.renamed_preset("renamed")
        self.api.fail = lambda m, path, body: dp.AuthError("bad") if m == "PATCH" else None
        with self.assertRaises(dp.AuthError):
            dp.cmd_apply("renamed", no_avatar=True)
        self.assertEqual(len([c for c in self.api.calls if c[0] == "PATCH"]), 1)

    # --- keyboard -------------------------------------------------------------

    def keys(self, *seq):
        """Pretend to be in a terminal and type these keys."""
        it = iter(seq)
        return mock.patch.multiple(dp, keys_ok=lambda: True, _getch=lambda: next(it))

    def test_read_line_edits_and_esc_goes_back(self):
        with self.keys("g", "a", "x", dp.BACKSPACE, "m", "e", dp.ENTER), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(dp.read_line("> "), "game")
        with self.keys("a", dp.ESC), redirect_stdout(io.StringIO()):
            with self.assertRaises(dp.Cancel):
                dp.read_line("> ")

    def test_read_key_needs_no_enter(self):
        with self.keys("", dp.BACKSPACE, "3"), redirect_stdout(io.StringIO()):
            self.assertEqual(dp.read_key("> "), "3")

    def test_ask_yes_keys(self):
        for key, expected in ((dp.ENTER, True), ("n", False), ("Y", True)):
            with self.keys(key), redirect_stdout(io.StringIO()):
                self.assertEqual(dp.ask_yes("ok?", True), expected)
        with self.keys("z", dp.ESC), redirect_stdout(io.StringIO()):
            with self.assertRaises(dp.Cancel):
                dp.ask_yes("ok?")

    def test_plain_lines_when_not_a_terminal(self):
        with mock.patch("builtins.input", return_value="  2 "):
            self.assertEqual(dp.read_key("> "), "2")
        with mock.patch("builtins.input", return_value=""):
            self.assertEqual(dp.read_key("> "), dp.ENTER)
            self.assertFalse(dp.ask_yes("ok?"))

    def test_pick_preset_with_one_key(self):
        dp.cmd_save("alpha", assume_yes=True)
        dp.cmd_save("beta", assume_yes=True)
        with self.keys("9", "2"), redirect_stdout(io.StringIO()):
            self.assertEqual(dp.pick_preset("Which one?"), "beta")
        with self.keys(dp.ESC), redirect_stdout(io.StringIO()):
            with self.assertRaises(dp.Cancel):
                dp.pick_preset("Which one?")

    def test_menu_runs_on_single_keys_and_esc_quits(self):
        with self.keys("1", dp.ESC, dp.ESC), redirect_stdout(io.StringIO()) as out, \
                mock.patch.object(dp, "header", lambda: None):
            dp.interactive()  # 1 = save, Esc at the name = back, Esc = quit
        self.assertIn("Cancelled", out.getvalue())
        self.assertIn("Bye", out.getvalue())
        self.assertEqual(dp.all_presets(), [])

    def test_commands_without_a_name_are_guided(self):
        def run(*argv):
            with mock.patch.object(sys, "argv", ["discord-presets", *argv]), \
                    mock.patch.object(sys.stdin, "isatty", lambda: True), \
                    mock.patch.object(dp, "flow_save") as fs, \
                    mock.patch.object(dp, "flow_apply") as fa, \
                    mock.patch.object(dp, "pick_preset", return_value="picked"), \
                    mock.patch.object(dp, "cmd_show") as show:
                dp.main()
            return fs, fa, show
        fs, _, _ = run("save")
        fs.assert_called_once_with(None, None, None, False)
        fs, _, _ = run("save", "--no-bio")
        fs.assert_called_once_with(None, False, None, False)
        _, fa, _ = run("apply", "--no-avatar")
        fa.assert_called_once_with(None, True, None)
        _, _, show = run("show")
        show.assert_called_once_with("picked")

    def test_command_without_a_name_needs_a_terminal(self):
        with mock.patch.object(sys, "argv", ["discord-presets", "apply"]), \
                mock.patch.object(sys.stdin, "isatty", lambda: False), \
                redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            with self.assertRaises(SystemExit):
                dp.main()

    def test_guided_save_asks_only_whats_missing(self):
        with mock.patch.object(dp, "ask_name", return_value="g"), \
                mock.patch.object(dp, "ask_yes", return_value=False) as ask, \
                mock.patch.object(dp, "cmd_save") as save:
            dp.flow_save(None, False, None)
        self.assertEqual(ask.call_count, 1)  # only the status question
        save.assert_called_once_with("g", False, False, with_status=False)

    def test_profile_effect_saved_from_sku_id(self):
        self.api.profile = {"user_profile": dict(PROFILE["user_profile"],
                                                 profile_effect={"sku_id": "99", "expires_at": None})}
        dp.cmd_save("fx", assume_yes=True)
        self.assertEqual(self.load("fx")["profile_effect_id"], "99")
        self.api.profile = PROFILE  # effect removed since
        self.api.calls.clear()
        dp.cmd_apply("fx", no_avatar=True)
        self.assertIn({"collectibles_sku_ids": ["99"]}, self.api.patches("/users/@me/profile"))

    def test_profile_effect_read_from_raw_in_older_presets(self):
        self.api.profile = {"user_profile": dict(PROFILE["user_profile"],
                                                 profile_effect={"sku_id": "99", "expires_at": None})}
        dp.cmd_save("fx", assume_yes=True)
        f = dp.PRESETS_DIR / "fx"
        p = dp.read_preset(f)
        p["profile_effect_id"] = None  # as saved before the fix
        dp.write_preset(f, p)
        self.assertEqual(dp.preset_effect(self.load("fx")), "99")
        self.api.calls.clear()
        dp.cmd_apply("fx", no_avatar=True)  # effect still on the profile: nothing sent
        self.assertNotIn("collectibles_sku_ids", json.dumps(self.api.patches("/users/@me/profile")))

    def test_saved_effect_and_frame_are_restored_together(self):
        self.api.profile = {"user_profile": dict(
            PROFILE["user_profile"], profile_effect={"sku_id": "99"},
            collectibles=[{"sku_id": "99", "type": 1}, {"sku_id": "7", "type": 2}])}
        dp.cmd_save("fx", assume_yes=True)
        self.api.profile = PROFILE  # both removed since
        self.api.calls.clear()
        out = io.StringIO()
        with redirect_stdout(out):
            dp.cmd_apply("fx", no_avatar=True)
        self.assertIn({"collectibles_sku_ids": ["99", "7"]}, self.api.patches("/users/@me/profile"))
        self.assertRegex(out.getvalue(), r"Profile frame +none → #7")

    def test_profile_effect_swap_keeps_other_collectibles(self):
        dp.cmd_save("plain", assume_yes=True)  # no effect in the preset
        self.api.profile = {"user_profile": dict(
            PROFILE["user_profile"], profile_effect={"sku_id": "99"},
            collectibles=[{"sku_id": "99", "type": 1}, {"sku_id": "5", "type": 2}])}
        self.api.calls.clear()
        dp.cmd_apply("plain", no_avatar=True)
        self.assertIn({"collectibles_sku_ids": ["5"]}, self.api.patches("/users/@me/profile"))

    def test_overwrite_and_delete_always_ask(self):
        dp.cmd_save("keep", assume_yes=True)
        before = (dp.PRESETS_DIR / "keep" / "preset.json").read_text(encoding="utf-8")
        with mock.patch("builtins.input", side_effect=EOFError), redirect_stdout(io.StringIO()):
            with self.assertRaises(dp.Cancel):  # nobody to answer: no
                dp.cmd_save("keep")
            with self.assertRaises(dp.Cancel):
                dp.cmd_delete("keep")
        self.assertEqual((dp.PRESETS_DIR / "keep" / "preset.json").read_text(encoding="utf-8"), before)
        with mock.patch("builtins.input", return_value="y"), redirect_stdout(io.StringIO()):
            dp.cmd_delete("keep")  # an answer piped in is used
        self.assertEqual(dp.all_presets(), [])

    def not_ready(self, times):
        """The avatar answers 404 the first `times` tries, like a just-changed one."""
        left = [times]

        def fail(method, path, body):
            if "/avatars/" in path and left[0] > 0:
                left[0] -= 1
                e = dp.ApiError("Discord refused (404): Invalid resource")
                e.status = 404
                return e
        self.api.fail = fail

    def test_avatar_not_ready_says_to_try_later(self):
        self.not_ready(1)
        with mock.patch.object(dp.time, "sleep") as sleep, redirect_stdout(io.StringIO()):
            with self.assertRaises(dp.ApiError) as ctx:
                dp.cmd_save("fresh", assume_yes=True)
        self.assertIn("Try again in a few minutes", str(ctx.exception))
        sleep.assert_not_called()  # no waiting around
        tried = [p for m, p, _ in self.api.calls if "/avatars/" in p]
        self.assertEqual(len(tried), 1)
        self.assertIn("size=4096", tried[0])  # never a smaller size
        self.assertEqual(dp.all_presets(), [])  # nothing written

    def test_other_download_errors_still_stop_the_save(self):
        self.api.fail = lambda m, path, body: (
            dp.ApiError("Network error") if "/avatars/" in path else None)
        with self.assertRaises(dp.ApiError):
            dp.cmd_save("x", assume_yes=True)
        self.assertEqual(dp.all_presets(), [])

    # --- updates -------------------------------------------------------------

    def fake_github(self, location):
        """build_opener() whose request ends on a redirect to `location`."""
        def open_(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 302, "Found",
                                         {"Location": location}, None)
        return mock.patch.object(dp.urllib.request, "build_opener",
                                 return_value=mock.Mock(open=open_))

    def test_latest_release_read_from_the_redirect(self):
        with self.fake_github(f"https://github.com/{dp.REPO}/releases/tag/v1.4.2"):
            self.assertEqual(dp.latest_release(), "1.4.2")
        with self.fake_github(f"https://github.com/{dp.REPO}/releases"):  # no release yet
            self.assertIsNone(dp.latest_release())
        with self.fake_github(f"https://github.com/{dp.REPO}/releases/tag/v1.0; rm -rf"):
            self.assertIsNone(dp.latest_release())

    def test_newer_compares_numbers(self):
        with mock.patch.object(dp, "__version__", "1.9.0"):
            self.assertTrue(dp.newer("1.10.0"))
            self.assertFalse(dp.newer("1.9.0"))
            self.assertFalse(dp.newer("1.2.9"))
            self.assertFalse(dp.newer(None))
            self.assertFalse(dp.newer("garbage"))

    def test_notice_only_when_a_newer_version_exists(self):
        with mock.patch.object(dp, "__version__", "1.0.0"):
            for latest, shown in (("1.1.0", True), ("1.0.0", False), (None, False)):
                dp.save_config({"latest_version": latest} if latest else {})
                with self.subTest(latest=latest), redirect_stdout(io.StringIO()) as out:
                    dp.print_update_notice()
                self.assertEqual("Update available" in out.getvalue(), shown)
                if shown:
                    self.assertIn("update", out.getvalue())

    def test_background_check_at_most_once_a_day(self):
        dp.save_config({"update_checked_at": int(time.time()) - 60})
        with mock.patch.object(dp, "latest_release") as lr:
            self.assertIsNone(dp.start_update_check())
        lr.assert_not_called()
        dp.save_config({"update_checked_at": 0, "presets_dir": "kept"})
        with mock.patch.object(dp, "latest_release", return_value="9.9.9"):
            dp.start_update_check().join(5)
        cfg = dp.load_config()
        self.assertEqual((cfg["latest_version"], cfg["presets_dir"]), ("9.9.9", "kept"))
        self.assertGreater(cfg["update_checked_at"], 0)

    def test_no_update_check_outside_a_terminal(self):
        with mock.patch.object(dp, "start_update_check") as check, \
                mock.patch.object(dp.sys, "argv", ["x", "list"]), redirect_stdout(io.StringIO()):
            dp.main()
        check.assert_not_called()
        with mock.patch.dict(os.environ, {"DISCORD_PRESETS_NO_UPDATE_CHECK": "1"}):
            self.assertFalse(dp.update_checks_on())

    def run_update(self, kind, latest="2.0.0", os_name=None):
        patches = [mock.patch.object(dp, "latest_release", return_value=latest),
                   mock.patch.object(dp, "install_kind", return_value=kind),
                   mock.patch.object(dp, "__version__", "1.0.0"),
                   mock.patch.object(dp, "_find_uv", return_value="/bin/uv")]
        if os_name:
            patches.append(mock.patch.object(dp.os, "name", os_name))
        for p in patches:
            p.start()
        try:
            with redirect_stdout(io.StringIO()) as out:
                dp.cmd_update()
        finally:
            for p in reversed(patches):
                p.stop()
        return out.getvalue()

    def test_update_when_already_latest(self):
        with mock.patch.object(dp.subprocess, "run") as run:
            self.assertIn("latest version", self.run_update("uv", latest="1.0.0"))
        run.assert_not_called()

    def test_update_with_uv_installs_the_release_tag(self):
        with mock.patch.object(dp.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
            out = self.run_update("uv", os_name="posix")
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[:4], ["/bin/uv", "tool", "install", "--force"])
        self.assertIn("/archive/refs/tags/v2.0.0.zip", cmd[4])
        self.assertIn("Updated to 2.0.0", out)

    def test_update_on_windows_waits_for_this_window_to_close(self):
        with mock.patch.object(dp.subprocess, "Popen") as popen, \
                mock.patch.object(dp.subprocess, "run") as run:
            out = self.run_update("uv", os_name="nt")
        run.assert_not_called()  # never replaced while running
        script = popen.call_args[0][0][-1]
        self.assertIn(f"Wait-Process -Id {os.getpid()}", script)
        self.assertIn("v2.0.0.zip", script)
        self.assertIn("new window", out)

    def test_update_portable_copy_replaces_the_file(self):
        here = dp.PRESETS_DIR / "discord_presets.py"
        here.write_text('__version__ = "1.0.0"\n', encoding="utf-8")

        def served(code):
            r = mock.MagicMock()
            r.__enter__.return_value = r
            r.read.return_value = code
            r.geturl.return_value = "https://objects.githubusercontent.com/x"
            return mock.patch.object(dp.urllib.request, "urlopen", return_value=r)

        with mock.patch.object(dp, "__file__", str(here)):
            for bad in (b'__version__ = "1.5.0"\n', b'__version__ = "2.0.0"\nthis is not python(',
                        b"\xff\xfe"):
                with self.subTest(bad=bad), served(bad), self.assertRaises(dp.ApiError):
                    self.run_update("portable")
                self.assertEqual(here.read_text(encoding="utf-8"), '__version__ = "1.0.0"\n')
            with served(b'__version__ = "2.0.0"\nprint("new")\n'):
                self.assertIn("Updated to 2.0.0", self.run_update("portable"))
        self.assertIn('"2.0.0"', here.read_text(encoding="utf-8"))

    def test_update_git_checkout_says_git_pull(self):
        self.assertIn("git pull", self.run_update("git"))

    # --- uninstall -----------------------------------------------------------

    PS_LOADER = ('if (Test-Path "$env:APPDATA\\discord-presets\\completion.ps1") '
                 '{ . "$env:APPDATA\\discord-presets\\completion.ps1" }')

    def test_completion_lines_removed_in_the_file_s_own_encoding(self):
        mine = "Set-Alias ll Get-ChildItem\r\n# café\r\n"
        added = "\r\n" + dp.COMPLETION_MARKER + "\r\n" + self.PS_LOADER + "\r\n"
        manual = "discord-presets completion powershell | Out-String | Invoke-Expression\r\n"
        for enc, bom in (("utf-16-le", b"\xff\xfe"), ("utf-8", b"\xef\xbb\xbf"),
                         ("utf-8", b""), ("cp1252", b"")):
            with self.subTest(enc=enc, bom=bom):
                f = dp.PRESETS_DIR / "profile.ps1"
                f.write_bytes(bom + (mine + added + manual + "Write-Host end\r\n").encode(enc))
                self.assertTrue(dp.remove_completion_lines(f))
                self.assertEqual(f.read_bytes(), bom + (mine + "Write-Host end\r\n").encode(enc))
                self.assertFalse(dp.remove_completion_lines(f))  # nothing left: untouched

    def test_completion_lines_removed_from_bashrc(self):
        f = dp.PRESETS_DIR / ".bashrc"
        f.write_text("alias ll=ls\n\n" + dp.COMPLETION_MARKER + "\n"
                     '[ -f "/h/.config/discord-presets/completion.bash" ] && . '
                     '"/h/.config/discord-presets/completion.bash"\nexport X=1\n', encoding="utf-8")
        dp.remove_completion_lines(f)
        self.assertEqual(f.read_text(encoding="utf-8"), "alias ll=ls\nexport X=1\n")

    def uninstall(self, answers, kind="uv", os_name="posix", assume_yes=False):
        profile = dp.PRESETS_DIR.parent / ("profile-" + dp.PRESETS_DIR.name)
        profile.write_text("keep\n" + dp.COMPLETION_MARKER + "\nloader discord-presets\n",
                           encoding="utf-8")
        dp.save_config({"presets_dir": "x"})
        (dp.CONFIG_FILE.parent / "completion.ps1").write_text("x", encoding="utf-8")
        home = Path(tempfile.mkdtemp())  # never the real home: uninstall cleans ~/.config there
        with mock.patch.object(dp, "shell_profiles", return_value=[profile]), \
                mock.patch.object(dp.Path, "home", return_value=home), \
                mock.patch.object(dp, "install_kind", return_value=kind), \
                mock.patch.object(dp, "_find_uv", return_value="/bin/uv"), \
                mock.patch.object(dp.os, "name", os_name), \
                mock.patch.object(dp, "ask_yes", side_effect=answers) as ask, \
                mock.patch.object(dp.subprocess, "run", return_value=mock.Mock(returncode=0)) as run, \
                mock.patch.object(dp.subprocess, "Popen") as popen, \
                redirect_stdout(io.StringIO()) as out:
            dp.cmd_uninstall(assume_yes)
        return profile, ask, run, popen, out.getvalue()

    def test_list_says_where_it_looked(self):
        with redirect_stdout(io.StringIO()) as out:
            dp.cmd_list()
        self.assertIn(f"No presets yet in {dp.PRESETS_DIR}", out.getvalue())

    def test_uninstall_says_which_folder_it_looked_in(self):
        *_, out = self.uninstall([True])
        self.assertIn(f"No presets in {dp.PRESETS_DIR}", out)

    def test_uninstall_tells_how_to_find_a_saved_folder_again(self):
        dp.cmd_save("kept", assume_yes=True)
        with mock.patch.object(dp, "PRESETS_SOURCE", "saved setting"):
            *_, out = self.uninstall([True, False])
        self.assertIn(f'discord-presets folder "{dp.PRESETS_DIR}"', out)

    def test_uninstall_keeps_presets_unless_asked(self):
        dp.cmd_save("keepme", assume_yes=True)
        profile, ask, run, popen, out = self.uninstall([True, False])
        self.assertEqual(profile.read_text(encoding="utf-8"), "keep\n")
        self.assertFalse(dp.CONFIG_FILE.parent.exists())
        self.assertEqual([d.name for d in dp.all_presets()], ["keepme"])
        self.assertEqual(run.call_args[0][0], ["/bin/uv", "tool", "uninstall", "discord-profile-presets"])
        self.assertIn("presets stay", out)

    def test_uninstall_can_delete_presets_but_not_your_own_files(self):
        dp.cmd_save("gone", assume_yes=True)
        (dp.PRESETS_DIR / "my-notes.txt").write_text("mine", encoding="utf-8")
        self.uninstall([True, True])
        self.assertEqual([x.name for x in dp.PRESETS_DIR.iterdir()], ["my-notes.txt"])

    def test_uninstall_cancelled_changes_nothing(self):
        dp.cmd_save("stay", assume_yes=True)
        with self.assertRaises(dp.Cancel):
            self.uninstall([False])
        self.assertTrue(dp.CONFIG_FILE.is_file())
        self.assertEqual(len(dp.all_presets()), 1)

    def test_uninstall_yes_asks_nothing_and_keeps_presets(self):
        dp.cmd_save("stay", assume_yes=True)
        _, ask, run, _, _ = self.uninstall([], assume_yes=True)
        ask.assert_not_called()
        self.assertEqual(len(dp.all_presets()), 1)
        run.assert_called_once()

    def test_uninstall_on_windows_waits_for_this_window(self):
        _, _, run, popen, out = self.uninstall([True], os_name="nt")
        run.assert_not_called()
        script = popen.call_args[0][0][-1]
        self.assertIn(f"Wait-Process -Id {os.getpid()}", script)
        self.assertIn("'uninstall' 'discord-profile-presets'", script)

    def test_shell_profiles_include_git_bash_files_on_windows(self):
        home = Path(tempfile.mkdtemp())
        (home / ".zshrc").write_text("x", encoding="utf-8")
        with mock.patch.object(dp.Path, "home", return_value=home), \
                mock.patch.object(dp.os, "name", "nt"), \
                mock.patch.object(dp.shutil, "which", return_value=None):  # no PowerShell
            self.assertEqual(dp.shell_profiles(), [home / ".zshrc"])

    def test_uninstall_on_windows_also_cleans_git_bash_settings(self):
        stray = Path(tempfile.mkdtemp())
        legacy = stray / ".config" / "discord-presets"
        legacy.mkdir(parents=True)
        (legacy / "completion.zsh").write_text("x", encoding="utf-8")
        (legacy / "mine.txt").write_text("x", encoding="utf-8")
        with mock.patch.object(dp, "shell_profiles", return_value=[]), \
                mock.patch.object(dp.Path, "home", return_value=stray), \
                mock.patch.object(dp, "install_kind", return_value="uv"), \
                mock.patch.object(dp, "_find_uv", return_value="uv"), \
                mock.patch.object(dp.os, "name", "nt"), \
                mock.patch.object(dp, "ask_yes", return_value=True), \
                mock.patch.object(dp.subprocess, "Popen"), redirect_stdout(io.StringIO()):
            dp.cmd_uninstall()
        self.assertEqual([x.name for x in legacy.iterdir()], ["mine.txt"])

    def test_uninstall_portable_copy_says_delete_the_file(self):
        _, _, run, popen, out = self.uninstall([True], kind="portable", os_name=os.name)
        run.assert_not_called()
        popen.assert_not_called()
        self.assertIn("just a file", out)

    # --- security: a preset folder from someone else -------------------------

    def set_image_name(self, folder, value):
        p = json.loads((folder / "preset.json").read_text(encoding="utf-8"))
        p["avatar"] = value
        (folder / "preset.json").write_text(json.dumps(p), encoding="utf-8")

    def test_malicious_picture_names_are_refused(self):
        dp.cmd_save("evil", assume_yes=True)
        d = dp.PRESETS_DIR / "evil"
        secret = dp.PRESETS_DIR / "secret.png"
        secret.write_bytes(b"\x89PNG private")
        (d / "notes.txt").write_text("hi", encoding="utf-8")
        for bad in ["../secret.png", "..\\secret.png", str(secret), str(secret).replace("\\", "/"),
                    "C:secret.png", "avatar.gif:stream.png", "notes.txt", ".hidden.png", "",
                    "sub/avatar.gif", 42, ["avatar.gif"], {"x": 1}]:
            with self.subTest(bad=bad):
                self.set_image_name(d, bad)
                with self.assertRaises(dp.ApiError):
                    dp.load_preset("evil")
        self.assertEqual([c for c in self.api.calls if c[0] == "PATCH"], [])

    def test_picture_linked_outside_the_folder_is_refused(self):
        dp.cmd_save("link", assume_yes=True)
        d = dp.PRESETS_DIR / "link"
        outside = dp.PRESETS_DIR / "outside.png"
        outside.write_bytes(b"\x89PNG private")
        (d / "avatar.gif").unlink()
        try:
            (d / "avatar.png").symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("no symlinks here")
        self.set_image_name(d, "avatar.png")
        with self.assertRaises(dp.ApiError):
            dp.load_preset("link")

    def test_broken_or_odd_preset_files_are_errors_not_crashes(self):
        d = dp.PRESETS_DIR / "odd"
        d.mkdir()
        for content in ("[1, 2]", "\"text\"", "{bad json", "\udcff"):
            with self.subTest(content=content):
                (d / "preset.json").write_text(content, encoding="utf-8", errors="surrogateescape")
                with self.assertRaises(dp.ApiError):
                    dp.load_preset("odd")
                with redirect_stdout(io.StringIO()) as out:
                    dp.cmd_list()
                self.assertIn("odd", out.getvalue())
        (d / "preset.json").write_text('{"format": 2}', encoding="utf-8")
        (d / "raw.json").write_text("[1]", encoding="utf-8")
        with self.assertRaises(dp.ApiError):
            dp.load_preset("odd")

    def test_terminal_escape_sequences_are_stripped(self):
        dp.cmd_save("esc", assume_yes=True)
        d = dp.PRESETS_DIR / "esc"
        p = json.loads((d / "preset.json").read_text(encoding="utf-8"))
        p["global_name"] = "Dan\x1b]52;c;cGF5bG9hZA==\x07\x1b[2J"
        p["bio"] = "line 1\nline\t2\x9b31m"
        (d / "preset.json").write_text(json.dumps(p), encoding="utf-8")
        _, back = dp.load_preset("esc")
        self.assertEqual(back["global_name"], "Dan]52;c;cGF5bG9hZA==[2J")
        self.assertEqual(back["bio"], "line 1\nline\t231m")
        with redirect_stdout(io.StringIO()) as out:
            dp.cmd_show("esc")
            dp.cmd_list()
        self.assertNotIn("\x1b]", out.getvalue())
        self.assertNotIn("\x07", out.getvalue())

    def test_old_file_with_a_path_instead_of_a_picture_is_left_alone(self):
        (dp.PRESETS_DIR / "trap.json").write_text(
            json.dumps({"format": 1, "avatar": "../../secret.png"}), encoding="utf-8")
        self.assertEqual(dp.all_presets(), [])
        self.assertTrue((dp.PRESETS_DIR / "trap.json").exists())
        self.assertFalse((dp.PRESETS_DIR / "trap").exists())

    def test_requests_only_go_to_discord(self):
        dp.request = self._orig[0]  # the real one: these are refused before any network
        for url in ("https://evil.example/x", "https://discord.com.evil.example/api/v9/x",
                    "http://discord.com/api/v9/users/@me", "file:///etc/passwd"):
            with self.subTest(url=url), self.assertRaises(dp.ApiError):
                dp.request("GET", url, "fake-token")
        with self.assertRaises(dp.ApiError):  # the token never goes to the CDN
            dp.request("GET", dp.CDN + "/avatars/1/a.png", "fake-token")

    def test_redirects_never_carry_the_token_away(self):
        h = dp._SafeRedirect()
        req = urllib.request.Request(dp.API + "/users/@me", headers={"Authorization": "fake-token"})
        for bad in ("https://evil.example/x", "http://discord.com/api/v9/x"):
            with self.subTest(bad=bad), self.assertRaises(dp.ApiError):
                h.redirect_request(req, None, 302, "Found", {}, bad)
        same = h.redirect_request(req, None, 302, "Found", {}, dp.API + "/users/@me/x")
        self.assertEqual(same.get_header("Authorization"), "fake-token")
        cdn = h.redirect_request(req, None, 302, "Found", {}, dp.CDN + "/x.png")
        self.assertIsNone(cdn.get_header("Authorization"))

    # --- Tab completion ------------------------------------------------------

    def comp(self, *words, shell="bash"):
        with mock.patch.dict(os.environ, {"DISCORD_PRESETS_DIR": str(dp.PRESETS_DIR)}):
            return dp.complete(list(words), shell)

    def test_completion_commands_and_options(self):
        self.assertIn("apply", self.comp(""))
        self.assertEqual(self.comp("ap"), ["apply"])
        self.assertEqual(self.comp("save", "--no"), ["--no-bio", "--no-status"])
        self.assertNotIn("--no-bio", self.comp("save", "--no-bio", "-"))  # already given
        self.assertEqual(self.comp("completion", ""), ["bash", "powershell", "zsh"])
        self.assertEqual(self.comp("--dir", ""), [])  # paths: left to the shell
        self.assertEqual(self.comp("folder", ""), [])

    def test_completion_preset_names(self):
        for name in ("backup", "my preset", "Gaming"):
            dp.write_preset(dp.PRESETS_DIR / name, {"format": 2})
        (dp.PRESETS_DIR / "old.json").write_text("{}", encoding="utf-8")
        (dp.PRESETS_DIR / "notes").mkdir()  # not a preset
        before = sorted(x.name for x in dp.PRESETS_DIR.iterdir())
        self.assertEqual(self.comp("apply", "", shell="zsh"),
                         ["backup", "Gaming", "my preset", "old"])
        self.assertEqual(self.comp("apply", "g"), ["Gaming"])  # any case
        self.assertEqual(self.comp("show", "my\\ p"), ["my\\ preset"])  # bash escaping
        self.assertEqual(self.comp("apply", "backup", ""), [])  # one name only
        self.assertEqual(sorted(x.name for x in dp.PRESETS_DIR.iterdir()), before)  # read-only

    @staticmethod
    def byte_stdout():
        """A real text stdout over bytes (main() writes completion output to .buffer).
        Not a Mock: since Python 3.14, argparse asks stdout.fileno() whether to color."""
        out = io.BytesIO()
        return io.TextIOWrapper(out, encoding="utf-8"), out

    def test_completion_helper_never_fails(self):
        fake, out = self.byte_stdout()
        with mock.patch.object(dp.sys, "argv", ["x", "__complete", "bash", "_ap"]), \
                mock.patch.object(dp.sys, "stdout", fake):
            dp.main()
        self.assertEqual(out.getvalue(), b"apply\n")
        out.seek(0); out.truncate()
        with mock.patch.object(dp.sys, "argv", ["x", "__complete", "bash", "_apply", "_"]), \
                mock.patch.object(dp.sys, "stdout", fake), \
                mock.patch.object(dp, "preset_names", side_effect=OSError("boom")):
            dp.main()
        self.assertEqual(out.getvalue(), b"")

    def test_completion_scripts_have_unix_line_ends(self):
        for shell in dp.SHELLS:
            fake, out = self.byte_stdout()
            with mock.patch.object(dp.sys, "argv", ["x", "completion", shell]), \
                    mock.patch.object(dp.sys, "stdout", fake):
                dp.main()
            self.assertIn(b"__complete " + shell.encode(), out.getvalue())
            self.assertIn(b"discord-presets.exe", out.getvalue())  # Windows: both names
            self.assertNotIn(b"\r", out.getvalue())

    # --- folder per preset ----------------------------------------------------

    def test_save_writes_a_folder_with_real_image_files(self):
        dp.cmd_save("gaming", assume_yes=True)
        d = dp.PRESETS_DIR / "gaming"
        self.assertEqual(sorted(x.name for x in d.iterdir()),
                         ["avatar.gif", "banner.png", "preset.json", "raw.json"])
        on_disk = json.loads((d / "preset.json").read_text(encoding="utf-8"))
        self.assertEqual((on_disk["avatar"], on_disk["banner"]), ("avatar.gif", "banner.png"))
        self.assertNotIn("raw", on_disk)
        self.assertNotIn("base64", (d / "preset.json").read_text(encoding="utf-8"))
        self.assertTrue((d / "avatar.gif").read_bytes().startswith(b"GIF89a"))

    def test_old_single_file_presets_are_converted(self):
        dp.cmd_save("old", assume_yes=True)
        p = self.load("old")
        p["format"] = 1
        shutil.rmtree(dp.PRESETS_DIR / "old")
        (dp.PRESETS_DIR / "old.json").write_text(json.dumps(p), encoding="utf-8")
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual([d.name for d in dp.all_presets()], ["old"])
        self.assertIn("moved to its own folder", out.getvalue())
        self.assertFalse((dp.PRESETS_DIR / "old.json").exists())
        back = self.load("old")
        self.assertEqual((back["avatar"], back["banner"], back["raw"]),
                         (p["avatar"], p["banner"], p["raw"]))

    def test_old_file_left_alone_when_folder_exists(self):
        dp.cmd_save("dup", assume_yes=True)
        (dp.PRESETS_DIR / "dup.json").write_text(json.dumps({"format": 1}), encoding="utf-8")
        dp.all_presets()
        self.assertTrue((dp.PRESETS_DIR / "dup.json").exists())

    def test_missing_picture_is_an_error_not_a_removal(self):
        dp.cmd_save("pic", assume_yes=True)
        (dp.PRESETS_DIR / "pic" / "banner.png").unlink()
        with self.assertRaises(dp.ApiError):
            dp.cmd_apply("pic")
        self.assertEqual([c for c in self.api.calls if c[0] == "PATCH"], [])

    def test_picture_can_be_swapped_by_hand(self):
        dp.cmd_save("pic", assume_yes=True)
        d = dp.PRESETS_DIR / "pic"
        (d / "avatar.gif").unlink()
        (d / "avatar.png").write_bytes(b"\x89PNG fake")
        p = json.loads((d / "preset.json").read_text(encoding="utf-8"))
        p["avatar"] = "avatar.png"
        (d / "preset.json").write_text(json.dumps(p), encoding="utf-8")
        self.assertTrue(self.load("pic")["avatar"].startswith("data:image/png;base64,"))
        dp.write_preset(d, self.load("pic"))  # rewriting keeps just that one file
        self.assertEqual(sorted(x.name for x in d.glob("avatar.*")), ["avatar.png"])

    def test_delete_keeps_files_you_added(self):
        dp.cmd_save("mine", assume_yes=True)
        (dp.PRESETS_DIR / "mine" / "notes.txt").write_text("hi", encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            dp.cmd_delete("mine", assume_yes=True)
        self.assertEqual([x.name for x in (dp.PRESETS_DIR / "mine").iterdir()], ["notes.txt"])
        self.assertEqual(dp.all_presets(), [])

    def test_version_flags(self):
        for flag in ("-v", "--version"):
            out = io.StringIO()
            with mock.patch.object(sys, "argv", ["discord-presets", flag]), \
                    redirect_stdout(out), self.assertRaises(SystemExit):
                dp.main()
            self.assertIn(dp.__version__, out.getvalue())

    def test_unreadable_config_is_ignored(self):
        dp.CONFIG_FILE.parent.mkdir(parents=True)
        dp.CONFIG_FILE.write_text("{not json", encoding="utf-8")
        self.assertEqual(dp.resolve_presets_dir()[1], "default")


if __name__ == "__main__":
    unittest.main()
