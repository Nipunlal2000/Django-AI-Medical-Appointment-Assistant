"""CPU-only Sentence Transformers inference. No text is sent to a provider."""

from functools import cache

from .. import config


@cache
def encoder(model_name):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name, device="cpu", trust_remote_code=False)


def embed(texts):
    return encoder(config.EMBEDDING_MODEL).encode(
        texts, normalize_embeddings=True, show_progress_bar=False
    ).tolist()
