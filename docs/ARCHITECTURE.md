# Architecture

How the parts fit together and why. Module-level detail is in `DESIGN.md`. Update the diagrams whenever the code changes.

## 1. Context

```mermaid
flowchart LR
    operator[Exam office operator] -->|uploads sheets| system[Bubble sheet extractor]
    reviewer[Reviewer] -->|fixes flagged fields| system
    system -->|CSV, JSON, XLSX| records[School records]
    developer[Developer] -->|runs evaluation| system
```

Everything runs on one computer. There are no external services at runtime. One person can fill all three roles.

## 2. Layers

```mermaid
flowchart TD
    subgraph Interfaces
        cli[CLI]
        app[Streamlit app]
        api[FastAPI, Phase 9 only]
    end
    subgraph Service
        svc[ExtractionService]
    end
    subgraph Core
        pipe[Pipeline stages]
    end
    subgraph Infrastructure
        ocr[OCR engines]
        db[(SQLite)]
        files[File store]
    end
    cli --> svc
    app --> svc
    api -.-> svc
    svc --> pipe
    svc --> db
    svc --> files
    pipe --> ocr
```

| Layer | Owns | Must not |
|---|---|---|
| Interfaces | Input, display, wording | Contain rules or touch the database |
| Service | Order of work, saving, corrections, export | Process pixels |
| Pipeline | Turning one image into one record | Know about the database, the app or batches |
| Infrastructure | OCR models, SQL, files | Contain validation or review rules |

The evaluator calls the pipeline directly, so it never writes to the real database.

## 3. Pipeline

```mermaid
flowchart TD
    A[Image] --> B[Intake]
    B --> C[Quality check]
    C --> D{Page found?}
    D -->|no| X[status: failed, with advice]
    D -->|yes| E[Flat upright page]
    E --> F[Enhance]
    F --> G[Locate labels and values]
    F --> H[Locate ID grid]
    G --> I[OCR text fields]
    H --> J[Decode ID bubbles]
    J --> W[Cross-check handwritten roll digits]
    I --> K[Validate and cross-check]
    W --> K
    K --> L{Any review reason?}
    L -->|no| M[review_not_required]
    L -->|yes| N[review_required]
    M --> S[(SQLite and files, via ExtractionService)]
    N --> S
    S --> R[Review app: corrections with audit trail]
    R --> O[CSV, JSON, XLSX export]
```

Modules (as built): intake `pipeline/intake.py`, quality `quality.py`, flat upright page `rectify.py`, enhance `enhance.py`, ID grid and bubbles `omr.py`, labels and values `locate.py`, OCR `recognise.py` with `ocr/*_engine.py`, validation `validate.py`, pictures `annotate.py`, order of stages `run.py`; storage `storage/`, `service.py`, `cli.py`, `app/streamlit_app.py`. The ID grid is found before the labels, and its circles are reused to mask bubbles when reading labels.

A failure in one field does not stop the others. A failure in rectification stops the sheet, because every later stage depends on a flat page.

## 4. Processing one sheet

```mermaid
sequenceDiagram
    participant U as User
    participant I as App or CLI
    participant S as ExtractionService
    participant P as Pipeline
    participant D as SQLite and files
    U->>I: Upload sheet
    I->>S: process_image(path)
    S->>P: run(path, config)
    P-->>S: SheetRecord and images
    S->>D: Save crops, then record in one transaction
    S-->>I: SheetRecord
    I-->>U: Fields, status, reasons
```

## 5. Record lifecycle

```mermaid
stateDiagram-v2
    [*] --> review_not_required: all checks pass
    [*] --> review_required: any review reason
    [*] --> failed: page unusable
    review_required --> reviewed: human finishes review
    review_not_required --> reviewed: human corrects a value
    failed --> review_required: image replaced or typed in by hand
```

Processing a `reviewed` sheet again stores the new machine reading but keeps the human's values and the `reviewed` status.

## 6. Where data lives

| Data | Place | In git |
|---|---|---|
| Records, corrections, runs | `outputs/bubblesheet.db` | No |
| Copy of each processed original | `outputs/originals/<sheet_id>.<ext>` | No |
| Field crops and annotated image | `outputs/crops/<sheet_id>/`, `outputs/annotated/` | No |
| Evaluation runs | `outputs/eval/<run>/` | No. Final summary is copied into `docs/` |
| Synthetic dev set | `data/dev/` | Yes, it is fictional |
| Synthetic test set | `data/test_locked/` | No. Git commands could read it without the guard noticing. Recreate with `make unpack` (DECISIONS 22) |
| Real sheets | `data/real/` | Never |

## 7. Main choices

| Choice | Why | Cost |
|---|---|---|
| Classic vision plus pretrained OCR | Fits the brief, needs no training data, each step can be shown and explained | Weaker on messy handwriting |
| Bubbles are the main source for the roll number | Much more reliable than handwriting | A blank or double mark needs a human |
| Label matching instead of templates | A new layout needs new words, not new code | Depends on OCR reading the labels |
| SQLite | No server, one file, safe transactions | One writer at a time |
| Streamlit | A useful app in pure Python | Not built for many simultaneous users |
| Service layer | FastAPI can be added without changing the pipeline | One extra layer now |

## 8. Quality goals, in order
1. **Trust:** a wrong value should be flagged, not passed silently.
2. **Traceability:** every value can be checked against its crop.
3. **Privacy:** data stays local and can be deleted.
4. **Adaptability:** new wording is a config change.
5. **Speed:** measured, but never bought with silent errors.

## 9. Growing later

| Need | Change |
|---|---|
| Another website or app sends sheets | Phase 9 API over `ExtractionService` |
| Several people at once | PostgreSQL in place of SQLite, behind the same storage functions |
| Thousands of sheets a day | A job queue with several workers |
| Better handwriting | Train on collected corrections, as a new engine behind the OCR interface |
