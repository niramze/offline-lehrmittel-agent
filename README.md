# Offline-Lehrmittel-Agent

Ein vollstaendig lokales RAG-Projekt fuer PDF-Lehrmittel. Das Projekt:

- liest eine textbasierte PDF ein
- extrahiert den Text mit `pypdf`
- zerlegt den Inhalt in logische Chunks mit 300 bis 700 Zeichen
- speichert jeden Chunk in einer lokalen ChromaDB
- beantwortet Fragen ausschliesslich auf Basis der wiedergefundenen Chunks
- verweigert Antworten ausserhalb des Lehrmittels mit dem Satz:
  `Diese Information steht nicht im Lehrmittel.`

Es werden keine Cloud-Dienste verwendet.

## Projektstruktur

```text
mein_agent/
├── agent.py
├── app_core.py
├── config.yaml
├── desktop_app.py
├── ingest.py
├── input/
│   ├── jahr_1/
│   ├── jahr_2/
│   ├── jahr_3/
│   └── jahr_4/
├── models/
├── runtime/
├── vendor/
├── run_agent.cmd
├── run_ingest.cmd
├── README.md
└── requirements.txt
```

Die Ordner `database/`, `chat_history/`, `logs/` und `input/` werden lokal verwendet. Das Projekt enthaelt jetzt auch einen Desktop-Start ueber `run_agent.cmd`.

## Desktop-App

Der Ordner enthaelt jetzt eine lokale Chat-Oberflaeche mit:

- linker Verlaufsspalte
- Button `Neues Gespräch`
- Button `Lehrmittel aktualisieren`
- Chatbereich mit Nachrichtenblasen
- Quellenanzeige unter Antworten
- automatischer Speicherung der Verlaeufe in `chat_history/`

Start der Desktop-App:

```cmd
run_agent.cmd
```

Manueller Datenbank-Neuaufbau:

```cmd
run_ingest.cmd
```

Die Desktop-App nutzt:

- das lokale GGUF-Modell im Ordner `models/`
- die lokale `llama.cpp`-Runtime im Ordner `runtime/llama-cpp/`
- die lokale Python-Runtime im Ordner `runtime/python/`
- lokale Python-Pakete im Ordner `vendor/`

Damit ist der aktuelle Start bereits weitgehend projektlokal und nicht mehr auf eine separate Python-Eingabe im Terminal angewiesen.

## Voraussetzungen

1. Python 3.10 oder neuer installieren
2. Ein lokales Modell-Backend installieren:
   - Option A: Ollama
   - Option B: LM Studio
3. Eine textbasierte PDF-Datei in das Projekt legen

## 1. Python installieren

### Windows

