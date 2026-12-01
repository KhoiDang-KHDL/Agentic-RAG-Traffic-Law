from __future__ import annotations

from functools import lru_cache

from pyvi import ViTokenizer
from sentence_transformers import SentenceTransformer

from ai.infrastructure.config import settings

MODEL_NAME = settings.embedding_model
MODEL_REVISION = settings.embedding_revision
DEVICE = settings.embedding_device


def segment(text: str) -> str:
    return ViTokenizer.tokenize(text)


class Embedder:
    def __init__(self, model_name: str = MODEL_NAME, revision: str = MODEL_REVISION, device: str = DEVICE):
        self.model = SentenceTransformer(model_name, revision=revision, device=device)
        self.dim = self.model.get_embedding_dimension()
        self.max_tokens = self.model.max_seq_length

    def count_tokens(self, text: str) -> int:
        return len(self.model.tokenizer(segment(text))["input_ids"])

    def embed_documents(self, texts: list[str], batch_size: int = 32,
                        show_progress: bool = False) -> list[list[float]]:
        vectors = self.model.encode(
            [segment(t) for t in texts],
            batch_size=batch_size,
            normalize_embeddings=True,
            show_progress_bar=show_progress,
        )
        return vectors.tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


@lru_cache(maxsize=1)
def get_embedder() -> Embedder:
    return Embedder()
