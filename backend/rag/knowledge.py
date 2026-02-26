"""
MoodyBlues — RAG knowledge base backed by ChromaDB.

Supports uploading PDF, TXT, and MD documents. Documents are split into
chunks, embedded using the default all-MiniLM-L6-v2 model (local, no API key),
and stored in a persistent ChromaDB collection.
"""

import logging
import os
import uuid
from pathlib import Path
from typing import Optional

import chromadb
from langchain_text_splitters import RecursiveCharacterTextSplitter

logger = logging.getLogger(__name__)

# Persistent storage directory for ChromaDB
CHROMA_DIR = Path(__file__).resolve().parent.parent.parent / "chroma_db"

# Text splitter config
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200

# Supported file extensions
SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md"}


class KnowledgeBase:
    """ChromaDB-backed knowledge base for RAG.

    Usage:
        kb = KnowledgeBase()
        doc_id = kb.upload_document("/path/to/file.pdf", {"source": "azure-docs"})
        results = kb.search("how to resize a VM", k=3)
        docs = kb.list_documents()
        kb.delete_document(doc_id)
    """

    def __init__(self, persist_dir: str | Path | None = None):
        self._persist_dir = str(persist_dir or CHROMA_DIR)
        os.makedirs(self._persist_dir, exist_ok=True)

        self._client = chromadb.PersistentClient(path=self._persist_dir)
        self._collection = self._client.get_or_create_collection(
            name="moodyblues_knowledge",
            metadata={"hnsw:space": "cosine"},
        )

        self._splitter = RecursiveCharacterTextSplitter(
            chunk_size=CHUNK_SIZE,
            chunk_overlap=CHUNK_OVERLAP,
            separators=["\n\n", "\n", ". ", " ", ""],
        )

        logger.info(
            f"KnowledgeBase initialized at {self._persist_dir} "
            f"({self._collection.count()} chunks indexed)"
        )

    # ──────────────────── Upload ────────────────────

    def upload_document(
        self,
        file_path: str,
        metadata: dict | None = None,
    ) -> str:
        """Upload and index a document.

        Args:
            file_path: Path to a PDF, TXT, or MD file.
            metadata: Optional metadata to attach to the document.

        Returns:
            Document ID (UUID) that can be used to delete it later.
        """
        path = Path(file_path)
        ext = path.suffix.lower()

        if ext not in SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file type: {ext}. "
                f"Supported: {', '.join(SUPPORTED_EXTENSIONS)}"
            )

        # Read document text
        text = self._read_file(path, ext)
        if not text.strip():
            raise ValueError(f"Document is empty: {file_path}")

        # Generate a unique document ID
        doc_id = str(uuid.uuid4())

        # Split into chunks
        chunks = self._splitter.split_text(text)
        logger.info(f"Document '{path.name}' → {len(chunks)} chunks")

        if not chunks:
            raise ValueError("Document produced no text chunks after splitting")

        # Prepare metadata for each chunk
        base_metadata = {
            "doc_id": doc_id,
            "filename": path.name,
            "file_type": ext,
            "total_chunks": len(chunks),
        }
        if metadata:
            base_metadata.update(metadata)

        # Generate unique IDs for each chunk
        chunk_ids = [f"{doc_id}__chunk_{i}" for i in range(len(chunks))]

        # Build per-chunk metadata (ChromaDB needs metadata per chunk)
        chunk_metadatas = []
        for i in range(len(chunks)):
            m = {**base_metadata, "chunk_index": i}
            chunk_metadatas.append(m)

        # Add to ChromaDB (embeddings are computed automatically)
        self._collection.add(
            ids=chunk_ids,
            documents=chunks,
            metadatas=chunk_metadatas,
        )

        logger.info(
            f"Indexed document '{path.name}' as {doc_id} "
            f"({len(chunks)} chunks, {len(text)} chars)"
        )

        return doc_id

    def upload_text(
        self,
        text: str,
        filename: str,
        metadata: dict | None = None,
    ) -> str:
        """Upload raw text content (useful for API uploads).

        Args:
            text: The document text content.
            filename: Display name for the document.
            metadata: Optional extra metadata.

        Returns:
            Document ID.
        """
        if not text.strip():
            raise ValueError("Document text is empty")

        doc_id = str(uuid.uuid4())
        chunks = self._splitter.split_text(text)

        if not chunks:
            raise ValueError("Document produced no text chunks after splitting")

        ext = Path(filename).suffix.lower() or ".txt"

        base_metadata = {
            "doc_id": doc_id,
            "filename": filename,
            "file_type": ext,
            "total_chunks": len(chunks),
        }
        if metadata:
            base_metadata.update(metadata)

        chunk_ids = [f"{doc_id}__chunk_{i}" for i in range(len(chunks))]
        chunk_metadatas = [{**base_metadata, "chunk_index": i} for i in range(len(chunks))]

        self._collection.add(
            ids=chunk_ids,
            documents=chunks,
            metadatas=chunk_metadatas,
        )

        logger.info(f"Indexed text '{filename}' as {doc_id} ({len(chunks)} chunks)")
        return doc_id

    # ──────────────────── Search ────────────────────

    def search(self, query: str, k: int = 3) -> list[dict]:
        """Search the knowledge base for relevant chunks.

        Args:
            query: Natural language search query.
            k: Number of results to return.

        Returns:
            List of dicts with keys: text, filename, doc_id, score, chunk_index.
        """
        if self._collection.count() == 0:
            return []

        results = self._collection.query(
            query_texts=[query],
            n_results=min(k, self._collection.count()),
            include=["documents", "metadatas", "distances"],
        )

        output = []
        if results["documents"] and results["documents"][0]:
            for i, doc in enumerate(results["documents"][0]):
                meta = results["metadatas"][0][i] if results["metadatas"] else {}
                distance = results["distances"][0][i] if results["distances"] else 0.0

                output.append({
                    "text": doc,
                    "filename": meta.get("filename", "unknown"),
                    "doc_id": meta.get("doc_id", ""),
                    "chunk_index": meta.get("chunk_index", 0),
                    "score": round(1.0 - distance, 4),  # cosine similarity
                })

        return output

    # ──────────────────── Management ────────────────────

    def list_documents(self) -> list[dict]:
        """List all indexed documents (deduplicated by doc_id).

        Returns:
            List of dicts with keys: doc_id, filename, file_type, total_chunks.
        """
        if self._collection.count() == 0:
            return []

        # Get all metadata
        all_data = self._collection.get(include=["metadatas"])

        # Deduplicate by doc_id
        seen: dict[str, dict] = {}
        for meta in all_data["metadatas"]:
            doc_id = meta.get("doc_id", "")
            if doc_id and doc_id not in seen:
                seen[doc_id] = {
                    "doc_id": doc_id,
                    "filename": meta.get("filename", "unknown"),
                    "file_type": meta.get("file_type", ""),
                    "total_chunks": meta.get("total_chunks", 0),
                }

        return list(seen.values())

    def delete_document(self, doc_id: str) -> bool:
        """Delete all chunks belonging to a document.

        Args:
            doc_id: The document ID returned by upload_document().

        Returns:
            True if chunks were deleted, False if doc_id not found.
        """
        # Find all chunk IDs for this doc
        results = self._collection.get(
            where={"doc_id": doc_id},
            include=[],
        )

        if not results["ids"]:
            return False

        self._collection.delete(ids=results["ids"])
        logger.info(f"Deleted document {doc_id} ({len(results['ids'])} chunks)")
        return True

    def get_stats(self) -> dict:
        """Get knowledge base statistics."""
        docs = self.list_documents()
        return {
            "total_chunks": self._collection.count(),
            "total_documents": len(docs),
            "documents": docs,
        }

    # ──────────────────── File Reading ────────────────────

    def _read_file(self, path: Path, ext: str) -> str:
        """Read text content from a file based on its extension."""
        if ext == ".pdf":
            return self._read_pdf(path)
        else:
            # .txt and .md
            return path.read_text(encoding="utf-8")

    def _read_pdf(self, path: Path) -> str:
        """Extract text from a PDF file using PyPDF2."""
        try:
            from PyPDF2 import PdfReader

            reader = PdfReader(str(path))
            pages = []
            for i, page in enumerate(reader.pages):
                text = page.extract_text()
                if text:
                    pages.append(text)

            full_text = "\n\n".join(pages)
            logger.info(f"Extracted {len(pages)} pages from PDF '{path.name}'")
            return full_text

        except ImportError:
            raise RuntimeError(
                "PyPDF2 is required for PDF support. "
                "Install it with: pip install PyPDF2"
            )
        except Exception as e:
            raise RuntimeError(f"Failed to read PDF '{path.name}': {e}")


# ──────────────────── Singleton ────────────────────

_kb: KnowledgeBase | None = None


def get_knowledge_base() -> KnowledgeBase:
    """Get or create the singleton KnowledgeBase instance."""
    global _kb
    if _kb is None:
        _kb = KnowledgeBase()
    return _kb
