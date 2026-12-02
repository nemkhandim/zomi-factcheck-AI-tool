"""Zomi Fact-check - Reviewer dashboard (separate from the public chat).

Run:  streamlit run reviewer.py --server.port 8502
Protected by REVIEWER_PASSWORD in .env.
"""
import hmac

import streamlit as st

from factcheck import config, review_queue
from factcheck.logs import get_logger
from factcheck.retrieval import load_factchecks

st.set_page_config(page_title="Zomi Fact-check · Reviewers", page_icon="🗂", layout="wide")
log = get_logger("reviewer")
VERDICTS = ["FALSE", "TRUE", "MISLEADING", "MISCAPTIONED", "UNPROVEN"]


# ===============================================================
# reviewer login
# ===============================================================
def check_login() -> bool:
    if not config.REVIEWER_PASSWORD:
        st.error("The dashboard is locked: set REVIEWER_PASSWORD in .env and restart.")
        return False
    if st.session_state.get("reviewer_ok"):
        return True
    _, col, _ = st.columns([1, 1, 1])     # centred: empty | login box | empty
    with col:
        st.title("🗂 Reviewers")
        password = st.text_input("Password", type="password")
        if st.button("Log in", type="primary"):
            # compare_digest: safe comparison that doesn't leak timing information
            if hmac.compare_digest(password.encode(), config.REVIEWER_PASSWORD.encode()):
                st.session_state.reviewer_ok = True
                log.info("Reviewer logged in")
                st.rerun()
            else:
                log.warning("Failed reviewer login")
                st.error("Wrong password.")
    return False


if not check_login():
    st.stop()


# ==============================================================
# helpers to display a review item
# ==============================================================
def show_attachments(atts):
    imgs = [a for a in atts if a.get("kind") == "image"]
    if imgs:
        st.image([a["path"] for a in imgs], width=260)
    for a in atts:
        if a.get("kind") != "image":
            st.caption(f"📄 {a['name']}")


def review_item(it: dict):
    d = it["data"]
    st.write(f"**Why it is here:** {it['reason']}")
    user_msg = d.get("user_message") or ""
    st.markdown(f"### 💬 {user_msg or it['original_text'] or '(attachment only)'}")
    st.caption(f"{it['detected_language']} · translation confidence "
               f"{(it['translation_confidence'] or 0):.0%}")
    st.write(f"**English:** {it['claim'] or it['english']}")
    if d.get("uncertain_terms"):
        st.warning("Uncertain words: " + ", ".join(d["uncertain_terms"]))
    if it["original_text"] and it["original_text"].strip() != user_msg.strip():
        with st.expander("Text read from attachments"):
            st.text(it["original_text"])
    if d.get("word_by_word"):
        with st.expander("Word by word"):
            st.write("\n".join(f"- {w}" for w in d["word_by_word"]))
    if d.get("attachments"):
        show_attachments(d["attachments"])
        st.caption("📷 Check where and when a photo was really taken (Google Lens / TinEye).")
    if d.get("summary"):
        st.info(d["summary"])

    st.write("**Evidence**")
    if not d.get("evidence"):
        st.caption("No evidence found.")
    for e in d.get("evidence") or []:
        tag = " · EXAMPLE (ignored)" if e.get("example") else ""
        rating = f" · rated *{e['rating']}*" if e.get("rating") else ""
        st.markdown(f"- [{e['id']}] **{e.get('publisher')}**{rating}: "
                    f"[{(e.get('title') or '')[:90]}]({e.get('url', '')}){tag}")
    for chk in d.get("checks") or []:
        st.caption(f"{'✓' if chk['passed'] else '✗'} {chk['rule']}: {chk['detail']}")
    if d.get("agent_steps"):
        with st.expander(f"Research agent steps ({len(d['agent_steps'])})"):
            for i, s in enumerate(d["agent_steps"], 1):
                st.markdown(f"**{i}. `{s['tool']}`** {s['args']}")
                st.caption(s["result"])
    if d.get("errors"):
        st.warning("Steps that failed:\n\n- " + "\n- ".join(d["errors"]))
    st.caption("Zomi reference (manual look-up): zomidictionary.com · tongdot.com")

    # form to submit a verdict
    with st.form(f"form_{it['id']}"):
        # No default: a reviewer must choose a verdict on purpose (no accidental FALSE).
        verdict = st.selectbox("Your verdict", VERDICTS, index=None, placeholder="Choose a verdict…")
        expl = st.text_area("Explanation (English)")
        expl_z = st.text_area("Explanation (Zomi), shown to users word for word")
        urls = [e["url"] for e in d.get("evidence") or [] if e.get("url") and not e.get("example")]
        sources = st.text_area("Sources (one URL per line)", value="\n".join(urls[:3]))
        add_kb = st.checkbox("Add to knowledge base", value=True)
        if st.form_submit_button("Save verdict", type="primary"):
            if not verdict:
                st.error("Please choose a verdict.")
            elif not expl.strip():
                st.error("Please write an explanation.")
            else:
                kb = review_queue.resolve(it["id"], verdict, expl.strip(),
                                          [u.strip() for u in sources.splitlines() if u.strip()],
                                          explanation_zomi=expl_z.strip(), add_to_knowledge_base=add_kb)
                st.success("Saved" + (f" and added to the knowledge base as {kb}." if kb else "."))
                st.rerun()
    if st.button("Dismiss (spam / duplicate / not a claim)", key=f"dismiss_{it['id']}"):
        review_queue.dismiss(it["id"])
        st.rerun()


# ==============================================================
# dashboard
# ==============================================================
st.title("🗂 Reviewer dashboard")
facts = load_factchecks()          # just reads the file - no AI model needs to load
if any(fc.example for fc in facts):
    st.error("**DEMO DATA** is loaded (USE_EXAMPLE_DATA=true).")

pending = review_queue.list_items("pending")
resolved = review_queue.list_items("resolved")
m1, m2, m3, m4 = st.columns(4)
m1.metric("Waiting for review", len(pending))
m2.metric("Reviewed", len(resolved))
m3.metric("In knowledge base", len(facts))
m4.metric("Added by reviewers", sum(1 for r in resolved if r.get("kb_id")))

with st.sidebar:
    if st.button("🔄 Refresh"):
        st.rerun()
    if st.button("Log out"):
        st.session_state.reviewer_ok = False
        st.rerun()

tab_pending, tab_done = st.tabs([f"Pending ({len(pending)})", "Reviewed"])
with tab_pending:
    if not pending:
        st.info("Nothing to review 🎉")
    for it in pending:
        msg = (it["data"].get("user_message") or it["original_text"] or "").strip().replace("\n", " ")
        with st.expander(f"#{it['id']} · {it['created_at'][:16]} · {msg[:90] or '(attachment only)'}",
                         expanded=len(pending) == 1):
            review_item(it)
with tab_done:
    if resolved:
        st.dataframe([{"#": x["id"],
                       "user message": (x["data"].get("user_message") or x["original_text"] or "")[:90],
                       "claim (English)": x["claim"], "verdict": x["verdict"],
                       "knowledge base id": x["kb_id"], "reviewed": x["reviewed_at"]} for x in resolved],
                     hide_index=True, use_container_width=True)
    else:
        st.caption("No reviewed claims yet.")