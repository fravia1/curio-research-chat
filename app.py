"""
Curio research chat API.

The tool-calling loop from session_8_tool_calling.ipynb, running on MiniMax, wrapped in a small
FastAPI server. It also serves the Curio front end (static/index.html), so one
command runs the whole site.

    POST /api/chat   {"message": "...", "history": [{"role": "user"|"assistant", "content": "..."}]}
                  -> {"reply": "...", "tool_calls": [{"name": "...", "args": {...}}]}
    GET  /api/health -> {"ok": true, "model": "...", "key_set": true}
"""
import os
import re
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

load_dotenv()  # reads MINIMAX_API_KEY (and optional settings) from .env

# Provider: "minimax" (default) or "openai". MiniMax speaks the OpenAI API, so
# the notebook's ChatOpenAI works with MiniMax's address and key.
PROVIDER = os.getenv("CURIO_PROVIDER", "minimax").lower()
PROVIDERS = {
    "minimax": {"key": "MINIMAX_API_KEY", "base_url": os.getenv("MINIMAX_BASE_URL", "https://api.minimax.io/v1"),
                "model": "MiniMax-M3.1-Flash"},
    "openai": {"key": "OPENAI_API_KEY", "base_url": None, "model": "gpt-5-mini"},
}
if PROVIDER not in PROVIDERS:
    raise SystemExit(f"CURIO_PROVIDER must be one of {list(PROVIDERS)}")
CFG = PROVIDERS[PROVIDER]
MODEL = os.getenv("CURIO_MODEL", CFG["model"])
MAX_ROUNDS = int(os.getenv("CURIO_MAX_ROUNDS", "6"))      # safety cap on the tool loop
MAX_HISTORY = int(os.getenv("CURIO_MAX_HISTORY", "20"))   # turns of history sent to the model
STATIC = Path(__file__).parent / "static"


# ---------------------------------------------------------------- tools
@tool
def get_city_weather(city: str):
    """
    Fetches the current weather conditions for a specified city.

    Use this tool whenever a user asks about the weather, temperature,
    or humidity in a specific location.

    Args:
        city (str): The name of the city, e.g. "Delhi", "Mumbai", "Bengaluru".

    Returns:
        dict with temperature (°C), humidity (%) and condition.
    """
    fake_weather_db = {
        "Delhi": {"temperature": 34, "humidity": 48, "condition": "Hot"},
        "Mumbai": {"temperature": 31, "humidity": 78, "condition": "Humid"},
        "Bengaluru": {"temperature": 27, "humidity": 60, "condition": "Pleasant"},
    }
    return fake_weather_db.get(city, {"temperature": 30, "humidity": 50, "condition": "Unknown"})


@tool
def add_two_number(a: int, b: int) -> int:
    """
    Adds two numbers together. If the user asks to add two numbers, don't add
    yourself: call this tool.

    Args:
        a (int): The first number.
        b (int): The second number.
    """
    return a + b


def build_tools():
    tools = [get_city_weather, add_two_number]
    # Research tools from the notebook. Each is optional so one missing package
    # doesn't stop the server.
    try:
        from langchain_community.tools import (
            ArxivQueryRun, DuckDuckGoSearchRun, PubmedQueryRun, WikipediaQueryRun,
        )
        from langchain_community.utilities import WikipediaAPIWrapper
        for make in (
            DuckDuckGoSearchRun,
            lambda: WikipediaQueryRun(api_wrapper=WikipediaAPIWrapper()),
            ArxivQueryRun,
            PubmedQueryRun,
        ):
            try:
                tools.append(make())
            except Exception as e:  # missing optional dependency
                print(f"[curio] skipped a research tool: {e}")
    except ImportError as e:
        print(f"[curio] research tools unavailable: {e}")
    return tools


TOOLS = build_tools()
TOOL_REPO = {t.name: t for t in TOOLS}

SYSTEM_PROMPT = (
    "You are Curio, a friendly research assistant for curious people. "
    "Use tools only when needed. Once the results sufficiently answer the question, respond. "
    "Do not repeatedly search for the same information. If a tool fails, use information already "
    "retrieved when sufficient. Make at most 3 tool calls per user question. If evidence remains "
    "incomplete, explain the limitation. For questions about research, papers or facts, use the "
    "search tools rather than answering from memory, and mention where the information came from. "
    "Write in plain language for a general reader; keep answers concise. Reply in plain text only: no markdown, no asterisks, no # headings; use simple dashes for lists."
)

prompt = ChatPromptTemplate.from_messages([
    ("system", SYSTEM_PROMPT),
    MessagesPlaceholder("chat_history"),
    ("human", "{user_message}"),
    MessagesPlaceholder("internal_chat_history"),
])

_chain = None


def get_chain():
    """Built on first use so the server can start (and report) without a key."""
    global _chain
    if _chain is None:
        key = os.getenv(CFG["key"])
        if not key:
            raise HTTPException(503, f"{CFG['key']} is not set. Add it to curio-api/.env and restart.")
        llm = ChatOpenAI(model=MODEL, api_key=key, base_url=CFG["base_url"])
        _chain = prompt | llm.bind_tools(TOOLS)
    return _chain


def clean(text) -> str:
    """Drop any <think>...</think> reasoning some models put in their reply."""
    if isinstance(text, list):  # content blocks
        text = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in text)
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


def tool_loop(user_message: str, chat_history: list):
    """The notebook's loop: call the model, run any tools it asks for, repeat."""
    chain = get_chain()
    internal_history, calls = [], []
    for _ in range(MAX_ROUNDS):
        response = chain.invoke({
            "user_message": user_message,
            "chat_history": chat_history,
            "internal_chat_history": internal_history,
        })
        internal_history.append(response)
        if not response.tool_calls:
            return clean(response.content), calls

        for tool_details in response.tool_calls:
            calls.append({"name": tool_details["name"], "args": tool_details["args"]})
            try:
                tool_message = TOOL_REPO[tool_details["name"]].invoke(tool_details)
            except Exception:
                tool_message = ToolMessage(
                    content="No output found",
                    tool_call_id=tool_details["id"],
                    name=tool_details["name"],
                )
            internal_history.append(tool_message)

    return ("I looked into this but couldn't finish within my step limit. "
            "Try asking a narrower question."), calls


# ---------------------------------------------------------------- API
class Turn(BaseModel):
    role: str
    content: str


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[Turn] = []


app = FastAPI(title="Curio research chat")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("CURIO_ALLOWED_ORIGINS", "*").split(",")],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/api/health")
def health():
    return {"ok": True, "provider": PROVIDER, "model": MODEL, "key_set": bool(os.getenv(CFG["key"])),
            "tools": list(TOOL_REPO)}


@app.post("/api/chat")
def chat(body: ChatIn):
    history = []
    for t in body.history[-MAX_HISTORY:]:
        if t.role == "user":
            history.append(HumanMessage(content=t.content))
        elif t.role == "assistant":
            history.append(AIMessage(content=t.content))
    try:
        reply, calls = tool_loop(body.message, history)
    except HTTPException:
        raise
    except Exception as e:
        print(f"[curio] chat failed: {e!r}")
        raise HTTPException(502, "The model call failed. Check the server log.")
    return {"reply": reply, "tool_calls": calls}


@app.get("/how-it-works")
def how_it_works():
    return FileResponse(STATIC / "how-it-works.html")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
