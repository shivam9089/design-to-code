# Design-to-Code Agent: the plain-language guide

This guide explains the whole project in simple words: what it does, how it works inside, what
each tool is and why it was chosen, how to run it on your computer, and how to explain it to
other people. You don't need to know the tech stack before reading it.

---

## 1. What the project does (in one minute)

You give it a **picture of a web page** (a screenshot or a design). It gives you back **real code**
that builds that page.

The interesting part is *how*. It doesn't just ask an AI once and hope. It works like a careful
junior developer:

1. Looks at the picture and writes down what's on it (header, cards, buttons, colors).
2. Writes the code.
3. **Opens the code in a real browser** and takes a screenshot of the result.
4. **Compares** that screenshot with your picture, pixel by pixel, and asks the AI "what looks
   different?".
5. **Fixes** the biggest differences.
6. Repeats steps 3–5 until it looks close enough, or it runs out of tries or budget.
7. Lets *you* point at a part of the page and say "fix this", then gives you the code to download.

> **Analogy:** an artist copying a painting. They paint, step back, compare with the original,
> fix the parts that look wrong, and repeat. This project automates that loop for web pages.

Because it decides its own next step (fix again? stop? ask the user?), it's called an
**AI agent**, not just an AI call.

---

## 2. Key words you'll hear (glossary)

| Word | What it means in plain language |
|---|---|
| **LLM** (Large Language Model) | The AI "brain" that reads text and images and writes text or code. Examples: Claude (Anthropic), GPT (OpenAI), Gemini (Google). |
| **Prompt** | The instructions and information we send to the LLM. |
| **Agent** | A program where the AI works in steps, looks at results, and decides what to do next, instead of answering once. |
| **Frontend** | The part you see in the browser (buttons, pages). |
| **Backend** | The server behind it that does the work (talks to the AI, stores runs). |
| **API** | The "menu" of requests the frontend can send to the backend, like `POST /api/runs` ("start a run"). |
| **React** | A popular library for building web page interfaces out of small reusable pieces called *components*. |
| **Tailwind CSS** | A way of styling pages with short class names like `bg-white p-4 rounded-lg` instead of separate style files. The generated code uses it. |
| **shadcn/ui** | A set of ready-made, good-looking React components (buttons, cards, tables). The AI uses them so the code looks professional. |
| **Render** | Turning code into a visible page (what a browser does). |
| **Screenshot diff** | Comparing two images to find where they differ. |
| **SSIM** | "Structural similarity": a standard score for how similar two images *look to a human* (layout, edges), not just exact pixels. |
| **RAG** (Retrieval-Augmented Generation) | Before asking the AI, we *search our own knowledge* (component docs, design system, past results) and put the relevant pieces into the prompt. Like giving a student the right textbook pages before the exam. |
| **Embedding** | Turning a piece of text or an image into a list of numbers, so "similar meaning" becomes "numbers that are close". This is how the search finds related things. |
| **Vector database** | A database that can quickly find the embeddings closest to a question. We use **pgvector**, an add-on for PostgreSQL. |
| **Reranker** | A second, more careful model that re-orders search results so the best ones come first. |
| **Design system** | A company's style rules: its colors, fonts, spacing (called *tokens*) and its own components. |
| **Human-in-the-loop (HITL)** | The agent pauses to ask the user something, or lets the user review and correct the result. |
| **Checkpoint** | A saved snapshot of the agent's progress, so it can continue after a pause or a server restart. |
| **Docker / container** | A way to package a program with everything it needs, so it runs the same on any computer. |
| **Eval / benchmark** | A fixed test set we run the agent on, to measure quality with numbers instead of opinions. |
| **Ablation** | Turning features off one at a time to see how much each one helps. |
| **Trace** | A detailed timeline of one run: every step, every AI call, how long it took and what it cost. |
| **BYOK** (Bring Your Own Key) | A visitor uses *their own* AI account key, so they pay for their own runs. |

---

## 3. The big picture: the 4 main parts

```
   You (browser)
       │
       ▼
┌──────────────┐   requests & live updates   ┌───────────────────────────┐
│   Frontend   │ ◄─────────────────────────► │         Backend           │
│ React app    │                             │ Python + the AI agent     │
└──────────────┘                             └──┬───────────┬────────────┘
                                                │           │
                                   asks the AI  │           │ "render this code"
                                                ▼           ▼
                                   ┌──────────────┐  ┌──────────────────────┐
                                   │ AI model     │  │ Renderer             │
                                   │ Claude / GPT │  │ Node + real Chrome   │
                                   │ / Gemini     │  │ (sandboxed)          │
                                   └──────────────┘  └──────────────────────┘
                                                │
                                                ▼
                                   ┌──────────────────────────┐
                                   │ Database (PostgreSQL     │
                                   │ + pgvector): knowledge,  │
                                   │ design systems, examples,│
                                   │ saved progress           │
                                   └──────────────────────────┘
```

