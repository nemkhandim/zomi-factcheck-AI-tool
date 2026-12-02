""" Zomi Fact-Check - public chat (Streamlit).

Run:  streamlit run app.py
The reviewer dashboard is a separate app: streamlit run reviewer.py --server.port 8502
"""
import time
import uuid

import streamlit as st
import threading

from factcheck import config, memory, review_queue
from factcheck.attachments import ALLOWED_TYPES, save_upload, validate
from factcheck.graph import build_graph, make_checkpointer, stream_turn
from factcheck.logs import get_logger
from factcheck.retrieval import get_store, load_factchecks
from factcheck.translate import REPLY_LANGUAGES

st.set_page_config(page_title="Zomi Fact-Check", page_icon="🔎", layout="wide")

@st.cache_resource(show_spinner="Starting Zomi Fact-Check (loading the fact-check index)…")
def _warm_up():
    """Load the embedding model and vector store once, when the app starts - not on the first question."""
    from factcheck.retrieval import get_store
    get_store().search("warm up", k=1)
    from factcheck.llm import check_models
    threading.Thread(target=check_models, daemon=True).start()   # NEW: warns in Terminal if a model was retired
    return True

_warm_up()
log = get_logger("app")

BADGE = {
    "verified_local": "✅ Verified by our reviewers",
    "verified_online": "✅ Verified by a professional fact-checker",
    "ai_verified": "✅ Verified from trusted sources (checked by AI)",
    "evidence": "📰 Not verified yet: what trusted sources say",
    "not_verified": "⏳ Not verified yet: sent to our reviewers",
    "degraded": "⚠️ Could not check automatically: sent to our reviewers",
    "followup": "💬 From this conversation",
    "chitchat": "💬",
    "not_claim": "ℹ️ Not a checkable claim",
    "error": "⚠️ Error",
}

STEP_NAMES = {"read_attachments": "Read attachments", "translate_in": "Translate", "understand": "Understand",
              "answer_followup": "Answer follow-up", "extract_claim": "Find the claim", "recall_user": "Memory",
              "local_check": "1. Our fact-checks", "online_check": "2. Google Fact Check",
              "research": "3. Research agent", "verify": "Verify evidence", "decide": "Decide",
              "write_reply": "Write + translate answer", "save_verified": "Save to knowledge base",
              "enqueue": "Send to reviewers", "remember": "Save memory"}


@st.cache_resource            # build once; survives Streamlit reruns
def get_graph():
    return build_graph(make_checkpointer())


try:
    graph = get_graph()
    store = get_store()
except Exception as e:
    log.exception("Startup failed")
    st.error(f"Fact-check could not start: {e}")
    st.stop()

ss = st.session_state
ss.setdefault("messages", [])
ss.setdefault("thread_id", uuid.uuid4().hex)    # one chat = one LangGraph thread (short-term memory)
ss.setdefault("user_id", "")
ss.setdefault("reply_language", "Zomi")
ss.setdefault("updates", [])


# =============================================================
# sidebar
# =============================================================
with st.sidebar:
    st.title("🔎 Zomi Fact-Check")
    st.caption("AI-assisted fact-checking for Zomi")

    if any(fc.example for fc in load_factchecks()):
        st.error("**DEMO DATA**: example fact-checks are loaded. They are never used as verified "
                 "answers, but set `USE_EXAMPLE_DATA=false` before real use.")
    if config.DEBUG_MODE:
        st.warning("🧪 Testing mode: translations and timings are shown. Set `DEBUG_MODE=false` for real users.")

    if st.button("New chat", help="Start a new conversation"):
        ss.messages, ss.thread_id = [], uuid.uuid4().hex
        st.rerun()

    st.divider()
    st.subheader("👤 Your memory")
    uid = st.text_input("Nickname (optional)", value=ss.user_id,
                        help="With a nickname we remember your reply language and the claims you asked "
                             "about, so we can tell you when reviewers decide. Leave empty to stay anonymous.").strip()
    if uid != ss.user_id:
        ss.user_id, ss.updates = uid, []
        if uid:
            ss.reply_language = memory.get_profile(uid)["reply_language"]
        st.rerun()
    lang = st.selectbox("Reply language", REPLY_LANGUAGES, index=REPLY_LANGUAGES.index(ss.reply_language))
    if lang != ss.reply_language:
        ss.reply_language = lang
        if ss.user_id:
            memory.set_reply_language(ss.user_id, lang)
    if ss.user_id:
        past = memory.past_claims(ss.user_id, limit=10)
        with st.expander(f"Your past checks ({len(past)})"):
            for h in past:
                st.caption(f"{h['created_at'][:10]} · {h['verdict'] or h['outcome']}: {h['claim']}")
        if st.button("🗑 Forget me", help="Delete everything remembered about this nickname"):
            memory.forget_user(ss.user_id)
            ss.user_id = ""
            st.rerun()
        st.caption("We never store real names, locations or phone numbers.")

    st.divider()
    st.caption(f"Knowledge base: {len(store.items)} fact-checks · retriever: {store.name}")


