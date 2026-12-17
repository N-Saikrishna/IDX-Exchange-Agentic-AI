"""RAG knowledge assistant: answers real estate and MLS-field questions from indexed documents.

    python src/rag.py summaries          # write market summaries for the top cities (data/docs/)
    python src/rag.py build              # chunk + embed every source document
    echo "What does DOM mean?" | python src/rag.py ask

Sources: docs/glossary.md, docs/schema.md, docs/reso_fields.md (in the repo), plus any .md, .txt
or .pdf placed in data/docs/ (git-ignored: market summaries and any official IDX documents).
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from functools import lru_cache
from typing import Any, Dict, List, Tuple

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db import ROOT  # noqa: E402

MODEL = os.getenv("OPENAI_MODEL", "gpt-5.4-mini")
REPO_DOCS = ["docs/glossary.md", "docs/schema.md", "docs/reso_fields.md"]
PRIVATE_DOCS_DIR = os.path.join(ROOT, "data", "docs")
RAG_DIR = os.getenv("IDX_RAG_DIR", os.path.join(ROOT, "data", "rag"))
INDEX_FILE = os.path.join(RAG_DIR, "index.npz")
CHUNKS_FILE = os.path.join(RAG_DIR, "chunks.json")

MAX_CHUNK_CHARS = 1500
OVERLAP_LINES = 2
TOP_K = 5

ANSWER_PROMPT = """You answer questions about real estate terms, MLS data fields, and California market statistics
for the IDX assistant. Use ONLY the numbered context passages below.
- If the context does not contain the answer, say you don't have that in the knowledge base. Do not guess,
  and do not cite anything in that case.
