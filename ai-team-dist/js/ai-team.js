/* ==========================================================================
   Adonai AI Team — agent console (web + Android WebView)
   Five agents over the live store system: Aria (brand), Bruno (ads),
   Chika (customer response), Dala (research), Eli (strategy), plus the
   socials hub and the targeted-goal board.
   ========================================================================== */
(function () {
  "use strict";

  var LIVE_STORE_ORIGIN = "https://www.adonaithrift-store.online";
  var STORE_KEY = "adonai-ai-server";
  var STATE_KEY = "adonai-ai-state";

  /* ------------------------------------------------------------- helpers */
  function $(id) { return document.getElementById(id); }
  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }
  function readJSON(key, fallback) {
    try { return JSON.parse(localStorage.getItem(key) || "null") || fallback; }
    catch (_) { return fallback; }
  }
  function writeJSON(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch (_) {}
  }

  function defaultBase() {
    return location.hostname === "appassets.androidplatform.net"
      ? LIVE_STORE_ORIGIN : location.origin;
  }
  function sanitizeBase(base) {
    return typeof base === "string" && base.indexOf("appassets.androidplatform.net") !== -1
      ? defaultBase() : base;
  }
  function apiBase() {
    var saved = sanitizeBase(localStorage.getItem(STORE_KEY) || "");
    return saved || defaultBase();
  }

  function api(path, options) {
    options = options || {};
    var opts = {
      method: options.method || "GET",
      headers: { "Content-Type": "application/json" },
      body: options.body != null ? JSON.stringify(options.body) : undefined
    };
    return fetch(apiBase() + path, opts).then(function (resp) {
      return resp.json().catch(function () { return {}; }).then(function (data) {
        if (!resp.ok || data.ok === false) {
          var err = new Error(data.error || ("Request failed (" + resp.status + ")"));
          err.status = resp.status;
          throw err;
        }
        return data;
      });
    });
  }

  var toastTimer = null;
  function toast(message, isError) {
    var node = $("aiToast");
    node.textContent = message;
    node.classList.toggle("err", !!isError);
    node.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { node.hidden = true; }, 3200);
  }

  function ugx(value) {
    var n = Number(value || 0);
    if (n >= 1000000) return "UGX " + (n / 1000000).toFixed(n % 1000000 ? 1 : 0) + "M";
    if (n >= 1000) return "UGX " + Math.round(n / 1000) + "K";
    return "UGX " + n;
  }
  function ugxFull(value) {
    return "UGX " + Number(value || 0).toLocaleString("en-UG");
  }

  /* -------------------------------------------- minimal safe markdown ---- */
  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function inlineMd(s) {
    return esc(s)
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>")
      .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g,
        '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  }
  function renderMarkdown(src) {
    var lines = String(src || "").split("\n");
    var out = [];
    var listType = null;
    var inCode = false;
    var codeBuf = [];
    var tableBuf = null;

    function closeList() {
      if (listType) { out.push("</" + listType + ">"); listType = null; }
    }
    function flushTable() {
      if (!tableBuf) return;
      var rows = tableBuf;
      var html = "<table>";
      rows.forEach(function (row, i) {
        var tag = i === 0 ? "th" : "td";
        html += "<tr>" + row.map(function (c) { return "<" + tag + ">" + inlineMd(c) + "</" + tag + ">"; }).join("") + "</tr>";
      });
      html += "</table>";
      out.push(html);
      tableBuf = null;
    }

    lines.forEach(function (line) {
      if (line.trim().indexOf("```") === 0) {
        if (inCode) { out.push("<pre><code>" + esc(codeBuf.join("\n")) + "</code></pre>"); codeBuf = []; inCode = false; }
        else { closeList(); flushTable(); inCode = true; }
        return;
      }
      if (inCode) { codeBuf.push(line); return; }

      var t = line.trim();
      if (/^\|.*\|$/.test(t)) {
        closeList();
        var cells = t.slice(1, -1).split("|").map(function (c) { return c.trim(); });
        if (/^[\s:-]+$/.test(cells.join(""))) return; // separator row
        tableBuf = tableBuf || [];
        tableBuf.push(cells);
        return;
      } else { flushTable(); }

      if (!t) { closeList(); return; }
      if (/^(-{3,}|\*{3,})$/.test(t)) { closeList(); out.push("<hr>"); return; }
      var h = t.match(/^(#{1,4})\s+(.*)$/);
      if (h) { closeList(); out.push("<h" + h[1].length + ">" + inlineMd(h[2]) + "</h" + h[1].length + ">"); return; }
      if (/^>\s?/.test(t)) { closeList(); out.push("<blockquote>" + inlineMd(t.replace(/^>\s?/, "")) + "</blockquote>"); return; }
      var ul = t.match(/^[-*]\s+(.*)$/);
      var ol = t.match(/^\d+[.)]\s+(.*)$/);
      if (ul || ol) {
        var want = ul ? "ul" : "ol";
        if (listType !== want) { closeList(); out.push("<" + want + ">"); listType = want; }
        out.push("<li>" + inlineMd((ul || ol)[1]) + "</li>");
        return;
      }
      closeList();
      out.push("<p>" + inlineMd(t) + "</p>");
    });
    if (inCode) out.push("<pre><code>" + esc(codeBuf.join("\n")) + "</code></pre>");
    closeList(); flushTable();
    return out.join("");
  }

  /* --------------------------------------------------------------- state */
  var state = readJSON(STATE_KEY, {
    view: "team",
    agentId: null,
    conversationId: null
  });
  var boot = { agents: [], channels: [], goal: {}, kpis: {}, stock: {}, llm: {} };

  function saveState() { writeJSON(STATE_KEY, state); }

  function setView(view) {
    state.view = view;
    saveState();
    ["team", "agent", "socials", "goal", "settings"].forEach(function (name) {
      var node = $("view-" + name);
      if (node) node.hidden = name !== view;
    });
    document.querySelectorAll(".ai-tab").forEach(function (tab) {
      tab.classList.toggle("active", tab.getAttribute("data-tab") === view);
    });
    $("aiApp").classList.toggle("agent-open", view === "agent");
    if (view === "socials") loadPosts();
    if (view === "goal") refreshGoalView();
  }

  /* ----------------------------------------------------------- rendering */
  function renderKpis() {
    var k = boot.kpis || {};
    var goal = boot.goal || {};
    var pace = "—";
    if (goal.target_ugx > 0) {
      var pct = Math.round((k.mtd_revenue || 0) / goal.target_ugx * 100);
      pace = pct + "%";
    }
    var growth = k.growth_pct;
    var team = $("teamKpis");
    team.innerHTML = "";
    [
      { label: "Revenue 30d", value: ugx(k.revenue), cls: growth != null ? (growth >= 0 ? "up" : "down") : "" },
      { label: "Orders · AOV", value: (k.orders || 0) + " · " + ugx(k.aov) },
      { label: "Goal pace", value: pace, cls: "lime" }
    ].forEach(function (item) {
      var card = el("div", "ai-kpi");
      card.appendChild(el("span", "", item.label));
      card.appendChild(el("strong", item.cls || "", item.value));
      team.appendChild(card);
    });

    var goalK = $("goalKpis");
    goalK.innerHTML = "";
    [
      { label: "Revenue (30d)", value: ugxFull(k.revenue) },
      { label: "Month-to-date", value: ugxFull(k.mtd_revenue) },
      { label: "Gross margin", value: (k.gross_margin_pct || 0) + "%" },
      { label: "Repeat rate", value: (k.repeat_rate || 0) + "%" },
      { label: "Marketing spend", value: ugxFull(k.marketing_spend) },
      { label: "Pieces in stock", value: (boot.stock || {}).in_stock_pieces || 0 }
    ].forEach(function (item) {
      var card = el("div", "ai-kpi");
      card.appendChild(el("span", "", item.label));
      card.appendChild(el("strong", "", item.value));
      goalK.appendChild(card);
    });
  }

  function renderAgents() {
    var wrap = $("agentCards");
    wrap.innerHTML = "";
    (boot.agents || []).forEach(function (agent) {
      var card = el("button", "ai-agent-card");
      card.type = "button";
      card.style.setProperty("--accent", agent.accent || "#8B5CF6");
      card.appendChild(el("span", "ai-agent-face", agent.emoji));
      var body = el("div", "ai-agent-body");
      var title = el("strong");
      title.appendChild(document.createTextNode(agent.name + " "));
      title.appendChild(el("em", "", agent.role));
      body.appendChild(title);
      body.appendChild(el("p", "", agent.mission));
      card.appendChild(body);
      card.appendChild(el("span", "ai-go", "›"));
      card.addEventListener("click", function () { openAgent(agent.id); });
      wrap.appendChild(card);
    });
  }

  function agentById(id) {
    return (boot.agents || []).filter(function (a) { return a.id === id; })[0] || null;
  }

  function renderRecentThreads(conversations) {
    var wrap = $("recentThreads");
    wrap.innerHTML = "";
    if (!conversations.length) {
      wrap.appendChild(el("p", "ai-empty", "No threads yet — open an agent and brief them."));
      return;
    }
    conversations.slice(0, 6).forEach(function (conv) {
      var agent = agentById(conv.agent_id);
      var btn = el("button", "ai-thread");
      btn.type = "button";
      var left = el("div");
      var strong = el("strong", "", (agent ? agent.emoji + " " + agent.name + " · " : "") + conv.title);
      left.appendChild(strong);
      btn.appendChild(left);
      btn.appendChild(el("span", "", conv.message_count + " msg"));
      btn.addEventListener("click", function () {
        openAgent(conv.agent_id, conv.id);
      });
      wrap.appendChild(btn);
    });
  }

  /* -------------------------------------------------------- agent chat -- */
  function appendMessage(container, role, content, mode) {
    var msg = el("div", "ai-msg " + (role === "user" ? "user" : "bot"));
    if (role === "user") {
      msg.textContent = content;
    } else {
      msg.innerHTML = renderMarkdown(content);
      if (mode) {
        msg.appendChild(el("span", "ai-msg-meta",
          mode === "llm" ? "✦ LLM reasoning" : "⚙ data-driven rules mode"));
      }
    }
    container.appendChild(msg);
    container.scrollTop = container.scrollHeight;
    return msg;
  }

  function renderSuggestions(agent) {
    var wrap = $("agentSuggestions");
    wrap.innerHTML = "";
    (agent.suggestions || []).forEach(function (text) {
      var chip = el("button", "", text);
      chip.type = "button";
      chip.addEventListener("click", function () {
        $("agentInput").value = text;
        $("agentForm").dispatchEvent(new Event("submit", { cancelable: true }));
      });
      wrap.appendChild(chip);
    });
  }

  function openAgent(agentId, conversationId) {
    var agent = agentById(agentId);
    if (!agent) return;
    state.agentId = agentId;
    state.conversationId = conversationId || null;
    saveState();

    $("agentFace").textContent = agent.emoji;
    $("agentName").textContent = agent.name;
    $("agentRole").textContent = agent.role;
    $("agentMsgs").innerHTML = "";
    renderSuggestions(agent);
    setView("agent");

    if (conversationId) {
      api("/api/ai/conversations/" + encodeURIComponent(conversationId)).then(function (data) {
        var box = $("agentMsgs");
        box.innerHTML = "";
        (data.messages || []).forEach(function (m) {
          appendMessage(box, m.role, m.content, m.mode);
        });
      }).catch(function (err) { toast(err.message, true); });
    } else {
      var box = $("agentMsgs");
      box.innerHTML = "";
      appendMessage(box, "assistant",
        "Hi, I'm **" + agent.name + "** — " + agent.mission +
        "\n\nBrief me below, or tap one of the suggested tasks. I read the store's live sales, stock and spend before I answer.");
    }
    loadThreadStrip();
  }

  function loadThreadStrip() {
    var strip = $("threadStrip");
    strip.innerHTML = "";
    strip.hidden = true;
    api("/api/ai/conversations?agent=" + encodeURIComponent(state.agentId || "")).then(function (data) {
      var convs = data.conversations || [];
      if (!convs.length) return;
      strip.hidden = false;
      convs.slice(0, 12).forEach(function (conv) {
        var chip = el("button", "", conv.title);
        chip.type = "button";
        if (conv.id === state.conversationId) chip.classList.add("active");
        chip.addEventListener("click", function () { openAgent(state.agentId, conv.id); });
        strip.appendChild(chip);
      });
      var fresh = el("button", "", "＋ New thread");
      fresh.type = "button";
      fresh.addEventListener("click", function () { openAgent(state.agentId, null); });
      strip.appendChild(fresh);
    }).catch(function () { /* strip is optional */ });
  }

  function sendAgentMessage(text) {
    var agentId = state.agentId;
    if (!agentId || !text) return;
    var box = $("agentMsgs");
    appendMessage(box, "user", text);
    $("agentSuggestions").innerHTML = "";

    var pending = el("div", "ai-msg bot pending");
    pending.appendChild(el("span", "ai-typing", ""));
    pending.innerHTML = '<span class="ai-typing"><i></i><i></i><i></i></span>';
    box.appendChild(pending);
    box.scrollTop = box.scrollHeight;

    $("agentSend").disabled = true;
    api("/api/ai/agents/run", {
      method: "POST",
      body: { agent: agentId, message: text, conversation_id: state.conversationId }
    }).then(function (data) {
      pending.remove();
      state.conversationId = data.conversation_id;
      saveState();
      appendMessage(box, "assistant", data.reply, data.mode);
      setModePill(data.mode);
      loadThreadStrip();
    }).catch(function (err) {
      pending.remove();
      appendMessage(box, "assistant", "⚠️ " + err.message);
      toast(err.message, true);
    }).finally(function () {
      $("agentSend").disabled = false;
    });
  }

  function setModePill(mode) {
    var pill = $("aiModePill");
    if (mode === "llm") { pill.textContent = "llm"; pill.classList.add("llm"); pill.classList.remove("err"); }
    else { pill.textContent = "rules"; pill.classList.remove("llm"); pill.classList.remove("err"); }
  }

  /* ----------------------------------------------------------- socials -- */
  function renderChannels() {
    var wrap = $("channelCards");
    wrap.innerHTML = "";
    (boot.channels || []).forEach(function (ch) {
      var card = el("div", "ai-channel" + (ch.connected ? " on" : ""));
      card.appendChild(el("span", "ai-ch-emoji", ch.emoji));
      var body = el("div", "ai-ch-body");
      body.appendChild(el("strong", "", ch.name));
      body.appendChild(el("span", "", ch.connected ? ch.handle : ch.hint));
      card.appendChild(body);
      card.appendChild(el("span", "ai-ch-state", ch.connected ? "connected" : "off"));
      var btn = el("button", "ai-ch-btn", ch.connected ? "Remove" : "Connect");
      btn.type = "button";
      btn.addEventListener("click", function () { toggleChannel(ch); });
      card.appendChild(btn);
      wrap.appendChild(card);
    });

    var picks = $("platformPicks");
    picks.innerHTML = "";
    (boot.channels || []).forEach(function (ch) {
      var label = el("label");
      var input = document.createElement("input");
      input.type = "checkbox";
      input.value = ch.id;
      if (ch.id === "instagram" || ch.id === "whatsapp") input.checked = true;
      label.appendChild(input);
      label.appendChild(document.createTextNode(ch.emoji + " " + ch.name));
      picks.appendChild(label);
    });
  }

  function toggleChannel(ch) {
    if (ch.connected) {
      api("/api/ai/socials/disconnect", { method: "POST", body: { platform: ch.id } })
        .then(function (data) { boot.channels = data.channels; renderChannels(); toast(ch.name + " removed"); })
        .catch(function (err) { toast(err.message, true); });
      return;
    }
    var handle = prompt("Handle or account name for " + ch.name + ":\n(e.g. @adonaithrift)");
    if (handle == null) return;
    handle = handle.trim();
    if (!handle) return;
    api("/api/ai/socials/connect", { method: "POST", body: { platform: ch.id, handle: handle } })
      .then(function (data) { boot.channels = data.channels; renderChannels(); toast(ch.name + " connected"); })
      .catch(function (err) { toast(err.message, true); });
  }

  function selectedPlatforms() {
    return Array.prototype.slice
      .call(document.querySelectorAll("#platformPicks input:checked"))
      .map(function (input) { return input.value; });
  }

  function loadPosts() {
    api("/api/ai/posts").then(function (data) {
      var wrap = $("postQueue");
      wrap.innerHTML = "";
      var posts = data.posts || [];
      if (!posts.length) {
        wrap.appendChild(el("p", "ai-empty", "Nothing queued yet."));
        return;
      }
      posts.forEach(function (post) {
        var card = el("div", "ai-post");
        var head = el("div", "ai-post-head");
        var plats = el("div", "ai-post-plats");
        (post.platforms || []).forEach(function (p) { plats.appendChild(el("span", "", p)); });
        head.appendChild(plats);
        head.appendChild(el("span", "ai-status " + post.status, post.status.replace("_", " ")));
        card.appendChild(head);

        var content = el("p", "ai-post-content", post.content);
        card.appendChild(content);
        if (post.result_notes) card.appendChild(el("p", "ai-post-notes", post.result_notes));
        if (post.scheduled_at) {
          card.appendChild(el("p", "ai-post-notes", "⏱ " + new Date(post.scheduled_at).toLocaleString()));
        }

        var actions = el("div", "ai-post-actions");
        if (post.status !== "published") {
          var pub = el("button", "btn lime sm", post.status === "needs_manual" ? "Retry publish" : "Publish now");
          pub.type = "button";
          pub.addEventListener("click", function () {
            pub.disabled = true;
            api("/api/ai/posts/" + encodeURIComponent(post.id) + "/publish", { method: "POST", body: {} })
              .then(function (data2) {
                toast(data2.post.status === "published" ? "Published ✓" : "Queued: " + data2.post.status,
                  data2.post.status === "failed");
                loadPosts();
              })
              .catch(function (err) { toast(err.message, true); pub.disabled = false; });
          });
          actions.appendChild(pub);
        }
        var copy = el("button", "btn ghost sm", "Copy");
        copy.type = "button";
        copy.addEventListener("click", function () {
          if (navigator.clipboard) {
            navigator.clipboard.writeText(post.content).then(function () { toast("Copied to clipboard"); });
          } else { toast("Clipboard unavailable", true); }
        });
        actions.appendChild(copy);

        var del = el("button", "btn ghost sm", "Delete");
        del.type = "button";
        del.addEventListener("click", function () {
          api("/api/ai/posts/" + encodeURIComponent(post.id) + "/delete", { method: "POST", body: {} })
            .then(function () { loadPosts(); toast("Post deleted"); })
            .catch(function (err) { toast(err.message, true); });
        });
        actions.appendChild(del);
        card.appendChild(actions);
        wrap.appendChild(card);
      });
    }).catch(function (err) { toast(err.message, true); });
  }

  /* -------------------------------------------------------------- goal -- */
  function renderGoal() {
    var goal = boot.goal || {};
    var k = boot.kpis || {};
    var target = Number(goal.target_ugx || 0);
    var mtd = Number(k.mtd_revenue || 0);
    var pct = target > 0 ? Math.min(100, Math.round(mtd / target * 100)) : 0;
    $("goalLabel").textContent = goal.label || "Monthly sales target";
    $("goalPct").textContent = target > 0 ? pct + "%" : "no target";
    $("goalBar").style.width = pct + "%";
    $("goalMtd").textContent = ugxFull(mtd);
    $("goalTarget").textContent = ugxFull(target);
    $("goalDeadline").textContent = goal.deadline ? ("due " + goal.deadline) : "";
    $("goalLabelInput").value = goal.label || "";
    $("goalTargetInput").value = target || "";
    $("goalDeadlineInput").value = goal.deadline || "";
    $("goalNotesInput").value = goal.notes || "";
  }

  function refreshGoalView() {
    api("/api/ai/context").then(function (data) {
      boot = Object.assign(boot, {
        kpis: data.context.kpis,
        stock: data.context.stock,
        goal: data.context.goal,
        channels: data.context.socials && data.context.socials.length ? data.context.socials : boot.channels
      });
      renderGoal();
      renderKpis();
    }).catch(function (err) { toast(err.message, true); });
  }

  function generateMemo() {
    var btn = $("memoBtn");
    var out = $("memoOut");
    btn.disabled = true;
    btn.textContent = "Eli is analysing…";
    out.hidden = false;
    out.innerHTML = "";
    var pending = el("div", "ai-msg bot");
    pending.innerHTML = '<span class="ai-typing"><i></i><i></i><i></i></span>';
    out.appendChild(pending);
    api("/api/ai/agents/run", {
      method: "POST",
      body: { agent: "eli", message: "Are we on track for our monthly revenue goal? Give me this week's strategy memo." }
    }).then(function (data) {
      out.innerHTML = "";
      appendMessage(out, "assistant", data.reply, data.mode);
      setModePill(data.mode);
    }).catch(function (err) {
      out.innerHTML = "";
      appendMessage(out, "assistant", "⚠️ " + err.message);
      toast(err.message, true);
    }).finally(function () {
      btn.disabled = false;
      btn.textContent = "Generate this week's memo";
    });
  }

  /* ---------------------------------------------------------- settings -- */
  function loadSettings() {
    $("setServer").value = localStorage.getItem(STORE_KEY) || "";
    api("/api/ai/settings").then(function (data) {
      $("setProvider").value = data.provider || "";
      $("setModel").value = data.model || "";
      $("setKeyState").textContent = data.key_set
        ? ("set · via " + (data.key_source || "server")) : "not set";
      $("setKey").placeholder = data.key_set ? "•••••• (leave blank to keep)" : "sk-…";
      setModePill(data.mode);
    }).catch(function (err) {
      $("setMsg").textContent = err.message;
      $("aiModePill").textContent = "offline";
      $("aiModePill").classList.add("err");
    });
  }

  function saveSettings() {
    var provider = $("setProvider").value;
    var model = $("setModel").value.trim();
    var key = $("setKey").value.trim();
    var base = $("setServer").value.trim();
    if (base) localStorage.setItem(STORE_KEY, sanitizeBase(base));
    else localStorage.removeItem(STORE_KEY);

    api("/api/ai/settings", {
      method: "POST",
      body: { provider: provider, model: model, api_key: key || undefined }
    }).then(function (data) {
      $("setKey").value = "";
      $("setKeyState").textContent = data.key_set ? "set · via settings" : "not set";
      $("setMsg").textContent = "Saved — agents now run in " +
        (data.mode === "llm" ? "LLM mode (" + data.provider + "/" + data.model + ")" : "rules mode") + ".";
      setModePill(data.mode);
      toast("Engine settings saved");
    }).catch(function (err) { toast(err.message, true); });
  }

  function testConnection() {
    $("setMsg").textContent = "Testing…";
    api("/api/ai/bootstrap").then(function (data) {
      $("setMsg").textContent = "Connected ✓ — " + data.agents.length + " agents online, engine: " +
        data.llm.mode + (data.llm.provider ? " (" + data.llm.provider + "/" + data.llm.model + ")" : "") + ".";
      setModePill(data.llm.mode);
      $("aiModePill").classList.remove("err");
    }).catch(function (err) {
      $("setMsg").textContent = "Failed: " + err.message;
      $("aiModePill").textContent = "offline";
      $("aiModePill").classList.add("err");
    });
  }

  /* ------------------------------------------------------------ bootstrap */
  function loadBootstrap() {
    return api("/api/ai/bootstrap").then(function (data) {
      boot.agents = data.agents;
      boot.channels = data.channels;
      boot.goal = data.goal;
      boot.kpis = data.kpis;
      boot.stock = data.stock;
      boot.llm = data.llm;
      renderAgents();
      renderChannels();
      renderGoal();
      renderKpis();
      setModePill(data.llm.mode);
      $("aiTopSub").textContent = (boot.goal && boot.goal.label) || "Adonai Store";
      var pulse = $("deskPulse");
      if (pulse) {
        pulse.classList.add("on");
        $("deskState").textContent = data.llm.mode === "llm"
          ? "Agents online · LLM engine (" + data.llm.provider + ")"
          : "Agents online · data-driven rules mode";
        $("deskStateSub").textContent = "Five specialists reading live store data.";
      }
      api("/api/ai/conversations").then(function (conv) {
        renderRecentThreads(conv.conversations || []);
      }).catch(function () {});
    }).catch(function (err) {
      var pulse = $("deskPulse");
      if (pulse) {
        $("deskState").textContent = "Cannot reach the store server";
        $("deskStateSub").textContent = err.message;
      }
      $("aiModePill").textContent = "offline";
      $("aiModePill").classList.add("err");
      toast("Cannot reach the store server — check Settings", true);
      renderAgents(); // keeps placeholders if we ever cache agents
    });
  }

  /* ------------------------------------------------------------- wiring -- */
  document.querySelectorAll(".ai-tab").forEach(function (tab) {
    tab.addEventListener("click", function () { setView(tab.getAttribute("data-tab")); });
  });
  $("agentBack").addEventListener("click", function () { setView("team"); loadBootstrap(); });
  $("agentHistoryBtn").addEventListener("click", function () {
    var strip = $("threadStrip");
    strip.hidden = !strip.hidden;
  });

  $("agentForm").addEventListener("submit", function (event) {
    event.preventDefault();
    var input = $("agentInput");
    var text = input.value.trim();
    if (!text) return;
    input.value = "";
    input.style.height = "auto";
    sendAgentMessage(text);
  });
  $("agentInput").addEventListener("input", function () {
    this.style.height = "auto";
    this.style.height = Math.min(this.scrollHeight, 120) + "px";
  });
  $("agentInput").addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      $("agentForm").dispatchEvent(new Event("submit", { cancelable: true }));
    }
  });

  $("postDraftBtn").addEventListener("click", function () {
    var brief = $("postBrief").value.trim();
    if (!brief) { toast("Describe the post first", true); return; }
    var btn = this;
    btn.disabled = true;
    btn.textContent = "Aria is writing…";
    api("/api/ai/posts/draft", {
      method: "POST",
      body: { brief: brief, platform: selectedPlatforms()[0] || "instagram" }
    }).then(function (data) {
      $("postContent").value = data.content;
      setModePill(data.mode);
      toast("Draft ready — edit then save");
    }).catch(function (err) { toast(err.message, true); })
      .finally(function () { btn.disabled = false; btn.textContent = "✨ Draft with Aria"; });
  });

  function savePost(status) {
    var content = $("postContent").value.trim();
    var platforms = selectedPlatforms();
    if (!content) { toast("Write or draft the post first", true); return; }
    if (!platforms.length) { toast("Pick at least one channel", true); return; }
    var body = { content: content, platforms: platforms, status: status || "draft" };
    if (status === "scheduled") {
      var when = $("postScheduleAt").value;
      if (!when) { toast("Choose a publish time", true); return; }
      body.scheduled_at = new Date(when).toISOString();
    }
    api("/api/ai/posts", { method: "POST", body: body }).then(function () {
      toast(status === "scheduled" ? "Scheduled ✓" : "Saved to queue");
      $("postBrief").value = "";
      $("postContent").value = "";
      $("scheduleRow").hidden = true;
      loadPosts();
    }).catch(function (err) { toast(err.message, true); });
  }
  $("postSaveBtn").addEventListener("click", function () { savePost("draft"); });
  $("postScheduleToggle").addEventListener("click", function () {
    $("scheduleRow").hidden = !$("scheduleRow").hidden;
  });
  $("postScheduleConfirm").addEventListener("click", function () { savePost("scheduled"); });

  $("goalForm").addEventListener("submit", function (event) {
    event.preventDefault();
    api("/api/ai/goal", {
      method: "POST",
      body: {
        label: $("goalLabelInput").value.trim(),
        target_ugx: Number($("goalTargetInput").value || 0),
        deadline: $("goalDeadlineInput").value || "",
        notes: $("goalNotesInput").value.trim()
      }
    }).then(function (data) {
      boot.goal = data.goal;
      renderGoal();
      renderKpis();
      toast("Goal saved ✓");
    }).catch(function (err) { toast(err.message, true); });
  });
  $("memoBtn").addEventListener("click", generateMemo);

  $("setSave").addEventListener("click", saveSettings);
  $("setTest").addEventListener("click", testConnection);
  $("aiModePill").addEventListener("click", function () { setView("settings"); });

  /* ------------------------------------------------------------- startup -- */
  setView(state.view === "agent" ? "team" : (state.view || "team"));
  loadBootstrap().then(function () {
    if (state.agentId && state.conversationId && state.view === "agent") {
      openAgent(state.agentId, state.conversationId);
    }
  });
})();