# ================================================================ 
# helpers for the chat page to show the AI's reasoning and timing (DEBUG_MODE only)
# ===============================================================
def show_attachments(atts):
    imgs = [a for a in atts if a.get("kind") == "image"]
    if imgs:
        st.image([a["path"] for a in imgs], width=220)
    for a in atts:
        if a.get("kind") != "image":
            st.caption(f"📄 {a['name']}")


def show_translation(s: dict):
    """Testing aid: how the bot understood the user's message (DEBUG_MODE only)."""
    if not config.DEBUG_MODE or not s.get("english"):
        return
    conf = s.get("translation_confidence") or 0
    icon = "🟢" if conf >= 0.8 else "🟡" if conf >= 0.5 else "🔴"
    st.caption(f"🔤 **Understood as:** {s['english']}  \n"
               f"{icon} {s.get('detected_language')} · confidence {conf:.0%}"
               + (f" · uncertain: {', '.join(s['uncertain_terms'])}" if s.get("uncertain_terms") else ""))
    if s.get("claim") and s["claim"] != s["english"]:
        st.caption(f"🎯 **Claim checked:** {s['claim']}")
    if s.get("word_by_word"):
        with st.expander("Word by word", expanded=False):
            st.write("\n".join(f"- {w}" for w in s["word_by_word"]))


def show_timing(s: dict, total: float | None = None):
    """Testing aid: how long each step took (DEBUG_MODE only)."""
    if not config.DEBUG_MODE or not s.get("timings"):
        return
    rows = [t for t in s["timings"] if t["step"] != "start_turn"]
    total = total or sum(t["seconds"] for t in rows)
    slowest = max((t["seconds"] for t in rows), default=1) or 1
    with st.expander(f"⏱ Timing: {total:.1f} s total"):
        for t in sorted(rows, key=lambda x: -x["seconds"]):
            bar = "█" * max(1, round(20 * t["seconds"] / slowest))
            st.text(f"{STEP_NAMES.get(t['step'], t['step']):26s} {t['seconds']:6.2f} s  {bar}")
        tools = [x for x in (s.get("agent_steps") or []) if "seconds" in x]
        if tools:
            research = next((t["seconds"] for t in rows if t["step"] == "research"), 0)
            searching = sum(x["wall"] for x in tools)
            st.caption(f"Research agent: {len(tools)} searches = {searching:.1f} s, "
                       f"AI thinking between searches = {max(research - searching, 0):.1f} s")
            for x in tools:
                st.caption(f"   {x['tool']}: {x['seconds']:.1f} s")


def show_details(s: dict):
    """'How we got this answer' - transparency for users, teachers and reviewers."""
    with st.expander("How we got this answer"):
        st.write(f"**Outcome:** {s.get('outcome')} - {s.get('reason', '')}")
        if s.get("claim"):
            st.write(f"**Claim checked:** {s['claim']}")
        if s.get("asked_before"):
            st.write(f"**Memory:** you asked this before on {s['asked_before']['created_at'][:10]}")
        if s.get("match_reason"):
            st.write(f"**Known fact-checks:** {s['match_reason']}")
        for c in s.get("candidates") or []:
            tag = " · EXAMPLE (ignored)" if c.get("example") else ""
            st.caption(f"[{c['id']}] {c.get('publisher')} rated '{c.get('verdict')}': {c['claim_en']}{tag}")
        for chk in s.get("checks") or []:
            st.caption(f"{'✓' if chk['passed'] else '✗'} {chk['rule']}: {chk['detail']}")
        if s.get("errors"):
            st.warning("Some steps failed and used a safe fallback:\n\n- " + "\n- ".join(s["errors"]))


