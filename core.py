"""NotebookAI core logic (no Streamlit imports so it can be tested headless)."""
import io, json, os, re, subprocess, tempfile
from collections import Counter

MAX_CONTEXT_CHARS = 18000  # keeps requests inside Groq free-tier token limits

# ---------------------------------------------------------------- sources
def extract_text(name: str, data: bytes) -> str:
    ext = name.lower().rsplit(".", 1)[-1]
    if ext == "pdf":
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)
    if ext == "docx":
        import docx
        return "\n".join(p.text for p in docx.Document(io.BytesIO(data)).paragraphs)
    return data.decode("utf-8", errors="ignore")

def fetch_url(url: str) -> str:
    import requests
    from bs4 import BeautifulSoup
    r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    for t in soup(["script", "style", "nav", "footer", "header", "aside"]):
        t.decompose()
    return re.sub(r"\n{3,}", "\n\n", soup.get_text("\n")).strip()

def chunk_text(text: str, size=1200, overlap=150):
    text = re.sub(r"[ \t]+", " ", text).strip()
    return [text[i:i + size] for i in range(0, len(text), size - overlap)] if text else []

def _tok(s): return re.findall(r"[a-z0-9]{3,}", s.lower())

def retrieve(query: str, chunks, k=5):
    """Simple keyword-overlap retrieval (IDF-weighted). Returns [(index, chunk)]."""
    q = set(_tok(query))
    df = Counter(w for c in chunks for w in set(_tok(c)))
    n = len(chunks)
    scored = []
    for i, c in enumerate(chunks):
        toks = Counter(_tok(c))
        s = sum((1 + toks[w]) ** 0.5 * (1 + (n / (1 + df[w]))) ** 0.5 for w in q if w in toks)
        scored.append((s, i))
    top = sorted(scored, reverse=True)[:k]
    return [(i, chunks[i]) for s, i in sorted(top, key=lambda x: x[1]) if s > 0] or [(i, chunks[i]) for _, i in top[:k]]

def sample_context(chunks, max_chars=MAX_CONTEXT_CHARS):
    """Evenly sample chunks across the whole document so long docs stay covered."""
    total = sum(len(c) for c in chunks)
    if total <= max_chars:
        return "\n\n".join(chunks)
    n = max(1, max_chars // len(chunks[0]))
    step = len(chunks) / n
    return "\n\n".join(chunks[int(i * step)] for i in range(n))

# ---------------------------------------------------------------- LLM
def get_client(api_key: str):
    from groq import Groq
    return Groq(api_key=api_key)

def llm(client, model, system, user, json_mode=False, temperature=0.4):
    kw = {"response_format": {"type": "json_object"}} if json_mode else {}
    r = client.chat.completions.create(
        model=model, temperature=temperature,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}], **kw)
    return r.choices[0].message.content

def parse_json(txt: str):
    txt = re.sub(r"^```(?:json)?|```$", "", txt.strip(), flags=re.M).strip()
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", txt, re.S)
        if not m: raise
        return json.loads(m.group(0))

GROUND = "Use ONLY the provided source material. If something is not in the sources, say so. "

def chat_answer(client, model, question, chunks, history=()):
    hits = retrieve(question, chunks)
    ctx = "\n\n".join(f"[Source {i+1}]\n{c}" for i, (_, c) in enumerate(hits))
    msgs = "\n".join(f"{r}: {t}" for r, t in list(history)[-6:])
    ans = llm(client, model, GROUND + "Answer concisely and cite sources like [Source 2].",
              f"Sources:\n{ctx}\n\nConversation so far:\n{msgs}\n\nQuestion: {question}")
    return ans

def gen_text(client, model, kind, ctx):
    prompts = {
        "summary": "Write a clear summary: a 3-sentence overview, then 6-10 key takeaways as bullets.",
        "briefing": "Write a professional briefing document in Markdown with sections: Executive Summary, Key Themes, Important Facts & Figures, Implications, Recommended Next Steps.",
        "study": "Write a study guide in Markdown: Key Concepts (with definitions), Important Terms glossary, 5 short-answer practice questions, and an essay prompt. Answers to practice questions go at the end under 'Answer Key'.",
        "faq": "Write an FAQ in Markdown: 8-12 questions a newcomer would ask, each with a concise answer. Use '### Question' headings.",
    }
    return llm(client, model, GROUND + "Output Markdown.", f"{prompts[kind]}\n\nSources:\n{ctx}")

def gen_quiz(client, model, ctx, n=5):
    p = (f'Create {n} multiple-choice questions. Return JSON: {{"questions":[{{"question":str,"options":[4 strings],'
         f'"answer_index":0-3,"explanation":str}}]}}')
    qs = parse_json(llm(client, model, GROUND + "Return only valid JSON.", f"{p}\n\nSources:\n{ctx}", json_mode=True))["questions"]
    return [q for q in qs if len(q.get("options", [])) >= 2 and 0 <= int(q.get("answer_index", -1)) < len(q["options"])]

def gen_mindmap(client, model, ctx):
    p = ('Create a mind map. Return JSON: {"title":str,"children":[{"title":str,"children":[{"title":str,"children":[]}]}]}. '
         'Max 6 branches, max depth 3, titles under 6 words.')
    return parse_json(llm(client, model, GROUND + "Return only valid JSON.", f"{p}\n\nSources:\n{ctx}", json_mode=True))

def mindmap_to_dot(tree) -> str:
    lines = ['digraph G { rankdir=LR; node [shape=box, style="rounded,filled", fontname="Helvetica"];']
    cnt = [0]
    colors = ["#cfe8ff", "#d5f5e3", "#fdebd0", "#f5d5f5", "#fff3b0", "#ffd6d6", "#d6f0f0"]
    def esc(s): return str(s).replace('"', "'")
    def walk(node, parent, depth, color):
        cnt[0] += 1; nid = f"n{cnt[0]}"
        lines.append(f'{nid} [label="{esc(node.get("title", "?"))}", fillcolor="{color}"];')
        if parent: lines.append(f"{parent} -> {nid};")
        for j, ch in enumerate(node.get("children") or []):
            walk(ch, nid, depth + 1, colors[(j + 1) % len(colors)] if depth == 0 else color)
    walk(tree, None, 0, "#ffffff")
    return "\n".join(lines) + "\n}"
