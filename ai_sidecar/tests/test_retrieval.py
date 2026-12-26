import asyncio
import json

import pytest

from ai_sidecar.tools import doctors as doctor_tools
from ai_sidecar import config, server
from ai_sidecar.retrieval import vector_store


@pytest.fixture
def vectors(monkeypatch):
    import chromadb

    client = chromadb.EphemeralClient()
    monkeypatch.setattr(vector_store, "chroma", lambda _: client)
    monkeypatch.setattr(config, "EMBEDDING_MODEL", "synthetic-model-a")

    def fake_embeddings(texts):
        return [[1.0, 0.0] if "derm" in text.lower() else [0.0, 1.0] for text in texts]

    monkeypatch.setattr(vector_store, "embed", fake_embeddings)
    return client


def test_doctor_reindex_and_model_isolation(vectors, monkeypatch):
    legacy = vectors.get_or_create_collection("doctor_specialties", embedding_function=None)
    legacy.upsert(ids=["legacy"], embeddings=[[1.0, 0.0, 0.0]])
    doctors = [
        {"id": 1, "name": "Demo A", "location": "A", "speciality": "Dermatology", "is_available": True},
        {"id": 2, "name": "Demo B", "location": "B", "speciality": "Cardiology", "is_available": True},
    ]

    async def directory():
        return doctors

    monkeypatch.setattr(doctor_tools, "directory", directory)
    for _ in range(2):
        result = json.loads(asyncio.run(doctor_tools.build_semantic_index()))
        assert result["data"]["count"] == 2
    search = json.loads(asyncio.run(doctor_tools.semantic_search_doctors("dermatologist")))
    assert search["data"]["doctors"] == [doctors[0]]
    doctors[0]["is_available"] = False
    assert not json.loads(asyncio.run(doctor_tools.semantic_search_doctors("dermatologist")))["success"]
    doctors.pop(0)
    asyncio.run(doctor_tools.build_semantic_index())
    first = vector_store.collection("doctors")
    assert first.get()["ids"] == ["2"]
    monkeypatch.setattr(config, "EMBEDDING_MODEL", "synthetic-model-b")
    assert vector_store.collection("doctors").count() == 0
    assert first.count() == legacy.count() == 1


def test_intents_and_memory_are_separate(vectors, monkeypatch):
    owner = "a" * 32

    async def profile(path):
        assert path == "patients/me/"
        return {"memory_scope": owner}

    monkeypatch.setattr(server, "patient_request", profile)
    assert json.loads(asyncio.run(server.build_intent_index()))["success"]
    assert json.loads(asyncio.run(server.save_memory("Morning slots")))["success"]
    assert json.loads(asyncio.run(server.recall_memory("Morning")))["data"] == ["Morning slots"]
    assert vector_store.collection("intents").count() == 11
    assert vector_store.collection("memory_" + owner).count() == 1
    owner = "b" * 32
    assert json.loads(asyncio.run(server.recall_memory("Morning")))["data"] == []
