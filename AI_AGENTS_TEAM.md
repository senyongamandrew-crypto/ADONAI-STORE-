# Adonai AI Team — the fourth app

**Five AI agents** that run the brand's intellectual work — connected to the
**entire store system** (live sales, stock, spend, customers, goal) and your
**social channels**. Delivered as a separately installable Android APK plus a
web console at `/ai-team`.

| | |
| --- | --- |
| **App** | Adonai AI Team · `com.adonaithrift.aiteam` |
| **APK** | `dist/adonai-ai-team.apk` (build: `npm run build:apk:ai`) |
| **Web** | `https://<your-domain>/ai-team` |
| **API** | every route under `/api/ai/*` (manager-level staff auth) |
| **Engine** | rules mode out of the box · OpenAI / Anthropic / Gemini when a key is set |

---

## 1. The team

| Agent | Role | What it does | Example briefs |
| --- | --- | --- | --- |
| 🎨 **Aria** | Brand & Marketing Director | Voice, campaigns, content calendars, promo concepts, social copy | "Plan a 7-day content calendar", "Write a launch post for the newest drop" |
| 📣 **Bruno** | Advertising Manager | Paid social plans — TikTok/IG/WhatsApp — with UGX budgets, targeting, ad copy, measurement | "Design a TikTok ad campaign", "Split a UGX 300,000 budget" |
| 💬 **Chika** | Customer Response Lead | Ready-to-send replies for sizing, delivery, payments, availability and complaints | "Draft a reply: customer wants delivery to Mukono today" |
| 🔍 **Dala** | Research Analyst | Market, competitor, sourcing and trend research grounded in store data | "Research the Kampala thrift opportunity", "What to know before the next bale" |
| 🎯 **Eli** | Strategy Analyst | Goal tracking, verdict-first strategy memos, weekly top-3 plans | "Are we on track for our monthly goal?", "Where are we leaking margin?" |

Every agent reads the **same live context** before answering: revenue and
growth vs the previous window, AOV, gross margin, channel mix, category mix,
top sellers, stock signals (aging 60d+, low stock, data gaps), marketing
spend ratio, customer/repeat rate, month-to-date revenue and the goal board.

### Engine modes

- **Rules mode (default, no key needed)** — each agent has a deterministic,
  data-driven composer that produces a real deliverable from the live numbers
  (calendar, ad pack, reply draft, research brief, strategy memo). The app is
  fully useful offline of any LLM.
- **LLM mode** — set a provider in **Settings** (or env vars) and agents
  reason over the same context with GPT / Claude / Gemini. Conversations keep
  the last 10 turns as history. If a call fails mid-run, the agent falls back
  to rules mode instead of erroring.

## 2. Connect an LLM key (optional)

**In the app:** Settings → Agent engine → provider, model, API key → *Save*.
The key is stored **server-side** (settings table) and never returned to the
browser or packed into the APK.

**Via environment** (Render dashboard — wins over settings):

```bash
ADONAI_AI_PROVIDER=openai        # or anthropic | gemini
ADONAI_AI_MODEL=gpt-4o-mini      # claude-sonnet-4-20250514 · gemini-2.0-flash
ADONAI_AI_API_KEY=sk-…
```

## 3. Socials hub

Channels: **WhatsApp Business, Instagram, Facebook Page, TikTok, X**.

- **Connect** stores a handle (and optional API credential: Graph token,
  page/IG ids, WhatsApp Cloud API token + phone number).
- **Composer** — describe the post, tap *Draft with Aria* to generate copy,
  edit, pick channels, then **Save** (draft) or **Schedule**.
- **Publish** is honest:
  - WhatsApp / Instagram / Facebook **with credentials** → real Graph API
    publish attempts (errors are reported, never hidden).
  - Everything else → status **`needs_manual`** with instructions — the app
    tells you to copy and post. A post is only ever marked `published` when
    the API accepted it.

## 4. Goal board

