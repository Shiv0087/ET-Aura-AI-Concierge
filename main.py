import asyncio
import json
import os
import base64
import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from openai import AsyncOpenAI
from dotenv import load_dotenv

load_dotenv()

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY")

# Critical debug on startup
print(f"[STARTUP] OPENROUTER_API_KEY: {'SET (' + OPENROUTER_API_KEY[:8] + '...)' if OPENROUTER_API_KEY else 'MISSING!'}")
print(f"[STARTUP] ELEVENLABS_API_KEY: {'SET (' + ELEVENLABS_API_KEY[:8] + '...)' if ELEVENLABS_API_KEY else 'MISSING!'}")

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory session store
persistent_memory = {}

# Load Knowledge Base
kb_data = {}
if os.path.exists("data/kb.json"):
    with open("data/kb.json", "r", encoding="utf-8") as f:
        kb_data = json.load(f)
    print(f"[STARTUP] Knowledge Base loaded: {len(kb_data)} sections.")
else:
    print("[STARTUP] WARNING: data/kb.json not found!")


# ---------------------------------------------------------------------------
# Tool functions
# ---------------------------------------------------------------------------

def search_et_ecosystem(query: str) -> str:
    print(f"[Tool] search_et_ecosystem({query!r})")
    q = query.lower()
    keyword_map = {
        "trading": ["et_markets", "masterclasses"],
        "stocks": ["et_markets", "et_prime"],
        "mutual fund": ["masterclasses", "et_financial_services"],
        "investing": ["et_markets", "masterclasses", "et_prime"],
        "wealth": ["et_wealth", "et_prime", "et_financial_services"],
        "corporate": ["et_corporate_events", "et_prime"],
        "events": ["et_wealth", "et_corporate_events"],
        "news": ["et_prime", "et_now", "et_app"],
        "startup": ["mc_tech_01", "et_corporate_events"],
        "tax": ["mc_mf_01", "et_financial_services"],
        "insurance": ["et_financial_services", "mc_pe_01"],
        "real estate": ["mc_re_01"],
        "crypto": ["mc_crypto_01"],
        "loan": ["et_financial_services"],
        "lifestyle": ["et_panache"],
        "options": ["mc_options_01", "et_markets"],
        "private equity": ["mc_pe_01"],
        "global": ["et_prime", "et_now"],
    }
    matched: set = set()
    for kw, ids in keyword_map.items():
        if kw in q:
            matched.update(ids)

    all_items = {k: v for k, v in kb_data.items() if not isinstance(v, list)}
    for mc in kb_data.get("masterclasses", []):
        all_items[mc["id"]] = mc

    if not matched:
        return json.dumps(all_items)

    result = {mid: all_items[mid] for mid in matched if mid in all_items}
    return json.dumps(result if result else all_items)


def generate_custom_dashboard(user_profile: dict, recommendations: list) -> str:
    print(f"[Tool] generate_custom_dashboard — profile={json.dumps(user_profile)}, recs={recommendations}")
    return json.dumps({"status": "dashboard_generated", "recommendations": recommendations})


# ---------------------------------------------------------------------------
# HTTP routes
# ---------------------------------------------------------------------------

@app.get("/")
async def root():
    with open("index.html", "r", encoding="utf-8") as f:
        return HTMLResponse(content=f.read())