def show_review_update(queue_id):
    item = review_queue.get(queue_id)
    if not item or item["status"] == "pending":
        st.caption(f"Review status: waiting for a reviewer (#{queue_id})")
    elif item["status"] == "resolved":
        st.success(f"**Update from reviewers: {item['verdict']}**\n\n{item['explanation_zomi'] or item['explanation']}")


# ================================================================ 
# chat page
# ===============================================================
def chat_page():
    st.header("💬 Check a claim")
    st.caption("Paste a post, rumour or claim in Zomi (Burmese or English work too), or attach a "
               "screenshot with 📎. You can ask follow-up questions like “What is the source?”")

    # long-term memory: verdicts on this user's earlier questions
    if ss.user_id:
        new = memory.new_reviewer_updates(ss.user_id)
        memory.mark_notified([u["id"] for u in new])
        ss.updates += new
    for u in ss.updates:
        r = u["review"]
        st.info(f"**Update on a claim you asked about on {u['created_at'][:10]}:** {u['claim']}\n\n"
                f"**{r['verdict']}**: {r['explanation_zomi'] or r['explanation']}")

    for m in ss.messages:
        with st.chat_message(m["role"]):
            if m["content"]:
                st.write(m["content"])
            if m.get("attachments"):
                show_attachments(m["attachments"])
            if m["role"] == "assistant":
                took = f" · ⏱ {m['total']:.1f} s" if m.get("total") else ""
                st.caption(BADGE.get(m["outcome"], "") + took)
                if m.get("state"):
                    show_translation(m["state"])
                    show_timing(m["state"], m.get("total"))
                if m.get("queue_id"):
                    show_review_update(m["queue_id"])
                if m.get("state"):
                    show_details(m["state"])

    sent = st.chat_input("Type a claim or attach a screenshot…", accept_file="multiple", file_type=ALLOWED_TYPES)
    if not sent or not (sent.text.strip() or sent.files):
        return
    text = sent.text.strip()
    problems = validate(text, sent.files)
    if problems:
        for p in problems:
            st.warning(p)
        return

    attachments = [save_upload(f.name, f.getvalue()) for f in sent.files]
    ss.messages.append({"role": "user", "content": text, "attachments": attachments})
    with st.chat_message("user"):
        st.write(text)
        show_attachments(attachments)

    with st.chat_message("assistant"):
        status = st.status("Checking…", expanded=False)      # one line + spinner, label changes
        answer_box = st.empty()                               # streamed answer
        streamed, final, started = "", None, time.perf_counter()
        try:
            for ev in stream_turn(graph, {"input_text": text, "attachments": attachments,
                                          "user_id": ss.user_id, "reply_language": ss.reply_language},
                                  ss.thread_id):
                elapsed = time.perf_counter() - started
                if ev["type"] == "progress":
                    status.update(label=f"{ev['text']}… ({elapsed:.0f} s)")
                elif ev["type"] == "token":
                    streamed += ev["text"]
                    answer_box.markdown(streamed + "▌")
                else:
                    final = ev["state"]
            total = time.perf_counter() - started
            status.update(label=f"Done in {total:.1f} s", state="complete", expanded=False)
            answer_box.markdown(final["reply"])
            ss.messages.append({"role": "assistant", "content": final["reply"], "outcome": final["outcome"],
                                "queue_id": final.get("queue_id"), "state": final, "total": total})
        except Exception:
            log.exception("Unexpected error in chat")
            status.update(label="Error", state="error")
            msg = ("Sorry, something went wrong on our side. Please try again in a moment. "
                   "Until it is verified, please do not share this claim.")
            answer_box.markdown(msg)
            ss.messages.append({"role": "assistant", "content": msg, "outcome": "error"})
    st.rerun()


chat_page()