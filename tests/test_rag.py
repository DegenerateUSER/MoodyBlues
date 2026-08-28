from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import numpy as np
import pytest

from backend.config import settings
from backend.rag.knowledge import KnowledgeBase


class Builder:
    def __init__(self, client, name, data=None):
        self.client = client
        self.name = name
        self.data = data if data is not None else []

    def insert(self, value):
        self.client.actions.append(("insert", self.name, value))
        return self

    def update(self, value):
        self.client.actions.append(("update", self.name, value))
        return self

    def delete(self):
        self.client.actions.append(("delete", self.name, None))
        return self

    def eq(self, column, value):
        self.client.actions.append(("filter", column, value))
        return self

    def execute(self):
        return SimpleNamespace(data=self.data)


class Client:
    def __init__(self):
        self.actions = []

    def table(self, name):
        return Builder(self, name)

    def rpc(self, name, arguments):
        self.actions.append(("rpc", name, arguments))
        if name == "reserve_knowledge_document":
            return Builder(self, name, True)
        return Builder(
            self,
            name,
            [
                {
                    "content": "tenant result",
                    "filename": "guide.txt",
                    "document_id": str(uuid4()),
                    "chunk_index": 0,
                    "similarity": 0.9,
                }
            ],
        )


class Database:
    def __init__(self):
        self.client = Client()

    async def run(self, operation):
        return operation()


class Embedder:
    def embed(self, texts):
        return [np.zeros(384, dtype=np.float32) for _ in texts]


@pytest.mark.asyncio
async def test_rag_reserves_and_writes_only_requested_tenant(tmp_path):
    tenant_id = uuid4()
    path = tmp_path / "document.txt"
    path.write_text("production runbook content", encoding="utf-8")
    database = Database()
    knowledge = KnowledgeBase(
        database,
        replace(settings, ENVIRONMENT="test"),
        embedder=Embedder(),
    )

    await knowledge.upload_document(tenant_id, path, "runbook.txt")

    reservation = next(
        action
        for action in database.client.actions
        if action[:2] == ("rpc", "reserve_knowledge_document")
    )
    assert reservation[2]["document_tenant_id"] == str(tenant_id)
    chunks = next(
        action for action in database.client.actions if action[:2] == ("insert", "knowledge_chunks")
    )
    assert {row["tenant_id"] for row in chunks[2]} == {str(tenant_id)}


@pytest.mark.asyncio
async def test_rag_search_passes_mandatory_tenant_filter():
    tenant_id = uuid4()
    database = Database()
    knowledge = KnowledgeBase(
        database,
        replace(settings, ENVIRONMENT="test"),
        embedder=Embedder(),
    )

    results = await knowledge.search(tenant_id, "runbook")

    call = next(
        action for action in database.client.actions if action[:2] == ("rpc", "match_knowledge")
    )
    assert call[2]["match_tenant_id"] == str(tenant_id)
    assert results[0]["text"] == "tenant result"
