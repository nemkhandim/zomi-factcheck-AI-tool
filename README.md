# Zomi Fact-Check

**An AI fact-checking chatbot for Zomi (Tedim Chin) speakers.**

People in Zomi communities receive news, rumours and health advice through Facebook, Messenger and Viber, usually in Zomi, often with no easy way to check it. Zomi Fact-Check lets anyone paste a message, a screenshot or a document **in Zomi, English or Burmese** and get back, in their own language:

- **TRUE / FALSE with sources**, when the claim can be verified from trusted sources, or
- **"Not verified yet, please don't share it"**, when it can't. The claim then goes to a human reviewer, whose verdict is saved and shown to the user later.

> The AI never decides a verdict on its own. A verdict comes either from a saved fact-check (by our reviewers or a professional fact-checker) or from fixed rules applied to evidence from trusted websites. Everything else goes to a person.

---

## Contents

1. [What it does](#1-what-it-does)
2. [Quick start](#2-quick-start)
3. [Using the chatbot](#3-using-the-chatbot)
4. [Using the reviewer dashboard](#4-using-the-reviewer-dashboard)
5. [Example use cases](#5-example-use-cases)
6. [How it works](#6-how-it-works)
7. [Technical decisions](#7-technical-decisions)
8. [Configuration](#8-configuration)
9. [Data and privacy](#9-data-and-privacy)
10. [Maintaining the data](#10-maintaining-the-data)
11. [Testing](#11-testing)
12. [Project structure](#12-project-structure)
13. [Course requirements](#13-course-requirements)
14. [Known limitations and future work](#14-known-limitations-and-future-work)

---

## 1. What it does

| Feature | Details |
|---|---|
| **Multilingual input** | Zomi, English or Burmese text; photos and screenshots; PDF, DOCX and TXT files (up to 5 files, 10 MB each) |
| **Zomi translation** | A careful Zomi → English translation with a confidence score, guided by our own glossary, dictionary, example sentences and grammar notes. English messages skip translation. |
| **Three-level fact-checking** | 1. our saved fact-checks → 2. Google Fact Check (professional fact-checkers) → 3. a research agent that searches trusted news sites. It stops at the first level that gives an answer. |
| **Strict automatic verdicts** | TRUE/FALSE from web evidence only with **2 independent trusted publishers**, **≥ 80% translation confidence** and an evidence summary that agrees. Otherwise the claim goes to human review. |
| **Answers in the user's language** | Replies in Zomi (default), English or Burmese, whatever language the question was in |
| **Knowledge that grows** | Verified answers and reviewer verdicts are saved, so the next person asking gets an instant answer |
| **Memory** | Short-term: follow-up questions in the same chat ("What is the source?"). Long-term (optional nickname): reply language, earlier questions, reviewer updates on the next visit. |
| **Reviewer dashboard** | A separate, password-protected app where reviewers see the user's original message, the translation, the evidence and the agent's steps, and give a verdict |
| **Transparency** | Every answer shows its badge and total time, and a "How we got this answer" panel: outcome, claim checked, the checks that passed or failed, and problems that occurred |

---

## 2. Quick start

### Requirements

- Python 3.11 and [uv](https://docs.astral.sh/uv/)
- API keys:
  - **OpenRouter** (all AI models): https://openrouter.ai
  - **Google Fact Check Tools API** (free): https://developers.google.com/fact-check/tools/api
  - **Tavily** (web search; 1,000 free credits per month): https://tavily.com

### Install

```bash
git clone <repository-url> zomi_factcheck
cd zomi_factcheck
uv sync
```

`uv sync` installs everything, including the test tools (pytest).

### Settings: `.env`

Copy `.env.example` to `.env` and fill in your values. `.env` holds **only secrets and two switches**; every other setting is in `factcheck/config.py`. Never commit `.env`.

```
OPENROUTER_API_KEY=
GOOGLE_FACTCHECK_API_KEY=
TAVILY_API_KEY=
REVIEWER_PASSWORD=

USE_EXAMPLE_DATA=false
DEBUG_MODE=false
```

Both switches are **off unless set to `true`**. `DEBUG_MODE=true` shows translations and timings in the app and writes user messages to the log file, so only use it while testing.

### Check the setup

Show the models, switches and trusted sites (the API key is masked):

```bash
python -m factcheck.config
```

Build the search index for the saved fact-checks:

```bash
python -m factcheck.build_index
```

### Run

The chatbot:

```bash
streamlit run app.py
```

The reviewer dashboard, in a second terminal:

```bash
streamlit run reviewer.py --server.port 8502
```

After changing `.env`, restart both apps; settings are read only when an app starts.

---

## 3. Using the chatbot

1. **Optional: enter a nickname** in the sidebar. With a nickname the app remembers your reply language and the claims you asked about, and shows reviewer verdicts on them when you come back. See [section 9](#9-data-and-privacy) for what is stored with and without a nickname.
2. **Choose the reply language** (Zomi by default). This only changes the answer's language; you can write in Zomi, English or Burmese.
3. **Type or paste the message**, or attach screenshots or documents with **+**.
4. A status line shows each step ("Translating…", "Checking our fact-checks…", "Searching trusted websites…").
5. **Read the answer**. Under it you see a badge and the total time:

| Badge | Meaning |
|---|---|
| ✅ Verified by our reviewers | A human reviewer checked this claim before |
| ✅ Verified by a professional fact-checker | Found on Google Fact Check; the publisher is named |
| ✅ Verified from trusted sources (checked by AI) | Two or more trusted publishers clearly agree; sources are listed |
| 📰 Not verified yet: what trusted sources say | Strong evidence but no clear yes/no; sent to reviewers |
| ⏳ Not verified yet: sent to our reviewers | Not enough reliable evidence. **Please don't share it yet.** |
| ⚠️ Could not check automatically: sent to our reviewers | A critical step failed (e.g. translation), so no verdict was attempted |
| ℹ️ Not a checkable claim | Greetings, opinions or questions without a factual claim |

6. **"How we got this answer"** shows the claim that was checked, the fact-checks that were compared, every rule and whether it passed, and any step that failed.
7. **Follow-up questions** work in the same chat, e.g. "What is the source?".
8. **Sidebar:** *New chat* starts a fresh conversation; *Forget me* deletes what is remembered for your nickname (see section 9 for exactly what that covers).

---

## 4. Using the reviewer dashboard

1. Start it with `streamlit run reviewer.py --server.port 8502` and log in with `REVIEWER_PASSWORD`. Without a password in `.env` the dashboard stays locked.
2. The top shows: claims waiting, claims reviewed, fact-checks in the knowledge base, and entries added by reviewers.
3. **Open a pending claim** to see why it is there, the user's original message, the language and translation confidence, the English text, uncertain words, word-by-word translation, attachments, the evidence found, the rule checks, the research agent's searches, and any failed steps.
4. **Give a verdict:** choose a verdict (there is no default, so it can't be saved by accident), write a short English explanation and, if possible, a Zomi explanation, which users then see word for word. Check the sources and save.
   - The verdict is **added to the knowledge base**. If the AI had saved this claim earlier, that entry is **updated** instead of duplicated.
   - Users with a nickname see the verdict on their next visit.
5. **Dismiss** spam, duplicates and messages that aren't claims.
6. Decided claims are listed in the **Reviewed** tab.

> **Tip:** if a claim can't be confirmed yet, leave it pending or choose UNPROVEN. A wrong "verified" answer does more harm than a slow one.

---

## 5. Example use cases

Timings are typical values from our tests; they depend on the network and the websites.

### 5.1 A health rumour that was checked before (a few seconds)

> **User (Zomi):** Tuisa dawn leng Covid dam ci hi
> *(English: "Drinking hot water cures COVID.")*

Level 1 finds it in the knowledge base (AP News fact-check). **Answer:** rated "False" by AP News, with the link. No web search needed.

### 5.2 Recent news, verified from two trusted sites

> **User (Zomi):** 49 vei na ASEAN summit ah Min Aung Hlaing kah khuan ngah lo
> *(Translated: "Min Aung Hlaing was not allowed to attend the 49th ASEAN summit.")*

The research agent found reports in **Myanmar Now** and **The Irrawaddy**: two independent trusted publishers agreeing. **Answer:** TRUE, with a short neutral summary and both sources. The answer was saved; asked again later, in any language, it is answered from level 1.

### 5.3 Only one source: goes to a reviewer

> **User (Zomi):** a message about students in the Philippines protesting with photos of Min Aung Hlaing

The research agent found **one** matching article (AP News). One source is not enough for an automatic verdict, so the answer is **"Not verified yet"** and the claim goes to the reviewer queue.

### 5.4 Local news that trusted sites don't cover

> **User (Zomi):** PDF Zoland ten ZRA te Saizang khua gei ah gate ah buluh uh a ZRA te minih si ci hi
> *(Translated: "It is reported that PDF Zoland attacked ZRA members at a gate near Saizang village, and two ZRA members died.")*

The translator keeps the hearsay marker *ci hi* ("it is reported"). No trusted site reported it. **Answer:** "We have not verified this claim yet… Please do not share it until it is verified." The reviewer sees the original Zomi message.

### 5.5 Professional fact-checks from the knowledge base

Imported from Google Fact Check, for example:
- "Eating garlic protects you from covid" → False (BBC)
- "The Myanmar earthquake was caused by HAARP" → no evidence (Full Fact)
- "Everyone in Myanmar over 18 must join the army, it was announced on TV" → False (AFP)

### 5.6 Follow-up question

> **User:** Drinking hot water cures covid → **Bot:** rated False …
> **User:** What is the source? → **Bot:** answers from the conversation (AP News, with the link)

### 5.7 Screenshots and documents

Attach a screenshot of a post or a PDF/Word file. The text in it (also text inside images) is read, added to the message, and its main claim is checked.

### 5.8 Not a claim

> **User:** Hello! → a short friendly reply; nothing is checked or queued.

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
    L3 --> V[verify<br/>rule-based quality gate]
    V --> D
    F --> W
    D --> W[write_reply<br/>template → user's language]
    W --> S[save_verified<br/>knowledge base]
    S -->|not verified| Q[enqueue<br/>reviewer queue]
    S --> M[remember]
    Q --> M
    M --> END([Answer])
```

The diagram can be regenerated from the code; paste the output into https://mermaid.live:

```bash
python -c "from factcheck.graph import build_graph; print(build_graph().get_graph().draw_mermaid())"
```

### 6.2 The research agent (level 3)

A small LangGraph agent using **function calling**. It plans about three different search queries at once; they run **in parallel**. Tools:
- `search_trusted_web(query, recent)`: Tavily web search, limited to the trusted-site list
- `lookup_zomi_words(text)`: our dictionary

Only the tools add sources to the evidence list, so the AI cannot invent a source. A **relevance filter** drops results that mention none of the key names in the claim or query (e.g. *Zoland*, *ZRA*, *Saizang*); Burmese-script results are always kept.

### 6.3 Outcomes

| Outcome | When | User sees |
|---|---|---|
| `verified_local` | Same claim found in our reviewers' fact-checks | Verdict with explanation |
| `verified_online` | Same claim found on Google Fact Check | The fact-checker's rating, publisher named |
| `ai_verified` | The quality gate passed (section 7.5) | TRUE/FALSE with summary and sources; saved |
| `evidence` | Strong evidence but no clear yes/no | What sources say; sent to reviewers |
| `not_verified` | Not enough reliable evidence | "Don't share yet"; sent to reviewers |
| `degraded` | A critical step (translation, finding the claim) failed | "Could not check automatically"; sent to reviewers |
| `followup` / `chitchat` / `not_claim` | Conversation | A normal reply |

### 6.4 Memory

- **Short-term:** each chat's history is saved by a LangGraph checkpointer (`data/checkpoints.db`), so follow-up questions work.
- **Long-term, per nickname** (`data/memory.db`): reply language, earlier claims, reviewer updates.
- **Shared:** the knowledge base `data/checked_facts.jsonl`, used for everyone.

---

## 7. Technical decisions

### 7.1 One API, a model per task

All models are called through **OpenRouter** using the OpenAI API format (`langchain_openai.ChatOpenAI`). One key gives access to several providers, and a model is changed with one line in `config.py`.

| Task | Model | Why |
|---|---|---|
| Zomi → English | `google/gemini-2.5-pro` | Best Zomi understanding in our tests (7.3) |
| Replies → Zomi/Burmese | `google/gemini-2.5-flash` | Fast; replies are short template text |
| Understanding, claim extraction, comparison, research agent, evidence judging | `anthropic/claude-haiku-4.5` | Fast, reliable function calling and structured output |
| Photos and screenshots | `openai/gpt-5-mini` | Reads images |

### 7.2 Translation without training: language data in the prompt

There is no large Zomi training dataset, so instead of training a model we give it our language knowledge with every message: matching **glossary** and **dictionary** entries, the most similar **example sentences** (TF-IDF), and **grammar notes**. The model works **word by word → literal → meaning** and reports a confidence score and uncertain words. Results are cached (`data/translation_cache.json`), and English messages skip translation.

### 7.3 Why Gemini Pro for translation (tested)

We compared models on real sentences (`tools/translation_profile.py`). The key test was the hearsay marker *ci hi* ("it is said / reportedly"):

| Setup | Time | *ci hi* read correctly? |
|---|---|---|
| Gemini 2.5 Pro | 9–10 s | ✓ in every run |
| Gemini 2.5 Flash, no thinking | 1.5 s | inconsistent |
| Gemini Flash, 512 thinking tokens | 4.5 s | ✗ |
| Gemini Flash, 1024 thinking tokens | 6.6 s | ✓ |

Flash was faster but inconsistent, and reported the same confidence whether right or wrong. Translation decides **which claim is checked**, so we chose correctness over speed.

### 7.4 Source priority: stop at the first answer

1. Our fact-checks (local, free, fast) → 2. Google Fact Check (professional fact-checkers) → 3. the research agent (slowest, uses search credits). Each level runs only if the previous one found nothing.

### 7.5 The quality gate for automatic verdicts

The AI only **labels** each evidence item (supports / contradicts / only related; same event or not). **Code rules** then decide, and **all** must pass:

- translation confidence **≥ 80%** (an uncertain translation could mean checking the wrong claim)
- at least **2 independent trusted publishers** about *this* claim (or 1 professional fact-check)
- the sources don't contradict each other, and all point the same way
- the evidence is recent, for time-sensitive claims
- the evidence **summary does not say the sources fail to support the claim**

The verdict is then derived by code (support → TRUE, contradict → FALSE). The summary is written without verdict words (a filter checks this), so it can't contradict the verdict. Reusing a **saved** fact-check needs only 50% translation confidence, because the match is also confirmed by a separate same-claim check.

> **Design decision after review.** The two-source rule and the summary check were added after a real error, **AI-0005**: two articles about the ICJ ruling on *Myanmar* were labelled as supporting a claim about a ruling on *Min Aung Hlaing*, while the AI's own summary said they did not. The entry was removed, and the case is kept as regression tests (`tests/test_pipeline_integration.py`).

### 7.6 Hybrid: instant answers plus human review

A purely automatic fact-checker would either guess or refuse most local news. Zomi Fact-Check answers instantly **when it can verify**, says so honestly when it can't, and hands the claim to a person. Reviewer verdicts are reused, so the system improves with every review.

### 7.7 Trusted sources only

Web search is limited to `TRUSTED_SITES` in `config.py`: AFP Fact Check, Reuters, AP, BBC, WHO, UNICEF, Human Rights Watch, Mizzima, The Irrawaddy and Myanmar Now. The list is enforced in the search request **and** again on every result.

### 7.8 Retrieval: multilingual embeddings

Saved fact-checks are found by **meaning**, using `intfloat/multilingual-e5-small` (runs locally) and a **Chroma** vector store (`vectordb/`, rebuilt automatically when the knowledge base changes). A TF-IDF search is the fallback. A similarity ≥ 0.95 is treated as the same question and answered without an extra AI comparison.

### 7.9 Latency work

| Case | Before | After | Main changes |
|---|---|---|---|
| New Zomi claim | ~66 s | ~25–30 s | Fast reply model; parallel searches in one round; claim found inside the translation call; relevance filter |
| New English claim | ~42 s | ~15–20 s | + translation skipped for English |
| Known claim | ~15 s | ~4–7 s | Translation cache; near-exact match skip |

### 7.10 Error handling

- Every pipeline step has a **safe fallback**. Short network problems are **retried once** after 2 s (the model client also retries each call up to 3 times).
- **Critical steps** (translation, finding the claim): a failure marks the answer as *degraded* and it **can never produce a verdict**; it goes to reviewers.
- **Other steps** (fact-check search, Google, research, verification, reply, memory): a failure is noted and the check **continues**.
- Users and reviewers see **plain-language messages** ("Our fact-checks: could not connect to the AI service. Continued with the other steps."); technical details go to `logs/truthlens.log`.
- Known gap: see [section 14](#14-known-limitations-and-future-work) on search failures that look like "nothing found".

### 7.11 Settings vs secrets

`factcheck/config.py` holds all normal settings; `.env` holds only secrets and the two switches. `.env` always takes priority over values left over in the terminal.

---

## 8. Configuration

All in `factcheck/config.py`:

| Setting | Value | Meaning |
|---|---|---|
| `TRANSLATION_MODEL` | `google/gemini-2.5-pro` | Incoming Zomi → English |
| `REPLY_MODEL` | `google/gemini-2.5-flash` | Replies in the user's language |
| `CHAT_MODEL` | `anthropic/claude-haiku-4.5` | All other AI steps |
| `VISION_MODEL` | `openai/gpt-5-mini` | Images |
| `REASONING_EFFORT` | `low` | Thinking time; only GPT-5 models use it (currently images) |
| `TRUSTED_SITES` | 10 sites | Web search is limited to these |
| `RESEARCH_MAX_ROUNDS` | `1` | Search rounds for the research agent |
| `WEB_MAX_RESULTS` | `3` | Results per search |
| `MIN_INDEPENDENT_SOURCES` | `2` | Trusted publishers needed for an automatic TRUE/FALSE |
| `MIN_CONFIDENCE_FOR_AUTO_VERDICT` | `0.8` | Translation confidence needed for a new verdict from web evidence |
| `MIN_TRANSLATION_CONFIDENCE` | `0.5` | Translation confidence needed to reuse a saved fact-check |
| `MATCH_THRESHOLD_NEURAL` | `0.75` | Minimum similarity to consider a saved fact-check (TF-IDF fallback: `0.35`) |
| `EXACT_MATCH_SCORE` | `0.95` | Treated as the same question; no AI comparison |
| `RECENT_DAYS` | `60` | "Recent" for time-sensitive claims |
| `AUDIT_AI_VERDICTS` | `False` | `True`: every automatic verdict also goes to reviewers |
| `IMPORT_TOPICS` | Myanmar-related list | Topics for importing Google fact-checks |

---

## 9. Data and privacy

Zomi Fact-Check is meant for people in and from Myanmar, where what people post and send can put them at risk. This section states **exactly** what is stored.

### 9.1 What is stored on the server

| What | Where | Stored for | Contains |
|---|---|---|---|
| **Every chat** (also without a nickname) | `data/checkpoints.db` | Until deleted by the operator | The messages and answers of each chat session, so follow-up questions work. Sessions are identified by a random ID, not by a name. |
| **Claims sent to reviewers** | `data/review_queue.db` | Until deleted by the operator | The user's original message, its translation, the claim, evidence and checks |
| **Attached files** | `data/uploads/` | Until deleted by the operator | Every photo or document sent, so reviewers can see it |
| **Translations** | `data/translation_cache.json` | Until the cache is cleared | Messages and their translations (so the same text isn't translated twice) |
| **Nickname profile** (only with a nickname) | `data/memory.db` | Until *Forget me* | Reply language, earlier claims, their outcomes |
| **Logs** | `logs/truthlens.log` | Rotated, last ~4 MB | Step timings, errors and claims sent to reviewers. With `DEBUG_MODE=true` also the full message text. |
| **Verified fact-checks** | `data/checked_facts.jsonl` | Permanently (shared knowledge) | The claim (and its Zomi wording if it was asked in Zomi), verdict and sources; no user information |

**"Forget me" deletes the nickname profile** (`memory.db`). It does **not** remove chat history, review-queue items or uploaded files, because those aren't linked to the nickname.

Nothing in this list is uploaded to the code repository; `.gitignore` excludes all of it.

### 9.2 What is sent to other services

| Service | Receives |
|---|---|
| OpenRouter and the model providers (Google, Anthropic, OpenAI) | The message text, attachments' content and the conversation context needed for each step |
| Google Fact Check Tools API | The English claim / search query |
| Tavily | The English search queries |

### 9.3 Advice to users

Don't send names, phone numbers, addresses or other personal details. The app is for checking **claims**, not for reporting people or places.

### 9.4 For operators

Use `DEBUG_MODE=false` for real users, keep the reviewer password private, and delete old chats, queue items, uploads and logs regularly. Automatic deletion is planned (section 14).

---

## 10. Maintaining the data

### 10.1 Zomi language data (`data/`)

| File | Columns | Content |
|---|---|---|
| `glossary.csv` | `zomi,english,note` | Fixed translations: names, places, organisations, recurring news words |
| `dictionary.csv` | `zomi,english,part_of_speech,category` | General Zomi ↔ English words |
| `translation_pairs.csv` | `zomi,english` | Example sentences with translations |
| `grammar.md` | text | Grammar notes, e.g. *ten* (who did the action) and *ci hi* (hearsay). Lines containing `TODO` are skipped. |

Rows or lines containing `TODO` are ignored. Edit the CSV files in a plain text editor; spreadsheets can change words (autocorrect) or values (`true` → `TRUE`).

After editing, check the files (columns, empty values, duplicates, unfinished grammar lines):

```bash
python tools/check_language_data.py
```

`--fix` trims spaces, removes exact duplicates and sorts the rows. Then clear the translation cache so the new data is used:

```bash
python -c "from factcheck.translate import clear_cache; clear_cache()"
```

If a file's header is wrong, the app writes a warning to the log, and the tests in `tests/test_language_data.py` fail.

### 10.2 The knowledge base (`data/checked_facts.jsonl`)

One fact-check per line. ID prefixes: `TL-` reviewers, `OF-` Google Fact Check, `AI-` verified from trusted sources, `EX-` examples (ignored unless `USE_EXAMPLE_DATA=true`, and never used as evidence).

Ways to grow it:
1. **Review the queue**: every reviewer verdict is saved.
2. **Import professional fact-checks.** Make a backup and preview first:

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

> Verdicts age: "X was barred from the summit" stays true; "the road is closed" may not. Every entry records `date_checked`.

---

## 11. Testing

All tests are in `tests/` and run with:

```bash
python -m pytest -v
```

| File | Type | What it checks | Cost |
|---|---|---|---|
| `test_pipeline_integration.py` | Integration | The real LangGraph pipeline end to end, with fake AI and fake websites: source priority, the quality gate (2 sources, 80% confidence, summary check), the **AI-0005 regression**, error handling, memory, unique knowledge-base IDs | Free, seconds |
| `test_language_data.py` | Data contract | The real language files match the code: dictionary columns, row lengths, part of speech in the prompt, grammar notes loaded, the checker reads the files | Free, seconds |
| `test_live_pipeline.py` | Live end-to-end | 5 real claims (Zomi and English) through the real models, Google Fact Check and web search, using a **copy** of the knowledge base | API credits, ~1–2 min |

The live tests are skipped unless requested:

```bash
RUN_LIVE=1 python -m pytest -m live -v -s
```

### Manual checks

| Check | Command |
|---|---|
| Whole pipeline (two-turn conversation) | `python -m factcheck.graph "Drinking hot water cures covid" "What is the source?"` |
| Translation only | `python -m factcheck.translate "49 vei na ASEAN summit ah Min Aung Hlaing kah khuan ngah lo"` |
| Language help for a text | `python -m factcheck.language_helper "lungno"` |
| Research agent only | `python -m factcheck.research_agent "Min Aung Hlaing was not allowed to attend the 49th ASEAN summit"` |
| Compare translation models | `python -m tools.translation_profile "a Zomi sentence"` |
| Search index | `python -m factcheck.build_index "a claim"` |

Files inside `factcheck/` and `tools/` are run with `python -m package.module` (no `.py`).

---

## 12. Project structure

```
zomi_factcheck/
├── app.py                       # chatbot (Streamlit)
├── reviewer.py                  # reviewer dashboard (Streamlit, separate app)
├── .env.example                 # names of the required settings (copy to .env)
├── pyproject.toml, uv.lock      # dependencies (uv)
├── graph.png, research_agent.png  # diagrams
├── factcheck/
│   ├── config.py                # all settings
│   ├── llm.py                   # model per task (OpenRouter, OpenAI format)
│   ├── prompts.py               # all prompts and reply templates
│   ├── logs.py                  # logging + progress messages for the UI
│   ├── language_helper.py       # glossary / dictionary / examples / grammar for prompts
│   ├── translate.py             # Zomi <-> English, confidence, cache, English detection
│   ├── attachments.py           # images (vision), PDF, DOCX, TXT; validation
│   ├── retrieval.py             # knowledge base + vector store (Chroma / TF-IDF)
│   ├── build_index.py           # build and test the search index
│   ├── online_factcheck.py      # Google Fact Check Tools API
│   ├── research_agent.py        # LangGraph agent: function calling, parallel web search
│   ├── verification.py          # evidence judging + rule-based quality gate
│   ├── review_queue.py          # human review queue (SQLite)
│   ├── memory.py                # long-term memory per nickname (SQLite)
│   └── graph.py                 # the main LangGraph pipeline, error handling, streaming
├── tools/
│   ├── check_language_data.py   # validate (and --fix) the language files
│   ├── import_google_factchecks.py  # grow the knowledge base
│   └── translation_profile.py   # compare translation models
├── tests/
│   ├── conftest.py              # real pipeline + fake services, temporary data folder
│   ├── test_pipeline_integration.py
│   ├── test_language_data.py
│   └── test_live_pipeline.py
└── data/
    ├── checked_facts.jsonl      # knowledge base
    ├── glossary.csv, dictionary.csv, translation_pairs.csv, grammar.md
    └── (created when running, not in the repository: *.db, uploads/, translation_cache.json)
```

---

## 13. Course requirements

| Requirement | Where |
|---|---|
| **AI agents** | The research agent decides which searches to run and calls tools (`research_agent.py`); the pipeline routes each message through an agentic workflow |
| **Streamlit** | `app.py` (users) and `reviewer.py` (reviewers) |
| **LangGraph / LangChain** | `graph.py` (StateGraph, conditional routing, checkpointer, streaming); `research_agent.py` (agent loop); LangChain models and tools |
| **Short-term memory** | LangGraph checkpointer per chat; follow-up answers |
| **Long-term memory** | `memory.py` (per nickname) and the shared, growing knowledge base |
| **OpenAI API** | All models are called through the OpenAI API format (via OpenRouter) |
| **Prompt engineering** | `prompts.py`: staged translation, claim extraction, same-claim matching, evidence judging, verdict-free summaries, fixed reply templates |
| **Function calling** | Research agent tools (`bind_tools`); structured outputs with Pydantic schemas (`with_structured_output(method="function_calling")`) |
| **Testing** | `tests/`: integration, data-contract and live tests (section 11) |

---

## 14. Known limitations and future work

### Known limitations

- **Search failures can look like "nothing found".** If Google Fact Check or the web search can't be reached (wrong key, timeout, network), the code currently treats it like an empty result. The outcome is safe — the claim is "not verified" and goes to a reviewer, never a wrong verdict — but neither the user nor the reviewer can see that a source was unavailable.
- **Some problems are only logged.** If shrinking a large photo, writing the evidence summary, or updating the status line fails, the app continues without telling the user (e.g. the original image is sent, or a plain source list replaces the summary).
- **Data is kept until deleted manually** (section 9); there is no automatic deletion yet.
- **Zomi coverage** depends on our language data; rare words, slang and dialects lower the confidence and send messages to reviewers.
- **Local news** is often not covered by two trusted sites, so many local claims need a reviewer.
- **New Zomi messages take ~25–30 s**; careful translation is ~10 s of that.
- **Imported fact-checks** include older claims and some about neighbouring countries. Tavily's free plan allows 1,000 searches a month.

### Future work

- Report search failures separately from empty results and show them in "How we got this answer" and the reviewer dashboard
- Automatic deletion of old chats, queue items, uploads and logs; per-reviewer accounts
- A **Messenger bot** (planned as the main channel) and a mobile-friendly web version
- Group identical claims in the review queue; merge near-duplicate fact-checks
- Show how old a verdict is for time-sensitive claims; search Burmese-language sources
- A larger evaluation set of Zomi claims with known answers

---

## Acknowledgements and data sources

- Fact-checks: Google Fact Check Tools API and the publishers named in each entry (AFP Fact Check, AP News, BBC, Full Fact, BOOM, FACTLY, VOA and others)
- News: the trusted sites listed in `config.py`; web search by Tavily
- Embeddings: `intfloat/multilingual-e5-small`
- Zomi language data written for this project; the reviewer dashboard links to zomidictionary.com and tongdot.com for manual look-ups