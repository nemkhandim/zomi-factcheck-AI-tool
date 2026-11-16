# Zomi Fact-Checking

**An AI fact-checking chatbot for Zomi (Tedim Chin) speakers.**

People in Zomi communities receive news, rumours and health advice through Facebook, Messenger and Viber, usually in Zomi, often with no way to check it. Existing fact-checking tools are hard to use for many Zomi people as they barely speak Burmese or don't know English. Zomi Fact-checking tool lets anyone paste a message, a screenshot or a document **in Zomi, English or Burmese** and get back, in their own language:

- **TRUE / FALSE with sources**, when the claim can be verified from trusted sources, or
- **"Not verified yet, please don't share it"**, when it can't. The claim then goes to a human reviewer, and the verdict comes back to the user later.

> TruthLens never invents a verdict. A verdict comes either from a saved fact-check, a professional fact-checker, or a rule-based check of evidence from trusted websites. Everything else goes to a person.

---

## Contents

1. [What it does](#1-what-it-does)
2. [Quick start](#2-quick-start)
3. [How to use it (users)](#3-how-to-use-it-users)
4. [How to use it (reviewers)](#4-how-to-use-it-reviewers)
5. [Common use cases, with examples](#5-common-use-cases-with-examples)
6. [How it works](#6-how-it-works)
7. [Technical decisions](#7-technical-decisions)
8. [Configuration](#8-configuration)
9. [Maintaining the data](#9-maintaining-the-data)
10. [Testing and debugging](#10-testing-and-debugging)
11. [Project structure](#11-project-structure)
12. [Course requirements](#12-course-requirements)
13. [Limitations and future work](#13-limitations-and-future-work)

---

## 1. What it does

| Feature | Details |
|---|---|
| **Multilingual input** | Zomi, English or Burmese text; photos and screenshots; PDF, DOCX and TXT files (up to 5 files, 10 MB each) |
| **Zomi translation** | A careful Zomi → English translation with a confidence score, guided by our own glossary, dictionary, example translations and grammar notes |
| **Three-level fact-checking** | 1. our own saved fact-checks → 2. Google Fact Check (professional fact-checkers) → 3. a research agent that searches trusted news sites. It stops at the first level that gives an answer. |
| **Safe verdicts** | TRUE/FALSE only when trusted evidence clearly agrees; otherwise "not verified" and the claim goes to human review |
| **Answers in the user's language** | Replies in Zomi (default), English or Burmese, whatever language the question was in |
| **Knowledge that grows** | Every verified answer and every reviewer verdict is saved, so the next person who asks gets an instant answer |
| **Memory** | Short-term: follow-up questions in a chat ("What is the source?"). Long-term: with a nickname, it remembers your reply language and tells you when a reviewer has answered a claim you asked about. |
| **Reviewer dashboard** | A separate password-protected app where reviewers see the user's original message, the translation, the evidence and the agent's steps, and give a verdict |
| **Transparency** | Every answer has a "How we got this answer" panel: outcome, claim checked, translation, the checks that passed or failed, and the time per step |

---

## 2. Quick start

### Requirements

- Python 3.11
- [uv](https://docs.astral.sh/uv/) (package manager)
- API keys:
  - **OpenRouter** (all AI models): https://openrouter.ai
  - **Google Fact Check Tools API** (free): https://developers.google.com/fact-check/tools/api
  - **Tavily** (web search, 1,000 free credits/month): https://tavily.com

### Install

```bash
git clone <your-repo-url> zomi_factcheck
cd zomi_factcheck
uv sync
```

### Create `.env` in the project folder

`.env` holds **only secrets and the two go-live switches**. Every other setting is in `factcheck/config.py`.

```
OPENROUTER_API_KEY=sk-or-v1-...
GOOGLE_FACTCHECK_API_KEY=...
TAVILY_API_KEY=...
REVIEWER_PASSWORD=choose-a-strong-password

USE_EXAMPLE_DATA=false
DEBUG_MODE=false
```

> `.env` is in `.gitignore`. Never commit it.

### Check the setup

Show the models, trusted sites and switches (API key hidden):

```bash
python -m factcheck.config
```

Build the fact-check search index:

```bash
python -m factcheck.build_index
```

### Run

The chatbot for users:

```bash
streamlit run app.py
```

The reviewer dashboard (a separate app, password protected):

```bash
streamlit run reviewer.py
```

Both open in your browser. Run them in two terminals to use both at once.

---

## 3. How to use it (users)

1. **Open the chatbot** (`streamlit run app.py`).
2. **Optional: enter a nickname** in the sidebar. With a nickname, TruthLens remembers your reply language and can tell you later when a reviewer has checked a claim you sent. Without one, nothing is stored about you.
3. **Choose your reply language** in the sidebar: **Zomi** (default), English or Burmese. This only changes the *answer's* language. You can always write in any of the three.
4. **Paste or type the message** you want checked, or attach a screenshot or document with the 📎 button.
5. **Watch the status line** while it works, for example "Translating… → Checking our fact-checks… → Searching trusted websites…".
6. **Read the answer.** It streams in your language and is marked with one of these badges:

| Badge | Meaning |
|---|---|
| ✅ **Verified by our reviewers** | Our own human reviewers checked this claim before |
| ✅ **Verified by a professional fact-checker** | Found on Google Fact Check (the publisher is named, e.g. AFP, Reuters) |
| ✅ **Verified from trusted sources** | Trusted news sites clearly agree; the sources are listed |
| ⏳ **Not verified yet** | Not enough reliable information. **Please don't share it yet.** It has been sent to reviewers. |
| ⚠️ **Could not check automatically** | A technical step failed, so it was sent to reviewers instead of guessing |

7. **Open "How we got this answer"** to see the claim that was checked, how your message was understood, which checks passed, and the sources.
8. **Ask follow-up questions** in the same chat, e.g. "What is the source?" or "When was this checked?".
9. **Sidebar buttons:**
   - **New chat** starts a fresh conversation.
   - **Forget me** permanently deletes everything stored for your nickname.

---

## 4. How to use it (reviewers)

1. **Start the dashboard** with `streamlit run reviewer.py` and log in with `REVIEWER_PASSWORD`.
2. The top of the page shows the queue statistics. The **Pending** tab lists claims waiting for a verdict, newest first.
3. **Open a claim** to see:
   - **Why it is here**, e.g. "Not enough reliable evidence"
   - **The user's original message** (as a heading, in the user's language), with the detected language and translation confidence
   - **The English translation**, with a word-by-word breakdown
   - **The evidence** the research agent found, and the checks that passed or failed
   - **The research agent's steps** (which searches it ran)
   - **Steps that failed**, if a technical problem occurred
   - Links to Zomi dictionaries for manual look-ups
4. **Give a verdict:** choose the verdict and write a short explanation in English (and in Zomi, if you can). Then save.
   - The verdict is **saved to the knowledge base**, so the next person asking gets an instant answer.
   - If the user had a nickname, they see your verdict **the next time they open the app**.
5. **Dismiss** items that aren't real claims, are duplicates, or can't be checked.
6. Previously decided claims are in the **Reviewed** tab.

> **Tip:** if you can't confirm a claim yet, leave it pending rather than guessing. A wrong "verified" answer does more harm than a slow one.

---

## 5. Common use cases, with examples

The examples below are real test runs. Timings are approximate and depend on the network and the websites.

### 5.1 A health rumour that was checked before (instant)

> **User (Zomi):** Tuisa dawn leng Covid dam ci hi
> *(English: "Drinking hot water cures COVID.")*

- **Level 1** finds it in our knowledge base (AP News fact-check).
- **Answer:** ✅ FALSE, rated "False" by AP News, with the source link.
- **Time:** a few seconds. No web search needed.

### 5.2 Recent political news, verified from trusted sites

> **User (Zomi):** 49 vei na ASEAN summit ah Min Aung Hlaing kah khuan ngah lo
> *(Translated: "Min Aung Hlaing was not allowed to attend the 49th ASEAN summit.")*

- Levels 1 and 2 had no match the first time, so the **research agent** searched trusted sites.
- **Myanmar Now** and **The Irrawaddy** both reported the ban.
- **Answer:** ✅ TRUE, "Based on trusted sources, this claim is TRUE", with a short summary and both sources.
- The answer was **saved**. Asked again later, in any language, it's answered from level 1 in about 4–7 s.

### 5.3 Local news that trusted sites don't cover (goes to a reviewer)

> **User (Zomi):** PDF Zoland ten ZRA te Saizang khua gei ah gate ah buluh uh a ZRA te minih si ci hi
> *(Translated: "It is reported that PDF Zoland attacked ZRA members at a gate near Saizang village, and two ZRA members died.")*

- The translator keeps the hearsay marker *ci hi* ("it is reported"). That matters for the claim.
- No trusted site reported it, so there's no professional fact-check and no reliable evidence.
- **Answer:** ⏳ "We have not verified this claim yet… Please do not share it until it is verified. Our reviewers will look into it."
- The claim appears in the **reviewer dashboard** with the original Zomi message.

### 5.4 A rumour fact-checked by professionals

> **User (English):** Did the junta arrest the German ambassador?

- **Answer:** ✅ FALSE. Myanmar Now and The Irrawaddy report that the German envoy was **summoned**, not arrested.

Other claims in the knowledge base that users can test, imported from Google Fact Check:
- "Eating garlic protects you from covid" → False (BBC)
- "The Myanmar earthquake was caused by HAARP" → no evidence (Full Fact)
- "Everyone in Myanmar over 18 must join the army, it was announced on TV" → False (AFP)
- "The UN declared war on Myanmar after the coup" → False (AFP, BOOM)

### 5.5 A follow-up question (short-term memory)

> **User:** Drinking hot water cures covid
> **Bot:** ✅ FALSE …
> **User:** What is the source?
> **Bot:** answers from the conversation: AP News, with the link.

### 5.6 A screenshot or document

Attach a screenshot of a Facebook post, or a PDF or Word file. TruthLens reads the text (including text inside images), adds it to the message and checks the main claim in it.

### 5.7 Not a claim

> **User:** Hello! / Thank you
> **Bot:** a short friendly reply. Nothing is checked or queued.

Opinions and questions that can't be checked as facts are answered with a note that there is no factual claim to check.

---

## 6. How it works

### 6.1 The pipeline (LangGraph)

```mermaid
graph TD
    START([User message]) --> A[read_attachments]
    A --> T[translate_in<br/>Zomi → English + claim]
    T --> U[understand<br/>new claim / follow-up / chit-chat]
    U -->|follow-up| F[answer_followup]
    U -->|chit-chat| D
    U -->|new claim| X[extract_claim]
    X -->|not a claim| D
    X --> R[recall_user<br/>long-term memory]
    R --> L1[1. local_check<br/>our fact-checks]
    L1 -->|found| D[decide]
    L1 -->|not found| L2[2. online_check<br/>Google Fact Check]
    L2 -->|found| D
    L2 -->|not found| L3[3. research agent<br/>trusted websites]
    L3 --> V[verify<br/>rule-based gate]
    V --> D
    F --> W
    D --> W[write_reply<br/>template → user's language]
    W --> S[save_verified<br/>knowledge base]
    S -->|not verified| Q[enqueue<br/>reviewer queue]
    S --> M[remember]
    Q --> M
    M --> END([Answer])
```

To regenerate the diagram from the code:

```bash
python -c "from factcheck.graph import build_graph; print(build_graph().get_graph().draw_mermaid())"
```

Paste the output into https://mermaid.live.

### 6.2 The research agent (level 3)

A small LangGraph agent with **function calling**:

```mermaid
graph LR
    S([claim]) --> A[agent<br/>chooses queries]
    A -->|tool calls| T[tools<br/>3 searches in parallel]
    T --> E([evidence list])
```

- **Tools:** `search_trusted_web(query, recent)` (Tavily, limited to the trusted-site list) and `lookup_zomi_words(text)` (our dictionary).
- The agent asks for **about 3 searches at once**, and they run **in parallel**.
- **Only the tools** add sources to the evidence list, so the AI cannot invent a source.
- A **relevance filter** drops results that don't mention any key name from the claim or query (e.g. *Zoland*, *ZRA*, *Saizang*). Burmese-script results are always kept.

### 6.3 Outcomes

| Outcome | When | What the user gets |
|---|---|---|
| `verified_local` | Same claim found in our reviewers' fact-checks | Instant verdict with explanation |
| `verified_online` | Same claim found on Google Fact Check | Instant verdict, publisher named |
| `ai_verified` | Trusted sources clearly support or contradict the claim | TRUE/FALSE with sources (saved for next time) |
| `evidence` | Strong evidence but no clear yes/no | Summary of what sources say; sent to reviewers |
| `not_verified` | Not enough reliable evidence | "Don't share yet"; sent to reviewers |
| `degraded` | A critical step (translation, finding the claim) failed | "Could not check automatically"; sent to reviewers |
| `followup` / `chitchat` / `not_claim` | Conversation | Normal reply |

### 6.4 Memory

- **Short-term:** each chat thread's history is saved by a LangGraph **checkpointer** (SQLite, `data/checkpoints.db`). The `understand` step uses the last 6 turns to resolve follow-ups like "Is that true?".
- **Long-term, per user** (`data/memory.db`, only with a nickname): reply language, claims asked before ("You asked about this claim before, on …") and reviewer updates delivered on the next visit. **Forget me** deletes it all.
- **Long-term, shared:** the knowledge base `data/checked_facts.jsonl`, used by everyone.

---

## 7. Technical decisions

### 7.1 One API, a model per task (OpenRouter)

All models are called through **OpenRouter**, using the OpenAI API format (`langchain_openai.ChatOpenAI` with OpenRouter's base URL). One key gives access to models from Google, Anthropic and OpenAI, and changing a model is a one-line change in `config.py`.

| Task | Model | Why |
|---|---|---|
| Zomi → English (incoming) | `google/gemini-2.5-pro` | Best Zomi understanding in our tests (see 7.3) |
| English → Zomi (replies) | `google/gemini-2.5-flash` | Fast (≈2–3 s); replies are short template text |
| Understand, find claim, compare, research agent, verify | `anthropic/claude-haiku-4.5` | Fast, reliable function calling and structured output |
| Photos and screenshots | `openai/gpt-5-mini` | Reads images |

### 7.2 Translation without fine-tuning: "RAG for language"

There is no large Zomi training dataset, so instead of training a model we **give the model our language knowledge with every message**:

- `language_helper.py` looks up the words in the message in our **glossary**, **dictionary** and **example translation pairs** (TF-IDF for similar examples), plus **grammar notes** (`grammar.md`).
- The prompt asks the model to work **word by word → literal → meaning**, and to report a **confidence score** and any uncertain words.
- Translations below **50% confidence** are not auto-verified; they go to reviewers.
- **English messages skip translation** (detected by a quick word check, with no AI call).
- Results are **cached** (`data/translation_cache.json`), so the same message is never translated twice.

The language data is written by a Zomi speaker. Improving it is the main way to improve translation quality (see 9.1).

### 7.3 Why Gemini Pro for incoming translation (tested)

We compared models on real Zomi sentences (`tools/translation_profile.py`). The key test was the hearsay marker ***ci hi*** ("it is said / reportedly"):

| Setup | Time | *ci hi* read correctly? |
|---|---|---|
| Gemini 2.5 Pro | 9–10 s | ✓ in every run |
| Gemini 2.5 Flash (no thinking) | 1.5 s | ✗ once, ✓ once (inconsistent) |
| Gemini Flash, 512 thinking tokens | 4.5 s | ✗ ("PDF Zoland **said** that…") |
| Gemini Flash, 1024 thinking tokens | 6.6 s | ✓ |

Flash was faster but **inconsistent, and always reported 90% confidence**, even when it was wrong, so a confidence safety net couldn't catch its mistakes. Reading *ci hi* wrongly changes the claim from "there is a report that…" to "PDF Zoland said…". Because translation decides **which claim is checked**, we chose correctness over speed.

### 7.4 Source priority: stop at the first answer

1. **Our fact-checks** (local, free, instant)
2. **Google Fact Check** (professional fact-checkers, free API)
3. **Research agent** (web search, slowest, uses Tavily credits)

Each level only runs if the previous one found nothing. A claim that's already known never triggers a web search.

### 7.5 The AI never writes the verdict on its own

- In **verify**, the AI only **judges each evidence item** (supports / contradicts / related, same event or not). **Code rules** then decide, and every check must pass:
  - the translation is confident enough
  - there is at least 1 independent trusted publisher (or professional fact-check) about *this* claim
  - the sources don't contradict each other
  - the sources point to one answer
  - the evidence is recent enough, for time-sensitive claims
- **Replies are templates** filled with stored data. The AI only translates them.
- A **verdict-word filter** removes words like "true" or "false" from AI-written summaries, so a summary can't contradict the official verdict.
- **Matching a saved fact-check** uses embeddings to find candidates, then the AI confirms it is the **same claim** (not just a similar topic). Invented IDs are ignored.

### 7.6 Hybrid: instant answers plus human review

A purely automatic fact-checker would either guess (dangerous) or refuse most local news (useless). TruthLens answers instantly **when it can verify**, and otherwise says so honestly and hands the claim to a person. Reviewer verdicts are saved and reused, so **the system gets better with every review**.

### 7.7 Trusted sources only

Web search is limited to a list in `config.py` (`TRUSTED_SITES`): international fact-checkers and news (AFP Fact Check, Reuters, AP, BBC, WHO, UNICEF) and Myanmar outlets (Mizzima, The Irrawaddy, Myanmar Now). The list is enforced twice: in the search request, and again on every result URL.

### 7.8 Retrieval: multilingual embeddings

- **Model:** `intfloat/multilingual-e5-small` (small, runs locally, handles many languages) with a **Chroma** vector store in `vectordb/`.
- The index **rebuilds itself** when `checked_facts.jsonl` changes. A **TF-IDF** retriever is available as a fallback (`RETRIEVER = "tfidf"`).
- A similarity of **≥ 0.95** counts as a near-exact match and is answered **without** an AI comparison (faster for repeated questions).

### 7.9 Latency work

Measured on new and repeated questions while building:

| Case | Before | After | Main changes |
|---|---|---|---|
| New Zomi claim | ~66 s | ~25–30 s | Fast reply model; parallel searches in one round; claim found inside the translation call; relevance filter |
| New English claim | ~42 s | ~15–20 s | + translation skipped for English |
| Known claim | ~15 s | ~4–7 s | Translation cache; near-exact match skip |

Every step is timed. The **⏱ Timing** panel under each answer shows where the time went.

### 7.10 Error handling

- Every pipeline step is wrapped in a `@safe` decorator with a **safe fallback**.
- **Short network problems** (connection drops, timeouts, a busy service) are **retried once** after 2 s. The model client also retries each call up to 3 times.
- **Critical steps** (translation, finding the claim): if they fail, the turn is marked *degraded* and **can never produce a verdict**; it goes to reviewers.
- **Non-critical steps** (fact-check search, Google, research, verify, reply, memory): if they fail, the check **continues** with the other steps.
- Users and reviewers see a **plain-language message** ("Our fact-checks: could not connect to the AI service. Continued with the other steps."). Technical details go to `logs/truthlens.log`.
- **Inputs are validated:** file count, size and type, and text length.

### 7.11 Settings vs secrets

- `factcheck/config.py`: **all normal settings** (models, trusted sites, thresholds, limits).
- `.env`: **only secrets** (API keys, reviewer password) and the two go-live switches (`USE_EXAMPLE_DATA`, `DEBUG_MODE`).

### 7.12 Example-data guard

Demo fact-checks are marked `"example": true`. They are **never** used as evidence or for a verdict. With `USE_EXAMPLE_DATA=true`, the app shows a **DEMO DATA** banner.

### 7.13 Privacy

- There are no accounts. A nickname is optional, and nothing is stored without one.
- **Forget me** deletes all stored data for a nickname.
- `DEBUG_MODE=true` logs user messages for testing. **Set it to `false` for real users.**
- The reviewer dashboard is password protected (constant-time comparison).

---

## 8. Configuration

All in `factcheck/config.py`. The most useful settings:

| Setting | Default | Meaning |
|---|---|---|
| `TRANSLATION_MODEL` | `google/gemini-2.5-pro` | Incoming Zomi → English |
| `REPLY_MODEL` | `google/gemini-2.5-flash` | Replies into the user's language |
| `CHAT_MODEL` | `anthropic/claude-haiku-4.5` | All other AI steps |
| `VISION_MODEL` | `openai/gpt-5-mini` | Images |
| `TRUSTED_SITES` | 10 sites | Web research is limited to these |
| `RESEARCH_MAX_ROUNDS` | `1` | Search rounds for the research agent |
| `WEB_MAX_RESULTS` | `3` | Results per web search |
| `MIN_TRANSLATION_CONFIDENCE` | `0.5` | Below this, no automatic verdict |
| `MIN_INDEPENDENT_SOURCES` | `1` | Trusted publishers needed for TRUE/FALSE |
| `MATCH_THRESHOLD_NEURAL` | `0.75` | Minimum similarity to consider a saved fact-check |
| `EXACT_MATCH_SCORE` | `0.95` | Near-exact match: answer without an AI comparison |
| `RECENT_DAYS` | `60` | "Recent" for time-sensitive claims |
| `AUDIT_AI_VERDICTS` | `False` | `True`: also send AI-verified answers to reviewers for a second look |
| `IMPORT_TOPICS` | Myanmar-related list | Topics for the Google Fact Check import |

`python -m factcheck.config` prints the current settings.

---

## 9. Maintaining the data

### 9.1 Zomi language data (`data/`)

| File | Content |
|---|---|
| `glossary.csv` | Key terms with fixed translations (place names, organisations, recurring news words) |
| `dictionary.csv` | General Zomi ↔ English words |
| `translation_pairs.csv` | Example sentences with their translations |
| `grammar.md` | Grammar notes, e.g. markers like *ten* (doer of an action) and *ci hi* (hearsay) |

After editing:

Check the files for empty rows, leftover TODOs and duplicates:

```bash
python tools/check_language_data.py
```

Clear the translation cache, so the new data is used:

```bash
python -c "from factcheck.translate import clear_cache; clear_cache()"
```

Then restart the app. Language data doesn't need an index.

### 9.2 The knowledge base (`data/checked_facts.jsonl`)

One fact-check per line. ID prefixes: `TL-` reviewers, `OF-` Google Fact Check, `AI-` verified from trusted sources, `EX-` examples.

Grow it by:
1. **Reviewing the queue**: every reviewer verdict is saved.
2. **Importing professional fact-checks:**
   Make a backup and look at what would be imported (nothing is saved yet):
   ```bash
   cp data/checked_facts.jsonl data/checked_facts.backup.jsonl
   python -m tools.import_google_factchecks --dry-run
   ```
   Then import and rebuild the index:
   ```bash
   python -m tools.import_google_factchecks
   python -m factcheck.build_index
   ```
   Duplicates (same link or same text) are skipped.

> **Verdicts age.** "X was barred from the summit" stays true; "the road is closed" may not. Every entry records `date_checked`.

---

## 10. Testing and debugging

### 10.1 Automated tests (pytest)

There are two layers of tests in `tests/`:

| Layer | File | What it does | Cost / time |
|---|---|---|---|
| **Pipeline integration tests** | `test_pipeline_integration.py` | Runs the **real LangGraph pipeline end to end** with fake AI models, a fake Google Fact Check and a fake research agent. Checks the outcome, which steps ran, what was saved and what was queued. All data goes to a temporary folder. | Free, a few seconds |
| **Live end-to-end tests** | `test_live_pipeline.py` | Real models, real Google Fact Check, real web search on 5 known claims (Zomi and English). Uses a **copy** of the knowledge base, so real data is never changed. | API credits, ~1–2 min |

Setup (once), then add to `pyproject.toml`:

```bash
uv add --dev pytest
```

```toml
[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["tests"]
```

Run:

Integration tests (after every change):

```bash
python -m pytest -v
```

Live tests (before a release or submission):

```bash
RUN_LIVE=1 python -m pytest -m live -v -s
```

**What the integration tests check**

| Area | Tests |
|---|---|
| Source priority | A known claim stops at level 1 (no Google, no research) · a Google match is answered, the publisher named, and the claim saved as `OF-` · strong trusted evidence gives TRUE and is saved as `AI-` |
| Safety: no verdict without evidence | Weak evidence → `not_verified` and queued, nothing saved · low translation confidence blocks even a perfect match · example data never becomes a match |
| Error handling | A failed translation (critical) → `degraded` and queued · a failed level 1 (non-critical) → continues with Google and research · error messages are plain language |
| Memory | A follow-up question is answered from the same chat · separate chats don't share history |

**What the live tests check:** a known health rumour → verified · the ASEAN claim in Zomi → verified · garlic/COVID → verified · a greeting → not a claim · the Saizang claim in Zomi → not verified. Each prints its outcome and total time.

### 10.2 Manual checks in the terminal

| Check | Command |
|---|---|
| Whole pipeline (a two-turn conversation) | `python -m factcheck.graph "Drinking hot water cures covid" "What is the source?"` |
| Translation only (word by word, literal, meaning, confidence) | `python -m factcheck.translate "49 vei na ASEAN summit ah Min Aung Hlaing kah khuan ngah lo"` |
| Compare translation models on one sentence (time, tokens, result) | `python -m tools.translation_profile "a Zomi sentence"` |
| Research agent only (queries, evidence, time) | `python -m factcheck.research_agent "Min Aung Hlaing was not allowed to attend the 49th ASEAN summit"` |
| Fact-check search index | `python -m factcheck.build_index` |

> Files inside `factcheck/` and `tools/` must be run with `python -m package.module` (no `.py`). Running them by file path causes "attempted relative import with no known parent package".

**Debug mode** (`DEBUG_MODE=true` in `.env`): shows each message's translation and per-step timing in the app, and writes `TRANSLATION` and `TIMING` lines to `logs/truthlens.log`.

---

## 11. Project structure

```
zomi_factcheck/
├── app.py                      # Streamlit chatbot (users)
├── reviewer.py                 # Streamlit reviewer dashboard (separate app)
├── .env                        # secrets + go-live switches (not in git)
├── factcheck/
│   ├── config.py               # all settings
│   ├── llm.py                  # model per task (OpenRouter, OpenAI format)
│   ├── prompts.py              # every prompt in one place
│   ├── logs.py                 # logging + progress messages for the UI
│   ├── language_helper.py      # glossary / dictionary / examples / grammar lookup
│   ├── translate.py            # Zomi <-> English, confidence, cache, English detection
│   ├── attachments.py          # images (vision), PDF, DOCX, TXT; validation
│   ├── retrieval.py            # knowledge base + vector store (Chroma / TF-IDF)
│   ├── build_index.py          # build and test the search index
│   ├── online_factcheck.py     # Google Fact Check Tools API
│   ├── research_agent.py       # LangGraph agent: function calling, parallel web search
│   ├── verification.py         # evidence judging + rule-based gate
│   ├── review_queue.py         # SQLite queue for human review
│   ├── memory.py               # long-term memory per nickname
│   └── graph.py                # the main LangGraph pipeline + streaming
├── tests/
│   ├── conftest.py                 # real pipeline + fake services, temporary data folder
│   ├── test_pipeline_integration.py # 12 end-to-end tests (free, fast)
│   └── test_live_pipeline.py       # 5 live tests with real APIs (RUN_LIVE=1)
├── tools/
│   ├── check_language_data.py      # validate the language CSV files
│   ├── import_google_factchecks.py # grow the knowledge base
│   └── translation_profile.py      # compare translation models
├── data/
│   ├── checked_facts.jsonl     # knowledge base
│   ├── glossary.csv, dictionary.csv, translation_pairs.csv, grammar.md
│   ├── translation_cache.json  # cached translations
│   ├── review_queue.db, memory.db, checkpoints.db
│   └── uploads/                # files users sent (for reviewers)
├── vectordb/                   # Chroma index (rebuilt automatically)
└── logs/truthlens.log
```

---

## 12. Course requirements

| Requirement | Where |
|---|---|
| **AI agents** | The pipeline is an agentic workflow; the **research agent** decides which searches to run and calls tools (`research_agent.py`) |
| **Streamlit** | `app.py` (users) and `reviewer.py` (reviewers) |
| **LangGraph / LangChain** | `graph.py` (StateGraph with conditional routing, checkpointer, streaming); `research_agent.py` (agent loop); LangChain models and tools |
| **Short-term memory** | LangGraph checkpointer per chat thread; follow-up answering |
| **Long-term memory** | `memory.py` (per nickname) and the shared, growing knowledge base |
| **OpenAI API** | All models are called through the OpenAI API format (via OpenRouter) |
| **Prompt engineering** | `prompts.py`: word-by-word → literal → meaning translation, claim extraction, same-claim matching, evidence judging, reply templates |
| **Function calling** | Research agent tools (`bind_tools`); structured outputs with Pydantic schemas (`with_structured_output(method="function_calling")`) |
| **Testing** | `tests/`: end-to-end pipeline integration tests and live tests (Section 10) |

---

## 13. Limitations and future work

**Limitations**
- **Zomi coverage** depends on our language data. Rare words, slang and dialects lower the confidence and send messages to reviewers.
- **Local news** (villages, townships) is often not on the trusted sites, so those claims usually need a reviewer.
- **New Zomi messages take about 25–30 s.** Careful translation takes about 10 s of that.
- **Imported fact-checks** include older claims and some about neighbouring countries.
- **Tavily's free plan** allows 1,000 searches per month.

**Future work**
- Grow the Zomi language data, and add Zomi wording (`claim_zomi`) to common fact-checks
- Merge near-duplicate fact-checks (same claim, several fact-checkers)
- Show how old a verdict is for time-sensitive claims
- Search in Burmese script for Myanmar-language outlets
- A larger evaluation set of Zomi claims with known answers, measuring accuracy and time (extending the live tests)
- A Zomi interface (in progress)

---

## Acknowledgements and data sources

- Fact-checks: Google Fact Check Tools API and the publishers named in each entry (AFP Fact Check, AP News, BBC, Full Fact, BOOM, FACTLY, VOA and others)
- News: the trusted sites listed in `config.py`
- Web search: Tavily
- Embeddings: `intfloat/multilingual-e5-small`
- Zomi language data: written for this project; the reviewer dashboard links to zomidictionary.com and tongdot.com for manual look-ups

**An AI fact-checking chatbot for Zomi (Tedim Chin) speakers.**

People in Zomi communities receive news, rumours and health advice through Facebook, Messenger and Viber, usually in Zomi, often with no way to check it. TruthLens Zomi lets anyone paste a message, a screenshot or a document **in Zomi, English or Burmese** and get back, in their own language:

- **TRUE / FALSE with sources**, when the claim can be verified from trusted sources, or
- **"Not verified yet, please don't share it"**, when it can't. The claim then goes to a human reviewer, and the verdict comes back to the user later.

> TruthLens never invents a verdict. A verdict comes either from a saved fact-check, a professional fact-checker, or a rule-based check of evidence from trusted websites. Everything else goes to a person.

---

## Contents

1. [What it does](#1-what-it-does)
2. [Quick start](#2-quick-start)
3. [How to use it (users)](#3-how-to-use-it-users)
4. [How to use it (reviewers)](#4-how-to-use-it-reviewers)
5. [Common use cases, with examples](#5-common-use-cases-with-examples)
6. [How it works](#6-how-it-works)
7. [Technical decisions](#7-technical-decisions)
8. [Configuration](#8-configuration)
9. [Maintaining the data](#9-maintaining-the-data)
10. [Testing and debugging](#10-testing-and-debugging)
11. [Project structure](#11-project-structure)
12. [Course requirements](#12-course-requirements)
13. [Limitations and future work](#13-limitations-and-future-work)

---

## 1. What it does

| Feature | Details |
|---|---|
| **Multilingual input** | Zomi, English or Burmese text; photos and screenshots; PDF, DOCX and TXT files (up to 5 files, 10 MB each) |
| **Zomi translation** | A careful Zomi → English translation with a confidence score, guided by our own glossary, dictionary, example translations and grammar notes |
| **Three-level fact-checking** | 1. our own saved fact-checks → 2. Google Fact Check (professional fact-checkers) → 3. a research agent that searches trusted news sites. It stops at the first level that gives an answer. |
| **Safe verdicts** | TRUE/FALSE only when trusted evidence clearly agrees; otherwise "not verified" and the claim goes to human review |
| **Answers in the user's language** | Replies in Zomi (default), English or Burmese, whatever language the question was in |
| **Knowledge that grows** | Every verified answer and every reviewer verdict is saved, so the next person who asks gets an instant answer |
| **Memory** | Short-term: follow-up questions in a chat ("What is the source?"). Long-term: with a nickname, it remembers your reply language and tells you when a reviewer has answered a claim you asked about. |
| **Reviewer dashboard** | A separate password-protected app where reviewers see the user's original message, the translation, the evidence and the agent's steps, and give a verdict |
| **Transparency** | Every answer has a "How we got this answer" panel: outcome, claim checked, translation, the checks that passed or failed, and the time per step |

---

## 2. Quick start

### Requirements

- Python 3.11
- [uv](https://docs.astral.sh/uv/) (package manager)
- API keys:
  - **OpenRouter** (all AI models): https://openrouter.ai
  - **Google Fact Check Tools API** (free): https://developers.google.com/fact-check/tools/api
  - **Tavily** (web search, 1,000 free credits/month): https://tavily.com

### Install

```bash
git clone <your-repo-url> zomi_factcheck
cd zomi_factcheck
uv sync
```

### Create `.env` in the project folder

`.env` holds **only secrets and the two go-live switches**. Every other setting is in `factcheck/config.py`.

```
OPENROUTER_API_KEY=sk-or-v1-...
GOOGLE_FACTCHECK_API_KEY=...
TAVILY_API_KEY=...
REVIEWER_PASSWORD=choose-a-strong-password

USE_EXAMPLE_DATA=false
DEBUG_MODE=false
```

> `.env` is in `.gitignore`. Never commit it.

### Check the setup

```bash
python -m factcheck.config        # shows models, trusted sites and switches (API key hidden)
python -m factcheck.build_index   # builds the fact-check search index
```

### Run

```bash
streamlit run app.py         # the chatbot for users
streamlit run reviewer.py    # the reviewer dashboard (separate app, password protected)
```

Both open in your browser. Run them in two terminals to use both at once.

---

## 3. How to use it (users)

1. **Open the chatbot** (`streamlit run app.py`).
2. **Optional: enter a nickname** in the sidebar. With a nickname, TruthLens remembers your reply language and can tell you later when a reviewer has checked a claim you sent. Without one, nothing is stored about you.
3. **Choose your reply language** in the sidebar: **Zomi** (default), English or Burmese. This only changes the *answer's* language. You can always write in any of the three.
4. **Paste or type the message** you want checked, or attach a screenshot or document with the 📎 button.
5. **Watch the status line** while it works, for example "Translating… → Checking our fact-checks… → Searching trusted websites…".
6. **Read the answer.** It streams in your language and is marked with one of these badges:

| Badge | Meaning |
|---|---|
| ✅ **Verified by our reviewers** | Our own human reviewers checked this claim before |
| ✅ **Verified by a professional fact-checker** | Found on Google Fact Check (the publisher is named, e.g. AFP, Reuters) |
| ✅ **Verified from trusted sources** | Trusted news sites clearly agree; the sources are listed |
| ⏳ **Not verified yet** | Not enough reliable information. **Please don't share it yet.** It has been sent to reviewers. |
| ⚠️ **Could not check automatically** | A technical step failed, so it was sent to reviewers instead of guessing |

7. **Open "How we got this answer"** to see the claim that was checked, how your message was understood, which checks passed, and the sources.
8. **Ask follow-up questions** in the same chat, e.g. "What is the source?" or "When was this checked?".
9. **Sidebar buttons:**
   - **New chat** starts a fresh conversation.
   - **Forget me** permanently deletes everything stored for your nickname.

---

## 4. How to use it (reviewers)

1. **Start the dashboard** with `streamlit run reviewer.py` and log in with `REVIEWER_PASSWORD`.
2. The top of the page shows the queue statistics. The **Pending** tab lists claims waiting for a verdict, newest first.
3. **Open a claim** to see:
   - **Why it is here**, e.g. "Not enough reliable evidence"
   - **The user's original message** (as a heading, in the user's language), with the detected language and translation confidence
   - **The English translation**, with a word-by-word breakdown
   - **The evidence** the research agent found, and the checks that passed or failed
   - **The research agent's steps** (which searches it ran)
   - **Steps that failed**, if a technical problem occurred
   - Links to Zomi dictionaries for manual look-ups
4. **Give a verdict:** choose the verdict and write a short explanation in English (and in Zomi, if you can). Then save.
   - The verdict is **saved to the knowledge base**, so the next person asking gets an instant answer.
   - If the user had a nickname, they see your verdict **the next time they open the app**.
5. **Dismiss** items that aren't real claims, are duplicates, or can't be checked.
6. Previously decided claims are in the **Reviewed** tab.

> **Tip:** if you can't confirm a claim yet, leave it pending rather than guessing. A wrong "verified" answer does more harm than a slow one.

---

## 5. Common use cases, with examples

The examples below are real test runs. Timings are approximate and depend on the network and the websites.

### 5.1 A health rumour that was checked before (instant)

> **User (Zomi):** Tuisa dawn leng Covid dam ci hi
> *(English: "Drinking hot water cures COVID.")*

- **Level 1** finds it in our knowledge base (AP News fact-check).
- **Answer:** ✅ FALSE, rated "False" by AP News, with the source link.
- **Time:** a few seconds. No web search needed.

### 5.2 Recent political news, verified from trusted sites

> **User (Zomi):** 49 vei na ASEAN summit ah Min Aung Hlaing kah khuan ngah lo
> *(Translated: "Min Aung Hlaing was not allowed to attend the 49th ASEAN summit.")*

- Levels 1 and 2 had no match the first time, so the **research agent** searched trusted sites.
- **Myanmar Now** and **The Irrawaddy** both reported the ban.
- **Answer:** ✅ TRUE, "Based on trusted sources, this claim is TRUE", with a short summary and both sources.
- The answer was **saved**. Asked again later, in any language, it's answered from level 1 in about 4–7 s.

### 5.3 Local news that trusted sites don't cover (goes to a reviewer)

> **User (Zomi):** PDF Zoland ten ZRA te Saizang khua gei ah gate ah buluh uh a ZRA te minih si ci hi
> *(Translated: "It is reported that PDF Zoland attacked ZRA members at a gate near Saizang village, and two ZRA members died.")*

- The translator keeps the hearsay marker *ci hi* ("it is reported"). That matters for the claim.
- No trusted site reported it, so there's no professional fact-check and no reliable evidence.
- **Answer:** ⏳ "We have not verified this claim yet… Please do not share it until it is verified. Our reviewers will look into it."
- The claim appears in the **reviewer dashboard** with the original Zomi message.

### 5.4 A rumour fact-checked by professionals

> **User (English):** Did the junta arrest the German ambassador?

- **Answer:** ✅ FALSE. Myanmar Now and The Irrawaddy report that the German envoy was **summoned**, not arrested.

Other claims in the knowledge base that users can test, imported from Google Fact Check:
- "Eating garlic protects you from covid" → False (BBC)
- "The Myanmar earthquake was caused by HAARP" → no evidence (Full Fact)
- "Everyone in Myanmar over 18 must join the army, it was announced on TV" → False (AFP)
- "The UN declared war on Myanmar after the coup" → False (AFP, BOOM)

### 5.5 A follow-up question (short-term memory)

> **User:** Drinking hot water cures covid
> **Bot:** ✅ FALSE …
> **User:** What is the source?
> **Bot:** answers from the conversation: AP News, with the link.

### 5.6 A screenshot or document

Attach a screenshot of a Facebook post, or a PDF or Word file. TruthLens reads the text (including text inside images), adds it to the message and checks the main claim in it.

### 5.7 Not a claim

> **User:** Hello! / Thank you
> **Bot:** a short friendly reply. Nothing is checked or queued.

Opinions and questions that can't be checked as facts are answered with a note that there is no factual claim to check.

---

## 6. How it works

### 6.1 The pipeline (LangGraph)

```mermaid
graph TD
    START([User message]) --> A[read_attachments]
    A --> T[translate_in<br/>Zomi → English + claim]
    T --> U[understand<br/>new claim / follow-up / chit-chat]
    U -->|follow-up| F[answer_followup]
    U -->|chit-chat| D
    U -->|new claim| X[extract_claim]
    X -->|not a claim| D
    X --> R[recall_user<br/>long-term memory]
    R --> L1[1. local_check<br/>our fact-checks]
    L1 -->|found| D[decide]
    L1 -->|not found| L2[2. online_check<br/>Google Fact Check]
    L2 -->|found| D
    L2 -->|not found| L3[3. research agent<br/>trusted websites]
    L3 --> V[verify<br/>rule-based gate]
    V --> D
    F --> W
    D --> W[write_reply<br/>template → user's language]
    W --> S[save_verified<br/>knowledge base]
    S -->|not verified| Q[enqueue<br/>reviewer queue]
    S --> M[remember]
    Q --> M
    M --> END([Answer])
```

To regenerate the diagram from the code:

```bash
python -c "from factcheck.graph import build_graph; print(build_graph().get_graph().draw_mermaid())"
```

Paste the output into https://mermaid.live.

### 6.2 The research agent (level 3)

A small LangGraph agent with **function calling**:

```mermaid
graph LR
    S([claim]) --> A[agent<br/>chooses queries]
    A -->|tool calls| T[tools<br/>3 searches in parallel]
    T --> E([evidence list])
```

- **Tools:** `search_trusted_web(query, recent)` (Tavily, limited to the trusted-site list) and `lookup_zomi_words(text)` (our dictionary).
- The agent asks for **about 3 searches at once**, and they run **in parallel**.
- **Only the tools** add sources to the evidence list, so the AI cannot invent a source.
- A **relevance filter** drops results that don't mention any key name from the claim or query (e.g. *Zoland*, *ZRA*, *Saizang*). Burmese-script results are always kept.

### 6.3 Outcomes

| Outcome | When | What the user gets |
|---|---|---|
| `verified_local` | Same claim found in our reviewers' fact-checks | Instant verdict with explanation |
| `verified_online` | Same claim found on Google Fact Check | Instant verdict, publisher named |
| `ai_verified` | Trusted sources clearly support or contradict the claim | TRUE/FALSE with sources (saved for next time) |
| `evidence` | Strong evidence but no clear yes/no | Summary of what sources say; sent to reviewers |
| `not_verified` | Not enough reliable evidence | "Don't share yet"; sent to reviewers |
| `degraded` | A critical step (translation, finding the claim) failed | "Could not check automatically"; sent to reviewers |
| `followup` / `chitchat` / `not_claim` | Conversation | Normal reply |

### 6.4 Memory

- **Short-term:** each chat thread's history is saved by a LangGraph **checkpointer** (SQLite, `data/checkpoints.db`). The `understand` step uses the last 6 turns to resolve follow-ups like "Is that true?".
- **Long-term, per user** (`data/memory.db`, only with a nickname): reply language, claims asked before ("You asked about this claim before, on …") and reviewer updates delivered on the next visit. **Forget me** deletes it all.
- **Long-term, shared:** the knowledge base `data/checked_facts.jsonl`, used by everyone.

---

## 7. Technical decisions

### 7.1 One API, a model per task (OpenRouter)

All models are called through **OpenRouter**, using the OpenAI API format (`langchain_openai.ChatOpenAI` with OpenRouter's base URL). One key gives access to models from Google, Anthropic and OpenAI, and changing a model is a one-line change in `config.py`.

| Task | Model | Why |
|---|---|---|
| Zomi → English (incoming) | `google/gemini-2.5-pro` | Best Zomi understanding in our tests (see 7.3) |
| English → Zomi (replies) | `google/gemini-2.5-flash` | Fast (≈2–3 s); replies are short template text |
| Understand, find claim, compare, research agent, verify | `anthropic/claude-haiku-4.5` | Fast, reliable function calling and structured output |
| Photos and screenshots | `openai/gpt-5-mini` | Reads images |

### 7.2 Translation without fine-tuning: "RAG for language"

There is no large Zomi training dataset, so instead of training a model we **give the model our language knowledge with every message**:

- `language_helper.py` looks up the words in the message in our **glossary**, **dictionary** and **example translation pairs** (TF-IDF for similar examples), plus **grammar notes** (`grammar.md`).
- The prompt asks the model to work **word by word → literal → meaning**, and to report a **confidence score** and any uncertain words.
- Translations below **50% confidence** are not auto-verified; they go to reviewers.
- **English messages skip translation** (detected by a quick word check, with no AI call).
- Results are **cached** (`data/translation_cache.json`), so the same message is never translated twice.

The language data is written by a Zomi speaker. Improving it is the main way to improve translation quality (see 9.1).

### 7.3 Why Gemini Pro for incoming translation (tested)

We compared models on real Zomi sentences (`tools/translation_profile.py`). The key test was the hearsay marker ***ci hi*** ("it is said / reportedly"):

| Setup | Time | *ci hi* read correctly? |
|---|---|---|
| Gemini 2.5 Pro | 9–10 s | ✓ in every run |
| Gemini 2.5 Flash (no thinking) | 1.5 s | ✗ once, ✓ once (inconsistent) |
| Gemini Flash, 512 thinking tokens | 4.5 s | ✗ ("PDF Zoland **said** that…") |
| Gemini Flash, 1024 thinking tokens | 6.6 s | ✓ |

Flash was faster but **inconsistent, and always reported 90% confidence**, even when it was wrong, so a confidence safety net couldn't catch its mistakes. Reading *ci hi* wrongly changes the claim from "there is a report that…" to "PDF Zoland said…". Because translation decides **which claim is checked**, we chose correctness over speed.

### 7.4 Source priority: stop at the first answer

1. **Our fact-checks** (local, free, instant)
2. **Google Fact Check** (professional fact-checkers, free API)
3. **Research agent** (web search, slowest, uses Tavily credits)

Each level only runs if the previous one found nothing. A claim that's already known never triggers a web search.

### 7.5 The AI never writes the verdict on its own

- In **verify**, the AI only **judges each evidence item** (supports / contradicts / related, same event or not). **Code rules** then decide, and every check must pass:
  - the translation is confident enough
  - there is at least 1 independent trusted publisher (or professional fact-check) about *this* claim
  - the sources don't contradict each other
  - the sources point to one answer
  - the evidence is recent enough, for time-sensitive claims
- **Replies are templates** filled with stored data. The AI only translates them.
- A **verdict-word filter** removes words like "true" or "false" from AI-written summaries, so a summary can't contradict the official verdict.
- **Matching a saved fact-check** uses embeddings to find candidates, then the AI confirms it is the **same claim** (not just a similar topic). Invented IDs are ignored.

### 7.6 Hybrid: instant answers plus human review

A purely automatic fact-checker would either guess (dangerous) or refuse most local news (useless). This fact-check answers instantly **when it can verify**, and otherwise says so honestly and hands the claim to a person. Reviewer verdicts are saved and reused, so **the system gets better with every review**.

### 7.7 Trusted sources only

Web search is limited to a list in `config.py` (`TRUSTED_SITES`): international fact-checkers and news (AFP Fact Check, Reuters, AP, BBC, WHO, UNICEF) and Myanmar outlets (Mizzima, The Irrawaddy, Myanmar Now). The list is enforced twice: in the search request, and again on every result URL.

### 7.8 Retrieval: multilingual embeddings

- **Model:** `intfloat/multilingual-e5-small` (small, runs locally, handles many languages) with a **Chroma** vector store in `vectordb/`.
- The index **rebuilds itself** when `checked_facts.jsonl` changes. A **TF-IDF** retriever is available as a fallback (`RETRIEVER = "tfidf"`).
- A similarity of **≥ 0.95** counts as a near-exact match and is answered **without** an AI comparison (faster for repeated questions).

### 7.9 Latency work

Measured on new and repeated questions while building:

| Case | Before | After | Main changes |
|---|---|---|---|
| New Zomi claim | ~66 s | ~25–30 s | Fast reply model; parallel searches in one round; claim found inside the translation call; relevance filter |
| New English claim | ~42 s | ~15–20 s | + translation skipped for English |
| Known claim | ~15 s | ~4–7 s | Translation cache; near-exact match skip |

Every step is timed. The **⏱ Timing** panel under each answer shows where the time went.

### 7.10 Error handling

- Every pipeline step is wrapped in a `@safe` decorator with a **safe fallback**.
- **Short network problems** (connection drops, timeouts, a busy service) are **retried once** after 2 s. The model client also retries each call up to 3 times.
- **Critical steps** (translation, finding the claim): if they fail, the turn is marked *degraded* and **can never produce a verdict**; it goes to reviewers.
- **Non-critical steps** (fact-check search, Google, research, verify, reply, memory): if they fail, the check **continues** with the other steps.
- Users and reviewers see a **plain-language message** ("Our fact-checks: could not connect to the AI service. Continued with the other steps."). Technical details go to `logs/truthlens.log`.
- **Inputs are validated:** file count, size and type, and text length.

### 7.11 Settings vs secrets

- `factcheck/config.py`: **all normal settings** (models, trusted sites, thresholds, limits).
- `.env`: **only secrets** (API keys, reviewer password) and the two go-live switches (`USE_EXAMPLE_DATA`, `DEBUG_MODE`).

### 7.12 Example-data guard

Demo fact-checks are marked `"example": true`. They are **never** used as evidence or for a verdict. With `USE_EXAMPLE_DATA=true`, the app shows a **DEMO DATA** banner.

### 7.13 Privacy

- There are no accounts. A nickname is optional, and nothing is stored without one.
- **Forget me** deletes all stored data for a nickname.
- `DEBUG_MODE=true` logs user messages for testing. **Set it to `false` for real users.**
- The reviewer dashboard is password protected (constant-time comparison).

---

## 8. Configuration

All in `factcheck/config.py`. The most useful settings:

| Setting | Default | Meaning |
|---|---|---|
| `TRANSLATION_MODEL` | `google/gemini-2.5-pro` | Incoming Zomi → English |
| `REPLY_MODEL` | `google/gemini-2.5-flash` | Replies into the user's language |
| `CHAT_MODEL` | `anthropic/claude-haiku-4.5` | All other AI steps |
| `VISION_MODEL` | `openai/gpt-5-mini` | Images |
| `TRUSTED_SITES` | 9 sites | Web research is limited to these |
| `RESEARCH_MAX_ROUNDS` | `1` | Search rounds for the research agent |
| `WEB_MAX_RESULTS` | `3` | Results per web search |
| `MIN_TRANSLATION_CONFIDENCE` | `0.5` | Below this, no automatic verdict |
| `MIN_INDEPENDENT_SOURCES` | `1` | Trusted publishers needed for TRUE/FALSE |
| `MATCH_THRESHOLD_NEURAL` | `0.75` | Minimum similarity to consider a saved fact-check |
| `EXACT_MATCH_SCORE` | `0.95` | Near-exact match: answer without an AI comparison |
| `RECENT_DAYS` | `60` | "Recent" for time-sensitive claims |
| `AUDIT_AI_VERDICTS` | `False` | `True`: also send AI-verified answers to reviewers for a second look |
| `IMPORT_TOPICS` | Myanmar-related list | Topics for the Google Fact Check import |

`python -m factcheck.config` prints the current settings.

---

## 9. Maintaining the data

### 9.1 Zomi language data (`data/`)

| File | Content |
|---|---|
| `glossary.csv` | Key terms with fixed translations (place names, organisations, recurring news words) |
| `dictionary.csv` | General Zomi ↔ English words |
| `translation_pairs.csv` | Example sentences with their translations |
| `grammar.md` | Grammar notes, e.g. markers like *ten* (doer of an action) and *ci hi* (hearsay) |

After editing:

```bash
python tools/check_language_data.py                                  # finds empty rows, TODOs, duplicates
python -c "from factcheck.translate import clear_cache; clear_cache()"   # so new data is used
```

Then restart the app. Language data doesn't need an index.

### 9.2 The knowledge base (`data/checked_facts.jsonl`)

One fact-check per line. ID prefixes: `TL-` reviewers, `OF-` Google Fact Check, `AI-` verified from trusted sources, `EX-` examples.

Grow it by:
1. **Reviewing the queue**: every reviewer verdict is saved.
2. **Importing professional fact-checks:**
   ```bash
   cp data/checked_facts.jsonl data/checked_facts.backup.jsonl
   python -m tools.import_google_factchecks --dry-run    # look first
   python -m tools.import_google_factchecks              # then import
   python -m factcheck.build_index
   ```
   Duplicates (same link or same text) are skipped.

> **Verdicts age.** "X was barred from the summit" stays true; "the road is closed" may not. Every entry records `date_checked`.

---

## 10. Testing and debugging

```bash
# Whole pipeline in the terminal (a two-turn conversation)
python -m factcheck.graph "Drinking hot water cures covid" "What is the source?"

# Translation only (shows word by word, literal, meaning, confidence)


# Compare translation models on one sentence (time, tokens, result)
python -m tools.translation_profile "a Zomi sentence"

# Research agent only (queries, evidence, time)
python -m factcheck.research_agent "Min Aung Hlaing was not allowed to attend the 49th ASEAN summit"

# Fact-check search index
python -m factcheck.build_index
```

> Files inside `factcheck/` and `tools/` must be run with `python -m package.module` (no `.py`). Running them by file path causes "attempted relative import with no known parent package".

**Debug mode** (`DEBUG_MODE=true` in `.env`): shows each message's translation and per-step timing in the app, and writes `TRANSLATION` and `TIMING` lines to `logs/truthlens.log`.

---

## 11. Project structure

```
zomi_factcheck/
├── app.py                      # Streamlit chatbot (users)
├── reviewer.py                 # Streamlit reviewer dashboard (separate app)
├── .env                        # secrets + go-live switches (not in git)
├── factcheck/
│   ├── config.py               # all settings
│   ├── llm.py                  # model per task (OpenRouter, OpenAI format)
│   ├── prompts.py              # every prompt in one place
│   ├── logs.py                 # logging + progress messages for the UI
│   ├── language_helper.py      # glossary / dictionary / examples / grammar lookup
│   ├── translate.py            # Zomi <-> English, confidence, cache, English detection
│   ├── attachments.py          # images (vision), PDF, DOCX, TXT; validation
│   ├── retrieval.py            # knowledge base + vector store (Chroma / TF-IDF)
│   ├── build_index.py          # build and test the search index
│   ├── online_factcheck.py     # Google Fact Check Tools API
│   ├── research_agent.py       # LangGraph agent: function calling, parallel web search
│   ├── verification.py         # evidence judging + rule-based gate
│   ├── review_queue.py         # SQLite queue for human review
│   ├── memory.py               # long-term memory per nickname
│   └── graph.py                # the main LangGraph pipeline + streaming
├── tools/
│   ├── check_language_data.py      # validate the language CSV files
│   ├── import_google_factchecks.py # grow the knowledge base
│   └── translation_profile.py      # compare translation models
├── data/
│   ├── checked_facts.jsonl     # knowledge base
│   ├── glossary.csv, dictionary.csv, translation_pairs.csv, grammar.md
│   ├── translation_cache.json  # cached translations
│   ├── review_queue.db, memory.db, checkpoints.db
│   └── uploads/                # files users sent (for reviewers)
├── vectordb/                   # Chroma index (rebuilt automatically)
└── logs/truthlens.log
```


---

## 12. Limitations and future work

**Limitations**
- **Zomi coverage** depends on our language data. Rare words, slang and dialects lower the confidence and send messages to reviewers.
- **Local news** (villages, townships) is often not on the trusted sites, so those claims usually need a reviewer.
- **New Zomi messages take about 25–30 s.** Careful translation takes about 10 s of that.
- **Imported fact-checks** include older claims and some about neighbouring countries.
- **Tavily's free plan** allows 1,000 searches per month.

**Future work**
- Grow the Zomi language data, and add Zomi wording (`claim_zomi`) to common fact-checks
- Merge near-duplicate fact-checks (same claim, several fact-checkers)
- Show how old a verdict is for time-sensitive claims
- Search in Burmese script for Myanmar-language outlets
- An evaluation set of Zomi claims with known answers (`eval/`)
- A Zomi interface (in progress)

---

## Acknowledgements and data sources

- Fact-checks: Google Fact Check Tools API and the publishers named in each entry (AFP Fact Check, AP News, BBC, Full Fact, BOOM, FACTLY, VOA and others)
- News: the trusted sites listed in `config.py`
- Web search: Tavily
- Embeddings: `intfloat/multilingual-e5-small`
- Zomi language data: written for this project; the reviewer dashboard links to zomidictionary.com and tongdot.com for manual look-ups