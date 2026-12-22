from collections.abc import Iterable
from functools import lru_cache

from fastembed import TextEmbedding

MODEL = "BAAI/bge-small-en-v1.5"


class Embedder:
    """Local embedding model; no API key and no network once the model is cached."""

    def __init__(self, cache_dir: str | None = None, threads: int = 2) -> None:
        """Load the model, downloading it into `cache_dir` the first time."""
        self._model = TextEmbedding(MODEL, cache_dir=cache_dir, threads=threads)
        self.embed_query = lru_cache(maxsize=1024)(self._embed_query)

    def _embed_query(self, text: str) -> str:
        return _literal(next(iter(self._model.query_embed(text))))

    def embed_documents(self, texts: list[str]) -> list[str]:
        """Return one pgvector literal per text, in order."""
        return [_literal(v) for v in self._model.embed(texts, batch_size=32)]


def _literal(vector: Iterable[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vector) + "]"
