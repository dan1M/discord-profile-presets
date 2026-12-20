"""
Offline tests: the Discord API is mocked, no token or network needed.
Run with:  python -m unittest discover tests
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import discord_presets as dp  # noqa: E402

ME = {"id": "1", "username": "user", "global_name": "Dan", "avatar": "a_abc", "bio": "old"}
PROFILE = {"user_profile": {"bio": "my bio", "pronouns": "he/him", "banner": "bn",
                            "accent_color": 16711680, "theme_colors": [1234567, 7654321]}}


class FakeApi:
    def __init__(self):
        self.calls = []

    def __call__(self, method, url, token=None, body=None, raw=False):
        path = url.replace(dp.API, "")
        self.calls.append((method, path, body))
        if raw:
            return b"GIF89a" + b"x" * 100
        if method == "GET" and path == "/users/@me":
            return ME
        if method == "GET" and path.endswith("/profile"):
            return PROFILE
        return {}

    def patches(self, path):
        return [body for m, p, body in self.calls if m == "PATCH" and p == path]


class PresetTests(unittest.TestCase):
    def setUp(self):
        self.api = FakeApi()
        self._orig = (dp.request, dp.PRESETS_DIR, dp._token)
        dp.request = self.api
        dp._token = "fake-token"
        dp.PRESETS_DIR = Path(tempfile.mkdtemp())

    def tearDown(self):
        dp.request, dp.PRESETS_DIR, dp._token = self._orig

    def load(self, name):
        return json.loads((dp.PRESETS_DIR / f"{name}.json").read_text(encoding="utf-8"))

    def test_save_without_bio_by_default(self):
        dp.cmd_save("gaming", assume_yes=True)
        p = self.load("gaming")
        self.assertNotIn("bio", p)
        self.assertEqual(p["global_name"], "Dan")
        self.assertEqual(p["format"], dp.FORMAT_VERSION)
        self.assertTrue(p["avatar"].startswith("data:image/gif;base64,"))
        self.assertTrue(p["banner"].startswith("data:image/png;base64,"))

    def test_save_with_bio(self):
        dp.cmd_save("gaming", with_bio=True, assume_yes=True)
        self.assertEqual(self.load("gaming")["bio"], "my bio")

    def test_apply_leaves_bio_alone_when_not_saved(self):
        dp.cmd_save("chill", assume_yes=True)
        self.api.calls.clear()
        dp.cmd_apply("chill")
        body = self.api.patches("/users/@me/profile")[0]
        self.assertNotIn("bio", body)
        self.assertEqual(body["pronouns"], "he/him")

    def test_apply_sets_bio_when_saved(self):
        dp.cmd_save("chill", with_bio=True, assume_yes=True)
        self.api.calls.clear()
        dp.cmd_apply("chill")
        self.assertEqual(self.api.patches("/users/@me/profile")[0]["bio"], "my bio")

    def test_apply_no_avatar_no_banner(self):
        dp.cmd_save("chill", assume_yes=True)
        self.api.calls.clear()
        dp.cmd_apply("chill", no_avatar=True, no_banner=True)
        self.assertNotIn("avatar", self.api.patches("/users/@me")[0])
        self.assertNotIn("banner", self.api.patches("/users/@me/profile")[0])

    def test_preset_name_is_sanitized(self):
        self.assertEqual(dp.preset_file("../my preset!").name, "my preset.json")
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


if __name__ == "__main__":
    unittest.main()