Set the targeted goal (name, UGX target, deadline, notes). The board shows
**month-to-date vs target** with a progress bar, plus the live scoreboard
(revenue, margin, repeat rate, marketing ratio, aging stock). One tap runs
**Eli's strategy memo** — verdict first, then the top 3 moves, risks and a
30-day outlook.

## 5. Android APK

The AI Team shares the native shell with POS and Delivery as a **third
target**:

```bash
npm run build:apk:ai           # release → dist/adonai-ai-team.apk
npm run build:apk:ai:debug     # debug
./build-ai-apk.sh              # same as the release build
```

- Package: `com.adonaithrift.aiteam` · label: **Adonai AI Team** · own
  launcher icons (`ic_launcher_ai*`).
- The bundle (`scripts/bundle-ai.js`) packages **only** the agent console —
  `ai-team.html`, `css/ai-team.css`, `js/ai-team.js`, `manifest-ai.json`,
  icons — and cleans the shared assets folder first, so register, admin or
  rider pages can never leak in. `scripts/verify-ai-apk.py` enforces this in
  CI.
- Inside the APK the page defaults to the **live store origin** for all API
  calls (same CORS path as the delivery app); Settings lets you point it
  elsewhere.
- Branch/preview builds install alongside the real apps as
  `com.adonaithrift.aiteam.preview` / **Adonai AI Team Preview**.

CI (`build-pos-apk.yml`) builds, signs and verifies the AI Team APK alongside
POS and Delivery and publishes it to the run artifacts, the `apk-dist`
branch and releases.

## 6. Web console

Served at `/ai-team` — same UI as the APK, responsive: phones get the
full-screen app, desktops get the explainer + phone frame. Tabs: **Team ·
Socials · Goal · Settings**.

## 7. API surface

All routes are manager-level (same policy as Strategy & insights) and live
in `ai_team.py` (routed from `api.py`):

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/ai/bootstrap` | agents + channels + goal + KPIs + engine status |
| POST | `/api/ai/agents/run` | brief an agent (`agent`, `message`, `conversation_id?`) |
| GET | `/api/ai/conversations` · `/<id>` · DELETE `/<id>` | thread history |
| GET | `/api/ai/context` | full live business context |
| GET/POST | `/api/ai/goal` | read / update the targeted goal |
| GET/POST | `/api/ai/settings` | LLM engine config (key never echoed) |
| GET | `/api/ai/socials` | channel list + connection state |
| POST | `/api/ai/socials/connect` · `/disconnect` | manage channels (+ optional credential) |
| GET/POST | `/api/ai/posts` | post queue |
| POST | `/api/ai/posts/draft` | AI-draft post copy (`brief`, `platform`) |
| POST | `/api/ai/posts/<id>/publish` · `/delete` | publish (honest) / remove |

New tables (created automatically at boot): `ai_agent_conversations`,
`ai_agent_messages`, `ai_social_posts`. Goal, LLM config and social
credentials live in the existing `settings` table.

## 8. Tests

```bash
.venv/bin/python -m unittest discover -s tests -p test_ai_team_api.py -v
.venv/bin/python -m unittest discover -s tests -p test_ai_team_apk_packaging.py -v
node tests/ai-team-app.test.js        # also part of `npm test`
```

They cover: all five agents running and persisting history in rules mode,
grounded replies, goal validation, key masking, honest publish statuses,
the AI-only APK bundle (no register/delivery/admin leakage), the third
Gradle target, and the console UI (bootstrap, chat round-trip with markdown
escaping, tabs, socials flow, settings, offline handling).

## 9. House rules for the agents

1. **Ground every claim in live store data** — no invented sales, prices or
   promises (same rule as the storefront's social proof).
2. **Never fake a publish** — `published` only when the platform API accepted.
3. **Drafts for customers stay drafts** — Chika produces replies; staff send
   them. No autonomous customer messaging.
4. **Keys stay server-side** — never rendered, never logged, never in the APK.
5. **Manager-only** — the whole surface sits behind staff auth; PIN-free
   deployments should restrict the host (same policy as financial insights).
