"""Embeddings for active listings (rets_property), built once and cached locally.

    python src/embeddings.py build            # embed every listing (resumes if interrupted)
    python src/embeddings.py build --limit 200
    python src/embeddings.py status

Vectors are stored as float16 in data/embeddings/ (git-ignored): one .npz file
per finished batch while building, merged into listings.npz at the end.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db import ROOT, query  # noqa: E402

MODEL = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
EMB_DIR = os.getenv("IDX_EMBEDDINGS_DIR", os.path.join(ROOT, "data", "embeddings"))
CHUNK_DIR = os.path.join(EMB_DIR, "chunks")
INDEX_FILE = os.path.join(EMB_DIR, "listings.npz")
MANIFEST_FILE = os.path.join(EMB_DIR, "manifest.json")

MAX_INPUTS_PER_REQUEST = 1000
MAX_EST_TOKENS_PER_REQUEST = 250_000  # API limit is 300k tokens per request; leave headroom
MAX_CHARS_PER_LISTING = 6000  # ~1,500 tokens, far below the 8,191-token input limit

LISTING_SQL = """
    SELECT L_ListingID, L_Type_, L_City, L_Keyword2, LM_Dec_3, LM_Int2_3, YearBuilt,
           L_SystemPrice, ArchitecturalStyle, View, L_Remarks
    FROM rets_property
    WHERE L_Status = 'Active' AND L_SystemPrice >= 10000
    ORDER BY L_ListingID
"""


def _client():
    from openai import OpenAI

    return OpenAI(max_retries=6)


def build_listing_text(row: Dict[str, Any]) -> str:
    """The handbook's listing text, plus architectural style and view description."""
    parts = [f"{row.get('L_Type_') or 'Home'} in {row.get('L_City') or 'California'}, CA."]
    beds, baths = row.get("L_Keyword2"), row.get("LM_Dec_3")
    if beds is not None:
        parts.append(f"{beds} beds.")
    if baths is not None:
        parts.append(f"{float(baths):g} baths.")
    if row.get("LM_Int2_3"):
        parts.append(f"{int(row['LM_Int2_3']):,} sq ft.")
    if row.get("YearBuilt"):
        parts.append(f"Built {int(row['YearBuilt'])}.")
    if row.get("L_SystemPrice"):
        parts.append(f"Price: ${int(row['L_SystemPrice']):,}.")
    if row.get("ArchitecturalStyle"):
        parts.append(f"Style: {row['ArchitecturalStyle']}.")
    if row.get("View"):
        parts.append(f"View: {row['View']}.")
    remarks = (row.get("L_Remarks") or "").replace("\n", " ").strip()
    text = " ".join(parts) + (" " + remarks if remarks else "")
    return text[:MAX_CHARS_PER_LISTING]


def embed_texts(texts: Sequence[str]) -> np.ndarray:
    """Embed a batch of texts; returns an (n, dims) float32 array."""
    resp = _client().embeddings.create(model=MODEL, input=list(texts))
    return np.array([d.embedding for d in sorted(resp.data, key=lambda d: d.index)], dtype=np.float32)


def get_embedding(text: str) -> np.ndarray:
    return embed_texts([text.replace("\n", " ").strip()[:MAX_CHARS_PER_LISTING]])[0]


def _batches(rows: List[Dict[str, Any]]) -> List[List[Tuple[str, str]]]:
    """Group (listing_id, text) pairs so each request stays under the input and token limits."""
    batches, current, tokens = [], [], 0
    for row in rows:
        text = build_listing_text(row)
        est = len(text) // 3 + 1  # conservative chars-per-token estimate
        if current and (len(current) >= MAX_INPUTS_PER_REQUEST or tokens + est > MAX_EST_TOKENS_PER_REQUEST):
            batches.append(current)
            current, tokens = [], 0
        current.append((str(row["L_ListingID"]), text))
        tokens += est
    if current:
        batches.append(current)
    return batches


def _done_ids() -> set:
    """IDs already embedded: in the merged index or in batch files not yet merged."""
    done = set()
    if os.path.exists(INDEX_FILE):
        with np.load(INDEX_FILE, allow_pickle=False) as z:
            done.update(z["ids"].tolist())
    for path in glob.glob(os.path.join(CHUNK_DIR, "chunk_*.npz")):
        with np.load(path, allow_pickle=False) as z:
            done.update(z["ids"].tolist())
    return done


