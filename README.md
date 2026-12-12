# Curio: a research chat with tool calling

[![Deploy with Vercel](https://vercel.com/button)](https://vercel.com/new/clone?repository-url=https%3A%2F%2Fgithub.com%2Ffravia1%2Fcurio-research-chat&env=MINIMAX_API_KEY&envDescription=Your%20MiniMax%20API%20key%20from%20platform.minimax.io&project-name=curio-research-chat)

Curio is a small research news site with an **Ask Curio** chat. The chat answers questions with a
tool-calling loop: the model decides which tools to use, the server runs them, and the results go
back to the model until it can answer.

- **Model:** MiniMax 3.1 Flash, through MiniMax's OpenAI-compatible API (OpenAI also supported)
- **Tools:** web search (DuckDuckGo), Wikipedia, arXiv, PubMed, plus two demo tools (weather, add)
- **Stack:** Python, FastAPI, LangChain; a single HTML page for the front end, no build step

## How it works

```
Browser ──question──▶ Curio server ──prompt + tools──▶ MiniMax
   ▲                    │    ▲                          │
   └──────answer────────┘    └──────reply / tool calls──┘
                        │    ▲
                  run tools  results
                        ▼    │
          Web search · Wikipedia · arXiv · PubMed
```

1. The page sends the question and the earlier chat turns to `POST /api/chat`.
2. The server builds a prompt (instructions, earlier turns, question, tool results so far) and sends it to the model with the tool list.
3. If the model answers without asking for tools, the answer goes back to the page.
4. If it asks for tools, the server runs them and adds the results to the prompt. A failing tool returns "No output found" instead of crashing.
5. Steps 2 to 4 repeat, up to 6 rounds per question.

The page shows the answer and a "Sources checked" line naming the tools used. Once the server is
running, `/how-it-works` explains all of this in a page you can send to testers.

## Project files

| File | Purpose |
|---|---|
| `app.py` | The server: tools, tool loop, API, and serving the pages |
| `static/index.html` | The Curio site with the chat |
| `static/how-it-works.html` | Explainer page for testers |
| `requirements.txt` | Python packages |
| `.env.example` | Template for your settings and API key |
| `render.yaml` | One-click deploy to Render |

## Run it on your computer

You need Python 3.9 or newer and a MiniMax API key from [platform.minimax.io](https://platform.minimax.io).

**1. Get the code**

```bash
git clone https://github.com/fravia1/curio-research-chat.git
```

```bash
cd curio-research-chat
```

**2. Add your API key**

```bash
cp .env.example .env
```

Open `.env` in a text editor and paste your key after `MINIMAX_API_KEY=`. The `.env` file is listed in
`.gitignore`, so it is never committed. Never put your key anywhere else in the code.

**3. Install the packages**

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

On Windows, activate with `.venv\Scripts\activate` instead.

**4. Start the server**

```bash
uvicorn app:app --port 8000 --reload --reload-include .env
```

Open http://localhost:8000. The chat badge says **Online** when the server has a key, and
**Under maintenance** when it doesn't. With `--reload`, the server restarts by itself when you
save `app.py` or `.env`.

## Share it with testers

### A lasting link: deploy to Vercel

1. Click **Deploy with Vercel** at the top of this page and sign in to Vercel with GitHub.
2. Vercel copies this repository to your GitHub account and asks for `MINIMAX_API_KEY`: paste your key. Vercel stores it as a secret, not in the code.
3. Click **Deploy**. After a minute or two you get a `https://…vercel.app` address to share.

Already have the code in your own GitHub account? On [vercel.com/new](https://vercel.com/new), import the
repository, add `MINIMAX_API_KEY` under **Environment Variables**, and deploy. Vercel detects `app.py` as a
FastAPI app; no extra configuration is needed. To change the key later: project **Settings → Environment
Variables**, then redeploy.

### Or deploy to Render

1. Fork or push this repository to your GitHub account.
2. On [render.com](https://render.com), choose **New → Blueprint** and pick the repository. Render reads `render.yaml`.
3. When asked for `MINIMAX_API_KEY`, paste your key. Render stores it as a secret, not in the code.
4. Share the `https://…onrender.com` address Render gives you.

Any Python host works the same way: start command `uvicorn app:app --host 0.0.0.0 --port $PORT`,
with `MINIMAX_API_KEY` set in the host's environment settings.

### A quick temporary link from your computer

With the server running, [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/) gives a public address without an account:

```bash
cloudflared tunnel --url http://localhost:8000
```

It prints a `https://…trycloudflare.com` address. The link works only while your computer is awake and
both commands are running, and it changes each time the tunnel restarts.

### Before you share

- Anyone with the link spends your MiniMax credit. Set a spending limit in the MiniMax console.
- The key stays on the server: the pages and the API never send it to the browser.
- The articles on the home page are sample content, there to show the layout.

## Settings

Set these in `.env` (or in your host's environment settings).

| Setting | Default | What it does |
|---|---|---|
| `MINIMAX_API_KEY` | none | Your MiniMax key (required) |
| `CURIO_MODEL` | `MiniMax-M3.1-Flash` | Model id. If the first question returns a model error, try `MiniMax-M3.1-Flash-Preview` |
| `MINIMAX_BASE_URL` | `https://api.minimax.io/v1` | MiniMax address. Mainland China accounts use `https://api.minimaxi.com/v1` |
| `CURIO_PROVIDER` | `minimax` | Set to `openai` to use OpenAI instead (needs `OPENAI_API_KEY`, default model `gpt-5-mini`) |
| `CURIO_MAX_ROUNDS` | `6` | Most model calls per question |
| `CURIO_MAX_HISTORY` | `20` | Earlier chat turns sent with each question |
| `CURIO_ALLOWED_ORIGINS` | `*` | Websites allowed to call the API from a browser, comma-separated |

## API

`POST /api/chat`

```json
{"message": "What's new in sleep research?", "history": [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello!"}]}
```

returns

```json
{"reply": "…", "tool_calls": [{"name": "arxiv", "args": {"query": "sleep memory"}}]}
```

`GET /api/health` returns the provider, model, whether a key is set, and the tools that loaded.

To host the page somewhere other than this server, set `API_BASE` near the top of the chat script in
`static/index.html` to the server's address, and set `CURIO_ALLOWED_ORIGINS` to the page's address.

## Add your own tool

Write a function with LangChain's `@tool` decorator in `app.py` and add it to the list in
`build_tools()`. The model reads the function's docstring to decide when to call it, so describe what it
does, its arguments, and what it returns.

## Troubleshooting

| Problem | Fix |
|---|---|
| `No such file or directory` | Run the command from the project folder |
| `command not found: uvicorn` | Activate the environment (`source .venv/bin/activate`) or use `.venv/bin/uvicorn` |
| `Address already in use` | Another program uses the port: add `--port 8010` |
| Badge says Under maintenance | Add your key to `.env`, save, and check the server is running |
| Model error on the first question | Set `CURIO_MODEL=MiniMax-M3.1-Flash-Preview` |
| Reply says it couldn't finish | The 6-round limit was hit: ask a narrower question or raise `CURIO_MAX_ROUNDS` |

## License

[MIT](LICENSE): free to use, change and share, with the copyright notice kept.
