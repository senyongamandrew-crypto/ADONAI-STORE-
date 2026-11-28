"""Adonai AI Team API regressions — agents, goal, socials, post queue.

All writes use an isolated temporary DB. Proves the five-agent surface
(brand marketing, advertising, customer response, research, strategy)
answers from live store data with no LLM key configured, and that the
social queue never fakes a publish.

Run: .venv/bin/python -m unittest discover -s tests -p test_ai_team_api.py -v
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
_TEMP = tempfile.TemporaryDirectory(prefix="adonai-ai-team-tests-")
TEST_DATABASE_URL = "sqlite:///" + str(Path(_TEMP.name) / "ai_team.db")
os.environ.update({
    "DATABASE_URL": TEST_DATABASE_URL,
    "ADONAI_REQUIRE_STAFF_AUTH": "0",
    "ADONAI_RATE_LIMIT_DISABLED": "1",
    "ADONAI_SEED_DEMO_CATALOG": "0",
    "ADONAI_SEED_DEMO_USERS": "0",
})
from database import get_db
from db_init import init_db
from models import AIAgentConversation, AIAgentMessage, AISocialPost, StoreSetting
import api
import ai_team


class AITeamApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not init_db():
            raise RuntimeError("Isolated AI Team schema failed to initialize")

    def setUp(self):
        with get_db() as session:
            session.query(AIAgentMessage).delete()
            session.query(AIAgentConversation).delete()
            session.query(AISocialPost).delete()
            session.query(StoreSetting).filter(
                StoreSetting.key.in_([
                    "ai_goal", "ai_social_accounts", "ai_social_creds",
                    "ai_llm_provider", "ai_llm_model", "ai_llm_api_key",
                ])
            ).delete(synchronize_session=False)

    def request(self, method, path, body=None, headers=None, query=None):
        url = urlsplit(path)
        status, _, response = api.handle_api_request(
            method, url.path, parse_qs(url.query) if query is None else query,
            json.dumps(body).encode() if body is not None else b"",
            headers=headers or {}, client_addr="127.0.0.1")
        return status, json.loads(response)

    # ----------------------------- bootstrap ------------------------------
    def test_bootstrap_lists_all_five_agents(self):
        status, data = self.request("GET", "/api/ai/bootstrap")
        self.assertEqual(status, 200, data)
        ids = [a["id"] for a in data["agents"]]
        self.assertEqual(ids, ["aria", "bruno", "chika", "dala", "eli"])
        for agent in data["agents"]:
            self.assertTrue(agent["mission"])
            self.assertTrue(agent["suggestions"])
        self.assertEqual(data["llm"]["mode"], "rules")  # no key configured
        self.assertEqual(len(data["channels"]), 5)

    def test_unknown_route_is_404(self):
        status, data = self.request("GET", "/api/ai/nope")
        self.assertEqual(status, 404, data)

    # ------------------------------ agents -------------------------------
    def test_unknown_agent_is_rejected(self):
        status, data = self.request("POST", "/api/ai/agents/run",
                                    {"agent": "hal9000", "message": "hello"})
        self.assertEqual(status, 400, data)

    def test_empty_message_is_rejected(self):
        status, data = self.request("POST", "/api/ai/agents/run",
                                    {"agent": "eli", "message": "   "})
        self.assertEqual(status, 400, data)

    def test_every_agent_runs_in_rules_mode_and_persists_history(self):
        for agent_id in ["aria", "bruno", "chika", "dala", "eli"]:
            status, data = self.request("POST", "/api/ai/agents/run",
                                        {"agent": agent_id, "message": "Do your best work"})
            self.assertEqual(status, 200, (agent_id, data))
            self.assertEqual(data["mode"], "rules")
            self.assertGreater(len(data["reply"]), 200, agent_id)
            self.assertTrue(data["conversation_id"].startswith("CONV-"))

        status, data = self.request("GET", "/api/ai/conversations")
        self.assertEqual(status, 200, data)
        self.assertEqual(len(data["conversations"]), 5)

        conv_id = data["conversations"][0]["id"]
        status, data = self.request("GET", f"/api/ai/conversations/{conv_id}")
        self.assertEqual(status, 200, data)
        self.assertEqual(len(data["messages"]), 2)
        self.assertEqual(data["messages"][0]["role"], "user")
        self.assertEqual(data["messages"][1]["role"], "assistant")

    def test_second_turn_reuses_the_conversation(self):
        status, data = self.request("POST", "/api/ai/agents/run",
                                    {"agent": "chika", "message": "Do you deliver to Mukono?"})
        conv_id = data["conversation_id"]
        status, data = self.request("POST", "/api/ai/agents/run",
                                    {"agent": "chika", "message": "And on Saturdays?",
                                     "conversation_id": conv_id})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["conversation_id"], conv_id)
        status, data = self.request("GET", f"/api/ai/conversations/{conv_id}")
        self.assertEqual(len(data["messages"]), 4)

    def test_rules_replies_are_grounded_in_store_numbers(self):
        status, data = self.request("POST", "/api/ai/agents/run",
                                    {"agent": "eli", "message": "Strategy check"})
        self.assertIn("UGX", data["reply"])
        self.assertIn("margin", data["reply"].lower())

    def test_conversation_delete(self):
        status, data = self.request("POST", "/api/ai/agents/run",
                                    {"agent": "aria", "message": "Delete me later"})
        conv_id = data["conversation_id"]
        status, data = self.request("DELETE", f"/api/ai/conversations/{conv_id}")
        self.assertEqual(status, 200, data)
        status, data = self.request("GET", f"/api/ai/conversations/{conv_id}")
        self.assertEqual(status, 404, data)

    # ------------------------------- goal --------------------------------
    def test_goal_roundtrip_and_validation(self):
        status, data = self.request("POST", "/api/ai/goal", {
            "label": "Monthly sales target",
            "target_ugx": 5000000,
            "deadline": "2026-12",
            "notes": "Beat November",
        })
        self.assertEqual(status, 200, data)
        self.assertEqual(data["goal"]["target_ugx"], 5000000)

        status, data = self.request("GET", "/api/ai/goal")
        self.assertEqual(data["goal"]["deadline"], "2026-12")

        status, data = self.request("POST", "/api/ai/goal", {"deadline": "next week"})
        self.assertEqual(status, 400, data)

    # ------------------------------ settings -----------------------------
    def test_llm_settings_mask_the_key(self):
        status, data = self.request("POST", "/api/ai/settings", {
            "provider": "openai", "model": "gpt-4o-mini", "api_key": "sk-secret-123",
        })
        self.assertEqual(status, 200, data)
        self.assertNotIn("sk-secret-123", json.dumps(data))
        self.assertTrue(data["key_set"])

        status, data = self.request("GET", "/api/ai/settings")
        self.assertEqual(status, 200, data)
        self.assertNotIn("sk-secret-123", json.dumps(data))
        self.assertEqual(data["provider"], "openai")
        self.assertEqual(data["mode"], "llm")

    def test_invalid_provider_is_rejected(self):
        status, data = self.request("POST", "/api/ai/settings", {"provider": "skynet"})
        self.assertEqual(status, 400, data)

    # ------------------------------ socials ------------------------------
    def test_connect_and_disconnect_channel(self):
        status, data = self.request("POST", "/api/ai/socials/connect",
                                    {"platform": "tiktok", "handle": "@adonaithrift"})
        self.assertEqual(status, 200, data)
        connected = [c["id"] for c in data["channels"] if c["connected"]]
        self.assertEqual(connected, ["tiktok"])

        status, data = self.request("POST", "/api/ai/socials/disconnect",
                                    {"platform": "tiktok"})
        connected = [c["id"] for c in data["channels"] if c["connected"]]
        self.assertEqual(connected, [])

    def test_connect_rejects_unknown_platform_and_blank_handle(self):
        status, data = self.request("POST", "/api/ai/socials/connect",
                                    {"platform": "myspace", "handle": "x"})
        self.assertEqual(status, 400, data)
        status, data = self.request("POST", "/api/ai/socials/connect",
                                    {"platform": "tiktok", "handle": "  "})
        self.assertEqual(status, 400, data)

    # ---------------------------- post queue -----------------------------
    def test_post_requires_platforms_and_content(self):
        status, data = self.request("POST", "/api/ai/posts",
                                    {"content": "hi", "platforms": []})
        self.assertEqual(status, 400, data)
        status, data = self.request("POST", "/api/ai/posts",
                                    {"content": "", "platforms": ["tiktok"]})
        self.assertEqual(status, 400, data)

    def test_post_create_publish_honestly_reports_manual_channels(self):
        status, data = self.request("POST", "/api/ai/posts", {
            "content": "Weekend denim drop 🧵", "platforms": ["tiktok"], "status": "draft",
        })
        self.assertEqual(status, 200, data)
        post_id = data["post"]["id"]
        self.assertEqual(data["post"]["status"], "draft")

        status, data = self.request("POST", f"/api/ai/posts/{post_id}/publish", {})
        self.assertEqual(status, 200, data)
        # Without credentials the queue must say so — never claim "published".
        self.assertEqual(data["post"]["status"], "needs_manual")
        self.assertIn("not available", data["post"]["result_notes"])

        status, data = self.request("POST", f"/api/ai/posts/{post_id}/delete", {})
        self.assertEqual(status, 200, data)
        status, data = self.request("GET", "/api/ai/posts")
        self.assertEqual(data["posts"], [])

    def test_ai_draft_returns_post_copy_not_a_plan(self):
        status, data = self.request("POST", "/api/ai/posts/draft",
                                    {"brief": "flash sale on denim", "platform": "instagram"})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["mode"], "rules")
        self.assertIn("Adonai", data["content"])
        self.assertNotIn("## ", data["content"])  # copy, not a markdown plan

    def test_scheduled_post_validates_timestamp(self):
        status, data = self.request("POST", "/api/ai/posts", {
            "content": "later", "platforms": ["whatsapp"],
            "status": "scheduled", "scheduled_at": "not-a-date",
        })
        self.assertEqual(status, 400, data)

    # ----------------------------- context -------------------------------
    def test_context_carries_live_kpis_and_stock(self):
        status, data = self.request("GET", "/api/ai/context")
        self.assertEqual(status, 200, data)
        ctx = data["context"]
        for key in ["revenue", "orders", "aov", "mtd_revenue", "repeat_rate"]:
            self.assertIn(key, ctx["kpis"])
        for key in ["in_stock_pieces", "aging_60d_items", "missing_cost"]:
            self.assertIn(key, ctx["stock"])
        self.assertIn("goal", ctx)


if __name__ == "__main__":
    unittest.main()
