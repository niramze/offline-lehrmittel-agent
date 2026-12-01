from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET


def project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def default_base_root(app_root: Path) -> Path:
    if app_root.name.lower() == "rwa":
        return app_root.parent
    return app_root


def read_settings_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def initial_data_root(base_root: Path) -> Path:
    env_root = os.environ.get("MEIN_AGENT_DATA_ROOT", "").strip()
    if env_root:
        return Path(env_root).expanduser().resolve()
    settings = read_settings_file(base_root / "agent_settings.json")
    configured = str(settings.get("data_root", "")).strip()
    if configured:
        return Path(configured).expanduser().resolve()
    return base_root.resolve()


APP_ROOT = Path(os.environ.get("MEIN_AGENT_RESOURCE_ROOT", "")).expanduser().resolve() if os.environ.get("MEIN_AGENT_RESOURCE_ROOT", "").strip() else project_root()
BASE_ROOT = Path(os.environ.get("MEIN_AGENT_BASE_ROOT", "")).expanduser().resolve() if os.environ.get("MEIN_AGENT_BASE_ROOT", "").strip() else default_base_root(APP_ROOT).resolve()
SETTINGS_FILE = BASE_ROOT / "agent_settings.json"
ROOT = initial_data_root(BASE_ROOT)
APP_VERSION = "1.1.0-voll"
VERSION_FILE = APP_ROOT / "version.json"
UPDATES_DIR = ROOT / "updates"
BACKUPS_DIR = ROOT / "backups"
UPDATE_NAME_PATTERN = re.compile(r"^update_1\.(\d+)\.(\d+)_(alpha|beta|voll)\.zip$", re.IGNORECASE)
UPDATE_TAG_RANK = {"alpha": 0, "beta": 1, "voll": 2}
PROTECTED_UPDATE_PREFIXES = (
    "backups/",
    "chat_history/",
    "database/",
    "input/",
    "logs/",
    "updates/",
    "__pycache__/",
)
BLOCKED_UPDATE_PREFIXES = (
    "runtime/python/",
)
VENDOR_DIR = APP_ROOT / "vendor"
if VENDOR_DIR.exists() and str(VENDOR_DIR) not in sys.path:
    sys.path.insert(0, str(VENDOR_DIR))

from pypdf import PdfReader, PdfWriter  # noqa: E402
import yaml  # noqa: E402


REFUSAL_TEXT = "Diese Information steht nicht im Lehrmittel."
SUPPORTED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
SUPPORTED_TEXT_EXTENSIONS = {".txt", ".docx"}
SUPPORTED_PDF_EXTENSIONS = {".pdf"}
DATABASE_SCHEMA_VERSION = 3
ANSWER_MODE_STRICT = "strict"
ANSWER_MODE_EXPANDED = "expanded"
SEARCH_MEMORY_VERSION = 1
SEARCH_MEMORY_LIMIT = 160
SEARCH_MEMORY_PATH = ROOT / "database" / "search_memory.json"


def configure_data_root(data_root: Path | str) -> None:
    global ROOT, UPDATES_DIR, BACKUPS_DIR, SEARCH_MEMORY_PATH
    ROOT = Path(data_root).expanduser().resolve()
    UPDATES_DIR = ROOT / "updates"
    BACKUPS_DIR = ROOT / "backups"
    SEARCH_MEMORY_PATH = ROOT / "database" / "search_memory.json"


def load_app_settings() -> dict[str, Any]:
    return read_settings_file(SETTINGS_FILE)


def save_app_settings(settings: dict[str, Any]) -> None:
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")


def mark_first_run_completed(data_root: Path | str) -> None:
    settings = load_app_settings()
    settings["first_run_completed"] = True
    settings["data_root"] = str(Path(data_root).expanduser().resolve())
    settings["updated_at"] = dt.datetime.now().isoformat(timespec="seconds")
    save_app_settings(settings)


def is_first_run() -> bool:
    return not bool(load_app_settings().get("first_run_completed"))


def seed_data_root_from_base() -> None:
    source_database = BASE_ROOT / "database"
    target_database = ROOT / "database"
    if source_database.resolve() == target_database.resolve():
        return
    if not source_database.exists() or not source_database.is_dir():
        return
    has_target_data = target_database.exists() and any(target_database.iterdir())
    if has_target_data:
        return
    target_database.parent.mkdir(parents=True, exist_ok=True)
    if target_database.exists():
        shutil.rmtree(target_database)
    shutil.copytree(source_database, target_database)
QUERY_STOP_WORDS = {
    "aber",
    "als",
    "am",
    "an",
    "auf",
    "aus",
    "bei",
    "bin",
    "bis",
    "da",
    "das",
    "dass",
    "de",
    "den",
    "der",
    "des",
    "die",
    "dies",
    "diese",
    "dieser",
    "dieses",
    "aktuelle",
    "antwort",
    "anleitung",
    "auflistung",
    "bisherige",
    "bisheriges",
    "beschreibe",
    "beschreiben",
    "bitte",
    "chat",
    "du",
    "ein",
    "eine",
    "einem",
    "einen",
    "einer",
    "eines",
    "einige",
    "er",
    "erklaer",
    "erklaere",
    "erklaeren",
    "es",
    "fuer",
    "für",
    "frage",
    "fragen",
    "geben",
    "genannt",
    "geht",
    "gib",
    "habe",
    "hat",
    "heisst",
    "ich",
    "im",
    "in",
    "inwiefern",
    "ist",
    "kann",
    "kannst",
    "liste",
    "machen",
    "man",
    "mir",
    "mit",
    "nach",
    "name",
    "nenne",
    "nennen",
    "nennt",
    "nent",
    "oder",
    "sich",
    "sie",
    "sind",
    "schritt",
    "schrit",
    "teil",
    "teile",
    "teils",
    "thema",
    "und",
    "vom",
    "von",
    "vor",
    "warum",
    "was",
    "welche",
    "welcher",
    "welches",
    "wenn",
    "wer",
    "wie",
    "wieso",
    "wo",
    "wofuer",
    "wofür",
    "zu",
    "zum",
    "zur",
}


DEFAULT_CONFIG: dict[str, Any] = {
    "chunking": {
        "min_chunk_size": 300,
        "chunk_size": 500,
        "max_chunk_size": 700,
    },
    "retrieval": {
        "top_k": 5,
        "min_score": 0.8,
    },
    "runtime": {
        "host": "127.0.0.1",
        "port": 8080,
        "context_size": 4096,
        "request_timeout_seconds": 180,
        "scan_interval_seconds": 30,
        "max_answer_tokens": 700,
    },
    "hardware_acceleration": {
        "mode": "auto",
        "gpu_layers": -1,
        "main_gpu": 0,
        "split_mode": "layer",
        "prefer": ["nvidia_cuda", "amd_hip", "intel_sycl", "vulkan", "cpu"],
        "detect_npu": True,
    },
    "previews": {
        "max_image_size": 260,
    },
}


def load_config() -> dict[str, Any]:
    config = json.loads(json.dumps(DEFAULT_CONFIG))
    config_paths = []
    for config_path in (ROOT / "config.yaml", APP_ROOT / "config.yaml"):
        if config_path not in config_paths:
            config_paths.append(config_path)

    for config_path in config_paths:
        if not config_path.exists():
            continue
        with config_path.open("r", encoding="utf-8") as handle:
            loaded = yaml.safe_load(handle) or {}
        merge_dicts(config, loaded)
    return config


def merge_dicts(target: dict[str, Any], updates: dict[str, Any]) -> None:
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            merge_dicts(target[key], value)
        else:
            target[key] = value


