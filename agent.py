from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from typing import Any

import chromadb
import requests
import yaml


REFUSAL_TEXT = "Diese Information steht nicht im Lehrmittel."


def load_config(config_path: Path) -> dict[str, Any]:
    with config_path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def normalize_embedding(vector: list[float]) -> list[float]:
    length = math.sqrt(sum(value * value for value in vector))
    if length == 0:
        return vector
    return [value / length for value in vector]


def request_query_embedding(question: str, config: dict[str, Any]) -> list[float]:
    provider = config["embedding"]["provider"].strip().lower()

    if provider == "ollama":
        base_url = config["embedding"]["ollama"]["base_url"].rstrip("/")
        model = config["embedding"]["ollama"]["model"]
        response = requests.post(
            f"{base_url}/api/embeddings",
            json={"model": model, "prompt": question},
            timeout=int(config["runtime"]["request_timeout_seconds"]),
        )
        response.raise_for_status()
        payload = response.json()
        return normalize_embedding(payload["embedding"])

    if provider == "lmstudio":
        base_url = config["embedding"]["lmstudio"]["base_url"].rstrip("/")
        model = config["embedding"]["lmstudio"]["model"]
        response = requests.post(
            f"{base_url}/embeddings",
            json={"model": model, "input": [question]},
            timeout=int(config["runtime"]["request_timeout_seconds"]),
        )
        response.raise_for_status()
        payload = response.json()
        return normalize_embedding(payload["data"][0]["embedding"])

    raise ValueError(f"Unsupported embedding provider: {provider}")


def get_collection(config: dict[str, Any]):
    database_path = Path(config["storage"]["database_path"])
    if not database_path.is_absolute():
        database_path = Path(__file__).resolve().parent / database_path

    if not database_path.exists():
        raise FileNotFoundError("Die lokale Datenbank wurde nicht gefunden. Bitte zuerst ingest.py ausfuehren.")

    client = chromadb.PersistentClient(path=str(database_path))
    return client.get_collection(config["storage"]["collection_name"])


def retrieve_context(question: str, config: dict[str, Any]) -> list[dict[str, Any]]:
    collection = get_collection(config)
    query_embedding = request_query_embedding(question, config)

    result = collection.query(
        query_embeddings=[query_embedding],
        n_results=int(config["retrieval"]["top_k"]),
        include=["documents", "metadatas", "distances"],
    )

    documents = result.get("documents", [[]])[0]
    metadatas = result.get("metadatas", [[]])[0]
    distances = result.get("distances", [[]])[0]
    threshold = float(config["retrieval"]["similarity_threshold"])

    matches: list[dict[str, Any]] = []
    for document, metadata, distance in zip(documents, metadatas, distances):
        if document is None or metadata is None or distance is None:
            continue
        if distance <= threshold:
            matches.append(
                {
                    "text": document,
                    "metadata": metadata,
                    "distance": distance,
                }
            )

    return matches


def build_prompt(question: str, matches: list[dict[str, Any]]) -> str:
    context_blocks = []
    for index, item in enumerate(matches, start=1):
        page = item["metadata"].get("page", "?")
        chunk_index = item["metadata"].get("chunk_index", "?")
        context_blocks.append(
            f"[{index}] Seite {page}, Chunk {chunk_index}\n{item['text']}"
        )

    context = "\n\n".join(context_blocks)
    return (
        "Du bist ein streng offline arbeitender RAG-Agent.\n"
        "Nutze ausschliesslich den bereitgestellten Kontext aus dem Lehrmittel.\n"
        f"Wenn die Antwort nicht vollstaendig und eindeutig im Kontext steht, antworte exakt mit: {REFUSAL_TEXT}\n"
        "Nutze kein Weltwissen und erfinde nichts.\n"
        "Gib ausschliesslich gueltiges JSON im Format "
        '{"supported": true, "answer": "..."}. '
        f'Falls die Information fehlt, nutze {{"supported": false, "answer": "{REFUSAL_TEXT}"}}.\n\n'
        f"Frage:\n{question}\n\n"
        f"Kontext:\n{context}"
    )


