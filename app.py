import streamlit as st
import core, audio_overview, video_overview

st.set_page_config(page_title="NotebookAI", page_icon="📓", layout="wide")
S = st.session_state
for k, v in {"sources": {}, "chat": [], "out": {}}.items():
    S.setdefault(k, v)

# ---------------- sidebar: key, model, sources
with st.sidebar:
    st.title("📓 NotebookAI")
    key = ""
    try: key = st.secrets["GROQ_API_KEY"]
    except Exception: key = ""
    if not key:
        key = st.text_input("Groq API key", type="password", help="Free key at console.groq.com")
    model = st.selectbox("Model", ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "openai/gpt-oss-120b"])
    st.divider()
    st.subheader("Sources")
    files = st.file_uploader("PDF / DOCX / TXT / MD", type=["pdf", "docx", "txt", "md"], accept_multiple_files=True)
    url = st.text_input("Or a web page URL")
    pasted = st.text_area("Or paste text", height=100)
    if st.button("➕ Add sources", use_container_width=True):
        try:
            for f in files or []:
                S.sources[f.name] = core.extract_text(f.name, f.getvalue())
            if url.strip():
                with st.spinner("Fetching page…"):
                    S.sources[url.strip()] = core.fetch_url(url.strip())
            if pasted.strip():
                S.sources[f"pasted-{len(S.sources)+1}"] = pasted
        except Exception as e:
            st.error(f"Couldn't read a source: {e}")
        S.out = {}
    for n in list(S.sources):
        c1, c2 = st.columns([5, 1])
        c1.caption(f"📄 {n[:38]} ({len(S.sources[n]):,} chars)")
        if c2.button("✕", key=f"rm{n}"):
            del S.sources[n]; S.out = {}; st.rerun()
    if st.button("Clear notebook"):
        S.sources, S.chat, S.out = {}, [], {}; st.rerun()

st.header("Turn your sources into a notebook")
if not S.sources:
    st.info("Add at least one source in the sidebar to begin."); st.stop()
if not key:
    st.warning("Enter your Groq API key in the sidebar."); st.stop()

client = core.get_client(key)
text = "\n\n".join(f"## {n}\n{t}" for n, t in S.sources.items())
chunks = core.chunk_text(text)
ctx = core.sample_context(chunks)

def run(name, fn, *a, **kw):
    """Generate once, cache in session; return stored result."""
    if st.button(f"✨ Generate {name}", key=f"gen-{name}"):
        with st.spinner(f"Generating {name}…"):
            try: S.out[name] = fn(*a, **kw)
            except Exception as e: st.error(f"{name} failed: {e}")
    return S.out.get(name)

tabs = st.tabs(["💬 Chat", "🎧 Audio", "🎬 Video", "📋 Briefing", "📚 Study guide",
                "❓ FAQ", "📝 Quiz", "🧠 Mind map", "📄 Summary"])

with tabs[0]:
    for role, msg in S.chat:
        st.chat_message(role).write(msg)
    if q := st.chat_input("Ask about your sources…"):
        st.chat_message("user").write(q)
        with st.spinner("Thinking…"):
            try: a = core.chat_answer(client, model, q, chunks, S.chat)
            except Exception as e: a = f"Error: {e}"
        st.chat_message("assistant").write(a)
        S.chat += [("user", q), ("assistant", a)]

with tabs[1]:
    st.caption("Two-host podcast generated from your sources.")
    def make_audio():
        script = audio_overview.gen_audio_script(client, model, ctx)
        return {"script": script, "mp3": audio_overview.build_audio(script)}
    r = run("audio", make_audio)
    if r:
        st.audio(r["mp3"], format="audio/mp3")
        st.download_button("Download MP3", r["mp3"], "overview.mp3", "audio/mpeg")
        with st.expander("Transcript"):
            for t in r["script"]: st.markdown(f"**{t['speaker']}:** {t['text']}")

with tabs[2]:
    st.caption("Narrated slide video (takes ~1 min).")
    nslides = st.slider("Slides", 4, 10, 6)
    def make_video():
        slides = video_overview.gen_video_slides(client, model, ctx, nslides)
        return video_overview.build_video(slides)
    r = run("video", make_video)
    if r:
        st.video(r); st.download_button("Download MP4", r, "overview.mp4", "video/mp4")

for tab, kind, label in [(tabs[3], "briefing", "briefing"), (tabs[4], "study", "study guide"),
                         (tabs[5], "faq", "FAQ"), (tabs[8], "summary", "summary")]:
    with tab:
        r = run(label, core.gen_text, client, model, kind, ctx)
        if r:
            st.markdown(r); st.download_button("Download .md", r, f"{kind}.md", key=f"dl-{kind}")

with tabs[6]:
    n = st.slider("Questions", 3, 10, 5)
    qs = run("quiz", core.gen_quiz, client, model, ctx, n)
    if qs:
        score = 0
        for i, q in enumerate(qs):
            st.markdown(f"**{i+1}. {q['question']}**")
            pick = st.radio("Answer", q["options"], index=None, key=f"q{i}", label_visibility="collapsed")
            if pick is not None:
                ok = q["options"].index(pick) == int(q["answer_index"]); score += ok
                (st.success if ok else st.error)(("Correct! " if ok else f"Not quite — answer: {q['options'][int(q['answer_index'])]}. ") + q.get("explanation", ""))
        st.metric("Score", f"{score}/{len(qs)}")

with tabs[7]:
    tree = run("mind map", core.gen_mindmap, client, model, ctx)
    if tree:
        st.graphviz_chart(core.mindmap_to_dot(tree), use_container_width=True)