def ensure_structure() -> None:
    required = [
        ROOT / "database",
        ROOT / "chat_history",
        ROOT / "logs",
        UPDATES_DIR,
        BACKUPS_DIR,
        ROOT / "input",
        ROOT / "input" / "jahr_1",
        ROOT / "input" / "jahr_2",
        ROOT / "input" / "jahr_3",
        ROOT / "input" / "jahr_4",
    ]
    if APP_ROOT == ROOT:
        required.extend([ROOT / "models", ROOT / "runtime", ROOT / "ui_assets"])
    for path in required:
        path.mkdir(parents=True, exist_ok=True)
    if not VERSION_FILE.exists():
        VERSION_FILE.write_text(
            json.dumps(
                {
                    "version": APP_VERSION,
                    "updated_at": dt.datetime.now().isoformat(timespec="seconds"),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )


def setup_logging() -> logging.Logger:
    ensure_structure()
    logger = logging.getLogger("mein_agent")
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    log_path = ROOT / "logs" / "agent.log"
    handler = logging.FileHandler(log_path, encoding="utf-8")
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    return logger


MOJIBAKE_REPLACEMENTS = {
    "\u00c3\u00a4": "ä",
    "\u00c3\u00b6": "ö",
    "\u00c3\u00bc": "ü",
    "\u00c3\u0084": "Ä",
    "\u00c3\u0096": "Ö",
    "\u00c3\u009c": "Ü",
    "\u00c3\u009f": "ß",
    "\u00c3\u00a9": "é",
    "\u00c3\u00a8": "è",
    "\u00c3\u00a0": "à",
    "\u00e2\u0080\u0093": "–",
    "\u00e2\u0080\u0094": "—",
    "\u00e2\u0080\u0098": "‘",
    "\u00e2\u0080\u0099": "’",
    "\u00e2\u0080\u009c": "“",
    "\u00e2\u0080\u009d": "”",
    "\u00e2\u0080\u00a6": "…",
    "\u00c2\u00a0": " ",
    "\u00c2": "",
    "F?r": "Für",
    "f?r": "für",
    "Wof?r": "Wofür",
    "wof?r": "wofür",
    "Gespr?ch": "Gespräch",
    "gespr?ch": "gespräch",
    "M?gliche": "Mögliche",
    "m?gliche": "mögliche",
    "m?glich": "möglich",
    "ausw?hlen": "auswählen",
    "w?hlen": "wählen",
    "hinzuf?gen": "hinzufügen",
    "?ndern": "ändern",
    "L?schen": "Löschen",
    "l?schen": "löschen",
    "gel?scht": "gelöscht",
    "ge?ffnet": "geöffnet",
    "?ffnen": "öffnen",
    "?berf?hrt": "überführt",
    "?bernommen": "übernommen",
    "k?nnen": "können",
    "sp?ter": "später",
    "Unterst?tzte": "Unterstützte",
}


def repair_text_encoding(text: str) -> str:
    repaired = str(text or "")
    for _ in range(2):
        previous = repaired
        for broken, fixed in MOJIBAKE_REPLACEMENTS.items():
            repaired = repaired.replace(broken, fixed)
        if repaired == previous:
            break
    return repaired


def clean_text(text: str) -> str:
    text = repair_text_encoding(text)
    text = text.replace("\x00", " ")
    text = text.replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def normalize_token(token: str) -> str:
    replacements = {
        "ä": "ae",
        "ö": "oe",
        "ü": "ue",
        "ß": "ss",
        "é": "e",
        "è": "e",
        "à": "a",
    }
    normalized = repair_text_encoding(token).lower()
    for source, replacement in replacements.items():
        normalized = normalized.replace(source, replacement)

    if normalized in {"aufriggern", "aufrigen", "aufrigern", "aufrriggen"}:
        return "aufriggen"
    if normalized in {"abrigern", "abrigen", "abrigggern"}:
        return "abriggen"
    if normalized in {"bootes", "boots", "boote", "booten"}:
        return "boot"
    if normalized in {"bootsteil", "bootsteils", "bootsteile", "bootsteilen"}:
        return "boot"
    if normalized in {"vorteile", "vorteils"}:
        return "vorteil"
    if normalized in {"winterlagers", "winterlagern"}:
        return "winterlager"
    if normalized in {"nent", "nennt"}:
        return "nennt"
    if normalized in {"heisst", "heiszt"}:
        return "heisst"
    if normalized == "hinten":
        return "hinter"
    if normalized.startswith("hinter"):
        return "hinter"
    if normalized.startswith("vorder"):
        return "vorder"
    return normalized


def tokenize(text: str) -> list[str]:
    text = repair_text_encoding(text)
    raw_tokens = re.findall(r"[\w]+", text.lower(), flags=re.UNICODE)
    return [normalize_token(token) for token in raw_tokens]


def unique_in_order(tokens: list[str]) -> list[str]:
    unique: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        if token in seen:
            continue
        unique.append(token)
        seen.add(token)
    return unique


def expand_query_tokens(tokens: list[str]) -> list[str]:
    expanded = list(tokens)
    token_set = set(tokens)
    if "hinter" in token_set and ("boot" in token_set or "jolle" in token_set):
        expanded.extend(["heck", "spiegel", "achtersteven", "hintersteven", "achter"])
    if "vorder" in token_set and ("boot" in token_set or "jolle" in token_set):
        expanded.extend(["bug", "vorsteven", "vordersteven"])
    return unique_in_order(expanded)


def query_tokens(text: str) -> list[str]:
    tokens = [token for token in tokenize(text) if token not in QUERY_STOP_WORDS and len(token) > 1]
    return expand_query_tokens(tokens) or tokenize(text)


def keyword_tokens(text: str) -> list[str]:
    return unique_in_order([token for token in tokenize(text) if token not in QUERY_STOP_WORDS and len(token) > 1])


def chapter_key(source: dict[str, Any]) -> str:
    year = str(source.get("year", "")).strip()
    source_name = str(source.get("source", "")).strip()
    chapter = str(source.get("chapter", "")).strip()
    if not year or not source_name or not chapter:
        return ""
    return f"{year}|{source_name}|{chapter}"


def parent_chapter_key(source: dict[str, Any]) -> str:
    chapter = str(source.get("chapter", "")).strip()
    if "." not in chapter:
        return ""
    parent = chapter.split(".", 1)[0]
    if not parent:
        return ""
    copy = dict(source)
    copy["chapter"] = parent
    return chapter_key(copy)


def extract_chapter_entries_from_text(text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line.strip(" .:-\t"))
        if not line:
            continue
        match = re.match(r"^(\d{1,2}(?:[.,]\s*\d{1,2}){0,3})\.?\s+(.{2,90})$", line)
        if not match:
            continue

        title = re.sub(r"[._]{2,}.*$", "", match.group(2)).strip(" .:-")
        if not title or title.lower().startswith(("abbildung", "aufgabe", "seite")):
            continue

        chapter = normalize_chapter_number(match.group(1))
        major = chapter.split(".", 1)[0]
        if not major.isdigit() or int(major) > 40:
            continue

        tokens = keyword_tokens(title)
        if not tokens:
            continue

        entries.append({"chapter": chapter, "title": title, "tokens": tokens})
    return entries


def build_toc_entries(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()
    for chunk in chunks:
        for item in extract_chapter_entries_from_text(str(chunk.get("text", ""))):
            key = (
                str(chunk.get("year", "")),
                str(chunk.get("source", "")),
                item["chapter"],
                " ".join(item["tokens"]),
            )
            if key in seen:
                continue
            seen.add(key)
            entry = dict(item)
            entry.update(
                {
                    "year": chunk.get("year", ""),
                    "source": chunk.get("source", ""),
                    "page": chunk.get("page", ""),
                    "display_page": chunk.get("display_page", ""),
                }
            )
            entries.append(entry)
    return entries


def toc_chapter_boosts(search_tokens: list[str], toc_entries: list[dict[str, Any]]) -> dict[str, float]:
    query = {token for token in search_tokens if token not in {"boot", "boote", "jolle", "schiff"}}
    if not query:
        return {}

    boosts: dict[str, float] = {}
    for entry in toc_entries:
        title_tokens = set(entry.get("tokens", []))
        if not title_tokens:
            continue

        title_text = str(entry.get("title", "")).lower()
        overlap = query & title_tokens
        partial_hits = {token for token in query if len(token) >= 4 and token in title_text}
        if not overlap and not partial_hits:
            continue

        score = (len(overlap) / max(len(title_tokens), 1)) + (len(overlap | partial_hits) / max(len(query), 1))
        if score < 0.25:
            continue

        key = chapter_key(entry)
        if not key:
            continue
        boosts[key] = max(boosts.get(key, 0.0), min(3.5, 1.1 + score))
    return boosts


def load_search_memory() -> dict[str, Any]:
    payload = read_json(SEARCH_MEMORY_PATH)
    if payload.get("version") != SEARCH_MEMORY_VERSION:
        return {"version": SEARCH_MEMORY_VERSION, "queries": []}
    queries = payload.get("queries", [])
    if not isinstance(queries, list):
        queries = []
    return {"version": SEARCH_MEMORY_VERSION, "queries": queries}


def write_search_memory(payload: dict[str, Any]) -> None:
    SEARCH_MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload["queries"] = payload.get("queries", [])[:SEARCH_MEMORY_LIMIT]
    write_json(SEARCH_MEMORY_PATH, payload)


def search_memory_hints(search_tokens: list[str]) -> tuple[dict[str, float], dict[str, float]]:
    current = set(search_tokens)
    if not current:
        return {}, {}

    payload = load_search_memory()
    chunk_boosts: dict[str, float] = {}
    chapter_boosts: dict[str, float] = {}
    for entry in payload.get("queries", []):
        stored = set(entry.get("tokens", []))
        if not stored:
            continue
        similarity = len(current & stored) / max(len(current | stored), 1)
        if similarity < 0.35:
            continue

        for chunk_id, count in dict(entry.get("chunk_ids", {})).items():
            chunk_boosts[str(chunk_id)] = chunk_boosts.get(str(chunk_id), 0.0) + min(3.0, float(count) * 0.55) * similarity
        for key, count in dict(entry.get("chapters", {})).items():
            chapter_boosts[str(key)] = chapter_boosts.get(str(key), 0.0) + min(2.5, float(count) * 0.45) * similarity
    return chunk_boosts, chapter_boosts


def remember_search_result(question: str, matches: list[dict[str, Any]]) -> None:
    tokens = query_tokens(question)
    if not tokens or not matches:
        return

    signature = " ".join(sorted(set(tokens)))
    payload = load_search_memory()
    queries = payload.setdefault("queries", [])
    entry = next((item for item in queries if item.get("signature") == signature), None)
    if entry is None:
        entry = {
            "signature": signature,
            "tokens": unique_in_order(tokens),
            "chunk_ids": {},
            "chapters": {},
            "uses": 0,
            "updated_at": "",
        }
        queries.insert(0, entry)
    else:
        queries.remove(entry)
        queries.insert(0, entry)

    entry["uses"] = int(entry.get("uses", 0)) + 1
    entry["updated_at"] = dt.datetime.now().isoformat(timespec="seconds")

    chunk_ids = dict(entry.get("chunk_ids", {}))
    chapters = dict(entry.get("chapters", {}))
    for item in matches[:4]:
        chunk_id = str(item.get("id", "")).strip()
        if chunk_id:
            chunk_ids[chunk_id] = min(20, int(chunk_ids.get(chunk_id, 0)) + 1)
        key = chapter_key(item)
        if key:
            chapters[key] = min(20, int(chapters.get(key, 0)) + 1)

    entry["chunk_ids"] = dict(sorted(chunk_ids.items(), key=lambda pair: pair[1], reverse=True)[:12])
    entry["chapters"] = dict(sorted(chapters.items(), key=lambda pair: pair[1], reverse=True)[:12])
    payload["queries"] = queries[:SEARCH_MEMORY_LIMIT]
    write_search_memory(payload)


def normalize_chapter_number(value: str) -> str:
    cleaned = value.replace(",", ".")
    cleaned = re.sub(r"\s+", "", cleaned)
    cleaned = re.sub(r"\.{2,}", ".", cleaned).strip(".")
    return cleaned


def extract_chapter_candidates(text: str) -> list[str]:
    candidates: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        match = re.match(r"^(\d{1,2}(?:[.,]\s*\d{1,2}){0,3})\.?\s+(.{2,80})$", line)
        if not match:
            continue

        title = match.group(2).strip().lower()
        if title.startswith(("abbildung", "aufgabe", "seite")):
            continue

        chapter = normalize_chapter_number(match.group(1))
        major = chapter.split(".", 1)[0]
        if not major.isdigit() or int(major) > 40:
            continue
        candidates.append(chapter)
    return candidates


def infer_chapter_for_page(text: str, previous_chapter: str = "") -> str:
    lower_text = text.lower()
    if previous_chapter.startswith("13.") and "die jacht wird" in lower_text:
        return "13.3"

    candidates = extract_chapter_candidates(text)
    if not candidates:
        return previous_chapter

    for candidate in candidates:
        if "." in candidate:
            return candidate
    return candidates[0]


def infer_display_page(page_number: int, chapter: str = "") -> int:
    if chapter and page_number >= 143:
        return max(page_number - 142, 1)
    return page_number


def format_source_reference(source: dict[str, Any], include_score: bool = False) -> str:
    chapter = str(source.get("chapter", "")).strip()
    display_page = source.get("display_page") or source.get("page") or "?"

    if chapter:
        label = f"Kap. {chapter}/S.{display_page}"
    else:
        label = f"S.{display_page}"

    source_type = str(source.get("source_type", "")).strip().lower()
    if source_type == "image":
        label += " (Bild)"

    if include_score and source.get("score") is not None:
        label += f" | Treffer {source.get('score')}"

    return label


def normalize_answer_mode(value: str) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in {ANSWER_MODE_EXPANDED, "erweitert", "expanded"}:
        return ANSWER_MODE_EXPANDED
    return ANSWER_MODE_STRICT


def sanitize_name(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_.-]+", "_", value).strip("._")
    return cleaned or "datei"


def sanitize_database_name(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", value).strip("._-")
    return cleaned or "datenbank"


def make_output_name(path: Path, suffix: str = ".pdf") -> str:
    short_hash = hashlib.sha1(str(path).encode("utf-8", errors="ignore")).hexdigest()[:8]
    return f"{sanitize_name(path.stem)}_{short_hash}{suffix}"


def relative_to_root(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)


def parse_version_label(version: str) -> tuple[int, int, int, int]:
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)(?:[-_](alpha|beta|voll))?$", str(version).strip(), re.IGNORECASE)
    if not match:
        return (1, 0, 0, 0)
    major, minor, hotfix, tag = match.groups()
    return (
        int(major),
        int(minor),
        int(hotfix),
        UPDATE_TAG_RANK.get((tag or "beta").lower(), 0),
    )


def current_version_info() -> dict[str, Any]:
    ensure_structure()
    payload = read_json(VERSION_FILE)
    version = str(payload.get("version") or APP_VERSION).strip()
    return {
        "version": version,
        "key": parse_version_label(version),
        "updated_at": payload.get("updated_at", ""),
    }


def parse_update_filename(path: Path) -> dict[str, Any] | None:
    match = UPDATE_NAME_PATTERN.match(path.name)
    if not match:
        return None
    minor, hotfix, tag = match.groups()
    version = f"1.{int(minor)}.{int(hotfix)}-{tag.lower()}"
    return {
        "path": path,
        "file_name": path.name,
        "version": version,
        "major": 1,
        "minor": int(minor),
        "hotfix": int(hotfix),
        "tag": tag.lower(),
        "key": (1, int(minor), int(hotfix), UPDATE_TAG_RANK[tag.lower()]),
    }


def normalize_update_payload_name(member_name: str) -> str | None:
    name = member_name.replace("\\", "/").strip()
    if not name or name.endswith("/") or name == "manifest.json" or name.startswith("__MACOSX/"):
        return None
    if name.startswith("payload/"):
        name = name[len("payload/") :]
    name = name.lstrip("/")
    if not name:
        return None
    parts = Path(name).parts
    if any(part == ".." for part in parts):
        raise ValueError(f"Unsicherer Update-Pfad: {member_name}")
    normalized = "/".join(parts)
    lowered = normalized.lower()
    if lowered.startswith(PROTECTED_UPDATE_PREFIXES):
        raise ValueError(f"Geschützter Datenordner darf nicht überschrieben werden: {normalized}")
    if lowered.startswith(BLOCKED_UPDATE_PREFIXES):
        raise ValueError(f"Dieser Laufzeitordner darf nicht per Update ersetzt werden: {normalized}")
    return normalized


def _zip_payload_members(zip_path: Path) -> list[str]:
    with zipfile.ZipFile(zip_path) as archive:
        members: list[str] = []
        for name in archive.namelist():
            normalized = normalize_update_payload_name(name)
            if normalized is not None:
                members.append(normalized)
        return members


def inspect_update_package(path: Path) -> dict[str, Any]:
    info = parse_update_filename(path)
    if info is None:
        return {
            "path": path,
            "file_name": path.name,
            "valid": False,
            "errors": ["Dateiname passt nicht zum Schema update_1.x.y_tag.zip."],
        }

    errors: list[str] = []
    manifest: dict[str, Any] = {}
    members: list[str] = []
    try:
        with zipfile.ZipFile(path) as archive:
            corrupt = archive.testzip()
            if corrupt:
                errors.append(f"ZIP ist beschädigt: {corrupt}")
            if "manifest.json" in archive.namelist():
                manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
            members = _zip_payload_members(path)
    except Exception as exc:
        errors.append(f"ZIP konnte nicht gelesen werden: {exc}")

    payload_files = members
    if not payload_files and not errors:
        errors.append("Keine Update-Dateien im ZIP gefunden.")

    current = current_version_info()
    info.update(
        {
            "valid": not errors,
            "errors": errors,
            "manifest": manifest,
            "file_count": len(payload_files),
            "payload_files": payload_files,
            "is_newer": info["key"] > current["key"],
            "current_version": current["version"],
        }
    )
    return info


def discover_update_packages() -> list[dict[str, Any]]:
    ensure_structure()
    packages = [inspect_update_package(path) for path in sorted(UPDATES_DIR.glob("*.zip"), key=lambda item: item.name.lower())]
    packages.sort(key=lambda item: item.get("key", (0, 0, 0, -1)), reverse=True)
    return packages


def latest_update_package(require_newer: bool = True) -> dict[str, Any] | None:
    for package in discover_update_packages():
        if not package.get("valid"):
            continue
        if require_newer and not package.get("is_newer"):
            continue
        return package
    return None


def repair_database_record(record: dict[str, Any]) -> dict[str, Any]:
    repaired = dict(record)
    for key, value in list(repaired.items()):
        if not isinstance(value, str):
            continue
        if key == "text":
            repaired[key] = clean_text(value)
        else:
            repaired[key] = repair_text_encoding(value)
    return repaired


def get_available_memory_bytes() -> int | None:
    try:
        if os.name == "nt":
            import ctypes

            class MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = MemoryStatusEx()
            status.dwLength = ctypes.sizeof(MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status.ullAvailPhys)
            return None

        pages = os.sysconf("SC_AVPHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        if isinstance(pages, int) and isinstance(page_size, int):
            return pages * page_size
    except Exception:
        return None
    return None


def hidden_subprocess_kwargs() -> dict[str, Any]:
    if os.name != "nt":
        return {}

    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = 0
    return {
        "startupinfo": startupinfo,
        "creationflags": subprocess.CREATE_NO_WINDOW,
    }


def run_probe_command(command: list[str], timeout_seconds: int = 4) -> str:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=timeout_seconds,
            check=False,
            **hidden_subprocess_kwargs(),
        )
    except Exception:
        return ""
    return (result.stdout or "").strip()


def detect_local_accelerators(detect_npu: bool = True) -> dict[str, Any]:
    hardware = {
        "gpus": [],
        "npus": [],
        "has_nvidia": False,
        "has_amd": False,
        "has_intel": False,
        "has_npu": False,
    }

    gpu_output = run_probe_command(
        [
            "powershell.exe",
            "-NoProfile",
            "-Command",
            "Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name",
        ]
    )
    gpu_names = [line.strip() for line in gpu_output.splitlines() if line.strip()]
    if not gpu_names:
        gpu_names = [
            line.strip()
            for line in run_probe_command(["wmic", "path", "win32_VideoController", "get", "Name"]).splitlines()
            if line.strip() and line.strip().lower() != "name"
        ]

    nvidia_output = run_probe_command(["nvidia-smi", "-L"], timeout_seconds=3)
    if nvidia_output:
        gpu_names.extend([line.strip() for line in nvidia_output.splitlines() if line.strip()])

    seen_gpus: set[str] = set()
    for name in gpu_names:
        normalized = name.lower()
        if normalized in seen_gpus:
            continue
        seen_gpus.add(normalized)
        hardware["gpus"].append(name)
        if "nvidia" in normalized or "geforce" in normalized or "rtx" in normalized or "gtx" in normalized:
            hardware["has_nvidia"] = True
        if "amd" in normalized or "radeon" in normalized or "ryzen" in normalized:
            hardware["has_amd"] = True
        if "intel" in normalized or "arc" in normalized or "iris" in normalized or "uhd" in normalized:
            hardware["has_intel"] = True

    if detect_npu:
        npu_output = run_probe_command(
            [
                "powershell.exe",
                "-NoProfile",
                "-Command",
                (
                    "Get-CimInstance Win32_PnPEntity | "
                    "Where-Object { $_.Name -match '\\bNPU\\b|Neural|AI Boost|Ryzen AI|Hexagon|\\bVPU\\b|Movidius' } | "
                    "Select-Object -ExpandProperty Name"
                ),
            ]
        )
        npu_names = [line.strip() for line in npu_output.splitlines() if line.strip()]
        hardware["npus"] = sorted(set(npu_names))
        hardware["has_npu"] = bool(hardware["npus"])

    return hardware


def read_pdf_pages(pdf_path: Path) -> list[dict[str, Any]]:
    reader = PdfReader(str(pdf_path))
    pages: list[dict[str, Any]] = []
    for index, page in enumerate(reader.pages, start=1):
        text = clean_text(page.extract_text() or "")
        if text:
            pages.append({"page": index, "text": text})
    return pages


def read_text_file(text_path: Path) -> str:
    for encoding in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            return clean_text(text_path.read_text(encoding=encoding))
        except UnicodeDecodeError:
            continue
    return clean_text(text_path.read_text(encoding="utf-8", errors="ignore"))


def read_docx_text(docx_path: Path) -> str:
    paragraphs: list[str] = []
    namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}

    with zipfile.ZipFile(docx_path) as archive:
        xml_names = [
            name
            for name in archive.namelist()
            if name == "word/document.xml" or name.startswith("word/header") or name.startswith("word/footer")
        ]
        for xml_name in xml_names:
            root = ET.fromstring(archive.read(xml_name))
            for paragraph in root.findall(".//w:p", namespace):
                parts = []
                for text_node in paragraph.findall(".//w:t", namespace):
                    parts.append(text_node.text or "")
                joined = "".join(parts).strip()
                if joined:
                    paragraphs.append(joined)

    return clean_text("\n\n".join(paragraphs))


def chunk_text(text: str, min_chunk_size: int, chunk_size: int, max_chunk_size: int) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    chunks: list[str] = []
    buffer: list[str] = []
    buffer_length = 0

    def flush() -> None:
        nonlocal buffer, buffer_length
        if not buffer:
            return
        chunk = "\n\n".join(buffer).strip()
        if chunk:
            chunks.append(chunk)
        buffer = []
        buffer_length = 0

    for paragraph in paragraphs:
        if len(paragraph) > max_chunk_size:
            flush()
            sentences = re.split(r"(?<=[.!?])\s+", paragraph)
            local_buffer: list[str] = []
            local_length = 0
            for sentence in sentences:
                sentence = sentence.strip()
                if not sentence:
                    continue
                addition = len(sentence) + (1 if local_buffer else 0)
                if local_length + addition <= max_chunk_size or local_length < min_chunk_size:
                    local_buffer.append(sentence)
                    local_length += addition
                else:
                    chunks.append(" ".join(local_buffer).strip())
                    local_buffer = [sentence]
                    local_length = len(sentence)
            if local_buffer:
                chunks.append(" ".join(local_buffer).strip())
            continue

        addition = len(paragraph) + (2 if buffer else 0)
        if buffer_length + addition <= chunk_size or buffer_length < min_chunk_size:
            buffer.append(paragraph)
            buffer_length += addition
        else:
            flush()
            buffer.append(paragraph)
            buffer_length = len(paragraph)

    flush()
    return [chunk for chunk in chunks if chunk]


def paginate_text_for_pdf(text: str, max_chars: int = 92, lines_per_page: int = 46) -> list[str]:
    normalized = clean_text(text)
    if not normalized:
        return [""]

    lines: list[str] = []
    for raw_line in normalized.splitlines():
        line = raw_line.strip()
        if not line:
            lines.append("")
            continue
        wrapped = textwrap.wrap(
            line,
            width=max_chars,
            break_long_words=True,
            replace_whitespace=False,
            drop_whitespace=True,
        )
        lines.extend(wrapped or [""])

    pages = []
    for start in range(0, len(lines), lines_per_page):
        pages.append("\n".join(lines[start : start + lines_per_page]).strip())
    return pages or [normalized]


def escape_pdf_text(value: str) -> bytes:
    escaped = value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return escaped.encode("cp1252", errors="replace")


def write_text_pdf(page_texts: list[str], output_pdf: Path) -> None:
    page_texts = page_texts or [""]
    objects: list[bytes] = []

    page_object_numbers = []
    content_object_numbers = []
    next_object = 4
    for _ in page_texts:
        page_object_numbers.append(next_object)
        content_object_numbers.append(next_object + 1)
        next_object += 2

    pages_kids = " ".join(f"{number} 0 R" for number in page_object_numbers)
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{pages_kids}] /Count {len(page_texts)} >>".encode("ascii"))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    for index, page_text in enumerate(page_texts):
        content = b"BT\n/F1 11 Tf\n14 TL\n50 790 Td\n"
        for line in page_text.splitlines() or [""]:
            content += b"(" + escape_pdf_text(line) + b") Tj\nT*\n"
        content += b"ET\n"

        content_object = (
            f"<< /Length {len(content)} >>\nstream\n".encode("ascii")
            + content
            + b"endstream"
        )
        page_object = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources "
            f"<< /Font << /F1 3 0 R >> >> /Contents {content_object_numbers[index]} 0 R >>"
        ).encode("ascii")

        objects.append(page_object)
        objects.append(content_object)

    buffer = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
    offsets = [0]
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(buffer))
        buffer += f"{number} 0 obj\n".encode("ascii")
        buffer += obj + b"\nendobj\n"

    xref_offset = len(buffer)
    buffer += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    buffer += b"0000000000 65535 f \n"
    for offset in offsets[1:]:
        buffer += f"{offset:010d} 00000 n \n".encode("ascii")

    buffer += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
    ).encode("ascii")

    output_pdf.write_bytes(buffer)


