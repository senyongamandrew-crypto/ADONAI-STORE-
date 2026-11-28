"use strict";
/* Adonai AI Team — the fourth application.
   Drives the real ai-team.html + js/ai-team.js against an in-memory API
   that mirrors ai_team.py's rules, proving the manager journey:
     bootstrap (5 agents + KPIs + channels) -> open an agent -> brief it ->
     receive a data-grounded reply -> socials connect/draft/queue ->
     goal save -> engine settings, plus safe markdown and view routing. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { JSDOM } = require("jsdom");
const css = require("css-tree");

const source = name => fs.readFileSync(path.join(__dirname, "..", name), "utf8");
const settle = async (times = 8) => { for (let i = 0; i < times; i++) await new Promise(r => setTimeout(r, 0)); };

function response(status, data) {
  return Promise.resolve({ status, ok: status >= 200 && status < 300, json: () => Promise.resolve(data) });
}

function fixture(options) {
  options = options || {};
  const dom = new JSDOM(source("ai-team.html"), {
    url: options.url || "https://store.example/ai-team",
    runScripts: "outside-only", pretendToBeVisual: true
  });
  const win = dom.window;

  const db = {
    goal: { label: "Monthly sales target", target_ugx: 5000000, deadline: "2026-12", notes: "" },
    channels: [
      { id: "whatsapp", name: "WhatsApp Business", emoji: "🟢", hint: "Cloud API", connected: false, handle: "", has_credential: false },
      { id: "instagram", name: "Instagram", emoji: "📸", hint: "Graph API", connected: true, handle: "@adonaithrift", has_credential: false },
      { id: "tiktok", name: "TikTok", emoji: "🎵", hint: "handle", connected: false, handle: "", has_credential: false },
      { id: "facebook", name: "Facebook Page", emoji: "🔵", hint: "Graph", connected: false, handle: "", has_credential: false },
      { id: "x", name: "X (Twitter)", emoji: "✖", hint: "handle", connected: false, handle: "", has_credential: false }
    ],
    agents: [
      { id: "aria", name: "Aria", role: "Brand & Marketing Director", emoji: "🎨", accent: "#8B5CF6", mission: "Guards the Adonai voice.", suggestions: ["Plan a 7-day content calendar"] },
      { id: "bruno", name: "Bruno", role: "Advertising Manager", emoji: "📣", accent: "#F59E0B", mission: "Plans paid campaigns.", suggestions: ["Design a TikTok ad campaign"] },
      { id: "chika", name: "Chika", role: "Customer Response Lead", emoji: "💬", accent: "#10B981", mission: "Drafts customer replies.", suggestions: ["Draft a reply: sizing question"] },
      { id: "dala", name: "Dala", role: "Research Analyst", emoji: "🔍", accent: "#06B6D4", mission: "Researches the business.", suggestions: ["Research the Kampala thrift market"] },
      { id: "eli", name: "Eli", role: "Strategy Analyst", emoji: "🎯", accent: "#EF4444", mission: "Measures progress to goal.", suggestions: ["Are we on track?"] }
    ],
    kpis: { revenue: 2450000, prev_revenue: 2100000, growth_pct: 16.7, orders: 31, aov: 79032,
            mtd_revenue: 1800000, gross_margin_pct: 47.2, marketing_spend: 120000,
            marketing_ratio_pct: 4.9, customers_identified: 24, repeat_rate: 21.0 },
    stock: { in_stock_pieces: 210, stock_units: 260, aging_60d_items: 18, low_stock_items: 9,
             new_intakes_30d: 34, missing_cost: 3, missing_photo: 12 },
    posts: [],
    conversations: [],
    messages: {},
    settings: { provider: "", model: "", mode: "rules", key_set: false, key_source: "" },
    calls: [],
    nextId: 1
  };

  const bootstrap = () => ({
    ok: true, agents: db.agents, channels: db.channels, goal: db.goal,
    kpis: db.kpis, stock: db.stock,
    llm: { provider: db.settings.provider, model: db.settings.model, mode: db.settings.mode, key_set: db.settings.key_set },
    server_time: new Date().toISOString()
  });

  win.fetch = (url, opts) => {
    opts = opts || {};
    const p = new URL(url, "https://store.example").pathname;
    const method = opts.method || "GET";
    const body = opts.body ? JSON.parse(opts.body) : {};
    db.calls.push({ path: p, method, body });

    if (p === "/api/ai/bootstrap" && method === "GET") return response(200, bootstrap());
    if (p === "/api/ai/context" && method === "GET") {
      return response(200, { ok: true, context: { kpis: db.kpis, stock: db.stock, goal: db.goal, socials: db.channels } });
    }
    if (p === "/api/ai/agents/run" && method === "POST") {
      if (body.agent === "<script>alert(1)</script>") return response(400, { ok: false, error: "Unknown agent" });
      const convId = body.conversation_id || "CONV-" + (db.nextId++);
      const reply = "**Live numbers:** UGX " + db.kpis.revenue + " revenue, margin " +
        db.kpis.gross_margin_pct + "%. <img src=x onerror=alert(1)> plain text check.\n\n" +
        "- move 1\n- move 2\n";
      db.messages[convId] = (db.messages[convId] || []).concat(
        [{ role: "user", content: body.message }, { role: "assistant", content: reply, mode: "rules" }]);
      if (!db.conversations.find(c => c.id === convId)) {
        db.conversations.unshift({ id: convId, agent_id: body.agent, title: body.message.slice(0, 40), message_count: 2 });
      }
      return response(200, { ok: true, agent: body.agent, conversation_id: convId, reply, mode: "rules", title: "t" });
    }
    if (p === "/api/ai/conversations" && method === "GET") {
      return response(200, { ok: true, conversations: db.conversations });
    }
    if (/^\/api\/ai\/conversations\/[^/]+$/.test(p) && method === "GET") {
      const id = p.split("/").pop();
      const msgs = db.messages[id];
      if (!msgs) return response(404, { ok: false, error: "Conversation not found" });
      return response(200, { ok: true, conversation: { id }, messages: msgs });
    }
    if (p === "/api/ai/socials/connect" && method === "POST") {
      const ch = db.channels.find(c => c.id === body.platform);
      if (!ch) return response(400, { ok: false, error: "Unknown platform" });
      if (!String(body.handle || "").trim()) return response(400, { ok: false, error: "handle required" });
      ch.connected = true; ch.handle = body.handle;
      return response(200, { ok: true, channels: db.channels });
    }
    if (p === "/api/ai/socials/disconnect" && method === "POST") {
      const ch = db.channels.find(c => c.id === body.platform);
      if (ch) { ch.connected = false; ch.handle = ""; }
      return response(200, { ok: true, channels: db.channels });
    }
    if (p === "/api/ai/posts" && method === "GET") return response(200, { ok: true, posts: db.posts });
    if (p === "/api/ai/posts" && method === "POST") {
      if (!Array.isArray(body.platforms) || !body.platforms.length) return response(400, { ok: false, error: "Choose at least one platform" });
      if (!String(body.content || "").trim()) return response(400, { ok: false, error: "content required" });
      const post = { id: "POST-" + (db.nextId++), platforms: body.platforms, content: body.content,
                     status: body.status || "draft", result_notes: "", scheduled_at: body.scheduled_at || null };
      db.posts.unshift(post);
      return response(200, { ok: true, post });
    }
    if (p === "/api/ai/posts/draft" && method === "POST") {
      return response(200, { ok: true, mode: "rules", content: "Adonai weekend denim drop ✨ #AdonaiThrift", conversation_id: "" });
    }
    if (/^\/api\/ai\/posts\/[^/]+\/publish$/.test(p) && method === "POST") {
      const post = db.posts.find(x => x.id === p.split("/")[4]);
      post.status = "needs_manual";
      post.result_notes = "tiktok: direct publishing not available — copy and post from the app.";
      return response(200, { ok: true, post });
    }
    if (p === "/api/ai/goal" && method === "POST") {
      db.goal = Object.assign({}, db.goal, body);
      return response(200, { ok: true, goal: db.goal });
    }
    if (p === "/api/ai/settings" && method === "GET") return response(200, Object.assign({ ok: true }, db.settings));
    if (p === "/api/ai/settings" && method === "POST") {
      db.settings = { provider: body.provider || "", model: body.model || "",
                      mode: body.provider ? "llm" : "rules", key_set: !!body.api_key || db.settings.key_set,
                      key_source: "settings" };
      return response(200, { ok: true, provider: db.settings.provider, model: db.settings.model,
                             mode: db.settings.mode, key_set: db.settings.key_set });
    }
    return response(404, { ok: false, error: "API route not found " + p });
  };

  // Browser APIs jsdom lacks.
  win.prompt = () => "@newhandle";
  win.HTMLElement.prototype.scrollIntoView = function () {};

  win.eval(source("js/ai-team.js"));
  return { win, db, dom };
}

async function boot(options) {
  const f = fixture(options);
  await settle();
  return f;
}

(async () => {
  /* ---------------- bootstrap renders the team ---------------- */
  {
    const { win, db } = await boot();
    const cards = win.document.querySelectorAll(".ai-agent-card");
    assert.equal(cards.length, 5, "five agent cards");
    assert.match(cards[0].textContent, /Aria/);
    assert.match(win.document.getElementById("teamKpis").textContent, /2\.5M|2,450,000|UGX/);
    assert.equal(win.document.getElementById("aiModePill").textContent, "rules");
    // channels render with connection state
    const connected = win.document.querySelectorAll(".ai-channel.on");
    assert.equal(connected.length, 1, "instagram pre-connected");
    // goal board prefilled from bootstrap
    assert.match(win.document.getElementById("goalTarget").textContent, /5,000,000/);
    console.log("  ✓ bootstrap renders five agents, KPIs, channels, goal");
  }

  /* ---------------- agent chat round trip ---------------- */
  {
    const { win, db } = await boot();
    win.document.querySelectorAll(".ai-agent-card")[4].dispatchEvent(new win.Event("click", { bubbles: true }));
    await settle();
    assert.equal(win.document.getElementById("view-agent").hidden, false, "agent view open");
    assert.equal(win.document.getElementById("agentName").textContent, "Eli");
    const input = win.document.getElementById("agentInput");
    input.value = "Are we on track?";
    win.document.getElementById("agentForm").dispatchEvent(new win.Event("submit", { bubbles: true, cancelable: true }));
    await settle();
    const msgs = win.document.querySelectorAll("#agentMsgs .ai-msg");
    assert.ok(msgs.length >= 3, "intro + user + assistant");
    const last = msgs[msgs.length - 1];
    assert.match(last.textContent, /UGX 2450000|UGX 2,450,000/);
    assert.match(last.textContent, /rules mode/);
    // XSS: the <img onerror> in the reply must be escaped, not executed.
    assert.equal(win.document.querySelectorAll("#agentMsgs img").length, 0, "no raw img injected");
    assert.match(last.innerHTML, /&lt;img/);
    // conversation persisted for the thread strip
    assert.equal(db.conversations.length, 1);
    console.log("  ✓ agent brief → grounded reply, history saved, markdown escaped");
  }

  /* ---------------- view routing via tabs ---------------- */
  {
    const { win } = await boot();
    const tabs = win.document.querySelectorAll(".ai-tab");
    assert.equal(tabs.length, 4);
    tabs[1].dispatchEvent(new win.Event("click", { bubbles: true }));
    await settle();
    assert.equal(win.document.getElementById("view-socials").hidden, false);
    assert.equal(win.document.getElementById("view-team").hidden, true);
    tabs[3].dispatchEvent(new win.Event("click", { bubbles: true }));
    await settle();
    assert.equal(win.document.getElementById("view-settings").hidden, false);
    console.log("  ✓ tab routing switches views");
  }

  /* ---------------- socials: connect, draft, queue, honest publish ---------------- */
  {
    const { win, db } = await boot();
    win.document.querySelector('.ai-tab[data-tab="socials"]').dispatchEvent(new win.Event("click", { bubbles: true }));
    await settle();

    // Connect tiktok through the prompt-driven button.
    const tiktokCard = Array.from(win.document.querySelectorAll(".ai-channel"))
      .find(c => c.textContent.includes("TikTok"));
    tiktokCard.querySelector(".ai-ch-btn").dispatchEvent(new win.Event("click", { bubbles: true }));
    await settle();
    assert.equal(db.channels.find(c => c.id === "tiktok").connected, true);

    // Draft with Aria fills the copy box.
    win.document.getElementById("postBrief").value = "weekend denim sale";
    win.document.getElementById("postDraftBtn").dispatchEvent(new win.Event("click", { bubbles: true }));
    await settle();
    assert.match(win.document.getElementById("postContent").value, /denim/);

    // Save to queue.
    win.document.getElementById("postSaveBtn").dispatchEvent(new win.Event("click", { bubbles: true }));
    await settle();
    assert.equal(db.posts.length, 1);

    // Publish reports needs_manual (never fake success).
    const pub = win.document.querySelector(".ai-post .btn.lime");
    pub.dispatchEvent(new win.Event("click", { bubbles: true }));
    await settle();
    assert.equal(db.posts[0].status, "needs_manual");
    assert.match(win.document.querySelector(".ai-post .ai-status").textContent, /manual/i);
    console.log("  ✓ socials connect → AI draft → queue → honest publish status");
  }

  /* ---------------- goal save ---------------- */
  {
    const { win, db } = await boot();
    win.document.querySelector('.ai-tab[data-tab="goal"]').dispatchEvent(new win.Event("click", { bubbles: true }));
    await settle();
    win.document.getElementById("goalTargetInput").value = "7500000";
    win.document.getElementById("goalForm").dispatchEvent(new win.Event("submit", { bubbles: true, cancelable: true }));
    await settle();
    assert.equal(db.goal.target_ugx, 7500000);
    assert.match(win.document.getElementById("goalTarget").textContent, /7,500,000/);
    console.log("  ✓ goal board saves and re-renders the target");
  }

  /* ---------------- settings + engine pill ---------------- */
  {
    const { win, db } = await boot();
    win.document.querySelector('.ai-tab[data-tab="settings"]').dispatchEvent(new win.Event("click", { bubbles: true }));
    await settle();
    win.document.getElementById("setProvider").value = "openai";
    win.document.getElementById("setModel").value = "gpt-4o-mini";
    win.document.getElementById("setKey").value = "sk-test-123";
    win.document.getElementById("setSave").dispatchEvent(new win.Event("click", { bubbles: true }));
    await settle();
    assert.equal(db.settings.mode, "llm");
    assert.equal(win.document.getElementById("aiModePill").textContent, "llm");
    assert.equal(win.document.getElementById("setKey").value, "", "key field cleared after save");
    assert.ok(!win.document.body.innerHTML.includes("sk-test-123"), "key never rendered into the page");
    console.log("  ✓ engine settings switch the pill to llm and clear the key field");
  }

  /* ---------------- offline handling ---------------- */
  {
    const dom = new JSDOM(source("ai-team.html"), { url: "https://store.example/ai-team", runScripts: "outside-only", pretendToBeVisual: true });
    const win = dom.window;
    win.fetch = () => Promise.reject(new Error("network down"));
    win.HTMLElement.prototype.scrollIntoView = function () {};
    win.eval(source("js/ai-team.js"));
    await settle(10);
    assert.equal(win.document.getElementById("aiModePill").textContent, "offline");
    assert.match(win.document.getElementById("aiModePill").className, /err/);
    console.log("  ✓ offline server marks the app offline instead of hanging");
  }

  /* ---------------- CSS parses ---------------- */
  {
    const ast = css.parse(source("css/ai-team.css"));
    assert.ok(ast.type === "StyleSheet");
    console.log("  ✓ css/ai-team.css parses cleanly");
  }

  console.log("\nAll Adonai AI Team frontend tests passed.");
  process.exit(0);
})().catch(err => {
  console.error(err);
  process.exit(1);
});
