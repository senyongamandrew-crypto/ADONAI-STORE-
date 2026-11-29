"""Adonai AI Team must be downloadable as its own APK — never as the POS,
delivery, or the Admin Suite.

These are content/config regressions for the separate AI Team build
(com.adonaithrift.aiteam / dist/adonai-ai-team.apk), not a claim that a
synthetic ZIP is a compiled APK. Gradle compilation, signing and badging of
the real APKs are verified in CI by scripts/verify-ai-apk.py.
"""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SPEC = spec_from_file_location("ai_team_apk_verifier", ROOT / "scripts" / "verify-ai-apk.py")
VERIFY = module_from_spec(SPEC)
SPEC.loader.exec_module(VERIFY)


def source(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


class AITeamApkContentTests(unittest.TestCase):
    def make_fixture(self, corrupt_asset=None, extra_asset=None, index_html=None):
        temporary = tempfile.TemporaryDirectory(prefix="adonai-ai-team-apk-content-")
        self.addCleanup(temporary.cleanup)
        target = Path(temporary.name) / "synthetic-ai-team-content.zip"
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name in ["AndroidManifest.xml", "resources.arsc"]:
                archive.writestr(name, b"not compiled")
            archive.writestr("classes.dex", b" ".join(VERIFY.CLASSES))
            for asset in VERIFY.ASSETS:
                archive.writestr("assets/public/" + asset,
                                 b"stale" if corrupt_asset == asset else (ROOT / asset).read_bytes())
            archive.writestr(
                "assets/public/index.html",
                index_html if index_html is not None
                else b"<!DOCTYPE html><html><head><meta http-equiv=\"refresh\" content=\"0; url=ai-team.html\"></head></html>")
            if extra_asset:
                archive.writestr("assets/public/" + extra_asset, b"must not ride along")
        return target

    def test_agent_console_assets_must_match_current_source(self):
        VERIFY.content_checks(self.make_fixture())
        with self.assertRaisesRegex(ValueError, "stale or changed UI asset"):
            VERIFY.content_checks(self.make_fixture(corrupt_asset="js/ai-team.js"))

    def test_pos_delivery_and_admin_pages_cannot_ride_inside_the_ai_apk(self):
        for leaked in ("pos.html", "admin.html", "delivery.html"):
            with self.assertRaisesRegex(ValueError, "must not contain POS/delivery/admin asset"):
                VERIFY.content_checks(self.make_fixture(extra_asset=leaked))

    def test_entry_page_must_open_the_agent_console(self):
        wrong = b"<!DOCTYPE html><html><head><meta http-equiv=\"refresh\" content=\"0; url=pos.html\"></head></html>"
        with self.assertRaisesRegex(ValueError, "must open ai-team.html"):
            VERIFY.content_checks(self.make_fixture(index_html=wrong))


class SeparateAppIdentityTests(unittest.TestCase):
    def test_gradle_has_three_distinct_application_ids(self):
        gradle = source("android/app/build.gradle")
        self.assertIn("com.adonaithrift.pos", gradle)
        self.assertIn("com.adonaithrift.delivery", gradle)
        self.assertIn("com.adonaithrift.aiteam", gradle)
        self.assertIn("com.adonaithrift.aiteam.preview", gradle)
        self.assertIn("aiTeamBuild", gradle)
        self.assertIn("ADONAI_APP_TARGET", gradle)

    def test_ai_team_label_and_icon_are_never_the_other_apps(self):
        gradle = source("android/app/build.gradle")
        self.assertIn('"Adonai AI Team"', gradle)
        self.assertIn("@mipmap/ic_launcher_ai", gradle)
        self.assertIn("@mipmap/ic_launcher_ai_round", gradle)

    def test_native_shell_opens_the_agent_console_for_the_ai_target(self):
        activity = source("android/app/src/main/java/com/adonaithrift/pos/MainActivity.java")
        self.assertIn("AI_TEAM_URL", activity)
        self.assertIn("BuildConfig.AI_TEAM_APP", activity)
        self.assertIn("/assets/public/ai-team.html", activity)

    def test_bundle_is_agent_console_only_and_redirects_to_it(self):
        bundler = source("scripts/bundle-ai.js")
        self.assertIn("'ai-team.html'", bundler)
        self.assertIn("url=ai-team.html", bundler)
        for other in ("'pos.html'", "'admin.html'", "'app.js'", "'delivery.html'"):
            self.assertNotIn(other, bundler,
                             f"AI Team bundle must not package {other}")
        # A shared, uncleaned assets folder is how other pages would leak in.
        self.assertIn("rmSync", bundler)

    def test_builder_writes_a_distinct_ai_filename(self):
        builder = source("scripts/build-pos-apk.js")
        self.assertIn("outputBase: 'adonai-ai-team'", builder)
        self.assertIn("target: 'ai'", source("scripts/build-ai-apk.js"))
        self.assertIn("bundleAiTeam", builder)

    def test_ai_app_defaults_to_live_server_inside_the_apk(self):
        app = source("js/ai-team.js")
        self.assertIn("appassets.androidplatform.net", app)
        self.assertIn("https://www.adonaithrift-store.online", app)

    def test_server_routes_ai_team_page_and_download(self):
        serve = source("serve.py")
        self.assertIn('"/ai-team": "ai-team.html"', serve)
        self.assertIn('"/manifest-ai.json": "manifest-ai.json"', serve)
        self.assertIn('"/download/ai-apk": "dist/adonai-ai-team.apk"', serve)
        # Downloads must never resolve to another app's file.
        self.assertNotIn('"adonai-pos-v2.apk"', serve.split('"/download/ai-apk"')[1][:120])
        self.assertNotIn('"adonai-delivery.apk"', serve.split('"/download/ai-apk"')[1][:120])

    def test_api_dispatches_the_ai_namespace_to_the_team_module(self):
        api_src = source("api.py")
        self.assertIn("import ai_team", api_src)
        self.assertIn('clean_path.startswith("/api/ai/")', api_src)
        self.assertIn("ai_team.route_request", api_src)

    def test_agents_cover_the_requested_team(self):
        team = source("ai_team.py")
        for agent in ["aria", "bruno", "chika", "dala", "eli"]:
            self.assertIn(f'"{agent}"', team)
        for domain in ["Brand & Marketing", "Advertising", "Customer Response",
                       "Research Analyst", "Strategy Analyst"]:
            self.assertIn(domain, team)


if __name__ == "__main__":
    unittest.main()
