from __future__ import annotations

import argparse
import math
import re
import shutil
from pathlib import Path
from typing import Any

import chromadb
import requests
import yaml
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader


def load_config(config_path: Path) -> dict[str, Any]:
    with config_path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def clean_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = text.replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def read_pdf_pages(pdf_path: Path) -> list[dict[str, Any]]:
    reader = PdfReader(str(pdf_path))
    pages: list[dict[str, Any]] = []

    for index, page in enumerate(reader.pages, start=1):
        extracted = clean_text(page.extract_text() or "")
        if extracted:
            pages.append({"page": index, "text": extracted})

    return pages


def split_paragraph(paragraph: str, max_chunk_size: int, overlap: int) -> list[str]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_chunk_size,
        chunk_overlap=min(overlap, max_chunk_size // 4),
        separators=["\n\n", "\n", ". ", " ", ""],
        length_function=len,
        is_separator_regex=False,
    )
    return [chunk.strip() for chunk in splitter.split_text(paragraph) if chunk.strip()]


def build_chunks(
    pages: list[dict[str, Any]],
    min_chunk_size: int,
    chunk_size: int,
    max_chunk_size: int,
    chunk_overlap: int,
) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    chunk_index = 0

    for page_data in pages:
        page_number = page_data["page"]
        paragraphs = [part.strip() for part in page_data["text"].split("\n\n") if part.strip()]
        buffer: list[str] = []
        buffer_length = 0

        def flush_buffer() -> None:
            nonlocal chunk_index, buffer, buffer_length
            if not buffer:
                return

            chunk_text = "\n\n".join(buffer).strip()
            if chunk_text:
                chunk_index += 1
                chunks.append(
                    {
                        "id": f"page-{page_number}-chunk-{chunk_index}",
                        "text": chunk_text,
                        "page": page_number,
                        "chunk_index": chunk_index,
                    }
                )

            buffer = []
            buffer_length = 0

        for paragraph in paragraphs:
            if len(paragraph) > max_chunk_size:
                flush_buffer()
                for piece in split_paragraph(paragraph, max_chunk_size, chunk_overlap):
                    chunk_index += 1
                    chunks.append(
                        {
                            "id": f"page-{page_number}-chunk-{chunk_index}",
                            "text": piece,
                            "page": page_number,
                            "chunk_index": chunk_index,
                        }
                    )
                continue

            separator = 2 if buffer else 0
            projected_length = buffer_length + separator + len(paragraph)

            if projected_length <= chunk_size or buffer_length < min_chunk_size:
                buffer.append(paragraph)
                buffer_length = projected_length
            else:
                flush_buffer()
                buffer.append(paragraph)
                buffer_length = len(paragraph)

        flush_buffer()

    return merge_small_tail_chunks(chunks, min_chunk_size, max_chunk_size)


def merge_small_tail_chunks(
    chunks: list[dict[str, Any]],
    min_chunk_size: int,
    max_chunk_size: int,
) -> list[dict[str, Any]]:
    if not chunks:
        return []

    merged: list[dict[str, Any]] = []

    for chunk in chunks:
        if (
            merged
            and len(chunk["text"]) < min_chunk_size
            and merged[-1]["page"] == chunk["page"]
            and len(merged[-1]["text"]) + 2 + len(chunk["text"]) <= max_chunk_size
        ):
            merged[-1]["text"] = merged[-1]["text"] + "\n\n" + chunk["text"]
        else:
            merged.append(dict(chunk))

    return merged


def normalize_embedding(vector: list[float]) -> list[float]:
    length = math.sqrt(sum(value * value for value in vector))
    if length == 0:
        return vector
    return [value / length for value in vector]


def request_embeddings(texts: list[str], config: dict[str, Any]) -> list[list[float]]:
    provider = config["embedding"]["provider"].strip().lower()

    if provider == "ollama":
        return embed_with_ollama(texts, config)
    if provider == "lmstudio":
        return embed_with_lmstudio(texts, config)

    raise ValueError(f"Unsupported embedding provider: {provider}")


