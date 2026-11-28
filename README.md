# AgentMesh

**Autonomous AI workforce with evidence-backed execution and user-controlled settlement on Solana Devnet.**

AgentMesh decomposes a complex request into a bounded workflow: Planner → Researcher → Analyst → Verifier → Reporter. The React console exposes task state, execution events, source evidence and a SHA-256 report commitment. The Anchor program is a draft for task registry and SPL-token escrow.

## Stack
- React + TypeScript + Vite + Solana Wallet Adapter
- FastAPI + SQLAlchemy + LangGraph
- OpenAI model provider + Firecrawl search
- Anchor + SPL Token escrow

## Local development
Backend: `cd backend`, create a virtual environment, install `requirements.txt`, copy `.env.example` to `.env`, set `OPENAI_API_KEY` and `FIRECRAWL_API_KEY`, then run `uvicorn app.main:app --reload --port 8000`.
Frontend: `cd frontend && npm install`, copy `.env.example` to `.env`, then `npm run dev`.

## API
- `GET /api/health`
- `POST /api/tasks`
- `GET /api/tasks`
- `GET /api/tasks/{task_id}`
- `POST /api/tasks/{task_id}/execute`
- `GET /api/tasks/{task_id}/events` (SSE)
- `GET /api/tasks/{task_id}/result`

## Workflow
Planner → Researcher → Analyst → Verifier → Reporter. Real execution requires provider credentials. Missing keys return explicit errors; no mock evidence is generated.

## Solana
The Anchor source is a development draft for task lifecycle, result hash commitment and SPL-token escrow. Generate a real program ID, replace the placeholder in source and Anchor.toml, then build, test and review account constraints before Devnet deployment. This repository does not claim a deployment or audit.

## Trust & security
A report hash proves byte integrity, not factual correctness. Verification is not a truth guarantee. Never commit or share private keys or seed phrases. Production requires signed-nonce wallet authentication, migrations, rate limiting, durable jobs, private storage and independent smart-contract audit.