| Part | Folder | What it does | Built with |
|---|---|---|---|
| **Frontend** | `frontend/` | The website you use: upload, watch the agent live, compare, review, download. | React 19, TypeScript, Vite, Tailwind |
| **Backend** | `backend/` | The brain: runs the agent loop, talks to the AI, searches knowledge, saves everything. | Python 3.12, FastAPI, LangGraph |
| **Renderer** | `renderer/` | A safe "test browser": turns generated code into a page, takes screenshots, compares images, checks accessibility, builds download projects. | Node.js, esbuild, Playwright (headless Chrome), axe-core |
| **Database** | (Docker) | Stores searchable knowledge and the agent's saved progress. | PostgreSQL 16 + pgvector |

**Why a separate renderer?** Running untrusted AI-written code is risky, and turning React code into
a page is something Node.js tools do best. So it lives in its own locked-down service with no
internet access. The Python backend calls it like a tool.

---

## 4. What happens during one run, step by step

Say you upload `pricing.png`.

1. **Upload.** The frontend sends the image to the backend (`POST /api/runs`). The backend checks it
   (type, size), makes clean copies and creates a run folder `data/runs/<run_id>/`.
2. **Live updates start.** The frontend opens a live connection (called **SSE**, Server-Sent Events)
   and every step the agent takes appears on screen as it happens.
