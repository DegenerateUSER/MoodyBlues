"""Tenant-isolated RAG storage backed by Supabase pgvector."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastembed import TextEmbedding
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from backend.config import Settings
from backend.db import Database

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md"}
CHUNK_SIZE = 1_000
CHUNK_OVERLAP = 200
MAX_CHUNKS = 2_500


class KnowledgeBase:
    def __init__(
        self,
        database: Database,
        config: Settings,
        embedder: Any | None = None,
    ):
        self._db = database
        self._config = config
        self._embedder = embedder
        self._embed_lock = asyncio.Lock()
        self._index_lock = asyncio.Semaphore(2)
        self._splitter = RecursiveCharacterTextSplitter(
            chunk_size=CHUNK_SIZE,
            chunk_overlap=CHUNK_OVERLAP,
            separators=["\n\n", "\n", ". ", " ", ""],
        )

    async def _embedding_model(self):
        if self._embedder is None:
            async with self._embed_lock:
                if self._embedder is None:
                    self._embedder = await asyncio.to_thread(
                        TextEmbedding,
                        model_name="sentence-transformers/all-MiniLM-L6-v2",
                        cache_dir=str(self._config.EMBEDDING_CACHE_DIR),
                    )
        return self._embedder

    async def _embed(self, texts: list[str]) -> list[list[float]]:
        model = await self._embedding_model()
        return await asyncio.to_thread(lambda: [vector.tolist() for vector in model.embed(texts)])

    async def upload_document(
        self,
        tenant_id: UUID,
        file_path: Path,
        filename: str,
    ) -> UUID:
        extension = file_path.suffix.lower()
        if extension not in SUPPORTED_EXTENSIONS:
            raise ValueError("Unsupported document type.")
        text = await asyncio.to_thread(self._read_file, file_path, extension)
        if not text.strip():
            raise ValueError("Document contains no extractable text.")
        if len(text) > self._config.MAX_DOCUMENT_CHARS:
            raise ValueError("Document text exceeds the configured limit.")

        chunks = self._splitter.split_text(text)
        if not chunks or len(chunks) > MAX_CHUNKS:
            raise ValueError("Document produces an unsupported number of chunks.")
        document_id = uuid4()
        client = self._db.client
        if not client:
            raise RuntimeError("database unavailable")
        async with self._index_lock:
            reservation = await self._db.run(
                lambda: client.rpc(
                    "reserve_knowledge_document",
                    {
                        "document_id": str(document_id),
                        "document_tenant_id": str(tenant_id),
                        "document_filename": filename,
                        "document_file_type": extension,
                        "document_chunk_count": len(chunks),
                        "maximum_documents": self._config.MAX_KNOWLEDGE_DOCUMENTS,
                    },
                ).execute()
            )
            if reservation.data is not True:
                raise ValueError("Tenant knowledge document quota reached.")
            try:
                embeddings = await self._embed(chunks)
                rows = [
                    {
                        "tenant_id": str(tenant_id),
                        "document_id": str(document_id),
                        "chunk_index": index,
                        "content": chunk,
                        "embedding": embedding,
                    }
                    for index, (chunk, embedding) in enumerate(zip(chunks, embeddings, strict=True))
                ]
                for offset in range(0, len(rows), 100):
                    batch = rows[offset : offset + 100]
                    await self._db.run(
                        lambda batch=batch: client.table("knowledge_chunks").insert(batch).execute()
                    )
                await self._db.run(
                    lambda: (
                        client.table("knowledge_documents")
                        .update({"status": "ready"})
                        .eq("tenant_id", str(tenant_id))
                        .eq("id", str(document_id))
                        .execute()
                    )
                )
            except asyncio.CancelledError:
                await asyncio.shield(self._delete_partial(tenant_id, document_id))
                raise
            except Exception:
                await self._delete_partial(tenant_id, document_id)
                raise
        return document_id

    async def _delete_partial(self, tenant_id: UUID, document_id: UUID) -> None:
        client = self._db.client
        if client:
            await self._db.run(
                lambda: (
                    client.table("knowledge_documents")
                    .delete()
                    .eq("tenant_id", str(tenant_id))
                    .eq("id", str(document_id))
                    .execute()
                )
            )

    async def search(self, tenant_id: UUID, query: str, limit: int = 3) -> list[dict]:
        if not query:
            return []
        client = self._db.client
        if not client:
            raise RuntimeError("database unavailable")
        embedding = (await self._embed([query]))[0]
        result = await self._db.run(
            lambda: client.rpc(
                "match_knowledge",
                {
                    "query_embedding": embedding,
                    "match_tenant_id": str(tenant_id),
                    "match_count": min(max(limit, 1), 10),
                    "minimum_similarity": 0.2,
                },
            ).execute()
        )
        return [
            {
                "text": row["content"],
                "filename": row["filename"],
                "document_id": row["document_id"],
                "chunk_index": row["chunk_index"],
                "score": float(row["similarity"]),
            }
            for row in result.data
        ]

    async def list_documents(self, tenant_id: UUID) -> list[dict]:
        client = self._db.client
        if not client:
            raise RuntimeError("database unavailable")
        result = await self._db.run(
            lambda: (
                client.table("knowledge_documents")
                .select("id,filename,file_type,chunk_count,created_at")
                .eq("tenant_id", str(tenant_id))
                .eq("status", "ready")
                .order("created_at", desc=True)
                .execute()
            )
        )
        return [
            {
                "doc_id": row["id"],
                "filename": row["filename"],
                "file_type": row["file_type"],
                "total_chunks": row["chunk_count"],
                "created_at": row["created_at"],
            }
            for row in result.data
        ]

    async def delete_document(self, tenant_id: UUID, document_id: UUID) -> bool:
        client = self._db.client
        if not client:
            raise RuntimeError("database unavailable")
        result = await self._db.run(
            lambda: (
                client.table("knowledge_documents")
                .delete()
                .eq("tenant_id", str(tenant_id))
                .eq("id", str(document_id))
                .execute()
            )
        )
        return bool(result.data)

    async def get_stats(self, tenant_id: UUID) -> dict:
        documents = await self.list_documents(tenant_id)
        return {
            "total_documents": len(documents),
            "total_chunks": sum(document["total_chunks"] for document in documents),
            "documents": documents,
        }

    def _read_file(self, path: Path, extension: str) -> str:
        if extension != ".pdf":
            text = path.read_text(encoding="utf-8")
            if "\x00" in text:
                raise ValueError("Text documents may not contain NUL bytes.")
            return text

        reader = PdfReader(path, strict=True)
        if len(reader.pages) > self._config.MAX_PDF_PAGES:
            raise ValueError("PDF exceeds the configured page limit.")
        output: list[str] = []
        total = 0
        for page in reader.pages:
            text = page.extract_text() or ""
            total += len(text)
            if total > self._config.MAX_DOCUMENT_CHARS:
                raise ValueError("PDF text exceeds the configured limit.")
            output.append(text)
        return "\n\n".join(output)