- Keep it short and plain (it is read on WhatsApp): a direct answer first, then a few bullets if useful.
- Cite the passages you used like [1] or [2].
- Do not use emojis."""


# ---------- loading and chunking ----------

def _read_source(path: str) -> str:
    if path.lower().endswith(".pdf"):
        from pypdf import PdfReader

        return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
    with open(path, encoding="utf-8") as f:
        return f.read()


def source_paths() -> List[str]:
    paths = [os.path.join(ROOT, p) for p in REPO_DOCS]
    for ext in ("md", "txt", "pdf"):
        paths += sorted(glob.glob(os.path.join(PRIVATE_DOCS_DIR, f"*.{ext}")))
    return [p for p in paths if os.path.exists(p)]


def _split_lines(lines: List[str], limit: int) -> List[List[str]]:
    """Split lines into groups of at most ~limit chars without breaking a line, overlapping a few lines."""
    groups, current, size = [], [], 0
    for line in lines:
        if current and size + len(line) + 1 > limit:
            groups.append(current)
            current = current[-OVERLAP_LINES:] if OVERLAP_LINES else []
            size = sum(len(l) + 1 for l in current)
        current.append(line)
        size += len(line) + 1
    if current:
        groups.append(current)
    return groups


def chunk_document(title: str, text: str, limit: int = MAX_CHUNK_CHARS) -> List[Dict[str, str]]:
    """Split on markdown headings; long sections are split on line boundaries. Each chunk names its doc and section."""
    sections: List[Tuple[str, List[str]]] = []
    heading, lines = title, []
    doc_title = title
    for line in text.splitlines():
        m = re.match(r"^(#{1,3})\s+(.*)", line)
        if m:
            if m.group(1) == "#":
                doc_title = m.group(2).strip()
            if any(l.strip() for l in lines):
                sections.append((heading, lines))
            heading, lines = m.group(2).strip(), []
        else:
            lines.append(line)
    if any(l.strip() for l in lines):
        sections.append((heading, lines))

    chunks = []
    for heading, body in sections:
        body = [l for l in body if l.strip()] or [""]
        label = doc_title if heading == doc_title else f"{doc_title} > {heading}"
        for group in _split_lines(body, limit):
            chunks.append({"source": title, "section": heading, "text": f"{label}\n" + "\n".join(group)})
    return chunks


# ---------- index ----------

def build_index() -> Dict[str, Any]:
    from embeddings import embed_texts

    chunks: List[Dict[str, str]] = []
    for path in source_paths():
        chunks += chunk_document(os.path.basename(path), _read_source(path))
    vectors = []
    for i in range(0, len(chunks), 200):
        vectors.append(embed_texts([c["text"] for c in chunks[i:i + 200]]))
    matrix = np.vstack(vectors).astype(np.float32)
    matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)

    os.makedirs(RAG_DIR, mode=0o700, exist_ok=True)
    np.savez(INDEX_FILE, vectors=matrix)
    with open(CHUNKS_FILE, "w") as f:
        json.dump(chunks, f)
    load_index.cache_clear()
    by_source: Dict[str, int] = {}
    for c in chunks:
        by_source[c["source"]] = by_source.get(c["source"], 0) + 1
    return {"chunks": len(chunks), "by_source": by_source}


@lru_cache(maxsize=1)
def load_index() -> Tuple[List[Dict[str, str]], np.ndarray]:
    if not os.path.exists(INDEX_FILE):
        raise FileNotFoundError("Knowledge index not built. Run: python src/rag.py build")
    with open(CHUNKS_FILE) as f:
        chunks = json.load(f)
    with np.load(INDEX_FILE, allow_pickle=False) as z:
        return chunks, z["vectors"]


def retrieve(question: str, top_k: int = TOP_K) -> List[Dict[str, Any]]:
    from embeddings import get_embedding

    chunks, matrix = load_index()
    q = get_embedding(question)
    scores = matrix @ (q / np.linalg.norm(q))
    order = np.argsort(-scores)[:top_k]
    return [{**chunks[i], "score": round(float(scores[i]), 3)} for i in order]


# ---------- answer ----------

def rag_answer(question: str, top_k: int = TOP_K) -> Dict[str, Any]:
    from nl_parser import _client

    hits = retrieve(question, top_k)
    context = "\n\n".join(f"[{n}] {h['text']}" for n, h in enumerate(hits, 1))
    resp = _client().chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": ANSWER_PROMPT},
            {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"},
        ],
    )
    answer = (resp.choices[0].message.content or "").strip()
    if re.search(r"don['’]t have\b.{0,80}\bknowledge base", answer, re.I):
        answer = re.sub(r"\s*\[\d+\]", "", answer)  # a "not found" answer cites nothing
    cited = sorted({int(n) for n in re.findall(r"\[(\d+)\]", answer) if 1 <= int(n) <= len(hits)})
    sources = [f"{hits[n - 1]['source']} > {hits[n - 1]['section']}" for n in cited]
    text = answer + (("\n\n_Sources: " + "; ".join(dict.fromkeys(sources)) + "_") if sources else "")
    return {"question": question, "answer": answer, "sources": sources,
            "retrieved": [{k: h[k] for k in ("source", "section", "score")} for h in hits], "text": text}


# ---------- market summaries (Week 5 output as a knowledge source) ----------

def write_market_summaries(n_cities: int = 40) -> str:
    from market_stats import format_market, market_summary, monthly_trend, top_cities

    cities = [r["City"] for r in top_cities(limit=n_cities)]
    parts = ["# California market summaries",
             "",
             "Generated from california_sold (March to September 2026) and rets_property active listings.",
             "Not financial advice.", ""]
    for city in cities:
        text = format_market(city, market_summary(city=city), monthly_trend(city=city))
        text = re.sub(r"[*_]", "", text).replace("\n\n", "\n")
        parts += [f"## {city}", "", text, ""]
    os.makedirs(PRIVATE_DOCS_DIR, exist_ok=True)
    path = os.path.join(PRIVATE_DOCS_DIR, "market_summaries.md")
    with open(path, "w") as f:
        f.write("\n".join(parts))
    return path


def main() -> None:
    ap = argparse.ArgumentParser(description="RAG knowledge assistant.")
    ap.add_argument("command", choices=["build", "ask", "summaries"])
    ap.add_argument("--cities", type=int, default=40)
    args = ap.parse_args()
    if args.command == "summaries":
        print(write_market_summaries(args.cities))
    elif args.command == "build":
        print(json.dumps(build_index(), indent=2))
    else:
        print(json.dumps(rag_answer(sys.stdin.read().strip()), indent=2))


if __name__ == "__main__":
    main()