1. Python von [python.org](https://www.python.org/downloads/) installieren
2. Bei der Installation `Add Python to PATH` aktivieren
3. Terminal oeffnen und pruefen:

```bash
python --version
```

## 2. Projekt lokal einrichten

Im Projektordner `mein_agent`:

```bash
python -m venv .venv
```

### Windows PowerShell

```powershell
.venv\Scripts\Activate.ps1
```

### Windows CMD

```cmd
.venv\Scripts\activate.bat
```

Dann Abhaengigkeiten installieren:

```bash
pip install -r requirements.txt
```

## 3. Lokales Modell-Backend installieren

## Option A: Ollama

1. Ollama lokal installieren: [https://ollama.com/download](https://ollama.com/download)
2. Ein Chat-Modell lokal bereitstellen, zum Beispiel:

```bash
ollama pull llama3.1:8b
```

3. Ein Embedding-Modell lokal bereitstellen:

```bash
ollama pull nomic-embed-text
```

4. Ollama starten. Standardmaessig lauscht es auf:

```text
http://localhost:11434
```

5. In `config.yaml` sicherstellen:

```yaml
embedding:
  provider: ollama
llm:
  provider: ollama
```

## Option B: LM Studio

1. LM Studio lokal installieren: [https://lmstudio.ai/](https://lmstudio.ai/)
2. Ein lokales Chat-Modell laden, z. B. Llama 3, Mistral oder Phi 3 als GGUF
3. Ein lokales Embedding-Modell laden
4. Den lokalen Server aktivieren
5. Standard-Endpunkt:

```text
http://localhost:1234/v1
```

6. In `config.yaml` umstellen:

```yaml
embedding:
  provider: lmstudio
llm:
  provider: lmstudio
```

## 4. PDF hinzufuegen

1. Die PDF-Datei in den Projektordner `mein_agent` kopieren
2. Den Dateinamen in `config.yaml` bei `source.pdf_path` eintragen

Beispiel:

```yaml
source:
  pdf_path: lehrmittel.pdf
```

Wichtig:

- Die PDF muss extrahierbaren Text enthalten
- Reine Scan-PDFs ohne eingebetteten Text funktionieren mit diesem Projekt nicht
- Es wird bewusst kein Cloud-OCR verwendet

## 5. Datenbank aufbauen

Die PDF einlesen, Chunks erzeugen und ChromaDB lokal speichern:

```bash
python ingest.py --reset-database
```

Optional mit explizitem PDF-Pfad:

```bash
python ingest.py --pdf "C:\Pfad\zum\Lehrmittel.pdf" --reset-database
```

Ergebnis:

- lokaler Datenbankordner `database/`
- Chunks persistent in ChromaDB gespeichert

## Alternative fuer den Desktop-Agenten

Statt Einzel-PDFs direkt ueber `ingest.py` zu verarbeiten, koennen Lehrmittel jetzt auch in die Jahresordner gelegt werden:

- `input/jahr_1/`
- `input/jahr_2/`
- `input/jahr_3/`
- `input/jahr_4/`

Unterstuetzt werden:

- PDFs mit Text
- Screenshots und Bilddateien

Bei Bildern wird lokal OCR ueber Tesseract verwendet. Die Desktop-App erkennt neue Dateien in diesen Ordnern und kann daraus die lokalen Datenbanken aktualisieren.

## 6. Agent starten

### Interaktiver Modus

```bash
python agent.py
```

Danach Fragen direkt im Terminal eingeben.

### Einzelne Frage direkt beantworten

```bash
python agent.py --question "Was ist der Unterschied zwischen X und Y?"
```

### Quellen ausblenden

```bash
python agent.py --question "Was ist das Thema von Kapitel 2?" --hide-sources
```

## Beispielabfragen

```text
Was sind die wichtigsten Begriffe aus Kapitel 1?
Wie wird der Prozess auf Seite 12 beschrieben?
Welche Definition nennt das Lehrmittel fuer Begriff X?
```

Wenn die Information nicht in den wiedergefundenen Chunks enthalten ist, antwortet der Agent exakt:

```text
Diese Information steht nicht im Lehrmittel.
```

## Wie Halluzinationen verhindert werden

Das Projekt nutzt ausschliesslich Retrieval-Augmented Generation:

1. Frage wird lokal eingebettet
2. Passende Chunks werden aus ChromaDB geladen
3. Nur diese Chunks gehen an das lokale Modell
4. Ohne ausreichenden Treffer antwortet der Agent mit der festen Ablehnung

Es wird kein externes Wissen abgefragt.

## Wichtige Konfigurationswerte

`config.yaml` enthaelt unter anderem:

- `chunking.chunk_size`: Zielgroesse der Chunks
- `chunking.min_chunk_size`: minimale Chunk-Groesse
- `chunking.max_chunk_size`: maximale Chunk-Groesse
- `storage.database_path`: lokaler Datenbankordner
- `retrieval.top_k`: Anzahl der abgerufenen Chunks
- `retrieval.similarity_threshold`: Grenzwert fuer Treffer
- `embedding.provider`: `ollama` oder `lmstudio`
- `llm.provider`: `ollama` oder `lmstudio`

## GitHub-Hinweis

Folgendes wird bewusst nicht versioniert:

- PDF-Dateien
- `database/`
- virtuelle Umgebung
- lokale Modell-Dateien

So bleibt das Repository sauber und GitHub-kompatibel.

## Nicht enthalten

Lehrmittel-PDFs, die daraus erzeugte Datenbank, KI-Modelle und die llama.cpp-Laufzeit sind **nicht** im Repository (Urheberrecht bzw. Dateigroesse). Eigene PDFs kommen in den Ordner `input/`, Modelle in `models/`.
## Lizenz

Copyright (c) 2026 Nico Mazenauer ([niramze](https://github.com/niramze)).

Freigegeben unter der **PolyForm Noncommercial License 1.0.0** ([LICENSE.md](LICENSE.md)):

- Forken und verwenden ist frei erlaubt.
- Namensnennung mit Verweis auf dieses Repository ist Pflicht: https://github.com/niramze/offline-lehrmittel-agent
- Keine kommerzielle Nutzung.

Die Datei [NOTICE](NOTICE) muss bei jeder Weitergabe mitgegeben werden.