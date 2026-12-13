"""Hybrid RAG policy & connector knowledge base (BM25 + Dense TF-IDF + Reciprocal Rank Fusion)."""

from collections import Counter
import math
from pathlib import Path
import re
from typing import Any
import numpy as np
from rank_bm25 import BM25Okapi


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_+-]+", text.lower())


class PolicyHybridRAG:
    """Retrieves enterprise governance policies and recovery procedures via RRF hybrid search."""

    def __init__(self, knowledge_dir: Path, rrf_k: int = 60) -> None:
        self.knowledge_dir = knowledge_dir
        self.rrf_k = rrf_k
        self.chunks: list[dict[str, str]] = []
        self._bm25: BM25Okapi | None = None
        self._vocab: dict[str, int] = {}
        self._idf: np.ndarray | None = None
        self._doc_vecs: np.ndarray | None = None
        self.index_directory()

    def index_directory(self) -> int:
        self.chunks = []
        if not self.knowledge_dir.exists():
            return 0
        for p in sorted(self.knowledge_dir.glob("*.md")):
            raw = p.read_text(encoding="utf-8")
            sections = re.split(r"\n(?=#{1,3}\s+)", raw.strip())
            for idx, sec in enumerate(sections, start=1):
                cleaned = sec.strip()
                if not cleaned:
                    continue
                first_line = cleaned.splitlines()[0].lstrip("# ").strip()
                self.chunks.append(
                    {
                        "chunk_id": f"{p.stem}::s{idx}",
                        "source": p.name,
                        "heading": first_line,
                        "content": cleaned,
                    }
                )
        if not self.chunks:
            return 0

        tokenized = [_tokens(f"{c['heading']} {c['content']}") for c in self.chunks]
        self._bm25 = BM25Okapi(tokenized)

        df: Counter[str] = Counter()
        for toks in tokenized:
            df.update(set(toks))
        self._vocab = {t: i for i, t in enumerate(sorted(df.keys()))}
        n = len(self.chunks)
        self._idf = np.array([math.log((1 + n) / (1 + df[t])) + 1.0 for t in sorted(df.keys())], dtype=np.float32)

        mat = np.zeros((n, len(self._vocab)), dtype=np.float32)
        for row_i, toks in enumerate(tokenized):
            cnts = Counter(toks)
            for t, tf in cnts.items():
                col_i = self._vocab[t]
                mat[row_i, col_i] = (1.0 + math.log(tf)) * float(self._idf[col_i])
            norm = float(np.linalg.norm(mat[row_i]))
            if norm > 0:
                mat[row_i] /= norm
        self._doc_vecs = mat
        return len(self.chunks)

    def retrieve(self, query: str, top_k: int = 3) -> list[dict[str, Any]]:
        if not self.chunks or self._bm25 is None or self._doc_vecs is None or self._idf is None:
            return []
        q_toks = _tokens(query)
        bm_scores = self._bm25.get_scores(q_toks)
        bm_ranked = sorted(range(len(self.chunks)), key=lambda i: bm_scores[i], reverse=True)

        q_vec = np.zeros((len(self._vocab),), dtype=np.float32)
        for t, tf in Counter(q_toks).items():
            if t in self._vocab:
                c_i = self._vocab[t]
                q_vec[c_i] = (1.0 + math.log(tf)) * float(self._idf[c_i])
        qn = float(np.linalg.norm(q_vec))
        if qn > 0:
            q_vec /= qn
        dense_scores = self._doc_vecs @ q_vec
        dense_ranked = sorted(range(len(self.chunks)), key=lambda i: dense_scores[i], reverse=True)

        rrf: dict[int, float] = {i: 0.0 for i in range(len(self.chunks))}
        for rank, idx in enumerate(bm_ranked, start=1):
            rrf[idx] += 1.0 / (self.rrf_k + rank)
        for rank, idx in enumerate(dense_ranked, start=1):
            rrf[idx] += 1.0 / (self.rrf_k + rank)

        top_indices = sorted(rrf.keys(), key=lambda i: rrf[i], reverse=True)[:top_k]
        return [
            {
                "chunk_id": self.chunks[i]["chunk_id"],
                "source": self.chunks[i]["source"],
                "heading": self.chunks[i]["heading"],
                "rrf_score": round(rrf[i], 5),
                "excerpt": self.chunks[i]["content"][:220],
            }
            for i in top_indices
        ]
