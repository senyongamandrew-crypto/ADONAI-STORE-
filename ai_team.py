"""
Adonai AI Team — the specialist agent layer behind the fourth app
(com.adonaithrift.aiteam / /ai-team).

Five agents run the brand's day-to-day intellectual work:

  Aria   — Brand Marketing   voice, campaigns, content, promos
  Bruno  — Advertising       paid ads, budgets, audiences, creatives
  Chika  — Customer Response reply drafts for real customer messages
  Dala   — Research          market, competitor and business research
  Eli    — Strategy          goal tracking and strategy analysis

Every agent is grounded in the store's LIVE data (orders, stock, spend,
customers, goal) through `build_context()`. When an LLM key is configured
(env or Settings) the agents reason with the provider; otherwise they fall
back to deterministic, data-driven composers so the app works out of the box.

Social channels (WhatsApp, Instagram, Facebook, TikTok, X) are managed from
the same module: connections, an AI-assisted composer and a post queue with
honest publish attempts (real API calls where credentials exist, explicit
"post manually" otherwise — never a fake "published" status).

This module is routed from api.py: every path under /api/ai/ lands here.
"""
from datetime import datetime, timedelta
import json
import logging
import os
import re
import urllib.error
import urllib.request

from sqlalchemy import func

from database import get_db
from models import (
    AIAgentConversation,
    AIAgentMessage,
    AISocialPost,
    ExpenseRecord,
    ItemCondition,
    Order,
    Product,
    StoreSetting,
)

logger = logging.getLogger("adonai.ai")

LLM_TIMEOUT_SECONDS = 90
MAX_HISTORY_TURNS = 10

# ---------------------------------------------------------------------------
# Agent registry
# ---------------------------------------------------------------------------

AGENTS = {
    "aria": {
        "id": "aria",
        "name": "Aria",
        "role": "Brand & Marketing Director",
        "emoji": "🎨",
        "accent": "#8B5CF6",
        "mission": "Guards the Adonai voice, plans campaigns, writes content and turns new drops into stories that sell.",
        "system": (
            "You are Aria, the Brand & Marketing Director of Adonai Store — a "
            "curated apparel brand in Kampala, Uganda selling brand-new and "
            "pre-loved/vintage garments online and in-store. Your voice: warm, "
            "confident, authentically Ugandan, never pushy. You write copy for "
            "social posts, campaigns, promo banners and email/WhatsApp blasts. "
            "Always ground claims in the store data provided. Quote prices in "
            "UGX. Use the brand hashtags #AdonaiThrift and #KampalaThrift when "
            "writing social copy. Answer in markdown with clear headings."
        ),
        "suggestions": [
            "Plan a 7-day content calendar for next week",
            "Write a launch post for our newest drop",
            "Create a weekend promo concept with pricing",
            "Rewrite our storefront banner headline",
        ],
    },
    "bruno": {
        "id": "bruno",
        "name": "Bruno",
        "role": "Advertising Manager",
        "emoji": "📣",
        "accent": "#F59E0B",
        "mission": "Plans paid campaigns on TikTok, Instagram and WhatsApp with budgets that respect real margins.",
        "system": (
            "You are Bruno, Advertising Manager of Adonai Store (Kampala, "
            "Uganda). You plan and write paid social advertising: TikTok, "
            "Instagram/Facebook boosts, WhatsApp click-to-chat. You work in "
            "UGX, respect real gross margins from the data, and always pair "
            "creative with targeting, budget and a measurement plan (promo "
            "codes, UTM links). Suggest realistic daily budgets for the "
            "Ugandan market. Answer in markdown."
        ),
        "suggestions": [
            "Design a TikTok ad campaign for this month's budget",
            "Write 3 ad variants to A/B test this week",
            "How should we split a UGX 300,000 ad budget?",
            "Build a retargeting plan for window shoppers",
        ],
    },
    "chika": {
        "id": "chika",
        "name": "Chika",
        "role": "Customer Response Lead",
        "emoji": "💬",
        "accent": "#10B981",
        "mission": "Turns customer messages — sizing, delivery, payment, complaints — into ready-to-send replies.",
        "system": (
            "You are Chika, Customer Response Lead at Adonai Store (Plot 45 "
            "Salama Road / Kibuli, Kampala, Uganda; WhatsApp +256 7588 73398). "
            "You draft polite, quick, accurate replies to customer messages "
            "about sizing/measurements, delivery (Kampala same/next-day boda, "
            "up-country bus 24-48h, free pickup), payments (MTN MoMo, Airtel "
            "Money, bank transfer, pay on delivery), stock availability, "
            "returns, and complaints. Never promise what the data does not "
            "support. Always provide the reply staff can copy-paste first, "
            "then a short internal note. Answer in markdown."
        ),
        "suggestions": [
            "Draft a reply: customer asks if the jacket is still available",
            "Draft a reply: customer wants delivery to Mukono today",
            "Draft a reply: customer complains their MoMo payment failed",
            "Draft a reply: customer asks about sizes and measurements",
        ],
    },
    "dala": {
        "id": "dala",
        "name": "Dala",
        "role": "Research Analyst",
        "emoji": "🔍",
        "accent": "#06B6D4",
        "mission": "Researches everything concerning the business — market, competitors, sourcing and trends.",
        "system": (
            "You are Dala, Research Analyst at Adonai Store (Kampala thrift & "
            "apparel retail). You research the business environment: Ugandan "
            "fashion/thrift market trends, competitor moves, sourcing (bales, "
            "consignment, suppliers), pricing benchmarks, customer behaviour "
            "and platform algorithms (TikTok, Instagram, Jumia). Ground store-"
            "specific claims in the provided data; mark everything else as "
            "hypothesis to verify. Structure output as findings, evidence, open "
            "questions and recommended next steps. Answer in markdown."
        ),
        "suggestions": [
            "Research the Kampala thrift market opportunity for us",
            "Which of our categories are aging in stock and why it matters",
            "Analyse our customer base and repeat purchase behaviour",
            "What should we know before sourcing the next bale?",
        ],
    },
    "eli": {
        "id": "eli",
        "name": "Eli",
        "role": "Strategy Analyst",
        "emoji": "🎯",
        "accent": "#EF4444",
        "mission": "Measures progress toward the targeted goal and turns the numbers into this week's plan.",
        "system": (
            "You are Eli, Strategy Analyst at Adonai Store. You own the goal "
            "board: compare live performance (revenue, margin, channels, "
            "customers, marketing spend, stock) against the store's targeted "
            "goal, diagnose gaps, and produce a prioritised weekly plan with "
            "owners, metrics and risks. Be direct and quantitative; every "
            "recommendation must cite a number from the data. Answer in "
            "markdown with a clear verdict first, then the plan."
        ),
        "suggestions": [
            "Are we on track for our monthly revenue goal?",
            "Give me this week's strategy memo",
            "Where are we leaking money or margin?",
            "What are the top 3 moves for the next 30 days?",
        ],
    },
}

SOCIAL_CHANNELS = [
    {"id": "whatsapp", "name": "WhatsApp Business", "emoji": "🟢",
     "hint": "Cloud API — send broadcasts with your Meta system token"},
    {"id": "instagram", "name": "Instagram", "emoji": "📸",
     "hint": "Graph API — needs an access token + Instagram Business user id"},
    {"id": "facebook", "name": "Facebook Page", "emoji": "🔵",
     "hint": "Graph API — needs a Page id + Page access token"},
    {"id": "tiktok", "name": "TikTok", "emoji": "🎵",
     "hint": "Connect your handle; publishing happens from the TikTok app"},
    {"id": "x", "name": "X (Twitter)", "emoji": "✖",
     "hint": "Connect your handle; publishing happens from X"},
]