def call_local_llm(prompt: str, config: dict[str, Any]) -> str:
    provider = config["llm"]["provider"].strip().lower()
    temperature = float(config["llm"]["temperature"])
    max_tokens = int(config["llm"]["max_tokens"])
    timeout = int(config["runtime"]["request_timeout_seconds"])

    if provider == "ollama":
        base_url = config["llm"]["ollama"]["base_url"].rstrip("/")
        model = config["llm"]["ollama"]["model"]
        response = requests.post(
            f"{base_url}/api/generate",
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": temperature,
                    "num_predict": max_tokens,
                },
            },
            timeout=timeout,
        )
        response.raise_for_status()
        return response.json().get("response", "").strip()

    if provider == "lmstudio":
        base_url = config["llm"]["lmstudio"]["base_url"].rstrip("/")
        model = config["llm"]["lmstudio"]["model"]
        response = requests.post(
            f"{base_url}/chat/completions",
            json={
                "model": model,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "Du antwortest nur mit gueltigem JSON. "
                            "Nutze ausschliesslich den vom Nutzer gelieferten Kontext."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
        return payload["choices"][0]["message"]["content"].strip()

    raise ValueError(f"Unsupported LLM provider: {provider}")


def parse_model_response(raw_response: str) -> dict[str, Any]:
    try:
        return json.loads(raw_response)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw_response, flags=re.DOTALL)
        if match:
            return json.loads(match.group(0))
        lowered = raw_response.lower()
        if "nicht im lehrmittel" in lowered:
            return {"supported": False, "answer": REFUSAL_TEXT}
        return {"supported": False, "answer": REFUSAL_TEXT}


def answer_question(question: str, config: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    matches = retrieve_context(question, config)
    if not matches:
        return REFUSAL_TEXT, []

    prompt = build_prompt(question, matches)
    raw_response = call_local_llm(prompt, config)
    parsed = parse_model_response(raw_response)

    if not parsed.get("supported", False):
        return REFUSAL_TEXT, matches

    answer = str(parsed.get("answer", "")).strip()
    if not answer or "nicht im lehrmittel" in answer.lower():
        return REFUSAL_TEXT, matches

    return answer, matches


def print_sources(matches: list[dict[str, Any]]) -> None:
    if not matches:
        return

    print("\nQuellen:")
    for index, item in enumerate(matches, start=1):
        page = item["metadata"].get("page", "?")
        snippet = item["text"].replace("\n", " ").strip()
        if len(snippet) > 220:
            snippet = snippet[:217] + "..."
        print(f"- [{index}] Seite {page} | Distanz {item['distance']:.4f}")
        print(f"  {snippet}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Offline-RAG-Agent fuer ein lokales Lehrmittel.")
    parser.add_argument("--config", default="config.yaml", help="Pfad zur Konfigurationsdatei.")
    parser.add_argument("--question", default=None, help="Optional: eine einzelne Frage direkt beantworten.")
    parser.add_argument(
        "--hide-sources",
        action="store_true",
        help="Quell-Chunks nach der Antwort nicht anzeigen.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    project_root = Path(__file__).resolve().parent
    config = load_config(project_root / args.config)

    if args.question:
        answer, matches = answer_question(args.question, config)
        print(answer)
        if not args.hide_sources:
            print_sources(matches)
        return

    print("Offline-Lehrmittel-Agent gestartet. Tippe 'exit' zum Beenden.")
    while True:
        question = input("\nFrage> ").strip()
        if not question:
            continue
        if question.lower() in {"exit", "quit"}:
            break

        answer, matches = answer_question(question, config)
        print(f"\nAntwort: {answer}")
        if not args.hide_sources:
            print_sources(matches)


if __name__ == "__main__":
    main()