def build_index(limit: int = 0) -> Dict[str, Any]:
    os.makedirs(CHUNK_DIR, mode=0o700, exist_ok=True)
    rows = query(LISTING_SQL)
    if limit:
        rows = rows[:limit]
    done = _done_ids()
    todo = [r for r in rows if str(r["L_ListingID"]) not in done]
    batches = _batches(todo)
    print(f"{len(rows):,} listings, {len(done):,} already embedded, {len(todo):,} to go in {len(batches)} requests", flush=True)

    start = time.time()
    existing = sorted(glob.glob(os.path.join(CHUNK_DIR, "chunk_*.npz")))
    next_chunk = int(os.path.basename(existing[-1])[6:11]) + 1 if existing else 0
    for i, batch in enumerate(batches, 1):
        ids = [b[0] for b in batch]
        vectors = embed_texts([b[1] for b in batch])
        np.savez(os.path.join(CHUNK_DIR, f"chunk_{next_chunk:05d}.npz"),
                 ids=np.array(ids), vectors=vectors.astype(np.float16))
        next_chunk += 1
        print(f"  request {i}/{len(batches)}: {len(ids)} listings ({time.time() - start:.0f}s)", flush=True)

    return finalize()


def finalize() -> Dict[str, Any]:
    """Merge batch files into listings.npz (keeping one vector per listing), then delete the batch files."""
    ids, vecs = [], []
    if os.path.exists(INDEX_FILE):
        with np.load(INDEX_FILE, allow_pickle=False) as z:
            ids.extend(z["ids"].tolist())
            vecs.append(z["vectors"])
    chunk_files = sorted(glob.glob(os.path.join(CHUNK_DIR, "chunk_*.npz")))
    for path in chunk_files:
        with np.load(path, allow_pickle=False) as z:
            ids.extend(z["ids"].tolist())
            vecs.append(z["vectors"])
    if not ids:
        raise SystemExit("No embeddings built yet.")
    matrix = np.vstack(vecs)
    _, first = np.unique(np.array(ids), return_index=True)
    keep = np.sort(first)
    ids_arr, matrix = np.array(ids)[keep], matrix[keep]
    tmp = INDEX_FILE + ".tmp.npz"
    np.savez(tmp, ids=ids_arr, vectors=matrix)
    os.replace(tmp, INDEX_FILE)
    for path in chunk_files:  # merged; keeping them would double the disk use
        os.remove(path)
    manifest = {
        "model": MODEL,
        "count": int(len(ids_arr)),
        "dims": int(matrix.shape[1]),
        "dtype": "float16",
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    with open(MANIFEST_FILE, "w") as f:
        json.dump(manifest, f, indent=2)
    load_index.cache_clear()
    print(json.dumps(manifest, indent=2))
    return manifest


@lru_cache(maxsize=1)
def load_index() -> Tuple[np.ndarray, np.ndarray]:
    """(ids, unit-normalized float32 matrix). Normalized rows make cosine similarity a dot product."""
    if not os.path.exists(INDEX_FILE):
        raise FileNotFoundError("Embeddings index not built. Run: python src/embeddings.py build")
    with np.load(INDEX_FILE, allow_pickle=False) as z:
        ids, matrix = z["ids"], z["vectors"].astype(np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return ids, matrix / np.where(norms == 0, 1, norms)


def status() -> Dict[str, Any]:
    out: Dict[str, Any] = {"embedded_listings": len(_done_ids())}
    if os.path.exists(MANIFEST_FILE):
        with open(MANIFEST_FILE) as f:
            out["index"] = json.load(f)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Build or inspect the listing embeddings index.")
    ap.add_argument("command", choices=["build", "finalize", "status"])
    ap.add_argument("--limit", type=int, default=0, help="only embed the first N listings (for testing)")
    args = ap.parse_args()
    if args.command == "build":
        build_index(args.limit)
    elif args.command == "finalize":
        finalize()
    else:
        print(json.dumps(status(), indent=2))


if __name__ == "__main__":
    main()