3. **Analyze.** The AI looks at the screenshot and writes a structured description: sections,
   colors, fonts, components. A small program also *measures* the real colors from the pixels
   (more accurate than the AI's guess).
4. **Clarify (optional).** If something is unclear ("is this dropdown open or closed?"), the agent
   **pauses and asks you** with multiple-choice answers.
5. **Retrieve (RAG).** It searches its knowledge for what this page needs:
   - documentation for matching shadcn/ui components (e.g. Card, Badge, Button),
   - icon names (e.g. "envelope" → `Mail`),
   - your design system's tokens and components, if you chose one,
   - similar pages it did well before (few-shot examples).
6. **Generate.** The AI writes the React + Tailwind code. You see it streaming in live.
7. **Render.** The renderer bundles the code and opens it in a real (offline) Chrome, takes a
   screenshot, and also runs an accessibility check.
   - If the code doesn't build, the error goes back to the AI to **repair** it (up to 2 times).
8. **Evaluate.** The render is compared with your screenshot:
   - **SSIM** (does it *look* the same?): 40%
   - **Pixel match** (exact pixels): 20%
   - **AI critique** (the AI compares both images and lists problems): 40%
   - Together = the **similarity score**, e.g. 86%. A heatmap shows where they differ.
9. **Decide.** If the score is below the target (90%), the agent **patches** the worst 3 issues
   with small, precise code edits (not a full rewrite), then goes back to step 7.
   It stops when:
   - the score reaches the target,
   - two rounds bring no real improvement,
   - it used all tries (4), or the time or cost budget runs out.
   It always keeps the **best** version: if a fix makes things worse, it goes back.
10. **Review.** It pauses again: you can **approve**, or **drag a box** on the preview and type
    "make this button green" to refine that region.
11. **Finish.** You can download the code as a ready-to-run project (`.zip`), and approved results
    are saved as examples that help future similar screenshots.

All the "pause and continue" logic is handled by **LangGraph**, which saves a checkpoint after every
step in the database. That's why a run can wait for your answer, or even survive a server restart.

---

## 5. Each technology, what it is and why it's here

### Frontend (`frontend/`)
- **React**: builds the interface from components (upload panel, agent steps, viewer, timeline).
- **TypeScript**: JavaScript with types, catches mistakes before running.
- **Vite**: the tool that runs the dev server and builds the site. Very fast.
- **Tailwind CSS**: styling.
- **TanStack Query**: fetches data from the backend and keeps it fresh.
- **Zustand**: a tiny "memory" for the current run's state (steps, scores, code).
- **Sandboxed iframe**: the generated page is shown inside a locked box so its code can't touch the
  app or your data.

### Backend (`backend/`)
- **Python + FastAPI**: the web server and its API (`/api/runs`, `/api/evals`, …).
- **LangGraph**: describes the agent as a graph of steps (analyze → retrieve → generate → render →
  evaluate → patch …) with rules for which step comes next, plus pause/resume and checkpoints.
- **Provider interface** (`app/llm/`): one common "plug" for all AI vendors. The agent never talks
  to a vendor directly, so switching between Claude, GPT and Gemini is a setting.
  - `anthropic_provider.py` → Claude, `openai_provider.py` → GPT, `gemini_provider.py` → Gemini
  - Each one handles its vendor's quirks: retries when busy, timeouts, refusals, cost per call.
- **fastembed**: runs small AI models *on your own computer* (free, private) for search:
  - `bge-small` turns text into embeddings,
  - a **reranker** sorts search results,
  - **CLIP** turns screenshots into embeddings, to find visually similar past runs.
- **uv**: a fast Python package manager (like npm, for Python).

### Renderer (`renderer/`)
- **Node.js + Fastify**: a small web server with `/render`, `/diff` and `/export`.
- **esbuild**: bundles the generated code (and allowed libraries) into one file, in milliseconds.
  It also *enforces a rule*: generated code may only import React, the vendored shadcn/ui
  components, lucide icons and its own files. Anything else is refused.
- **Playwright**: controls a headless Chrome to take the screenshot, with the network blocked.
- **Own SSIM + pixelmatch**: image comparison and the difference heatmap.
- **axe-core**: the standard accessibility checker (missing labels, low contrast, …).

### Database
- **PostgreSQL + pgvector**: one database for everything:
  - **hybrid search** = meaning search (vectors) + keyword search (full-text), merged with a method
    called *Reciprocal Rank Fusion*, then reranked. Measured result: the right document is in the
    top 5 results **96%** of the time (`data/eval/retrieval_results.md`).
  - design systems, saved examples, and the agent's checkpoints.

### Around it
- **Docker Compose**: starts all 4 parts with one command.
- **Langfuse** (optional, self-hosted): shows a timeline (trace) of every run: steps, AI calls,
  tokens, cost.
- **GitHub Actions**: runs all tests on every push, and publishes the static demo to GitHub Pages.

---

## 6. Things that make it more than a demo

- **Measured, not guessed:** a benchmark of 15 screens and an *ablation* (one-shot vs loop vs +RAG
  vs +examples). Results, including the honest "within noise on a small model" finding, are in
  `data/eval/benchmark_results.md` and on the **Evals** page.
- **Safety:**
  - generated code only runs in the locked renderer or a sandboxed iframe;
  - a "prompt injection" test screenshot tells the AI to steal cookies, and the agent ignored it in
    every run;
  - visitors' API keys are never saved or logged.
- **Cost control:** every AI call is priced; each run has a cost limit, and there's a daily limit.
- **Reliability:** retries for busy AI services, timeouts for stuck connections, resume after
  restarts. These were found and fixed by actually running the benchmark.
- **Accessibility:** every render is checked with axe-core.
- **Two demo modes:**
  - **Replay mode:** recorded runs play back step by step: free, no AI calls. The public site
    (GitHub Pages) is this.
  - **Bring your own key:** a visitor pastes their own key and runs it live; they pay, not you.
- **Export:** download a clean Vite + React + Tailwind project with only the components it uses.

---

## 7. Run it on your computer

### What you need to install once
1. **Docker** (on Mac, OrbStack or Docker Desktop). Check with `docker --version`.
2. **Git** (to get the code).
3. An AI key. Easiest free option: a **Gemini API key** from Google AI Studio (free tier).
   - Free tier note: Google may use what you send, so only use sample or public designs.
   - For best quality: an **Anthropic** key (Claude) or an **OpenAI** key, which cost money per run.

### Option A: with Docker (recommended, one command)

```bash
# 1. Get the code
git clone https://github.com/shivam9089/design-to-code.git
cd design-to-code

# 2. Create your settings file and add a key
cp .env.example .env
#    open .env in an editor and set, for the free option:
#      LLM_PROVIDER=gemini
#      GEMINI_API_KEY=your-key-here
#    (never share or commit this file; it's already ignored by git)

# 3. Start everything (first time takes a few minutes: it downloads and builds)
docker compose up -d --build

# 4. Load the component knowledge into the database (once)
docker compose exec backend python -m app.rag.ingest

# 5. Open the app
open http://localhost:5173
```

- Check that everything is healthy: the dot in the top-right should say **system ok**, or open
  `http://localhost:5173/#status`.
- Stop everything: `docker compose down` (your data stays).

### Option B: without Docker (for developers)

Needs **Node 22+** and **uv** (`brew install uv`). Postgres is optional: without it, search and
examples turn off and progress is kept only in memory.

```bash
cp .env.example .env          # add your key as above
make install                  # installs Python and Node packages
cd renderer && npx playwright install chromium && cd ..   # the test browser (once)

make dev-renderer             # terminal 1 → port 4001
make dev-backend              # terminal 2 → port 8000
make dev-frontend             # terminal 3 → open http://localhost:5173
```

### Try these once it runs
1. **A full run:** upload `data/benchmark/pricing.png`, keep "Ask me and let me review" ticked.
   - Watch the steps and the code streaming.
   - Open the tabs: Preview, Overlay, Diff, Code, Context (what it searched), Analysis.
   - At the review, drag a box on the preview, type a change, and click Refine. Then approve.
   - Click **Download code**, unzip it, and run `npm install && npm run dev` inside it.
2. **A design system:** go to **Library**, add the sample "Acme" system, then upload
   `data/benchmark/acme-dashboard.png` with Acme selected.
3. **Replays:** on the empty home page, click any recording to watch a past run (free).
4. **Benchmarks:** `make eval-smoke` (3 quick runs; needs `uv` installed and `make install` once, as
   it runs on your machine and uses the Docker database and renderer), then open the **Evals** page.
5. **Automated tests:** `make test` runs about 270 tests across the three parts, with a fake AI (no cost).

### Common problems
| Problem | Fix |
|---|---|
| "backend offline" | The backend isn't running. Docker: `docker compose ps` and `docker compose logs backend`. |
| "No API key is configured" | Add the key to `.env`, then `docker compose up -d backend` to reload it. |
| "busy / high demand" (Gemini) | The free tier is overloaded; it retries by itself. Try again in a few minutes. |
| Context tab says "no knowledge base" | Run the ingest step (Option A, step 4). |
| Port already in use | Something else uses 5173/8000/4001; stop it or change the port. |

---

## 8. Where things are in the code

| I want to see… | Look in |
|---|---|
| The agent's steps and rules | `backend/app/agent/graph.py` |
| The prompts sent to the AI | `backend/app/agent/prompts/` |
| How the score is calculated | `backend/app/agent/scoring.py` (+ `renderer/src/diff.ts`) |
| AI vendor adapters | `backend/app/llm/` |
| Search (RAG) | `backend/app/rag/` |
| Design systems | `backend/app/designsys/` |
| Benchmarks / evals | `backend/app/evals/`, `data/benchmark/` |
| Replays and bring-your-own-key | `backend/app/demo/`, `frontend/src/features/demo/` |
| The safe test browser | `renderer/src/` |
| The website screens | `frontend/src/features/` |
| Design decisions and history | `PLAN.md`, `PROGRESS.md` |

---

## 9. How to explain it to others

**In 30 seconds:**
> "It's an AI agent that turns a screenshot of a web page into real React code. The key idea is
> that it checks its own work: it renders the code in a real browser, compares it to the
> screenshot, and fixes the differences in a loop. It also searches component documentation and
> your company's design system before writing code, and you can review and correct it."

**In 2 minutes**, add:
1. **The loop:** analyze → retrieve → generate → render → compare → patch, keeping the best
   version and stopping on a target score or budget.
2. **RAG:** hybrid search over component docs, icons, design systems and past results, measured at
   96% recall in the top 5.
3. **Human-in-the-loop:** it asks when unsure and lets you fix a region by drawing a box.
4. **Engineering:**
   - works with Claude, GPT or Gemini;
   - code runs in a sandbox; it's tested against prompt injection;
   - it has cost caps and traces, and resumes after crashes.
5. **Measured:** a benchmark and ablation study with honest results, plus a free public demo
   that replays real runs.

**Questions people often ask:**
- *"Why not just ask ChatGPT?"* One answer is often 85–90% right. The loop catches what it got
  wrong by actually *looking* at the result, and the measured numbers show where it helps.
- *"Is running AI code safe?"* It runs only in an offline, locked-down browser with an import
  allow-list, and the preview iframe can't touch the app.
- *"What does a run cost?"* About $0.03 on a small model at list price (free on the Gemini free
  tier); more on top models. Every call is costed and capped.
- *"What would you do next?"* Run the benchmark on Claude and GPT with repeats, add Figma import
  and multiple screen sizes.