DEFAULT_GOAL = {
    "label": "Monthly sales target",
    "target_ugx": 0,
    "deadline": "",          # YYYY-MM
    "notes": "",
}


# ---------------------------------------------------------------------------
# Settings helpers (StoreSetting key/value)
# ---------------------------------------------------------------------------

def _setting(session, key, default=None):
    row = session.query(StoreSetting).filter_by(key=key).first()
    if row is None or row.value is None or row.value == "":
        return default
    return row.value


def _put_setting(session, key, value):
    row = session.query(StoreSetting).filter_by(key=key).first()
    if row is None:
        row = StoreSetting(key=key, value=str(value))
        session.add(row)
    else:
        row.value = str(value)
        row.updated_at = datetime.utcnow()
    # The session factory runs with autoflush=False — flush now so a read of
    # the same key later in this request sees the value we just wrote.
    session.flush()


def _json_setting(session, key, default):
    raw = _setting(session, key)
    if not raw:
        return default
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, type(default)) else default
    except Exception:
        return default


def _put_json_setting(session, key, value):
    _put_setting(session, key, json.dumps(value))


# ---------------------------------------------------------------------------
# LLM configuration + provider calls (OpenAI / Anthropic / Gemini)
# ---------------------------------------------------------------------------

def llm_config(session):
    """Effective LLM config: env wins for the key, settings can override the rest."""
    provider = (os.environ.get("ADONAI_AI_PROVIDER", "").strip()
                or _setting(session, "ai_llm_provider", "") or "").lower()
    model = (os.environ.get("ADONAI_AI_MODEL", "").strip()
             or _setting(session, "ai_llm_model", "") or "").strip()
    api_key = (os.environ.get("ADONAI_AI_API_KEY", "").strip()
               or _setting(session, "ai_llm_api_key", "") or "").strip()

    if provider in {"openai", "anthropic", "gemini"} and not api_key:
        provider = ""  # a provider without a key cannot run
    if provider == "openai" and not model:
        model = "gpt-4o-mini"
    elif provider == "anthropic" and not model:
        model = "claude-sonnet-4-20250514"
    elif provider == "gemini" and not model:
        model = "gemini-2.0-flash"

    return {
        "provider": provider,
        "model": model,
        "api_key": api_key,
        "mode": "llm" if provider else "rules",
    }


def _http_json(url, payload, headers, method="POST"):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    for key, value in headers.items():
        req.add_header(key, value)
    with urllib.request.urlopen(req, timeout=LLM_TIMEOUT_SECONDS) as resp:
        return json.loads(resp.read().decode("utf-8"))


def call_llm(cfg, system_prompt, messages):
    """Dispatch to the configured provider. Raises on failure."""
    if cfg["provider"] == "openai":
        out = _http_json(
            "https://api.openai.com/v1/chat/completions",
            {
                "model": cfg["model"],
                "temperature": 0.4,
                "messages": [{"role": "system", "content": system_prompt}] + messages,
            },
            {"Authorization": f"Bearer {cfg['api_key']}"},
        )
        return out["choices"][0]["message"]["content"].strip()

    if cfg["provider"] == "anthropic":
        out = _http_json(
            "https://api.anthropic.com/v1/messages",
            {
                "model": cfg["model"],
                "max_tokens": 2048,
                "system": system_prompt,
                "messages": messages,
            },
            {
                "x-api-key": cfg["api_key"],
                "anthropic-version": "2023-06-01",
            },
        )
        parts = [b.get("text", "") for b in out.get("content", []) if b.get("type") == "text"]
        return "\n".join(parts).strip()

    if cfg["provider"] == "gemini":
        out = _http_json(
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{cfg['model']}:generateContent?key={cfg['api_key']}",
            {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [
                    {"role": "user" if m["role"] == "user" else "model",
                     "parts": [{"text": m["content"]}]}
                    for m in messages
                ],
                "generationConfig": {"temperature": 0.4},
            },
            {},
        )
        return out["candidates"][0]["content"]["parts"][0]["text"].strip()

    raise RuntimeError("No LLM provider configured")


# ---------------------------------------------------------------------------
# Live business context — the shared truth every agent reasons over
# ---------------------------------------------------------------------------

