# Neerikkha / নিরীক্ষা

[![License](https://img.shields.io/badge/license-Add%20license-blue.svg)](#license)
[![Docker](https://img.shields.io/badge/docker-compose-2496ED.svg)](https://www.docker.com/)
[![Python](https://img.shields.io/badge/python-3.12+-3776AB.svg)](https://www.python.org/)
[![React](https://img.shields.io/badge/react-TypeScript-61DAFB.svg)](https://react.dev/)

**Neerikkha** is an AI-assisted Bangla land-document analysis application for examining deeds, mutation records, and khatian documents. The system extracts structured fields, supports human verification, compares documents, and provides evidence-based explanations.

> This is a development and academic capstone project. It does not provide definitive ownership or legal conclusions. Matches do not prove ownership, and mismatches do not prove fraud or illegality.

## Features

- Secure user registration and authentication
- Creation and management of land-document cases
- Encrypted upload of PDF and image documents
- Gemini-based OCR and field extraction
- Local Tesseract fallback
- Deed, khatian, and mutation classification
- Human review of extracted fields
- Cross-document comparison
- Mismatch-specific RAG guidance
- Standalone deed reading
- Session-based general RAG questions
- Bangla and English interface

## Supported Documents

The system supports:

- Registered deed
- Mutation or DCR record
- Record of Rights (Khatian)

A case requires all three document types before OCR and comparison can begin.

## Technology Stack

| Area | Technology |
|---|---|
| Frontend | React, TypeScript, Vite, CSS |
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| Cache and queues | Redis, RQ |
| OCR | Google Gemini, Google Cloud Vision, Tesseract |
| Retrieval | Supabase pgvector |
| Deployment | Docker Compose |

## Quick Start

### Prerequisites

- Git
- Docker Desktop
- Google Gemini API credentials
- Optional Supabase RAG credentials
- Optional Google Cloud Vision credentials

### 1. Clone the Repository

```powershell
git clone https://github.com/SiyamAl018/Neerikkha.git
cd Neerikkha
```

### 2. Create the Environment File

```powershell
Copy-Item .env.example .env
```

Configure the database, Redis, OCR, Gemini, and optional RAG values in `.env`.

### 3. Configure Secrets

Create the ignored secret files:

```text
.secrets/
├── gemini-rag-key.txt
└── supabase-rag-key.txt
```

Do not place API keys in frontend environment variables or commit them to Git.

### 4. Start the Application

```powershell
docker compose up -d --build
```

Open:

```text
http://127.0.0.1:8080
```

Stop the application:

```powershell
docker compose down
```

Remove containers and stored volumes:

```powershell
docker compose down -v
```

## OCR Setup

Gemini Vision is the primary field extractor.

1. Obtain a Gemini API key.
2. Add the key to the appropriate secret or environment configuration.
3. Configure the OCR settings described in `docs/MULTI-OCR.md`.
4. Restart the Docker containers.

Until OCR is configured, extraction remains disabled.

Google Cloud Vision is separate and disabled by default.

## Upload Rules

- Accepted formats: PDF, JPEG, PNG, TIFF, WEBP, and BMP
- Maximum file size: 10 MiB
- Maximum pages: 10 per file
- Maximum rendered image size: 20 MP
- Maximum active files per case: 30
- Multiple files may be uploaded for each document type
- Uploading a replacement replaces the active document of that type
- Uploaded documents are encrypted

Document contents are sent to configured cloud OCR providers only when extraction is requested.

## Using the Application

1. Open the application.
2. Register or sign in.
3. Create a case.
4. Enter the mouza and survey type.
5. Upload a deed, mutation, and khatian.
6. Confirm the uploaded document set.
7. Start OCR extraction.
8. Review or correct extracted fields.
9. View the cross-document comparison.

### Ask

Use **জিজ্ঞাসা** to ask follow-up questions about land documents and processes. Answers are generated from retrieved reference passages and validated for citations.

### Solution Guidance

After document comparison, use **সমাধান খুঁজুন** to receive guidance for detected mismatches. The system loads case facts from the server and invalidates the request if those facts change.

### Standalone Deed Reading

Use **দলিল পড়ুন** to extract and explain one deed without creating a complete case. Standalone results and files are session-only and are cleared when the page is closed.

## Extracted Fields

The extraction system reads:

- Owner or buyer
- Father or husband
- Mouza
- JL number
- Current dag numbers
- Land area and unit
- Land class

Each field may include:

- Source page
- Evidence snippet
- Original value
- Normalized value
- Confidence estimate
- Review status

Unreadable values remain `Unfetched`. Missing values are not filled from another document.

## OCR Fallback

Set `TESSERACT_FALLBACK=true` to enable local fallback processing after eligible Gemini failures.

The fallback workflow includes:

- Sharp image enhancement
- Bangla and English Tesseract OCR
- Deterministic seven-field parsing

Successful Gemini responses do not trigger fallback processing.

## RAG and Legal References

Neerikkha uses:

- `gemini-embedding-001` embeddings with 768 dimensions
- Supabase `match_rag_chunks`
- A dedicated Gemini RAG model
- Server-side case context
- Citation and supporting-quote verification

Required environment variables include:

```text
NEERIKKHA_RAG_MODEL
NEERIKKHA_RAG_SUPABASE_URL
NEERIKKHA_RAG_COLLECTION
NEERIKKHA_RAG_MODEL
```

The supplied reference guides are secondary material. They have not been verified as final legal authorities, and generated citation checks do not establish the legal correctness of every answer.

## Frontend Preview

The separate design preview is available at `/demo`. It uses in-memory fixtures and is not connected to real accounts or analysis.

Run the preview:

```powershell
cd frontend
npm install
npm run dev
```

Build the frontend:

```powershell
npm run build
```

## Backend Development

Start the backend development server:

```powershell
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Run backend tests:

```powershell
cd backend
python -m pytest tests -q
```

Run focused RAG tests:

```powershell
python -m pytest tests/test_rag.py -q
```

The live RAG smoke test uses synthetic data and removes its temporary account:

```powershell
python scripts/smoke_rag_api.py
```

Run this command inside the Compose API container.

## Health Check

```text
http://127.0.0.1:8080/health/live
```

Full dependency status:

```text
http://127.0.0.1:8080/health
```

## Project Status

Implemented:

- Buyer authentication
- Session and ownership checks
- Case management
- Encrypted document uploads
- Gemini OCR
- Local OCR fallback
- Human field review
- Three-document comparison
- RAG question answering
- Standalone deed reading
- Docker deployment foundation

Limited or unfinished:

- Public deployment
- Complete administrator provisioning
- Multi-factor authentication
- Verified handwritten OCR accuracy
- Risk analysis
- Automated legal or ownership determination
- Full browser and mobile compatibility testing

## Documentation

- [Local Setup](docs/RUNBOOK.md)
- [OCR Setup](docs/MULTI-OCR.md)
- [Tesseract Fallback](docs/TESSERACT_FALLBACK.md)
- [Comparison Behavior](docs/COMPARISON.md)
- [Milestone Handoff](docs/HANDOFF.md)
- [Roadmap](docs/ROADMAP.md)
- [Architectural Decisions](docs/DECISIONS.md)
- [GitHub Upload Map](docs/GITHUB-UPLOAD.md)

## Demo Data

Use synthetic or non-sensitive records for development and testing. Do not upload confidential or legally significant documents to a development environment unless it is properly secured and authorized.

## Security

- Store credentials outside source control.
- Restrict access to secret files.
- Enable HTTPS before production deployment.
- Keep dependencies and container images updated.
- Monitor OCR and RAG provider usage.
- Review database backups and document retention policies.

## Limitations

OCR may be inaccurate for poor scans, handwritten text, unusual layouts, or low-resolution documents. Cross-document matches do not establish ownership, authenticity, or freedom from fraud. RAG responses are informational and require official verification. The risk-reporting workflow is not yet implemented.

## License

A license has not yet been identified for this repository. Add an appropriate `LICENSE` file before public release.

## Repository

[https://github.com/SiyamAl018/Neerikkha](https://github.com/SiyamAl018/Neerikkha)
