"""Keep local normalized vectors separate from legacy and other model spaces."""

from functools import cache
from hashlib import sha256

from .. import config
from .embeddings import embed


@cache
def chroma(path):
    import chromadb

    return chromadb.PersistentClient(path=str(path))


def collection(kind):
    model = config.EMBEDDING_MODEL
    fingerprint = sha256(model.encode()).hexdigest()[:16]
    store = chroma(config.CHROMA_DB_PATH).get_or_create_collection(
        name=f"local_{kind}_v1_{fingerprint}",
        metadata={"embedding_model": model, "hnsw:space": "cosine"},
        embedding_function=None,
    )
    if store.metadata.get("embedding_model") != model:
        raise ValueError("Unexpected embedding model for this collection")
    return store


def refresh(kind, ids, documents, metadatas):
    """Upsert the complete snapshot before pruning stale rows in this model's index."""
    target = collection(kind)
    if ids:
        target.upsert(
            ids=ids, documents=documents, metadatas=metadatas, embeddings=embed(documents)
        )
    stale = set(target.get(include=[])["ids"]).difference(ids)
    if stale:
        target.delete(ids=list(stale))
    return target.count()


def nearest(kind, text, field, limit=5):
    target = collection(kind)
    count = target.count()
    if not count:
        return []
    result = target.query(
        query_embeddings=embed([text]), n_results=min(count, limit), include=[field]
    )
    return result[field][0]


def ranked(kind, query, limit=None):
    """Return document IDs with cosine similarities in descending order."""
    target = collection(kind)
    count = target.count()
    if not count:
        return []
    result = target.query(
        query_embeddings=embed([query]), n_results=min(count, limit or count), include=["distances"]
    )
    return [(key, 1 - distance) for key, distance in zip(result["ids"][0], result["distances"][0])]