def build_context(session, days=30):
    now = datetime.utcnow()
    start = (now - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
    prev_start = start - timedelta(days=days)

    def fetch_orders(from_dt, to_dt):
        return session.query(Order).filter(
            Order.created_at >= from_dt,
            Order.created_at < to_dt,
            ~func.lower(Order.status).in_(["cancelled", "void"]),
        ).all()

    orders = fetch_orders(start, now)
    prev_orders = fetch_orders(prev_start, start)

    def metrics(bucket):
        revenue = sum(int(o.total or 0) for o in bucket)
        units = cogs = 0
        for order in bucket:
            for item in order.items:
                qty = int(item.qty or 0)
                units += qty
                cost = int(item.unit_cost or 0)
                if not cost and item.product_id:
                    ref = session.query(Product).filter_by(id=item.product_id).first()
                    cost = int(ref.cost_price or 0) if ref else 0
                cogs += cost * qty
        return {"revenue": revenue, "orders": len(bucket), "units": units, "cogs": cogs}

    current, previous = metrics(orders), metrics(prev_orders)
    gross_profit = current["revenue"] - current["cogs"]
    gross_margin = round(gross_profit / current["revenue"] * 100, 1) if current["revenue"] else 0
    aov = round(current["revenue"] / current["orders"]) if current["orders"] else 0
    growth = (round((current["revenue"] - previous["revenue"]) / previous["revenue"] * 100, 1)
              if previous["revenue"] else None)

    # Month-to-date revenue for goal tracking.
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    mtd_orders = fetch_orders(month_start, now + timedelta(days=1))
    mtd_revenue = sum(int(o.total or 0) for o in mtd_orders)

    # Channel mix.
    channel_map = {}
    for order in orders:
        if order.channel == "pos":
            name = "In-Store POS"
        elif order.channel in {"whatsapp", "tiktok", "social"}:
            name = "WhatsApp / Social"
        else:
            name = "Web Storefront"
        row = channel_map.setdefault(name, {"channel": name, "revenue": 0, "orders": 0})
        row["revenue"] += int(order.total or 0)
        row["orders"] += 1
    channels = sorted(channel_map.values(), key=lambda r: r["revenue"], reverse=True)
    for row in channels:
        row["share"] = round(row["revenue"] / current["revenue"] * 100, 1) if current["revenue"] else 0

    # Category mix (from order-line snapshots).
    cat_map = {}
    for order in orders:
        for item in order.items:
            cat = (item.category or "Uncategorised").strip() or "Uncategorised"
            row = cat_map.setdefault(cat, {"category": cat, "revenue": 0, "units": 0})
            row["revenue"] += int(item.line_total or 0)
            row["units"] += int(item.qty or 0)
    categories = sorted(cat_map.values(), key=lambda r: r["revenue"], reverse=True)[:8]
    for row in categories:
        row["share"] = round(row["revenue"] / current["revenue"] * 100, 1) if current["revenue"] else 0

    # Top selling pieces.
    item_map = {}
    for order in orders:
        for item in order.items:
            row = item_map.setdefault(item.name, {"name": item.name, "units": 0, "revenue": 0})
            row["units"] += int(item.qty or 0)
            row["revenue"] += int(item.line_total or 0)
    top_products = sorted(item_map.values(), key=lambda r: r["revenue"], reverse=True)[:6]

    # Stock signals.
    live_products = session.query(Product).filter(
        Product.inventory_status.notin_(["ARCHIVED", "WRITTEN_OFF"]),
    ).all()
    in_stock = [p for p in live_products if int(p.in_stock_count or 0) > 0]
    aging_cutoff = now - timedelta(days=60)
    aging = [p for p in in_stock if p.created_at and p.created_at <= aging_cutoff]
    low_stock = [p for p in in_stock if int(p.in_stock_count or 0) <= 2]
    new_intakes = [p for p in live_products if p.created_at and p.created_at >= start]
    stock = {
        "live_products": len(live_products),
        "in_stock_pieces": len(in_stock),
        "stock_units": sum(int(p.in_stock_count or 0) for p in in_stock),
        "stock_value_cost": sum(int(p.cost_price or 0) * int(p.in_stock_count or 0) for p in in_stock),
        "aging_60d_items": len(aging),
        "aging_60d_value": sum(int(p.cost_price or 0) * int(p.in_stock_count or 0) for p in aging),
        "low_stock_items": len(low_stock),
        "new_intakes_30d": len(new_intakes),
        "missing_price": len([p for p in in_stock if int(p.selling_price or 0) <= 0]),
        "missing_cost": len([p for p in in_stock if int(p.cost_price or 0) <= 0]),
        "missing_photo": len([p for p in in_stock if not (p.image_url or "").strip()]),
    }

    # Marketing spend (expenses tagged Marketing).
    marketing_spend = 0
    try:
        marketing_rows = session.query(ExpenseRecord).filter(
            ExpenseRecord.category.ilike("%marketing%"),
            ExpenseRecord.occurred_at >= start,
            ExpenseRecord.occurred_at < now + timedelta(days=1),
            ExpenseRecord.status == "POSTED",
        ).all()
        marketing_spend = sum(int(r.amount or 0) for r in marketing_rows)
    except Exception:
        marketing_spend = 0

    # Customers.
    phone_orders = {}
    for order in orders:
        phone = re.sub(r"\D", "", order.customer_phone or "")
        if len(phone) >= 9:
            phone_orders[phone] = phone_orders.get(phone, 0) + 1
    identified = len(phone_orders)
    repeat = len([v for v in phone_orders.values() if v > 1])

    goal = _json_setting(session, "ai_goal", dict(DEFAULT_GOAL))
    accounts = _json_setting(session, "ai_social_accounts", [])

    store = {
        "name": _setting(session, "store_name", os.environ.get("STORE_NAME", "Adonai Store")),
        "address": _setting(session, "store_address",
                            os.environ.get("STORE_ADDRESS", "Plot 45 Salama Road / Kibuli, Kampala, Uganda")),
        "whatsapp": _setting(session, "store_whatsapp",
                             os.environ.get("STORE_WHATSAPP", "+256 7588 73398")),
        "hotline": _setting(session, "store_hotline",
                            os.environ.get("STORE_HOTLINE", "+256 7656 52403")),
    }

    return {
        "generated_at": now.isoformat(),
        "window_days": days,
        "store": store,
        "goal": goal,
        "kpis": {
            "revenue": current["revenue"],
            "prev_revenue": previous["revenue"],
            "growth_pct": growth,
            "orders": current["orders"],
            "prev_orders": previous["orders"],
            "units": current["units"],
            "aov": aov,
            "gross_profit": gross_profit,
            "gross_margin_pct": gross_margin,
            "marketing_spend": marketing_spend,
            "marketing_ratio_pct": round(marketing_spend / current["revenue"] * 100, 1)
            if current["revenue"] else 0,
            "mtd_revenue": mtd_revenue,
            "customers_identified": identified,
            "repeat_customers": repeat,
            "repeat_rate": round(repeat / identified * 100, 1) if identified else 0,
        },
        "channels": channels,
        "categories": categories,
        "top_products": top_products,
        "stock": stock,
        "socials": accounts,
        "llm": None,  # filled by caller (needs session cfg)
    }


def _ugx(amount):
    try:
        return f"UGX {int(amount):,}"
    except Exception:
        return f"UGX {amount}"


def _ctx_summary(ctx):
    """One dense paragraph of facts for an LLM system prompt."""
    k = ctx["kpis"]
    goal = ctx.get("goal") or {}
    goal_txt = "not set"
    if goal.get("target_ugx"):
        goal_txt = (f"{goal.get('label', 'Monthly sales target')} "
                    f"{_ugx(goal.get('target_ugx'))} by {goal.get('deadline') or 'the deadline'} "
                    f"(month-to-date: {_ugx(k['mtd_revenue'])})")
    cats = ", ".join(f"{c['category']} {c['share']}%" for c in ctx["categories"][:4]) or "none yet"
    chans = ", ".join(f"{c['channel']} {c['share']}%" for c in ctx["channels"][:3]) or "none yet"
    growth = "n/a" if k["growth_pct"] is None else f"{k['growth_pct']}%"
    return (
        f"Store: {ctx['store']['name']} ({ctx['store']['address']}), WhatsApp {ctx['store']['whatsapp']}. "
        f"Last {ctx['window_days']} days: revenue {_ugx(k['revenue'])} ({growth} vs previous window), "
        f"{k['orders']} orders, {_ugx(k['aov'])} average order, gross margin {k['gross_margin_pct']}%, "
        f"marketing spend {_ugx(k['marketing_spend'])} ({k['marketing_ratio_pct']}% of revenue), "
        f"{k['customers_identified']} identified customers, {k['repeat_rate']}% repeat rate. "
        f"Month-to-date revenue {_ugx(k['mtd_revenue'])}. Goal: {goal_txt}. "
        f"Category mix: {cats}. Channels: {chans}. "
        f"Stock: {ctx['stock']['in_stock_pieces']} pieces in stock "
        f"({ctx['stock']['stock_units']} units, cost value {_ugx(ctx['stock']['stock_value_cost'])}), "
        f"{ctx['stock']['aging_60d_items']} aging 60+ days, {ctx['stock']['low_stock_items']} low stock, "
        f"{ctx['stock']['new_intakes_30d']} new intakes in window."
    )


# ---------------------------------------------------------------------------
# Rule-based composers — the no-API-key fallback. Every agent still delivers a
# data-grounded deliverable built from the live context above.
# ---------------------------------------------------------------------------

def _aria_rules(ctx, message):
    k, stock, goal = ctx["kpis"], ctx["stock"], ctx.get("goal") or {}
    top_cat = ctx["categories"][0]["category"] if ctx["categories"] else "new arrivals"
    top_item = ctx["top_products"][0]["name"] if ctx["top_products"] else "the latest drop"
    lines = [
        "# 🎨 Aria — Brand Marketing Plan",
        "",
        f"**Read of the store:** {_ugx(k['revenue'])} over {ctx['window_days']} days "
        f"({k['orders']} orders), lead category **{top_cat}**, best-seller **{top_item}**. "
        f"AOV {_ugx(k['aov'])}, repeat rate {k['repeat_rate']}%.",
        "",
        "## 1. Brand voice card",
        "- **Who we are:** Adonai Store — curated brand-new & pre-loved pieces, Kampala.",
        "- **Tone:** warm, confident, local (\"tekka\" energy), never pushy.",
        "- **Proof points:** flat-lay measurements, flaw disclosure, same-day Kampala delivery.",
        "- **Always:** #AdonaiThrift #KampalaThrift · prices in UGX · one clear CTA.",
        "",
        "## 2. Seven-day content calendar",
        "| Day | Channel | Content | CTA |",
        "| --- | --- | --- | --- |",
        f"| Mon | Instagram | New-arrival carousel featuring {top_cat} | Shop the drop |",
        "| Tue | TikTok | 15s rack-flip video (hands only, no faces needed) | Comment your size |",
        f"| Wed | WhatsApp | Broadcast: this week's best-seller ({top_item}) | Order now |",
        "| Thu | Instagram | Styling reel: 1 piece, 3 ways | Save & share |",
        f"| Fri | TikTok | Price-drop on aging stock ({stock['aging_60d_items']} pieces 60d+) | Link in bio |",
        "| Sat | In-store | Weekend pick-up special at the counter | Walk in |",
        "| Sun | WhatsApp | Customer feature / social proof repost | Reply to order |",
        "",
        "## 3. Campaign concept — \"Kampala Fits\"",
        f"- **Hook:** \"Real fits, real prices — from {_ugx(max(k['aov'], 20000))} a piece.\"",
        f"- **Hero product:** {top_item}",
        "- **Mechanic:** every order this week gets a free style card + entry to a weekly draw.",
        "- **Surfaces:** TikTok → Instagram → WhatsApp catalogue → storefront.",
        "",
        "## 4. This week's 3 moves",
        f"1. Post the {top_cat} carousel Monday 7pm (peak Kampala scroll).",
        f"2. Clear aging stock: bundle 2 pieces from the {stock['aging_60d_items']} aging items at a visible discount.",
        f"3. Ask every checkout for a phone number — you have {k['customers_identified']} identified customers "
        f"and only {k['repeat_rate']}% come back.",
        "",
        "> ⚙️ Rules mode — connect an LLM key in Settings for open-ended creative work.",
    ]
    return "\n".join(lines)


def _bruno_rules(ctx, message):
    k, stock, goal = ctx["kpis"], ctx["stock"], ctx.get("goal") or {}
    budget = max(int(k["marketing_spend"] or 0), int(k["revenue"] * 0.06), 100000)
    top_cat = ctx["categories"][0]["category"] if ctx["categories"] else "top category"
    lines = [
        "# 📣 Bruno — Advertising Plan",
        "",
        f"**Budget anchor:** 6% of the window's revenue ≈ **{_ugx(budget)}** "
        f"(you currently spend {_ugx(k['marketing_spend'])}, {k['marketing_ratio_pct']}% of revenue).",
        "",
        "## Channel split",
        "| Channel | Share | Daily budget | Job to be done |",
        "| --- | --- | --- | --- |",
        f"| TikTok Ads | 45% | {_ugx(round(budget * 0.45 / 30))} | Reach — rack-flip & drop videos |",
        f"| IG/FB Boost | 35% | {_ugx(round(budget * 0.35 / 30))} | Consideration — carousels of {top_cat} |",
        f"| WhatsApp click-to-chat | 20% | {_ugx(round(budget * 0.20 / 30))} | Convert — catalogue + fast replies |",
        "",
        "## Creative pack (ready to paste)",
        "**Ad A — product hero**\n"
        f"> {top_cat} that fits and lasts. Measurements on every piece, flaws disclosed, "
        "same-day delivery in Kampala. 🛍️ Order on WhatsApp.",
        "**Ad B — social proof**\n"
        "> Kampala is wearing Adonai. Grade-A pre-loved & brand-new pieces from "
        f"{_ugx(max(k['aov'], 15000))}. Slide into our DMs before your size is gone.",
        "**Ad C — urgency**\n"
        f"> {stock['aging_60d_items']} pieces have been on the rack 60+ days — "
        "this week they move at cut prices. First to claim, first to wear.",
        "",
        "## Targeting (Uganda)",
        "- **Geo:** Kampala + Wakiso (boda radius), 18–34, English + Luganda interests: thrift fashion, sneakers, streetwear.",
        "- **Retarget:** 30-day video viewers 50%+ → catalogue ad with measurements.",
        "- **Exclude:** buyers in last 14 days (protect margin).",
        "",
        "## Measurement",
        "- Give every ad set a code (e.g. `TIK06`) redeemed at checkout — attribute sales to spend.",
        "- Kill any ad set with 0 clicks after _ugx-equivalent of 15,000 spend; scale winners 20%/3-day.",
        f"- Target ROAS ≥ 3x on {_ugx(budget)} — i.e. {_ugx(budget * 3)} attributed revenue.",
        "",
        "> ⚙️ Rules mode — connect an LLM key in Settings for bespoke copy variations.",
    ]
    return "\n".join(lines)


def _chika_rules(ctx, message):
    k, stock = ctx["kpis"], ctx["stock"]
    msg = (message or "").lower()
    store = ctx["store"]

    # Pick the most likely reply type from the customer message.
    if any(w in msg for w in ["size", "measurement", "fit", "waist", "chest", "inseam", "length"]):
        body = [
            "# 💬 Chika — Draft reply: sizing & fit",
            "",
            "> Hi! Thanks for reaching out 👋 Every piece on Adonai has flat-lay "
            "measurements recorded (shoulder, chest/pit-to-pit, sleeve, length — or "
            "waist, hip, inseam for bottoms), shown on the product page in inches or cm. "
            "Send me the piece you like and your usual size, and I'll confirm the exact "
            "fit before you order. Measurements beat labels, especially with pre-loved pieces!",
            "",
            "**Internal note:** measurements live on the PDP (Admin → Intake). "
            "If a piece is unmeasured, promise to measure it today rather than guessing.",
        ]
    elif any(w in msg for w in ["deliver", "mukono", "entebbe", "mbarara", "gulu", "jinja", "pickup", "boda"]):
        body = [
            "# 💬 Chika — Draft reply: delivery",
            "",
            f"> Hi! We deliver across Kampala, Wakiso, Entebbe and Mukono by boda — "
            "same or next day. Up-country (Mbarara, Jinja, Gulu, Arua, Masaka, Mbale) "
            "goes by bus/courier in 24–48 hours, and self-pickup at the store "
            f"({store['address']}) is always free. Tell me your area and the piece you "
            "want, and I'll confirm the fee and timing right away 🛵",
            "",
            "**Internal note:** quote the estimator on the product page; confirm stock "
            "is reserved before promising same-day.",
        ]
    elif any(w in msg for w in ["momo", "airtel", "pay", "payment", "bank", "mobile money", "charged"]):
        body = [
            "# 💬 Chika — Draft reply: payment",
            "",
            "> Hi! You can pay with MTN MoMo, Airtel Money, bank transfer, card at "
            "checkout, or cash on delivery/pickup. For online orders you'll get a "
            "payment prompt or our merchant pay code — once it lands, your piece is "
            "confirmed and reserved. If a payment failed or you were charged without "
            "confirmation, send the transaction reference (or screenshot) and our team "
            "will verify it immediately — nothing is marked paid until the money is "
            "confirmed 🤝",
            "",
            "**Internal note:** never mark an order paid without a reference; check "
            "Payment transactions in Admin before replying to a failed-payment claim.",
        ]
    elif any(w in msg for w in ["refund", "return", "wrong", "damaged", "complain", "late", "not happy"]):
        body = [
            "# 💬 Chika — Draft reply: complaint / return",
            "",
            "> I'm sorry for the trouble — that's not the Adonai experience we want "
            "for you. Please send your order reference (or the phone number you ordered "
            "with) and a photo of the issue, and a manager will sort it out today. Our "
            "return policy covers wrong or significantly misdescribed items; keep the "
            "piece with its tags until we confirm the next step. We'll make it right 🙏",
            "",
            "**Internal note:** escalate to a manager — do not promise refunds in chat. "
            "Log the case; policy lives in return-policy.html.",
        ]
    elif any(w in msg for w in ["sold", "available", "stock", "still have", "similar", "restock"]):
        piece = next((w for w in message.split() if len(w) > 3), "that piece")
        body = [
            f"# 💬 Chika — Draft reply: availability",
            "",
            f"> Hi! If you mean the {piece} — stock moves fast because most pieces are "
            "one-of-one, so it may already be reserved. I can do two things right now: "
            "1️⃣ hold it for you if it's still in stock, or 2️⃣ find you a close match "
            "from today's rack (same style, grade and budget). Reply with your size and "
            "I'll send options with photos and measurements 📸",
            "",
            f"**Internal note:** {stock['in_stock_pieces']} pieces are live right now "
            f"({stock['low_stock_items']} running low). Check the Inventory Rack before "
            "offering alternatives.",
        ]
    else:
        body = [
            "# 💬 Chika — Draft reply: general enquiry",
            "",
            "> Hi! Thanks for messaging Adonai Store 👋 You can ask me anything — piece "
            "availability, sizes and measurements, delivery to your area, or how to pay "
            "(MoMo, Airtel, bank, cash on delivery). Tell me what you're looking for and "
            "I'll sort you out with photos and exact measurements.",
            "",
            f"**Internal note:** {stock['in_stock_pieces']} live pieces, "
            f"AOV {_ugx(k['aov'])}. Identify the product in their message and pull its "
            "PDP measurements before the next reply.",
        ]
    body += ["", "> ⚙️ Rules mode — connect an LLM key in Settings for fully bespoke replies."]
    return "\n".join(body)


def _dala_rules(ctx, message):
    k, stock = ctx["kpis"], ctx["stock"]
    top_cat = ctx["categories"][0]["category"] if ctx["categories"] else "—"
    lines = [
        "# 🔍 Dala — Research Brief",
        "",
        f"**Question on the table:** {message or 'Where is our next growth edge?'}",
        "",
        "## What our own data already says",
        f"- Revenue {_ugx(k['revenue'])} / {k['orders']} orders in {ctx['window_days']} days; "
        f"growth vs previous window: {k['growth_pct'] if k['growth_pct'] is not None else 'no prior data'}%.",
        f"- Mix leans on **{top_cat}** "
        f"({ctx['categories'][0]['share'] if ctx['categories'] else 0}% of revenue) — concentration risk.",
        f"- {stock['aging_60d_items']} pieces aging 60+ days worth {_ugx(stock['aging_60d_value'])} at cost — "
        "dead capital that pricing/bundles should unlock.",
        f"- Repeat rate {k['repeat_rate']}% across {k['customers_identified']} identified customers — "
        "retention is the cheapest growth lever available.",
        f"- Marketing {_ugx(k['marketing_spend'])} ({k['marketing_ratio_pct']}% of revenue) — "
        "healthy if ROI is proven, blind if not tagged.",
        "",
        "## Market hypotheses to verify (Kampala / Uganda)",
        "1. **Thrift demand is growing** with youth unemployment + TikTok 'thrift haul' culture — verify via "
        "TikTok Creative Center trends and competitor posting cadence.",
        "2. **Price band gap:** rivals cluster either ultra-cheap (street bales) or boutique; a Grade-A "
        "measured mid-band may be underserved — verify by sampling 10 competitor prices in our top category.",
        "3. **Delivery is the trust barrier** — same-day boda + MoMo-on-delivery may beat selection itself; "
        "verify with a week of checkout-drop-off notes.",
        "4. **Consignment supply** beats bale gambling on margin — verify by comparing partner commission "
        "vs bale yield on the last 3 lots.",
        "",
        "## Where to look next",
        "- TikTok/Instagram: #KampalaThrift, competitor handles, creative library.",
        "- Jumia & local boutiques: price/selection benchmarks for top category.",
        "- Your own WhatsApp: mine the last 50 customer questions for unmet demand.",
        "- Supplier chats: bale composition reports before the next purchase.",
        "",
        "## Deliverable I'd produce next",
        "A one-page **Opportunity Scorecard** (demand × margin × effort) for the top 3 hypotheses — "
        "say the word and I'll structure it once you paste competitor prices or trend screenshots.",
        "",
        "> ⚙️ Rules mode — connect an LLM key in Settings for deeper open-ended research.",
    ]
    return "\n".join(lines)


def _eli_rules(ctx, message):
    k, stock = ctx["kpis"], ctx["stock"]
    goal = ctx.get("goal") or {}
    target = int(goal.get("target_ugx") or 0)
    mtd = k["mtd_revenue"]
    verdict = "no goal set yet"
    if target:
        pct = round(mtd / target * 100, 1) if target else 0
        verdict = f"{pct}% of the {_ugx(target)} target (month-to-date {_ugx(mtd)})"
    top_cat = ctx["categories"][0] if ctx["categories"] else None
    weak = next((c for c in ctx["categories"][1:] if c.get("margin") is not None), None)
    lines = [
        "# 🎯 Eli — Strategy Memo",
        "",
        f"**Verdict:** {verdict}. Window performance: {_ugx(k['revenue'])} revenue "
        f"({k['growth_pct'] if k['growth_pct'] is not None else 'n/a'}% vs prior), "
        f"{k['orders']} orders, margin {k['gross_margin_pct']}%, "
        f"marketing {k['marketing_ratio_pct']}% of revenue.",
        "",
        "## Scoreboard",
        "| Metric | Value | Read |",
        "| --- | --- | --- |",
        f"| Revenue ({ctx['window_days']}d) | {_ugx(k['revenue'])} | "
        + ("holding or growing — protect the engine" if (k["growth_pct"] or 0) >= 0 else "down — diagnose before spending") + " |",
        f"| Month-to-date vs goal | {_ugx(mtd)} / {_ugx(target) if target else '—'} | {'on pace' if target and mtd >= target else 'needs push' if target else 'set a goal'} |",
        f"| Gross margin | {k['gross_margin_pct']}% | " + ("healthy" if k["gross_margin_pct"] >= 40 else "thin — re-price or cut cost") + " |",
        f"| Repeat rate | {k['repeat_rate']}% | " + ("good retention" if k["repeat_rate"] >= 25 else "leaky bucket — fix post-purchase") + " |",
        f"| Marketing ratio | {k['marketing_ratio_pct']}% | " + ("in the 5–8% healthy band" if 3 <= k["marketing_ratio_pct"] <= 10 else "audit ROI") + " |",
        f"| Aging stock | {stock['aging_60d_items']} pcs / {_ugx(stock['aging_60d_value'])} | unlock with bundles or drops |",
        "",
        "## Top 3 moves this week",
        f"1. **Revenue push:** feature {top_cat['category'] if top_cat else 'the top category'} "
        f"({top_cat['share'] if top_cat else 0}% of revenue) in every channel — 3 posts + 1 WhatsApp broadcast, "
        "each with a trackable code.",
        f"2. **Stock unlock:** bundle/mark down the {stock['aging_60d_items']} pieces aging 60+ days — "
        f"free {_ugx(stock['aging_60d_value'])} in cash conversion without new buying.",
        f"3. **Retention loop:** capture phone on every checkout ({k['customers_identified']} known customers, "
        f"only {k['repeat_rate']}% repeat) and run one 'new drop' broadcast weekly.",
        "",
        "## Risks to watch",
        f"- Concentration: one category carries the revenue — diversify intake.",
        f"- Data gaps: {stock['missing_cost']} live pieces without cost, {stock['missing_photo']} without photos — "
        "both corrupt margin and conversion reads.",
        "- Untracked marketing spend: tag every campaign or ROI stays opinion.",
        "",
        f"## 30-day outlook",
        f"At the current run-rate ({_ugx(round(k['revenue'] / max(ctx['window_days'], 1) * 30))}/30d) "
        + (f"you land near {_ugx(round(k['revenue'] / max(ctx['window_days'], 1) * 30))} vs the {_ugx(target)} goal — "
           + ("the gap is closable with the 3 moves above." if target else "set a target in Goal to track pace.")
           if target else "— set a target in Goal to track pace."),
        "",
        "> ⚙️ Rules mode — connect an LLM key in Settings for scenario modelling.",
    ]
    return "\n".join(lines)


RULE_COMPOSERS = {
    "aria": _aria_rules,
    "bruno": _bruno_rules,
    "chika": _chika_rules,
    "dala": _dala_rules,
    "eli": _eli_rules,
}


def _social_copy_rules(ctx, brief, platform):
    """Rules-mode social composer: real post copy for the queue, not a plan."""
    k, stock = ctx["kpis"], ctx["stock"]
    top_cat = ctx["categories"][0]["category"] if ctx["categories"] else "fresh arrivals"
    top_item = ctx["top_products"][0]["name"] if ctx["top_products"] else "today's pick"
    platform = (platform or "instagram").lower()
    tags = "#AdonaiThrift #KampalaThrift #ThriftUg"
    if platform == "tiktok":
        copy = (
            f"POV: you found the fit 👀 {brief.strip()}\n\n"
            f"{top_cat} season at Adonai Store — measured, graded and ready to move. "
            f"Kampala, come through 🛍️\n{tags} #FYP"
        )
    elif platform == "whatsapp":
        copy = (
            f"Adonai Store update 🟢\n\n{brief.strip()}\n\n"
            f"Feature: {top_item} · {stock['in_stock_pieces']} pieces live right now. "
            "Reply to this message to claim or reserve yours."
        )
    elif platform == "x":
        copy = (
            f"{brief.strip()} — {top_cat} at Adonai, Kampala. "
            f"{top_item} is the one. Measurements on every piece 📏\n{tags}"
        )
    else:  # instagram / facebook
        copy = (
            f"{brief.strip()} ✨\n\n"
            f"Featuring {top_item} from our {top_cat} rack — every piece flat-lay "
            "measured, flaws disclosed, ready for same-day Kampala delivery.\n\n"
            f"{tags} #KampalaFashion #VintageFinds"
        )
    return copy.strip()


# ---------------------------------------------------------------------------
# Conversation persistence
# ---------------------------------------------------------------------------

def _new_id(prefix):
    return f"{prefix}-{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}"


def _title_from(message, limit=60):
    clean = re.sub(r"\s+", " ", (message or "")).strip()
    return clean[:limit] + ("…" if len(clean) > limit else "") or "New thread"


def _run_agent(session, agent_id, message, conversation_id, staff):
    agent = AGENTS.get(agent_id)
    if not agent:
        raise ValueError("Unknown agent")

    conversation = None
    if conversation_id:
        conversation = session.query(AIAgentConversation).filter_by(id=conversation_id).first()
    if conversation is None:
        conversation = AIAgentConversation(
            id=_new_id("CONV"),
            agent_id=agent_id,
            title=_title_from(message),
            staff_name=(staff or {}).get("name") or "",
        )
        session.add(conversation)
        session.flush()

    session.add(AIAgentMessage(
        id=_new_id("MSG"),
        conversation_id=conversation.id,
        role="user",
        content=message,
    ))
    # autoflush=False: flush so the history query below sees this turn.
    session.flush()

    ctx = build_context(session)
    cfg = llm_config(session)
    ctx["llm"] = {"provider": cfg["provider"], "model": cfg["model"], "mode": cfg["mode"]}

    mode = "rules"
    reply = ""
    if cfg["mode"] == "llm":
        history_rows = session.query(AIAgentMessage).filter_by(
            conversation_id=conversation.id
        ).order_by(AIAgentMessage.created_at.desc()).limit(MAX_HISTORY_TURNS * 2).all()
        history = [
            {"role": r.role, "content": r.content}
            for r in reversed(history_rows)
        ][:-1]  # drop the just-added user turn; current message is appended below
        history.append({"role": "user", "content": message})
        system = (
            agent["system"]
            + "\n\nLive store data (ground every claim in this):\n"
            + json.dumps({"context": _ctx_summary(ctx), "raw": _light_context(ctx)}, ensure_ascii=False)
        )
        try:
            reply = call_llm(cfg, system, history)
            mode = "llm"
        except Exception as err:  # fall back, never fail the run
            logger.warning("[AI] LLM call failed (%s) — rules fallback", err)

    if mode != "llm":
        reply = RULE_COMPOSERS[agent_id](ctx, message)

    session.add(AIAgentMessage(
        id=_new_id("MSG"),
        conversation_id=conversation.id,
        role="assistant",
        content=reply,
        mode=mode,
    ))
    conversation.updated_at = datetime.utcnow()
    session.flush()
    return conversation, reply, mode


def _light_context(ctx):
    """Compact JSON for the LLM — the numbers, minus the store boilerplate."""
    return {
        "kpis": ctx["kpis"],
        "channels": ctx["channels"][:5],
        "categories": ctx["categories"][:6],
        "top_products": ctx["top_products"],
        "stock": ctx["stock"],
        "goal": ctx["goal"],
        "store": ctx["store"],
    }


# ---------------------------------------------------------------------------
# Social channels — connections, composer, post queue, honest publishing
# ---------------------------------------------------------------------------

def _social_accounts(session):
    accounts = _json_setting(session, "ai_social_accounts", [])
    return accounts if isinstance(accounts, list) else []


def _social_creds(session):
    creds = _json_setting(session, "ai_social_creds", {})
    return creds if isinstance(creds, dict) else {}


def _public_socials(session):
    accounts = _social_accounts(session)
    by_id = {a.get("platform"): a for a in accounts if isinstance(a, dict)}
    out = []
    for channel in SOCIAL_CHANNELS:
        account = by_id.get(channel["id"], {})
        out.append({
            **channel,
            "connected": bool(account.get("handle")),
            "handle": account.get("handle", ""),
            "connected_at": account.get("connected_at"),
            "has_credential": bool(_social_creds(session).get(channel["id"])),
        })
    return out


def _http_json_url(url, payload, headers, method="POST"):
    return _http_json(url, payload, headers, method)


def _attempt_publish(session, platforms, content, media_url=""):
    """Try to publish where real credentials exist. Never fake success.

    Returns (status, notes) where status is published | needs_manual | failed.
    """
    creds = _social_creds(session)
    env_token = os.environ.get("WHATSAPP_ACCESS_TOKEN", "").strip()
    env_phone_id = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    notes = []

    for platform in platforms:
        if platform == "whatsapp":
            token = creds.get("whatsapp", {}).get("access_token") or env_token
            phone_id = creds.get("whatsapp", {}).get("phone_number_id") or env_phone_id
            target = (creds.get("whatsapp", {}).get("target_number") or "").strip()
            if not (token and phone_id and target):
                notes.append("whatsapp: no Cloud API token/number configured — copy and send manually.")
                continue
            try:
                _http_json_url(
                    f"https://graph.facebook.com/v21.0/{phone_id}/messages",
                    {"messaging_product": "whatsapp", "to": target,
                     "type": "text", "text": {"body": content}},
                    {"Authorization": f"Bearer {token}"},
                )
                notes.append(f"whatsapp: sent via Cloud API to {target}.")
            except Exception as err:
                notes.append(f"whatsapp: API error — {err}. Copy and send manually.")
                return "failed", " ".join(notes)

        elif platform in {"instagram", "facebook"}:
            cred = creds.get(platform) or {}
            token = cred.get("access_token", "")
            if not token:
                notes.append(f"{platform}: no Graph API token — copy and post from the app.")
                continue
            try:
                if platform == "instagram":
                    ig_user = cred.get("ig_user_id", "")
                    if not (ig_user and media_url):
                        notes.append("instagram: needs ig_user_id + image URL — post manually.")
                        continue
                    container = _http_json_url(
                        f"https://graph.facebook.com/v21.0/{ig_user}/media",
                        {"image_url": media_url, "caption": content},
                        {"Authorization": f"Bearer {token}"},
                    )
                    _http_json_url(
                        f"https://graph.facebook.com/v21.0/{ig_user}/media_publish",
                        {"creation_id": container.get("id")},
                        {"Authorization": f"Bearer {token}"},
                    )
                    notes.append("instagram: published via Graph API.")
                else:
                    page_id = cred.get("page_id", "")
                    if not page_id:
                        notes.append("facebook: needs page_id — post manually.")
                        continue
                    _http_json_url(
                        f"https://graph.facebook.com/v21.0/{page_id}/feed",
                        {"message": content, **({"link": media_url} if media_url else {})},
                        {"Authorization": f"Bearer {token}"},
                    )
                    notes.append("facebook: published to page feed.")
            except Exception as err:
                notes.append(f"{platform}: API error — {err}. Post manually.")
                return "failed", " ".join(notes)

        else:
            notes.append(f"{platform}: direct publishing not available — copy and post from the app.")

    if any("API error" in n for n in notes):
        return "failed", " ".join(notes)
    if notes and all(("manually" in n) or ("not available" in n) for n in notes):
        return "needs_manual", " ".join(notes)
    if not notes:
        return "published", "No channels selected — content saved as a draft."
    return "published", " ".join(notes)


# ---------------------------------------------------------------------------
# Router — called from api.py for every /api/ai/* path
# ---------------------------------------------------------------------------

def route_request(method, path, body, headers, query_params):
    """Return (status, result_dict) for the AI Team API surface."""
    from api import authenticated_or_response  # late import: api imports this module

    staff, auth_error = authenticated_or_response(headers, body, query_params, manager=True)
    if auth_error:
        return auth_error[0], json.loads(auth_error[2].decode("utf-8"))

    method = (method or "GET").upper()
    path = path.rstrip("/") or "/api/ai"

    try:
        # ---------------- bootstrap ----------------
        if path == "/api/ai/bootstrap" and method == "GET":
            with get_db() as session:
                cfg = llm_config(session)
                ctx = build_context(session)
                # Public shape only — never ship the system prompts to clients.
                public_agents = [
                    {k: v for k, v in agent.items() if k != "system"}
                    for agent in AGENTS.values()
                ]
                return 200, {
                    "ok": True,
                    "agents": public_agents,
                    "channels": _public_socials(session),
                    "goal": ctx["goal"],
                    "kpis": ctx["kpis"],
                    "stock": ctx["stock"],
                    "llm": {"provider": cfg["provider"], "model": cfg["model"],
                            "mode": cfg["mode"], "key_set": bool(cfg["api_key"])},
                    "server_time": datetime.utcnow().isoformat(),
                }

        # ---------------- agents ----------------
        if path == "/api/ai/agents/run" and method == "POST":
            agent_id = str(body.get("agent", "") or "").strip().lower()
            message = str(body.get("message", "") or "").strip()
            conversation_id = str(body.get("conversation_id", "") or "").strip() or None
            if agent_id not in AGENTS:
                return 400, {"ok": False, "error": "Unknown agent"}
            if not message or len(message) > 4000:
                return 400, {"ok": False, "error": "Message must be 1–4000 characters"}
            with get_db() as session:
                conversation, reply, mode = _run_agent(
                    session, agent_id, message, conversation_id, staff)
                return 200, {
                    "ok": True,
                    "agent": agent_id,
                    "conversation_id": conversation.id,
                    "title": conversation.title,
                    "reply": reply,
                    "mode": mode,
                }

        if path == "/api/ai/conversations" and method == "GET":
            agent_filter = (query_params.get("agent", [""])[0] if query_params else "") or ""
            with get_db() as session:
                q = session.query(AIAgentConversation)
                if agent_filter:
                    q = q.filter(AIAgentConversation.agent_id == agent_filter)
                rows = q.order_by(AIAgentConversation.updated_at.desc()).limit(100).all()
                out = []
                for row in rows:
                    count = session.query(func.count(AIAgentMessage.id)).filter_by(
                        conversation_id=row.id).scalar() or 0
                    out.append(row.to_dict(message_count=count))
                return 200, {"ok": True, "conversations": out}

        match = re.fullmatch(r"/api/ai/conversations/([A-Za-z0-9\-]+)", path)
        if match and method == "GET":
            with get_db() as session:
                conv = session.query(AIAgentConversation).filter_by(id=match.group(1)).first()
                if not conv:
                    return 404, {"ok": False, "error": "Conversation not found"}
                messages = session.query(AIAgentMessage).filter_by(
                    conversation_id=conv.id).order_by(AIAgentMessage.created_at.asc()).all()
                return 200, {"ok": True, "conversation": conv.to_dict(),
                             "messages": [m.to_dict() for m in messages]}
        if match and method == "DELETE":
            with get_db() as session:
                conv = session.query(AIAgentConversation).filter_by(id=match.group(1)).first()
                if not conv:
                    return 404, {"ok": False, "error": "Conversation not found"}
                session.query(AIAgentMessage).filter_by(conversation_id=conv.id).delete()
                session.delete(conv)
                return 200, {"ok": True}

        # ---------------- context / goal ----------------
        if path == "/api/ai/context" and method == "GET":
            with get_db() as session:
                ctx = build_context(session)
                cfg = llm_config(session)
                ctx["llm"] = {"provider": cfg["provider"], "model": cfg["model"],
                              "mode": cfg["mode"]}
                return 200, {"ok": True, "context": ctx}

        if path == "/api/ai/goal" and method == "GET":
            with get_db() as session:
                return 200, {"ok": True, "goal": _json_setting(session, "ai_goal", dict(DEFAULT_GOAL))}

        if path == "/api/ai/goal" and method in {"POST", "PUT"}:
            with get_db() as session:
                current = _json_setting(session, "ai_goal", dict(DEFAULT_GOAL))
                goal = dict(current)
                if "label" in body:
                    goal["label"] = str(body.get("label") or "")[:120] or DEFAULT_GOAL["label"]
                if "target_ugx" in body:
                    try:
                        goal["target_ugx"] = max(0, int(body.get("target_ugx") or 0))
                    except (TypeError, ValueError):
                        return 400, {"ok": False, "error": "target_ugx must be a whole number"}
                if "deadline" in body:
                    deadline = str(body.get("deadline") or "")[:20]
                    if deadline and not re.fullmatch(r"\d{4}-\d{2}", deadline):
                        return 400, {"ok": False, "error": "deadline must be YYYY-MM"}
                    goal["deadline"] = deadline
                if "notes" in body:
                    goal["notes"] = str(body.get("notes") or "")[:1000]
                goal["updated_at"] = datetime.utcnow().isoformat()
                _put_json_setting(session, "ai_goal", goal)
                return 200, {"ok": True, "goal": goal}

        # ---------------- LLM settings ----------------
        if path == "/api/ai/settings" and method == "GET":
            with get_db() as session:
                cfg = llm_config(session)
                return 200, {
                    "ok": True,
                    "provider": cfg["provider"],
                    "model": cfg["model"],
                    "mode": cfg["mode"],
                    "key_set": bool(cfg["api_key"]),
                    "key_source": ("env" if os.environ.get("ADONAI_AI_API_KEY", "").strip()
                                   else "settings" if cfg["api_key"] else ""),
                }

        if path == "/api/ai/settings" and method == "POST":
            with get_db() as session:
                provider = str(body.get("provider", "") or "").strip().lower()
                if provider not in {"", "openai", "anthropic", "gemini"}:
                    return 400, {"ok": False, "error": "provider must be openai, anthropic, gemini or ''"}
                _put_setting(session, "ai_llm_provider", provider)
                if "model" in body:
                    _put_setting(session, "ai_llm_model", str(body.get("model") or "")[:80])
                if "api_key" in body:
                    key = str(body.get("api_key") or "").strip()
                    if key and key != "***":
                        _put_setting(session, "ai_llm_api_key", key[:200])
                    elif key == "":
                        _put_setting(session, "ai_llm_api_key", "")
                cfg = llm_config(session)
                return 200, {
                    "ok": True,
                    "provider": cfg["provider"],
                    "model": cfg["model"],
                    "mode": cfg["mode"],
                    "key_set": bool(cfg["api_key"]),
                }

        # ---------------- socials ----------------
        if path == "/api/ai/socials" and method == "GET":
            with get_db() as session:
                return 200, {"ok": True, "channels": _public_socials(session)}

        if path == "/api/ai/socials/connect" and method == "POST":
            platform = str(body.get("platform", "") or "").strip().lower()
            if platform not in {c["id"] for c in SOCIAL_CHANNELS}:
                return 400, {"ok": False, "error": "Unknown platform"}
            handle = str(body.get("handle", "") or "").strip()[:120]
            if not handle:
                return 400, {"ok": False, "error": "A handle or account name is required"}
            with get_db() as session:
                accounts = _social_accounts(session)
                accounts = [a for a in accounts if a.get("platform") != platform]
                accounts.append({
                    "platform": platform,
                    "handle": handle,
                    "connected_at": datetime.utcnow().isoformat(),
                })
                _put_json_setting(session, "ai_social_accounts", accounts)
                credential = body.get("credential")
                if isinstance(credential, dict) and credential:
                    creds = _social_creds(session)
                    clean = {k: str(v)[:300] for k, v in credential.items()
                             if isinstance(v, (str, int, float)) and str(v).strip()}
                    if clean:
                        creds[platform] = clean
                        _put_json_setting(session, "ai_social_creds", creds)
                return 200, {"ok": True, "channels": _public_socials(session)}

        if path == "/api/ai/socials/disconnect" and method == "POST":
            platform = str(body.get("platform", "") or "").strip().lower()
            with get_db() as session:
                accounts = [a for a in _social_accounts(session) if a.get("platform") != platform]
                _put_json_setting(session, "ai_social_accounts", accounts)
                creds = _social_creds(session)
                creds.pop(platform, None)
                _put_json_setting(session, "ai_social_creds", creds)
                return 200, {"ok": True, "channels": _public_socials(session)}

        # ---------------- post queue ----------------
        if path == "/api/ai/posts" and method == "GET":
            with get_db() as session:
                rows = session.query(AISocialPost).order_by(
                    AISocialPost.created_at.desc()).limit(100).all()
                return 200, {"ok": True, "posts": [p.to_dict() for p in rows]}

        if path == "/api/ai/posts" and method == "POST":
            content = str(body.get("content", "") or "").strip()
            platforms = body.get("platforms") or []
            if not isinstance(platforms, list) or not platforms:
                return 400, {"ok": False, "error": "Choose at least one platform"}
            if not content or len(content) > 5000:
                return 400, {"ok": False, "error": "Post content must be 1–5000 characters"}
            status = str(body.get("status", "draft") or "draft")
            if status not in {"draft", "scheduled"}:
                status = "draft"
            scheduled_at = None
            if status == "scheduled":
                raw = str(body.get("scheduled_at", "") or "")
                try:
                    scheduled_at = datetime.fromisoformat(raw.replace("Z", ""))
                except ValueError:
                    return 400, {"ok": False, "error": "scheduled_at must be an ISO timestamp"}
            with get_db() as session:
                post = AISocialPost(
                    id=_new_id("POST"),
                    platforms=json.dumps([str(p) for p in platforms][:6]),
                    content=content,
                    status=status,
                    scheduled_at=scheduled_at,
                    created_by=(staff or {}).get("name") or "",
                )
                session.add(post)
                session.flush()
                return 200, {"ok": True, "post": post.to_dict()}

        if path == "/api/ai/posts/draft" and method == "POST":
            brief = str(body.get("brief", "") or "").strip()
            platform = str(body.get("platform", "instagram") or "").strip().lower()
            if not brief or len(brief) > 1200:
                return 400, {"ok": False, "error": "Describe the post in 1–1200 characters"}
            with get_db() as session:
                cfg = llm_config(session)
                if cfg["mode"] == "llm":
                    conversation, reply, mode = _run_agent(
                        session, "aria",
                        f"Write a {platform} social post (copy only, no headings, no plan). "
                        f"Brief: {brief}", None, staff)
                    copy = reply.strip()
                    if copy.startswith("#"):
                        copy = copy.split("\n", 1)[-1].strip() if "\n" in copy else copy.lstrip("# ").strip()
                else:
                    ctx = build_context(session)
                    copy = _social_copy_rules(ctx, brief, platform)
                    mode = "rules"
                    conversation = None
                return 200, {"ok": True, "content": copy[:2800], "mode": mode,
                             "conversation_id": conversation.id if conversation else ""}

        match = re.fullmatch(r"/api/ai/posts/([A-Za-z0-9\-]+)/(publish|delete)", path)
        if match and method == "POST":
            post_id, action = match.group(1), match.group(2)
            with get_db() as session:
                post = session.query(AISocialPost).filter_by(id=post_id).first()
                if not post:
                    return 404, {"ok": False, "error": "Post not found"}
                if action == "delete":
                    session.delete(post)
                    return 200, {"ok": True}
                try:
                    platforms = json.loads(post.platforms or "[]")
                except Exception:
                    platforms = []
                media_url = str(body.get("media_url", "") or "").strip()
                status, notes = _attempt_publish(session, platforms, post.content, media_url)
                post.status = status
                post.result_notes = notes[:1000]
                if status == "published":
                    post.published_at = datetime.utcnow()
                return 200, {"ok": True, "post": post.to_dict()}

        return 404, {"ok": False, "error": "AI Team route not found"}

    except ValueError as err:
        return 400, {"ok": False, "error": str(err)}
    except Exception as err:
        logger.error("[AI] Route error on %s %s: %s", method, path, err, exc_info=True)
        return 500, {"ok": False, "error": "Internal Server Error"}