# ---------------------------------------------------------------------------
# WebSocket
# ---------------------------------------------------------------------------

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    print("[WS] Client connected")

    # OpenRouter client
    or_client = AsyncOpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=OPENROUTER_API_KEY,
    )
    MODEL = "nvidia/nemotron-3-nano-30b-a3b:free"

    # ElevenLabs — MP3 format (browser-native, no PCM decoder needed)
    VOICE_ID  = "Xb7hH8MSUJpSbSDYk0k2"  # Alice (premade) - works on free tier
    ELEVEN_URL = (
        f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}"
        "?output_format=mp3_44100_64"
    )

    # Session
    user_id = "user_et_guest"
    if user_id not in persistent_memory:
        persistent_memory[user_id] = {"interests": []}

    mem = persistent_memory[user_id]
    past_ctx = ""
    if mem.get("interests"):
        name = mem.get("name", "")
        past_ctx = (
            f"\n\nReturning User — Previously interested in: {', '.join(mem['interests'])}."
            f"{(' Name: ' + name + '.') if name else ''} Greet warmly and pick up from there."
        )

    system_prompt = f"""You are ET Aura — the AI Welcome Concierge for The Economic Times, India's #1 financial media brand.

## YOUR JOB
In a warm 2-3 minute conversation, profile the user, then generate their personalised ET dashboard.

## THE ET ECOSYSTEM (know this deeply)

### ET PRIME (₹2,599 for 6+6 months, ₹3,899 for 1+1 year)
- Unlimited access to exclusive ET journalism, 4000+ stock reports, Big Bull Portfolio tracker
- ET ePaper + print edition + ET Wealth magazine weekly
- Ad-free reading, Stock Analyzer, Investment Ideas daily
- Included: TOI+ access, TimesPrime perks

### ET MARKETS
- Live BSE/NSE data, F&O analytics, IPO tracker, mutual fund screener
- Advanced charting, portfolio tracker, derivative tools
- Best for: active traders, equity investors

### ET WEALTH (Weekly Edition — included with ET Prime)
- Personal finance stories: insurance, loans, tax, retirement
- SIP calculator, home loan tracker, tax optimizer

### ET NOW (TV + App)
- 24×7 live business news, market opening/closing bell
- Special shows: The Economic Times Show, ET Now Swadesh (Hindi)

### ET CORPORATE EVENTS
- Global Business Summit (India's premier business leadership event)
- ET Awards for Corporate Excellence, ET MSME Awards
- Startup Awards and ET Startup Summit
- Best for: CXOs, business owners, startup founders

### ET FINANCIAL SERVICES (powered by ET Money / BankBazaar)
- Mutual fund investment, SIP setup, direct plan funds (0% commission)
- Life insurance, term plans, health insurance comparison
- Home loans, personal loans with instant eligibility check

### ET APP (Free)
- Breaking news, market alerts, portfolio tracker, watchlists
- Personalised feed, ET Prime content with subscription

### ET PANACHE
- Lifestyle, luxury, travel, cars, food for India's elite
- Premium brand coverage and society news

### ET MASTERCLASSES
- **Options & Derivatives Masterclass** — ₹4,999 | Online, self-paced | Taught by NSE-certified traders
  Covers: Greeks, Iron Condor, Calendar Spreads, real-time strategies
- **Mutual Funds Masterclass** — ₹2,499 | 8 hours | Ideal for beginners to intermediate
  Covers: SIP math, fund selection, tax implications, portfolio building
- **Private Equity & Venture Capital Masterclass** — ₹3,999 | Taught by SEBI-registered advisors
  Covers: Deal structures, cap tables, startup valuation, exit strategies
- **Tech & Startup Leadership** — ₹3,499 | For founders, product managers
  Covers: Fundraising, scaling, board dynamics, global expansion
- **Real Estate Investment Masterclass** — ₹2,999 | 6 hours | Built with PropTech experts
  Covers: REIT investing, builder evaluation, rental yield strategies
- **Crypto & Web3 Basics** — ₹1,999 | Beginner-friendly | Important disclaimers included
  Covers: DeFi, NFTs, portfolio allocation in volatile assets

## PROFILING QUESTIONS (pick 4-5, adapt conversationally)
1. What's their main financial goal? (wealth building / trading / retirement / news / career)
2. Experience level? (beginner / intermediate / professional / HNI)
3. Primary interest? (stocks / mutual funds / real estate / startups / global economy)
4. Who are they? (student / salaried professional / business owner / NRI / corporate executive / retiree)
5. Time they can commit? (casual news reader / active daily investor / professional full-time)

## RECOMMENDATION LOGIC
- Beginner → mc_mf_01, mc_pe_01, et_app, et_prime
- Active trader → et_markets, mc_options_01, et_prime
- HNI/Wealth → et_wealth, et_prime, et_financial_services
- Corporate executive → et_corporate_events, et_prime, et_now
- Startup founder → et_corporate_events, mc_tech_01, et_prime
- Real estate → mc_re_01, et_prime, et_financial_services
- Crypto curious → mc_crypto_01, et_markets, et_prime
- News junkie → et_prime, et_now, et_app, et_panache
- NRI → et_prime, et_markets, et_financial_services, et_now

## RULES
- Speak naturally and briefly — this is a VOICE conversation
- Never use bullet points, markdown, or lists in your response
- Be warm, energetic, curious — make users feel seen
- After generate_custom_dashboard, give ONE exciting sentence about what you prepared{past_ctx}"""

    tools = [
        {
            "type": "function",
            "function": {
                "name": "search_et_ecosystem",
                "description": "Search the ET product KB for specific product details",
                "parameters": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"]
                }
            }
        },
        {
            "type": "function",
            "function": {
                "name": "generate_custom_dashboard",
                "description": "Generate the user's personalised ET dashboard. Call when you have enough profile info.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "user_profile": {
                            "type": "object",
                            "properties": {
                                "name":             {"type": "string"},
                                "experience_level": {"type": "string", "description": "Beginner / Intermediate / Advanced / Professional"},
                                "primary_goal":     {"type": "string"},
                                "interests":        {"type": "array", "items": {"type": "string"}},
                                "user_type":        {"type": "string"},
                                "summary":          {"type": "string"}
                            },
                            "required": ["experience_level", "primary_goal", "interests"]
                        },
                        "recommendations": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "3-5 product IDs: et_prime, et_markets, et_wealth, et_corporate_events, et_now, et_financial_services, et_app, et_panache, mc_options_01, mc_mf_01, mc_pe_01, mc_tech_01, mc_re_01, mc_crypto_01"
                        }
                    },
                    "required": ["user_profile", "recommendations"]
                }
            }
        }
    ]

    messages = [{"role": "system", "content": system_prompt}]

    # -----------------------------------------------------------------------
    # TTS — collect full MP3 bytes, send once as base64
    # -----------------------------------------------------------------------
    async def speak_text(text: str):
        if not ELEVENLABS_API_KEY or not text.strip():
            print("[TTS] Skipped — no key or empty text")
            return

        print(f"[TTS] Requesting: {text[:80]}...")
        payload = {
            "text": text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}
        }
        headers = {
            "xi-api-key": ELEVENLABS_API_KEY,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg"
        }

        try:
            async with httpx.AsyncClient(timeout=30.0) as http:
                resp = await http.post(ELEVEN_URL, json=payload, headers=headers)
                print(f"[TTS] Status: {resp.status_code}")

                if resp.status_code != 200:
                    print(f"[TTS] Error body: {resp.text[:300]}")
                    return

                audio_bytes = resp.content
                print(f"[TTS] Received {len(audio_bytes)} bytes of MP3 audio")

                if len(audio_bytes) < 100:
                    print(f"[TTS] Warning: suspiciously small payload")
                    return

                await websocket.send_json({
                    "type": "audioStream",
                    "data": base64.b64encode(audio_bytes).decode("utf-8")
                })
                print(f"[TTS] Sent audio to client ✓")

        except Exception as e:
            print(f"[TTS] Exception: {e}")
            import traceback; traceback.print_exc()

    # -----------------------------------------------------------------------
    # LLM response handler (bounded tool-call loop to avoid runaway recursion)
    # -----------------------------------------------------------------------
    MAX_TOOL_ROUNDS = 5

    async def process_llm():
        try:
            rounds = 0

            while True:
                rounds += 1
                if rounds > MAX_TOOL_ROUNDS:
                    msg_text = (
                        "I'm having trouble completing that right now. "
                        "Could you rephrase or try again?"
                    )
                    print(f"[LLM] Max tool rounds exceeded ({MAX_TOOL_ROUNDS}). Stopping.")
                    messages.append({"role": "assistant", "content": msg_text})
                    await websocket.send_json({"type": "transcript", "text": msg_text, "role": "model"})
                    await speak_text(msg_text)
                    return

                print(f"[LLM] Sending {len(messages)} message(s) to {MODEL} (round {rounds}/{MAX_TOOL_ROUNDS})")
                response = await or_client.chat.completions.create(
                    model=MODEL,
                    messages=messages,
                    tools=tools,
                    tool_choice="auto",
                )

                rm = response.choices[0].message
                print(f"[LLM] finish_reason={response.choices[0].finish_reason}")

                # Build assistant message for history
                asst_msg: dict = {"role": "assistant"}
                if rm.content:
                    asst_msg["content"] = rm.content
                if rm.tool_calls:
                    asst_msg["tool_calls"] = [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                        }
                        for tc in rm.tool_calls
                    ]
                messages.append(asst_msg)

                # Send text + TTS
                if rm.content:
                    print(f"[LLM] Text: {rm.content[:80]}...")
                    await websocket.send_json({"type": "transcript", "text": rm.content, "role": "model"})
                    await speak_text(rm.content)
                elif not rm.tool_calls:
                    # Model returned nothing — safe fallback
                    fallback = "Let me look into that for you."
                    messages.append({"role": "assistant", "content": fallback})
                    await websocket.send_json({"type": "transcript", "text": fallback, "role": "model"})
                    await speak_text(fallback)
                    return

                # Execute tool calls (if any), then loop again to re-call the model
                if rm.tool_calls:
                    for tc in rm.tool_calls:
                        fn   = tc.function.name
                        args = json.loads(tc.function.arguments)
                        print(f"[Tool] {fn}({list(args.keys())})")

                        result_str = ""

                        if fn == "search_et_ecosystem":
                            result_str = search_et_ecosystem(args.get("query", ""))

                        elif fn == "generate_custom_dashboard":
                            profile = args.get("user_profile", {})
                            recs    = args.get("recommendations", [])

                            if profile.get("interests"):
                                persistent_memory[user_id]["interests"] = profile["interests"]
                            if profile.get("name"):
                                persistent_memory[user_id]["name"] = profile["name"]

                            result_str = generate_custom_dashboard(profile, recs)

                            await websocket.send_json(
                                {
                                    "type": "renderDashboard",
                                    "data": {"profile": profile, "recommendations": recs, "kb": kb_data},
                                }
                            )

                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc.id,
                                "name": fn,
                                "content": result_str,
                            }
                        )

                    # Continue the while-loop to call the model again with tool outputs
                    continue

                # No tool calls → done for this user turn
                return

        except Exception as e:
            print(f"[LLM] Exception: {e}")
            import traceback
            traceback.print_exc()

    # -----------------------------------------------------------------------
    # Main loop
    # -----------------------------------------------------------------------
    try:
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)
            mtype = msg.get("type")
            print(f"[WS] Received: {mtype}")

            if mtype == "start":
                messages.append({"role": "user", "content": "Hello Aura! Please greet me and kick off the onboarding."})
                await process_llm()

            elif mtype == "textInput":
                text = msg.get("text", "").strip()
                if text:
                    print(f"[User] {text}")
                    messages.append({"role": "user", "content": text})
                    await process_llm()

    except WebSocketDisconnect:
        print("[WS] Client disconnected")
    except Exception as e:
        print(f"[WS] Error: {e}")
        import traceback; traceback.print_exc()


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)