def embed_with_ollama(texts: list[str], config: dict[str, Any]) -> list[list[float]]:
    base_url = config["embedding"]["ollama"]["base_url"].rstrip("/")
    model = config["embedding"]["ollama"]["model"]
    timeout = int(config["runtime"]["request_timeout_seconds"])
    results: list[list[float]] = []

    for text in texts:
        response = requests.post(
            f"{base_url}/api/embeddings",
            json={"model": model, "prompt": text},
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
        embedding = payload.get("embedding")
        if not embedding:
            raise RuntimeError("Ollama returned no embedding.")
        results.append(normalize_embedding(embedding))

    return results


def embed_with_lmstudio(texts: list[str], config: dict[str, Any]) -> list[list[float]]:
    base_url = config["embedding"]["lmstudio"]["base_url"].rstrip("/")
    model = config["embedding"]["lmstudio"]["model"]
    timeout = int(config["runtime"]["request_timeout_seconds"])

    response = requests.post(
        f"{base_url}/embeddings",
        json={"model": model, "input": texts},
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()
    data = payload.get("data", [])

    if len(data) != len(texts):
        raise RuntimeError("LM Studio returned an unexpected number of embeddings.")

    return [normalize_embedding(item["embedding"]) for item in data]


def prepare_collection(project_root: Path, config: dict[str, Any], reset_database: bool):
    database_path = Path(config["storage"]["database_path"])
    if not database_path.is_absolute():
        database_path = project_root / database_path

    if reset_database and database_path.exists():
        shutil.rmtree(database_path)

    database_path.mkdir(parents=True, exist_ok=True)

    client = chromadb.PersistentClient(path=str(database_path))
    collection_name = config["storage"]["collection_name"]

    try:
        client.delete_collection(collection_name)
    except Exception:
        pass

    return client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )


def ingest_chunks(
    chunks: list[dict[str, Any]],
    collection,
    config: dict[str, Any],
    source_pdf: Path,
) -> None:
    batch_size = int(config["embedding"]["batch_size"])

    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        texts = [item["text"] for item in batch]
        embeddings = request_embeddings(texts, config)

        collection.add(
            ids=[item["id"] for item in batch],
            documents=texts,
            embeddings=embeddings,
            metadatas=[
                {
                    "page": item["page"],
                    "chunk_index": item["chunk_index"],
                    "source": str(source_pdf),
                }
                for item in batch
            ],
        )


def resolve_pdf_path(config: dict[str, Any], explicit_pdf: str | None) -> Path:
    pdf_value = explicit_pdf or config["source"]["pdf_path"]
    pdf_path = Path(pdf_value)
    if not pdf_path.is_absolute():
        pdf_path = Path(__file__).resolve().parent / pdf_path
    return pdf_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Liest ein Lehrmittel-PDF ein und baut eine lokale ChromaDB.")
    parser.add_argument("--config", default="config.yaml", help="Pfad zur Konfigurationsdatei.")
    parser.add_argument("--pdf", default=None, help="Optionaler Pfad zur Quell-PDF.")
    parser.add_argument(
        "--reset-database",
        action="store_true",
        help="Loescht die vorhandene Datenbank und baut sie neu auf.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    project_root = Path(__file__).resolve().parent
    config_path = project_root / args.config
    config = load_config(config_path)
    pdf_path = resolve_pdf_path(config, args.pdf)

    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF nicht gefunden: {pdf_path}")

    chunk_size = int(config["chunking"]["chunk_size"])
    min_chunk_size = int(config["chunking"]["min_chunk_size"])
    max_chunk_size = int(config["chunking"]["max_chunk_size"])
    chunk_overlap = int(config["chunking"]["chunk_overlap"])

    if not (300 <= min_chunk_size <= chunk_size <= max_chunk_size <= 700):
        raise ValueError("Chunk-Konfiguration muss zwischen 300 und 700 Zeichen liegen.")

    pages = read_pdf_pages(pdf_path)
    if not pages:
        raise RuntimeError("Die PDF enthaelt keinen extrahierbaren Text.")

    chunks = build_chunks(
        pages=pages,
        min_chunk_size=min_chunk_size,
        chunk_size=chunk_size,
        max_chunk_size=max_chunk_size,
        chunk_overlap=chunk_overlap,
    )

    if not chunks:
        raise RuntimeError("Es konnten keine Text-Chunks erstellt werden.")

    collection = prepare_collection(project_root, config, reset_database=args.reset_database)
    ingest_chunks(chunks, collection, config, pdf_path)

    print("Ingestion abgeschlossen.")
    print(f"PDF: {pdf_path}")
    print(f"Seiten mit Text: {len(pages)}")
    print(f"Chunks gespeichert: {len(chunks)}")
    print(f"Datenbank: {project_root / config['storage']['database_path']}")


if __name__ == "__main__":
    main()