def convert_text_source_to_pdf(source_path: Path, output_pdf: Path) -> list[dict[str, Any]]:
    if source_path.suffix.lower() == ".txt":
        extracted_text = read_text_file(source_path)
    elif source_path.suffix.lower() == ".docx":
        extracted_text = read_docx_text(source_path)
    else:
        raise ValueError(f"Nicht unterstützte Textquelle: {source_path}")

    page_texts = paginate_text_for_pdf(extracted_text)
    write_text_pdf(page_texts, output_pdf)
    return [
        {
            "page": index,
            "text": clean_text(page_text),
        }
        for index, page_text in enumerate(page_texts, start=1)
        if clean_text(page_text)
    ]


def find_tesseract() -> Path | None:
    candidates = [
        Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
        Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def ocr_image_to_text(image_path: Path, tesseract_path: Path) -> str:
    result = subprocess.run(
        [str(tesseract_path), str(image_path), "stdout", "--psm", "6", "quiet"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        check=True,
        **hidden_subprocess_kwargs(),
    )
    return clean_text(result.stdout)


def build_searchable_pdf_from_images(image_paths: list[Path], output_pdf: Path, tesseract_path: Path) -> None:
    with tempfile.TemporaryDirectory() as temp_dir_name:
        temp_dir = Path(temp_dir_name)
        temp_pdfs: list[Path] = []

        for index, image_path in enumerate(image_paths, start=1):
            base = temp_dir / f"page_{index:04d}"
            subprocess.run(
                [str(tesseract_path), str(image_path), str(base), "pdf", "quiet"],
                capture_output=True,
                check=True,
                **hidden_subprocess_kwargs(),
            )
            temp_pdfs.append(base.with_suffix(".pdf"))

        writer = PdfWriter()
        for pdf_path in temp_pdfs:
            reader = PdfReader(str(pdf_path))
            for page in reader.pages:
                writer.add_page(page)

        with output_pdf.open("wb") as handle:
            writer.write(handle)


def powershell_escape(value: str) -> str:
    return value.replace("'", "''")


def create_thumbnail_png(image_path: Path, output_png: Path, max_size: int) -> Path | None:
    command = f"""
Add-Type -AssemblyName System.Drawing
$in = '{powershell_escape(str(image_path))}'
$out = '{powershell_escape(str(output_png))}'
$max = {max_size}
$img = [System.Drawing.Image]::FromFile($in)
try {{
  $ratio = [Math]::Min($max / [double]$img.Width, $max / [double]$img.Height)
  if ($ratio -gt 1) {{ $ratio = 1 }}
  $w = [Math]::Max([int][Math]::Round($img.Width * $ratio), 1)
  $h = [Math]::Max([int][Math]::Round($img.Height * $ratio), 1)
  $bmp = New-Object System.Drawing.Bitmap($w, $h)
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.Clear([System.Drawing.Color]::White)
  $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
  $g.DrawImage($img, 0, 0, $w, $h)
  $g.Dispose()
  $bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Png)
  $bmp.Dispose()
}} finally {{
  $img.Dispose()
}}
"""
    try:
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", command],
            capture_output=True,
            text=True,
            check=True,
            **hidden_subprocess_kwargs(),
        )
    except Exception:
        return None

    return output_png if output_png.exists() else None


def collect_source_files(year_dir: Path) -> tuple[list[Path], list[Path]]:
    documents = sorted(
        [
            path
            for path in year_dir.rglob("*")
            if path.is_file() and path.suffix.lower() in (SUPPORTED_PDF_EXTENSIONS | SUPPORTED_TEXT_EXTENSIONS)
        ],
        key=lambda item: str(item).lower(),
    )
    images = sorted(
        [
            path
            for path in year_dir.rglob("*")
            if path.is_file() and path.suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS
        ],
        key=lambda item: str(item).lower(),
    )
    return documents, images


def calculate_signature(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths, key=lambda item: str(item).lower()):
        stat = path.stat()
        digest.update(str(path).encode("utf-8", errors="ignore"))
        digest.update(str(stat.st_size).encode("utf-8"))
        digest.update(str(int(stat.st_mtime)).encode("utf-8"))
    return digest.hexdigest()


def build_year_database(year_dir: Path, config: dict[str, Any], logger: logging.Logger) -> dict[str, Any]:
    documents, images = collect_source_files(year_dir)
    year_name = year_dir.name
    database_dir = ROOT / "database" / year_name
    rendered_dir = database_dir / "rendered"
    visuals_dir = database_dir / "visuals"
    rendered_dir.mkdir(parents=True, exist_ok=True)
    visuals_dir.mkdir(parents=True, exist_ok=True)

    input_files = documents + images
    signature = calculate_signature(input_files)
    index_path = database_dir / "index.json"
    existing = read_json(index_path)
    if existing.get("signature") == signature and existing.get("schema_version") == DATABASE_SCHEMA_VERSION:
        return {
            "year": year_name,
            "status": "unchanged",
            "chunks": len(existing.get("chunks", [])),
            "documents": len(existing.get("documents", [])),
            "images": len(existing.get("images", [])),
        }

    if rendered_dir.exists():
        shutil.rmtree(rendered_dir)
    if visuals_dir.exists():
        shutil.rmtree(visuals_dir)
    rendered_dir.mkdir(parents=True, exist_ok=True)
    visuals_dir.mkdir(parents=True, exist_ok=True)

    all_pages: list[dict[str, Any]] = []
    document_records: list[dict[str, Any]] = []
    image_records: list[dict[str, Any]] = []

    for source_path in documents:
        converted_pdf = rendered_dir / make_output_name(source_path, ".pdf")
        source_type = "pdf" if source_path.suffix.lower() == ".pdf" else source_path.suffix.lower().lstrip(".")

        if source_path.suffix.lower() == ".pdf":
            shutil.copy2(source_path, converted_pdf)
            pages = read_pdf_pages(converted_pdf)
        else:
            pages = convert_text_source_to_pdf(source_path, converted_pdf)

        document_records.append(
            {
                "source": source_path.name,
                "source_type": source_type,
                "original_path": relative_to_root(source_path),
                "converted_pdf": relative_to_root(converted_pdf),
                "pages": len(pages),
            }
        )

        for page in pages:
            all_pages.append(
                {
                    "source": source_path.name,
                    "source_type": source_type,
                    "page": page["page"],
                    "text": page["text"],
                    "original_path": relative_to_root(source_path),
                    "converted_pdf": relative_to_root(converted_pdf),
                    "visual_path": "",
                    "thumbnail_path": "",
                }
            )

    if images:
        tesseract_path = find_tesseract()
        compiled_pdf = rendered_dir / "images_compiled.pdf"
        stored_images: list[Path] = []

        for image_path in images:
            stored_image = visuals_dir / make_output_name(image_path, image_path.suffix.lower())
            shutil.copy2(image_path, stored_image)
            stored_images.append(stored_image)

        if tesseract_path:
            try:
                build_searchable_pdf_from_images(stored_images, compiled_pdf, tesseract_path)
            except Exception:
                logger.exception("Bild-PDF konnte nicht erstellt werden für %s", year_name)

        preview_size = int(config.get("previews", {}).get("max_image_size", 260))
        for index, (original_path, stored_image) in enumerate(zip(images, stored_images), start=1):
            thumbnail_path = visuals_dir / f"{stored_image.stem}_preview.png"
            thumbnail_result = create_thumbnail_png(stored_image, thumbnail_path, preview_size)
            extracted_text = ""
            if tesseract_path:
                try:
                    extracted_text = ocr_image_to_text(stored_image, tesseract_path)
                except Exception:
                    logger.exception("OCR fehlgeschlagen für %s", original_path)

            image_records.append(
                {
                    "source": original_path.name,
                    "source_type": "image",
                    "original_path": relative_to_root(original_path),
                    "visual_path": relative_to_root(stored_image),
                    "thumbnail_path": relative_to_root(thumbnail_result) if thumbnail_result else "",
                    "converted_pdf": relative_to_root(compiled_pdf) if compiled_pdf.exists() else "",
                    "page": index,
                }
            )

            if extracted_text:
                all_pages.append(
                    {
                        "source": original_path.name,
                        "source_type": "image",
                        "page": index,
                        "text": extracted_text,
                        "original_path": relative_to_root(original_path),
                        "converted_pdf": relative_to_root(compiled_pdf) if compiled_pdf.exists() else "",
                        "visual_path": relative_to_root(stored_image),
                        "thumbnail_path": relative_to_root(thumbnail_result) if thumbnail_result else "",
                    }
                )

    current_chapter = ""
    for page in all_pages:
        current_chapter = infer_chapter_for_page(page["text"], current_chapter)
        page["chapter"] = current_chapter
        page["display_page"] = infer_display_page(int(page["page"]), current_chapter)

    chunking = config["chunking"]
    chunks: list[dict[str, Any]] = []
    chunk_counter = 0
    for page in all_pages:
        split_chunks = chunk_text(
            text=page["text"],
            min_chunk_size=int(chunking["min_chunk_size"]),
            chunk_size=int(chunking["chunk_size"]),
            max_chunk_size=int(chunking["max_chunk_size"]),
        )
        for chunk_text_value in split_chunks:
            chunk_counter += 1
            chunks.append(
                {
                    "id": f"{year_name}-{chunk_counter}",
                    "year": year_name,
                    "source": page["source"],
                    "source_type": page["source_type"],
                    "page": page["page"],
                    "display_page": page["display_page"],
                    "chapter": page["chapter"],
                    "text": chunk_text_value,
                    "original_path": page["original_path"],
                    "converted_pdf": page["converted_pdf"],
                    "visual_path": page["visual_path"],
                    "thumbnail_path": page["thumbnail_path"],
                }
            )

    payload = {
        "schema_version": DATABASE_SCHEMA_VERSION,
        "year": year_name,
        "updated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "signature": signature,
        "files": [relative_to_root(path) for path in input_files],
        "documents": document_records,
        "images": image_records,
        "chunks": chunks,
    }
    write_json(index_path, payload)
    logger.info(
        "Database rebuilt: %s (%s chunks, %s documents, %s images)",
        year_name,
        len(chunks),
        len(document_records),
        len(image_records),
    )
    return {
        "year": year_name,
        "status": "rebuilt",
        "chunks": len(chunks),
        "documents": len(document_records),
        "images": len(image_records),
    }


def discover_database_names() -> list[str]:
    names = set()
    input_root = ROOT / "input"
    database_root = ROOT / "database"

    if input_root.exists():
        for path in input_root.iterdir():
            if path.is_dir():
                names.add(path.name)

    if database_root.exists():
        for path in database_root.iterdir():
            if path.is_dir():
                names.add(path.name)

    return sorted(names)


def import_files_to_database(
    target_name: str,
    file_paths: list[str | Path],
    create_new: bool,
) -> dict[str, Any]:
    input_root = ROOT / "input"
    db_name = sanitize_database_name(target_name)
    target_dir = input_root / db_name
    existing_names = set(discover_database_names())

    if create_new and db_name in existing_names:
        raise FileExistsError(f"Die Datenbank '{db_name}' existiert bereits.")
    if not create_new and db_name not in existing_names:
        raise FileNotFoundError(f"Die Datenbank '{db_name}' wurde nicht gefunden.")

    target_dir.mkdir(parents=True, exist_ok=True)
    import_stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    import_dir = target_dir / "imports" / import_stamp
    import_dir.mkdir(parents=True, exist_ok=True)

    imported: list[str] = []
    for original in file_paths:
        source = Path(original)
        if not source.exists() or not source.is_file():
            continue

        destination = import_dir / source.name
        if destination.exists():
            destination = import_dir / f"{sanitize_name(source.stem)}_{hashlib.sha1(str(source).encode('utf-8')).hexdigest()[:6]}{source.suffix.lower()}"

        shutil.copy2(source, destination)
        imported.append(str(destination))

    return {
        "database": db_name,
        "import_dir": str(import_dir),
        "imported_files": imported,
    }


class SearchIndex:
    def __init__(self, chunks: list[dict[str, Any]]) -> None:
        self.chunks = [repair_database_record(chunk) for chunk in chunks if isinstance(chunk, dict)]
        self.total_docs = max(len(self.chunks), 1)
        self.token_cache: dict[str, dict[str, int]] = {}
        self.token_sets: dict[str, set[str]] = {}
        self.lower_text: dict[str, str] = {}
        self.doc_lengths: dict[str, int] = {}
        self.df: dict[str, int] = {}
        total_length = 0

        for chunk in self.chunks:
            chunk_id = str(chunk.get("id", ""))
            text = clean_text(str(chunk.get("text", "")))
            counts: dict[str, int] = {}
            for token in tokenize(text):
                counts[token] = counts.get(token, 0) + 1

            token_set = set(counts)
            self.token_cache[chunk_id] = counts
            self.token_sets[chunk_id] = token_set
            self.lower_text[chunk_id] = f"{text.lower()}\n{' '.join(tokenize(text))}"
            doc_length = max(sum(counts.values()), 1)
            self.doc_lengths[chunk_id] = doc_length
            total_length += doc_length
            for token in token_set:
                self.df[token] = self.df.get(token, 0) + 1

        self.average_length = total_length / self.total_docs if self.chunks else 1.0
        self.toc_entries = build_toc_entries(self.chunks)

    def search(self, question: str, top_k: int, min_score: float) -> list[dict[str, Any]]:
        search_tokens = query_tokens(question)
        if not search_tokens:
            return []

        query_text = " ".join(search_tokens).lower().strip()
        query_token_set = set(search_tokens)
        learned_chunk_boosts, learned_chapter_boosts = search_memory_hints(search_tokens)
        toc_boosts = toc_chapter_boosts(search_tokens, self.toc_entries)

        results: list[dict[str, Any]] = []
        for chunk in self.chunks:
            chunk_id = str(chunk.get("id", ""))
            counts = self.token_cache.get(chunk_id, {})
            doc_length = self.doc_lengths.get(chunk_id, 1)
            score = 0.0

            for token in query_token_set:
                tf = counts.get(token, 0)
                if tf <= 0:
                    continue
                df = self.df.get(token, 0)
                idf = math.log(((self.total_docs - df + 0.5) / (df + 0.5)) + 1.0)
                numerator = tf * 2.2
                denominator = tf + 1.2 * (1 - 0.75 + 0.75 * (doc_length / max(self.average_length, 1.0)))
                score += idf * (numerator / denominator)

            lower_text = self.lower_text.get(chunk_id, "")
            if query_text and query_text in lower_text:
                score += 2.0
            for token in query_token_set:
                if len(token) >= 4 and token in lower_text and counts.get(token, 0) <= 0:
                    score += 1.5
                if re.search(rf"(^|\n)\s*{re.escape(token)}\s*:", lower_text):
                    score += 2.5

            overlap = len(query_token_set & self.token_sets.get(chunk_id, set()))
            if search_tokens:
                score += overlap / len(query_token_set)

            key = chapter_key(chunk)
            if key:
                score += toc_boosts.get(key, 0.0)
                score += learned_chapter_boosts.get(key, 0.0)
            parent_key = parent_chapter_key(chunk)
            if parent_key:
                score += toc_boosts.get(parent_key, 0.0) * 0.6
                score += learned_chapter_boosts.get(parent_key, 0.0) * 0.4
            score += learned_chunk_boosts.get(chunk_id, 0.0)

            if int(chunk.get("page", 0)) <= 15:
                score *= 0.35

            if score >= min_score:
                result = dict(chunk)
                result["score"] = round(score, 4)
                results.append(result)

        results.sort(key=lambda item: item["score"], reverse=True)
        return results[:top_k]


class DatabaseManager:
    def __init__(self, config: dict[str, Any], logger: logging.Logger) -> None:
        self.config = config
        self.logger = logger
        self._lock = threading.Lock()
        self._cached_chunks: list[dict[str, Any]] = []
        self._chunks_by_database: dict[str, list[dict[str, Any]]] = {}
        self._database_meta: dict[str, dict[str, Any]] = {}
        self._active_databases: set[str] = set()
        self._search_indexes: dict[tuple[str, ...], SearchIndex] = {}

    def refresh_all(self) -> list[dict[str, Any]]:
        reports: list[dict[str, Any]] = []
        input_root = ROOT / "input"
        for year_dir in sorted([path for path in input_root.iterdir() if path.is_dir()], key=lambda item: item.name):
            reports.append(build_year_database(year_dir, self.config, self.logger))
        self.reload()
        return reports

    def reload(self) -> None:
        chunks: list[dict[str, Any]] = []
        chunks_by_database: dict[str, list[dict[str, Any]]] = {}
        database_meta: dict[str, dict[str, Any]] = {}
        for index_path in sorted((ROOT / "database").glob("*/index.json"), key=lambda item: str(item).lower()):
            payload = read_json(index_path)
            database_name = payload.get("year") or index_path.parent.name
            db_chunks = [
                repair_database_record(chunk)
                for chunk in payload.get("chunks", [])
                if isinstance(chunk, dict)
            ]
            chunks.extend(db_chunks)
            chunks_by_database[database_name] = db_chunks
            database_meta[database_name] = {
                "name": database_name,
                "chunks": len(db_chunks),
                "documents": len(payload.get("documents", [])),
                "images": len(payload.get("images", [])),
                "updated_at": payload.get("updated_at", ""),
            }
        with self._lock:
            self._cached_chunks = chunks
            self._chunks_by_database = chunks_by_database
            self._database_meta = database_meta
            self._search_indexes = {}
            if not self._active_databases:
                self._active_databases = {name for name, meta in database_meta.items() if meta.get("chunks", 0) > 0}
            else:
                self._active_databases = {name for name in self._active_databases if name in database_meta}
                if not self._active_databases:
                    self._active_databases = {name for name, meta in database_meta.items() if meta.get("chunks", 0) > 0}

    def all_chunks(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._cached_chunks)

    def active_chunks(self) -> list[dict[str, Any]]:
        with self._lock:
            if not self._active_databases:
                return []
            chunks: list[dict[str, Any]] = []
            for database_name in sorted(self._active_databases):
                chunks.extend(self._chunks_by_database.get(database_name, []))
            return chunks

    def active_search_index(self) -> SearchIndex:
        with self._lock:
            key = tuple(sorted(self._active_databases))
            cached = self._search_indexes.get(key)
            if cached is not None:
                return cached

            chunks: list[dict[str, Any]] = []
            for database_name in key:
                chunks.extend(self._chunks_by_database.get(database_name, []))
            index = SearchIndex(chunks)
            self._search_indexes[key] = index
            return index

    def search_active_chunks(self, question: str, top_k: int, min_score: float) -> list[dict[str, Any]]:
        return self.active_search_index().search(question, top_k, min_score)

    def has_any_data(self) -> bool:
        return bool(self.all_chunks())

    def available_databases(self) -> list[dict[str, Any]]:
        with self._lock:
            names = set(discover_database_names()) | set(self._database_meta.keys())
            result = []
            for name in sorted(names):
                meta = dict(self._database_meta.get(name, {}))
                meta.setdefault("name", name)
                meta.setdefault("chunks", 0)
                meta.setdefault("documents", 0)
                meta.setdefault("images", 0)
                result.append(meta)
            return result

    def active_databases(self) -> set[str]:
        with self._lock:
            return set(self._active_databases)

    def set_active_databases(self, names: set[str]) -> None:
        with self._lock:
            valid_names = set(self._database_meta.keys()) | set(discover_database_names())
            self._active_databases = {name for name in names if name in valid_names}
            self._search_indexes = {}

    def import_files(self, target_name: str, file_paths: list[str], create_new: bool) -> dict[str, Any]:
        result = import_files_to_database(target_name, file_paths, create_new)
        reports = self.refresh_all()
        self.set_active_databases(self.active_databases() | {result["database"]})
        result["reports"] = reports
        return result


def search_chunks(question: str, chunks: list[dict[str, Any]], top_k: int, min_score: float) -> list[dict[str, Any]]:
    return SearchIndex(chunks).search(question, top_k, min_score)


def expand_logical_context(matches: list[dict[str, Any]], chunks: list[dict[str, Any]], limit: int = 14) -> list[dict[str, Any]]:
    if not matches:
        return []

    by_id = {chunk.get("id"): chunk for chunk in chunks}
    positions = {chunk.get("id"): index for index, chunk in enumerate(chunks)}
    expanded: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(item: dict[str, Any], score: float | None = None) -> None:
        item_id = str(item.get("id", ""))
        if not item_id or item_id in seen:
            return
        seen.add(item_id)
        copy = dict(item)
        if score is not None and "score" not in copy:
            copy["score"] = round(score, 4)
        expanded.append(copy)

    def major_chapter(item: dict[str, Any]) -> str:
        chapter = str(item.get("chapter", "")).strip()
        return chapter.split(".", 1)[0] if chapter else ""

    for match in matches:
        add(match)
        position = positions.get(match.get("id"))
        if position is None:
            continue

        for offset in (-1, 1):
            neighbor_index = position + offset
            if neighbor_index < 0 or neighbor_index >= len(chunks):
                continue
            neighbor = chunks[neighbor_index]
            if neighbor.get("year") != match.get("year") or neighbor.get("source") != match.get("source"):
                continue
            same_chapter = neighbor.get("chapter") and neighbor.get("chapter") == match.get("chapter")
            near_page = abs(int(neighbor.get("page", 0)) - int(match.get("page", 0))) <= 1
            same_major = major_chapter(neighbor) and major_chapter(neighbor) == major_chapter(match)
            if same_chapter or (near_page and same_major):
                add(neighbor, float(match.get("score", 0.0)) * 0.75)

        if len(expanded) >= limit:
            break

    return expanded[:limit]


def trim_context_matches(matches: list[dict[str, Any]], max_chars: int) -> list[dict[str, Any]]:
    trimmed: list[dict[str, Any]] = []
    used_chars = 0

    for item in matches:
        text = str(item.get("text", "")).strip()
        if not text:
            continue

        remaining = max_chars - used_chars
        if remaining < 450:
            break

        copy = dict(item)
        if len(text) > remaining:
            text = text[: max(450, remaining)].rsplit(" ", 1)[0].strip() + " ..."
        copy["text"] = text
        trimmed.append(copy)
        used_chars += len(text)

    return trimmed


def is_name_question(question: str) -> bool:
    tokens = set(tokenize(question))
    return bool({"nennt", "heisst", "name", "bezeichnet"} & tokens)


def directional_boat_terms(question: str) -> set[str]:
    tokens = set(query_tokens(question))
    if "hinter" in tokens and ("boot" in tokens or "jolle" in tokens):
        return {"heck", "spiegel", "achtersteven", "hintersteven", "achter"}
    if "vorder" in tokens and ("boot" in tokens or "jolle" in tokens):
        return {"bug", "vorsteven", "vordersteven"}
    return set()


def context_has_direct_support(question: str, matches: list[dict[str, Any]], answer_mode: str) -> bool:
    question = repair_text_encoding(question).strip()
    if not matches:
        return False

    mode = normalize_answer_mode(answer_mode)
    context_limit = 5 if mode == ANSWER_MODE_EXPANDED else 3
    context_tokens: set[str] = set()
    context_text_parts: list[str] = []
    for item in matches[:context_limit]:
        item_text = clean_text(str(item.get("text", "")))
        context_text_parts.append(item_text.lower())
        context_text_parts.append(" ".join(tokenize(item_text)))
        context_tokens.update(tokenize(item_text))
    context_text = "\n".join(context_text_parts)

    required_terms = directional_boat_terms(question)
    if required_terms and not any(
        token in context_tokens or (len(token) >= 4 and token in context_text) for token in required_terms
    ):
        return False

    light_tokens = {"boot", "jolle", "schiff", "frage", "antwort"}
    support_tokens = [token for token in query_tokens(question) if token not in light_tokens]
    if not support_tokens:
        return True

    matched_terms = {
        token
        for token in support_tokens
        if token in context_tokens or (len(token) >= 4 and token in context_text)
    }
    if is_name_question(question):
        return bool(matched_terms)

    top_score = float(matches[0].get("score", 0.0) or 0.0)
    if mode == ANSWER_MODE_STRICT:
        return bool(matched_terms) and top_score >= 0.9
    return bool(matched_terms)


def answer_has_direction_conflict(question: str, answer: str) -> bool:
    question = repair_text_encoding(question)
    answer = repair_text_encoding(answer)
    question_tokens = set(query_tokens(question))
    answer_tokens = set(tokenize(answer))
    asks_for_rear_boat_part = "hinter" in question_tokens and (
        "boot" in question_tokens or "jolle" in question_tokens
    )
    if not asks_for_rear_boat_part:
        return False
    rear_terms = {"heck", "spiegel", "achtersteven", "hintersteven", "achter"}
    return "kiel" in answer_tokens and not (rear_terms & answer_tokens)


class LlamaServerManager:
    def __init__(self, config: dict[str, Any], logger: logging.Logger) -> None:
        self.config = config
        self.logger = logger
        self.process: subprocess.Popen[str] | None = None
        self.log_handle = None
        self._lock = threading.Lock()
        self._hardware_info: dict[str, Any] | None = None
        self.active_acceleration = "CPU"

    @property
    def server_url(self) -> str:
        runtime = self.config["runtime"]
        return f"http://{runtime['host']}:{runtime['port']}"

    def find_model_path(self) -> Path:
        models = sorted((APP_ROOT / "models").glob("*.gguf"), key=lambda item: item.stat().st_size, reverse=True)
        if not models:
            raise FileNotFoundError("Kein GGUF-Modell im Ordner models gefunden.")
        return models[0]

    def find_server_binary(self) -> Path:
        path = APP_ROOT / "runtime" / "llama-cpp" / "llama-server.exe"
        if not path.exists():
            raise FileNotFoundError("llama-server.exe wurde nicht gefunden.")
        return path

    def _hardware_config(self) -> dict[str, Any]:
        return dict(self.config.get("hardware_acceleration", {}))

    def _detect_hardware_once(self) -> dict[str, Any]:
        if self._hardware_info is None:
            hw_config = self._hardware_config()
            self._hardware_info = detect_local_accelerators(bool(hw_config.get("detect_npu", True)))
            self.logger.info(
                "Hardware detection: GPUs=%s NPUs=%s",
                ", ".join(self._hardware_info.get("gpus", [])) or "none",
                ", ".join(self._hardware_info.get("npus", [])) or "none",
            )
        return self._hardware_info

    def _backend_runtime_candidates(self) -> list[dict[str, Any]]:
        base_runtime = APP_ROOT / "runtime"
        default_dir = base_runtime / "llama-cpp"
        return [
            {
                "backend": "nvidia_cuda",
                "label": "NVIDIA CUDA",
                "vendors": {"nvidia"},
                "dirs": [base_runtime / "llama-cpp-cuda", default_dir],
                "markers": ["ggml-cuda.dll", "ggml-cublas.dll"],
            },
            {
                "backend": "amd_hip",
                "label": "AMD HIP/ROCm",
                "vendors": {"amd"},
                "dirs": [base_runtime / "llama-cpp-hip", base_runtime / "llama-cpp-rocm", default_dir],
                "markers": ["ggml-hip.dll", "ggml-rocm.dll", "ggml-rocblas.dll"],
            },
            {
                "backend": "intel_sycl",
                "label": "Intel SYCL/oneAPI",
                "vendors": {"intel"},
                "dirs": [base_runtime / "llama-cpp-sycl", default_dir],
                "markers": ["ggml-sycl.dll"],
            },
            {
                "backend": "vulkan",
                "label": "Vulkan GPU",
                "vendors": {"nvidia", "amd", "intel"},
                "dirs": [base_runtime / "llama-cpp-vulkan", default_dir],
                "markers": ["ggml-vulkan.dll"],
            },
            {
                "backend": "cpu",
                "label": "CPU",
                "vendors": set(),
                "dirs": [default_dir],
                "markers": [],
            },
        ]

    def _hardware_vendor_available(self, backend: dict[str, Any], hardware: dict[str, Any]) -> bool:
        vendors = set(backend.get("vendors", set()))
        if not vendors:
            return True
        return any(bool(hardware.get(f"has_{vendor}", False)) for vendor in vendors)

    def _runtime_has_backend(self, runtime_dir: Path, backend: dict[str, Any]) -> bool:
        server_path = runtime_dir / "llama-server.exe"
        if not server_path.exists():
            return False
        markers = list(backend.get("markers", []))
        if not markers:
            return True
        return any((runtime_dir / marker).exists() for marker in markers)

    def _select_server_runtime(self) -> dict[str, Any]:
        hw_config = self._hardware_config()
        mode = str(hw_config.get("mode", "auto")).strip().lower()
        hardware = self._detect_hardware_once()
        preferences = [str(item).strip().lower() for item in hw_config.get("prefer", []) if str(item).strip()]
        if not preferences:
            preferences = ["nvidia_cuda", "amd_hip", "intel_sycl", "vulkan", "cpu"]
        if mode not in {"auto", ""}:
            preferences = [mode, "cpu"] if mode != "cpu" else ["cpu"]

        candidates = {item["backend"]: item for item in self._backend_runtime_candidates()}
        checked: list[str] = []
        for backend_name in preferences:
            backend = candidates.get(backend_name)
            if not backend:
                continue
            if not self._hardware_vendor_available(backend, hardware):
                checked.append(f"{backend_name}: keine passende Hardware erkannt")
                continue
            for runtime_dir in backend["dirs"]:
                if self._runtime_has_backend(runtime_dir, backend):
                    return {
                        "backend": backend["backend"],
                        "label": backend["label"],
                        "server_path": runtime_dir / "llama-server.exe",
                        "runtime_dir": runtime_dir,
                        "hardware": hardware,
                    }
            checked.append(f"{backend_name}: Runtime/Backend-DLL fehlt")

        cpu_path = self.find_server_binary()
        if checked:
            self.logger.info("No accelerated llama runtime selected: %s", "; ".join(checked))
        return {
            "backend": "cpu",
            "label": "CPU",
            "server_path": cpu_path,
            "runtime_dir": cpu_path.parent,
            "hardware": hardware,
        }

    def _thread_count(self) -> int:
        cpu_count = os.cpu_count() or 4
        return max(2, min(cpu_count - 1, 8))

    def _desired_context_size(self) -> int:
        requested = int(self.config["runtime"].get("context_size", 2048))
        requested = max(1024, requested)
        available = get_available_memory_bytes()
        if available is None:
            return min(requested, 3072)
        gib = available / (1024 ** 3)
        if gib < 3.5:
            return min(requested, 1024)
        if gib < 5.5:
            return min(requested, 1536)
        if gib < 7.0:
            return min(requested, 2048)
        return min(requested, 3072)

    def _build_launch_profiles(
        self,
        model_path: Path,
        runtime_choice: dict[str, Any],
    ) -> list[tuple[str, list[str]]]:
        runtime = self.config["runtime"]
        hw_config = self._hardware_config()
        server_path = Path(runtime_choice["server_path"])
        cpu_server_path = self.find_server_binary()
        backend = str(runtime_choice.get("backend", "cpu"))
        host = str(runtime["host"])
        port = str(runtime["port"])
        thread_count = str(self._thread_count())
        primary_ctx = self._desired_context_size()

        contexts = [primary_ctx]
        for fallback_ctx in (2048, 1536, 1024):
            if fallback_ctx < primary_ctx and fallback_ctx not in contexts:
                contexts.append(fallback_ctx)

        def base_command(ctx_size: int, selected_server_path: Path) -> list[str]:
            batch_size = "256" if ctx_size >= 2048 else "128"
            ubatch_size = "128" if ctx_size >= 2048 else "64"
            return [
                str(selected_server_path),
                "-m",
                str(model_path),
                "--host",
                host,
                "--port",
                port,
                "--ctx-size",
                str(ctx_size),
                "--threads",
                thread_count,
                "--threads-batch",
                thread_count,
                "--batch-size",
                batch_size,
                "--ubatch-size",
                ubatch_size,
                "--parallel",
                "1",
                "--n-predict",
                "-1",
                "--flash-attn",
                "off",
                "--no-webui",
            ]

        profiles: list[tuple[str, list[str]]] = []
        if backend != "cpu":
            gpu_layers = str(hw_config.get("gpu_layers", -1))
            split_mode = str(hw_config.get("split_mode", "layer"))
            main_gpu = str(hw_config.get("main_gpu", 0))
            for ctx_size in contexts:
                command = base_command(ctx_size, server_path)
                command.extend(
                    [
                        "--n-gpu-layers",
                        gpu_layers,
                        "--split-mode",
                        split_mode,
                        "--main-gpu",
                        main_gpu,
                        "--fit",
                        "on",
                    ]
                )
                profiles.append((f"{backend}_ctx_{ctx_size}_ngl_{gpu_layers}", command))

        for ctx_size in contexts:
            command = base_command(ctx_size, cpu_server_path)
            command.extend(
                [
                    "--device",
                    "none",
                    "--fit",
                    "off",
                    "--no-kv-offload",
                ]
            )
            profiles.append(
                (
                    f"cpu_ctx_{ctx_size}",
                    command,
                )
            )
        return profiles

    def _select_runtime_port(self) -> None:
        runtime = self.config["runtime"]
        host = str(runtime["host"])
        current_port = int(runtime["port"])

        if self._is_server_alive(host=host, port=current_port):
            return
        if not self._is_port_in_use(host, current_port):
            return

        new_port = self._find_free_port(host)
        self.logger.warning(
            "Port %s ist belegt. Lokaler Modell-Server wechselt für diese Sitzung auf Port %s.",
            current_port,
            new_port,
        )
        runtime["port"] = new_port

    def _find_free_port(self, host: str) -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind((host, 0))
            probe.listen(1)
            return int(probe.getsockname()[1])

    def _is_port_in_use(self, host: str, port: int) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(1)
            return probe.connect_ex((host, port)) == 0

    def _recent_log_hint(self) -> str:
        log_path = ROOT / "logs" / "llama_server.log"
        if not log_path.exists():
            return ""

        try:
            lines = [line.strip() for line in log_path.read_text(encoding="utf-8", errors="ignore").splitlines() if line.strip()]
        except Exception:
            return ""

        interesting = [
            line
            for line in lines[-80:]
            if any(token in line.lower() for token in ("error", "failed", "bind", "memory", "port", "exception"))
        ]
        if not interesting:
            return ""
        return interesting[-1]

    def _build_server_exit_message(self) -> str:
        hint = self._recent_log_hint()
        if hint:
            return f"Der lokale Modell-Server wurde beendet. Hinweis: {hint}"
        return (
            "Der lokale Modell-Server wurde beendet. "
            "Mögliche Ursachen sind zu wenig freier Arbeitsspeicher oder ein Port-Konflikt."
        )

    def _cleanup_finished_process(self) -> None:
        if self.process and self.process.poll() is not None:
            self.process = None
        if self.process is None and self.log_handle:
            self.log_handle.close()
            self.log_handle = None

    def start(self) -> None:
        with self._lock:
            if self.process and self.process.poll() is None:
                self._wait_until_ready(timeout_seconds=180)
                return
            self._cleanup_finished_process()

            if self._is_server_alive():
                self.logger.info("Reusing existing local llama server at %s", self.server_url)
                return

            model_path = self.find_model_path()
            runtime_choice = self._select_server_runtime()
            server_path = Path(runtime_choice["server_path"])
            self._select_runtime_port()
            profiles = self._build_launch_profiles(model_path, runtime_choice)
            last_error: Exception | None = None
            self.active_acceleration = str(runtime_choice.get("label", "CPU"))

            for profile_name, command in profiles:
                self._cleanup_finished_process()
                log_path = ROOT / "logs" / "llama_server.log"
                self.log_handle = log_path.open("a", encoding="utf-8")
                self.active_acceleration = "CPU" if profile_name.startswith("cpu_") else str(runtime_choice.get("label", "GPU"))
                self.logger.info(
                    "Starting llama server with model %s using profile %s (%s) on %s",
                    model_path.name,
                    profile_name,
                    self.active_acceleration,
                    self.server_url,
                )
                actual_server_path = Path(command[0])
                server_path = actual_server_path
                self.process = subprocess.Popen(
                    command,
                    cwd=str(actual_server_path.parent),
                    stdout=self.log_handle,
                    stderr=subprocess.STDOUT,
                    text=True,
                    **hidden_subprocess_kwargs(),
                )

                try:
                    self._wait_until_ready(timeout_seconds=240)
                    return
                except RuntimeError as exc:
                    last_error = exc
                    self.logger.warning("llama server profile %s exited during startup", profile_name)
                    self._cleanup_finished_process()
                    time.sleep(1)
                except TimeoutError as exc:
                    last_error = exc
                    self.logger.warning("llama server profile %s timed out during startup", profile_name)
                    self.stop()
                    time.sleep(1)

            if last_error:
                raise last_error
            raise RuntimeError(self._build_server_exit_message())

    def _wait_until_ready(self, timeout_seconds: int) -> None:
        deadline = time.time() + timeout_seconds
        while time.time() < deadline:
            if self._is_server_ready():
                return
            if self.process and self.process.poll() is not None:
                raise RuntimeError(self._build_server_exit_message())
            time.sleep(1)
        raise TimeoutError("Der lokale Modell-Server konnte nicht gestartet werden.")

    def _is_server_ready(self) -> bool:
        if not self._is_server_alive():
            return False
        return self._is_chat_ready()

    def _is_server_alive(self, host: str | None = None, port: int | None = None) -> bool:
        runtime = self.config["runtime"]
        check_host = host or str(runtime["host"])
        check_port = int(port or runtime["port"])
        try:
            payload = get_json(f"http://{check_host}:{check_port}/health", timeout=5)
            status = str(payload.get("status", "")).lower()
            return status in {"ok", "ready", "healthy"} or bool(payload)
        except Exception:
            return False

    def _is_chat_ready(self) -> bool:
        try:
            post_json(
                f"{self.server_url}/v1/chat/completions",
                {
                    "messages": [
                        {"role": "system", "content": "Antworte nur mit OK."},
                        {"role": "user", "content": "OK?"},
                    ],
                    "temperature": 0.0,
                    "max_tokens": 2,
                    "stream": False,
                },
                timeout=15,
            )
            return True
        except urllib.error.HTTPError as exc:
            if exc.code == 503:
                return False
            raise
        except Exception:
            return False

    def stop(self) -> None:
        with self._lock:
            if self.process and self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.process.kill()
            self.process = None
            if self.log_handle:
                self.log_handle.close()
                self.log_handle = None

    def complete(self, prompt: str) -> str:
        self.start()
        prompt = repair_text_encoding(prompt)
        max_response_tokens = min(int(self.config["runtime"]["max_answer_tokens"]), 320)
        payload = {
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Du antwortest ausschließlich mit Informationen aus dem gelieferten Kontext. "
                        "Verwende dabei korrekte deutsche Umlaute wie ä, ö, ü und ß. "
                        f"Falls die Information fehlt, antworte exakt mit: {REFUSAL_TEXT}"
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.0,
            "max_tokens": max_response_tokens,
            "stream": False,
        }

        response = self._post_chat_with_retry(payload)
        if response is not None:
            return repair_text_encoding(response["choices"][0]["message"]["content"]).strip()

        self.logger.warning("Chat completion endpoint blieb instabil; verwende completion endpoint.")

        fallback = {
            "prompt": prompt,
            "temperature": 0.0,
            "n_predict": max_response_tokens,
        }
        response = post_json(
            f"{self.server_url}/completion",
            fallback,
            timeout=int(self.config["runtime"]["request_timeout_seconds"]),
        )
        return repair_text_encoding(str(response.get("content", ""))).strip()

    def _post_chat_with_retry(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        timeout = int(self.config["runtime"]["request_timeout_seconds"])
        deadline = time.time() + min(timeout, 45)
        last_error: Exception | None = None

        while time.time() < deadline:
            try:
                return post_json(
                    f"{self.server_url}/v1/chat/completions",
                    payload,
                    timeout=timeout,
                )
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code != 503:
                    raise
            except Exception as exc:
                last_error = exc
                if self.process and self.process.poll() is not None and not self._is_server_alive():
                    raise RuntimeError(self._build_server_exit_message()) from exc

            time.sleep(1)

        if last_error:
            self.logger.warning("Chat completion endpoint did not recover after retries: %s", last_error)
        return None


def post_json(url: str, payload: dict[str, Any], timeout: int) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def get_json(url: str, timeout: int) -> dict[str, Any]:
    request = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def build_prompt(question: str, matches: list[dict[str, Any]], answer_mode: str = ANSWER_MODE_STRICT) -> str:
    question = repair_text_encoding(question).strip()
    context_blocks = []
    for index, item in enumerate(matches, start=1):
        header = f"[{index}] {format_source_reference(item)}"
        if item.get("source_type") == "image":
            header += " | Bildquelle"
        context_blocks.append(f"{header}\n{clean_text(str(item.get('text', '')))}")

    base_rules = (
        "Antworte nur aus dem Lehrmittel-Kontext. "
        f"Fehlt die Information, antworte exakt: {REFUSAL_TEXT}\n"
        "Formuliere in eigenen Worten, verwende korrekte deutsche Umlaute (ä, ö, ü, ß), "
        "wiederhole nicht nur die Frage, und rate keine fehlenden Details.\n"
        "Wenn Treffer nur zu ähnlichen, aber falschen Begriffen passen, antworte mit dem Ablehnungssatz.\n"
        "Bei Lagefragen unterscheide genau, ob der Kontext hinten, vorne, unten oder oben beschreibt.\n"
    )

    if normalize_answer_mode(answer_mode) == ANSWER_MODE_EXPANDED:
        mode_rules = (
            "Antwortmodus: ERWEITERT.\n"
            "Du darfst aus mehreren Kontextstellen eine logische Liste, Schrittfolge oder Zusammenfassung bilden. "
            "Jeder Punkt muss aus dem Kontext ableitbar sein; Unsicheres als 'sinngemäss' markieren.\n"
            "Antworte knapp mit höchstens 6 Punkten und ohne lange Einleitung.\n"
        )
    else:
        mode_rules = (
            "Antwortmodus: STRIKT.\n"
            "Nutze nur direkt belegte Aussagen und bilde keine neue Schrittfolge, wenn sie nicht klar im Kontext steht.\n"
        )

    return (
        base_rules
        + mode_rules
        + "\n"
        + f"Frage:\n{question}\n\n"
        + f"Kontext:\n{chr(10).join(context_blocks)}"
    )


def answer_question(
    question: str,
    config: dict[str, Any],
    database_manager: DatabaseManager,
    server_manager: LlamaServerManager,
    answer_mode: str = ANSWER_MODE_STRICT,
) -> tuple[str, list[dict[str, Any]]]:
    question = repair_text_encoding(question).strip()
    retrieval = config["retrieval"]
    mode = normalize_answer_mode(answer_mode)
    top_k = int(retrieval["top_k"])
    min_score = float(retrieval["min_score"])
    if mode == ANSWER_MODE_EXPANDED:
        top_k = max(top_k, 9)
        min_score = min(min_score, 0.45)
    active_chunks = database_manager.active_chunks()
    matches = database_manager.search_active_chunks(
        question=question,
        top_k=top_k,
        min_score=min_score,
    )
    if not matches:
        return REFUSAL_TEXT, []

    context_matches = expand_logical_context(matches, active_chunks, limit=10) if mode == ANSWER_MODE_EXPANDED else matches
    context_matches = trim_context_matches(
        context_matches,
        max_chars=2200 if mode == ANSWER_MODE_EXPANDED else 2000,
    )
    if not context_has_direct_support(question, context_matches, mode):
        return REFUSAL_TEXT, context_matches

    prompt = build_prompt(question, context_matches, mode)
    answer = repair_text_encoding(server_manager.complete(prompt)).strip()
    if not answer or "nicht im lehrmittel" in answer.lower():
        return REFUSAL_TEXT, context_matches
    if answer_has_direction_conflict(question, answer):
        return REFUSAL_TEXT, context_matches
    try:
        remember_search_result(question, context_matches)
    except Exception:
        pass
    return answer, context_matches


class ChatHistoryStore:
    def __init__(self) -> None:
        self.history_dir = ROOT / "chat_history"
        self.history_dir.mkdir(parents=True, exist_ok=True)

    def today_path(self) -> Path:
        return self.history_dir / f"{dt.date.today().isoformat()}.json"

    def load_all(self) -> list[dict[str, Any]]:
        sessions: list[dict[str, Any]] = []
        for file_path in sorted(self.history_dir.glob("*.json"), reverse=True):
            try:
                with file_path.open("r", encoding="utf-8") as handle:
                    payload = json.load(handle)
            except Exception:
                continue
            for session in payload.get("conversations", []):
                self._repair_session_text(session)
                sessions.append(session)
        sessions.sort(key=lambda item: item.get("updated_at", ""), reverse=True)
        return sessions

    def _repair_session_text(self, session: dict[str, Any]) -> None:
        if "title" in session:
            session["title"] = repair_text_encoding(str(session.get("title", "")))
        for message in session.get("messages", []):
            if isinstance(message, dict):
                if "text" in message:
                    message["text"] = repair_text_encoding(str(message.get("text", "")))
                if "sources" in message and isinstance(message["sources"], list):
                    repaired_sources = []
                    for source in message["sources"]:
                        if isinstance(source, str):
                            repaired_sources.append(repair_text_encoding(source))
                        elif isinstance(source, dict):
                            repaired_sources.append(repair_database_record(source))
                        else:
                            repaired_sources.append(source)
                    message["sources"] = repaired_sources

    def _read_payload(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            return {"conversations": []}
        try:
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except Exception:
            return {"conversations": []}
        if not isinstance(payload.get("conversations"), list):
            payload["conversations"] = []
        return payload

    def _write_payload(self, path: Path, payload: dict[str, Any]) -> None:
        with path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)

    def _remove_session_from_file(self, path: Path, session_id: str) -> bool:
        payload = self._read_payload(path)
        conversations = payload.get("conversations", [])
        filtered = [item for item in conversations if item.get("id") != session_id]
        if len(filtered) == len(conversations):
            return False
        payload["conversations"] = filtered
        self._write_payload(path, payload)
        return True

    def save_session(self, session: dict[str, Any]) -> None:
        self._repair_session_text(session)
        path = self.today_path()
        session_id = str(session.get("id", ""))
        if session_id:
            for file_path in self.history_dir.glob("*.json"):
                if file_path != path:
                    self._remove_session_from_file(file_path, session_id)

        payload = self._read_payload(path)
        conversations = payload.setdefault("conversations", [])
        conversations = [item for item in conversations if item.get("id") != session.get("id")]
        conversations.append(session)
        conversations.sort(key=lambda item: item.get("updated_at", ""), reverse=True)
        payload["conversations"] = conversations

        self._write_payload(path, payload)

    def rename_session(self, session_id: str, title: str) -> dict[str, Any] | None:
        clean_title = title.strip()[:80]
        if not session_id or not clean_title:
            return None

        updated_session: dict[str, Any] | None = None
        timestamp = dt.datetime.now().isoformat(timespec="seconds")
        for file_path in self.history_dir.glob("*.json"):
            payload = self._read_payload(file_path)
            changed = False
            for session in payload.get("conversations", []):
                if session.get("id") == session_id:
                    session["title"] = clean_title
                    session["updated_at"] = timestamp
                    updated_session = session
                    changed = True
            if changed:
                self._write_payload(file_path, payload)
        return updated_session

    def delete_session(self, session_id: str) -> bool:
        if not session_id:
            return False
        deleted = False
        for file_path in self.history_dir.glob("*.json"):
            deleted = self._remove_session_from_file(file_path, session_id) or deleted
        return deleted


def new_session() -> dict[str, Any]:
    timestamp = dt.datetime.now().isoformat(timespec="seconds")
    session_id = hashlib.sha1(timestamp.encode("utf-8")).hexdigest()[:12]
    return {
        "id": session_id,
        "title": "Neues Gespräch",
        "created_at": timestamp,
        "updated_at": timestamp,
        "messages": [],
    }
