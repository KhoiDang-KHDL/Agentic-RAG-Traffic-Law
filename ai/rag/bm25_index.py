from __future__ import annotations

import re
import unicodedata

from rank_bm25 import BM25Okapi

_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", text).lower()
    syllables = [s for s in _NON_WORD.sub(" ", text).split() if s != "_"]
    bigrams = [f"{a}_{b}" for a, b in zip(syllables, syllables[1:])]
    return syllables + bigrams


class BM25Index:
    def __init__(self, docs: list[dict]):
        self.docs = docs
        self.bm25 = BM25Okapi([tokenize(d["text"]) for d in docs])

    def search(self, query: str, top_k: int = 30) -> list[tuple[dict, float]]:
        scores = self.bm25.get_scores(tokenize(query))
        best = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:top_k]
        return [(self.docs[i], float(scores[i])) for i in best if scores[i] > 0]
