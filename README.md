# AgentMesh

**Autonomous AI workforce with evidence-backed execution and user-controlled settlement on Solana Devnet.**

AgentMesh decomposes a complex request into a bounded workflow: Planner → Researcher → Analyst → Verifier → Reporter. The React console exposes task state, execution events, source evidence and a SHA-256 report commitment. The Anchor program is a draft for task registry and SPL-token escrow.

## Stack
- React + TypeScript + Vite + Solana Wallet Adapter
- FastAPI + SQLAlchemy + LangGraph
- Configurable Gemini or OpenAI model provider + Firecrawl search
- Anchor + SPL Token escrow
- Vercel static hosting + Python Functions

## Local development
Backend: `cd backend`, create a virtual environment, install `requirements.txt`, copy your environment template to `.env`, set `LLM_PROVIDER=gemini` and `GOOGLE_API_KEY` (or choose `LLM_PROVIDER=openai` and set `OPENAI_API_KEY`), plus `FIRECRAWL_API_KEY`, then run `uvicorn app.main:app --reload --port 8000`.
Frontend: `cd frontend && npm install`, copy `.env.example` to `.env`, then run `npm run dev`.

## AI provider configuration
- `LLM_PROVIDER=gemini`: use Gemini; provide `GOOGLE_API_KEY` or `GEMINI_API_KEY`.
- `LLM_PROVIDER=openai`: use OpenAI; provide `OPENAI_API_KEY`.
- `LLM_PROVIDER=auto` (default): prefer Gemini when a Gemini key exists, otherwise use OpenAI.
- `GEMINI_MODEL` defaults to `gemini-2.5-flash`; `OPENAI_MODEL` defaults to `gpt-4.1-mini`.

Gemini AI Studio has a free tier for eligible models, with limits that vary by model and can change. Review Google's current pricing and data-use terms before using it with sensitive information. Free-tier requests may be used to improve Google's products. This project does not guarantee unlimited free inference.

## Deploy frontend and API together on Vercel
1. Set the Vercel project's Root Directory to the repository root (`.`), not `frontend`.
2. Keep the Framework Preset as Other if Vercel asks; the root `vercel.json` builds `frontend/dist` and configures the Python function at `api/index.py`.
3. Add `LLM_PROVIDER=gemini`, `GOOGLE_API_KEY` (or `GEMINI_API_KEY`), `FIRECRAWL_API_KEY`, and `DATABASE_URL` in Vercel Environment Variables. Use `LLM_PROVIDER=openai` and `OPENAI_API_KEY` if choosing OpenAI instead.
4. Set `VITE_SOLANA_RPC_URL=https://api.devnet.solana.com`. Leave `VITE_API_BASE_URL` empty because the frontend and API share one domain.
5. Redeploy. Verify `/api/health`; it reports the selected `llm_provider` without making a billable model call.

The API runs as a Vercel Python Function. Function execution has a maximum configured duration of 60 seconds; a full multi-agent run may exceed the limit and will need to be split into queued/background steps if that happens.

## Database
Vercel function instances do not provide durable local disk storage. Configure `DATABASE_URL` to a PostgreSQL database for persistent tasks. Without it, the API uses `/tmp/agentmesh.db` as a temporary fallback and task data may disappear between instances or deployments. Use a pooled PostgreSQL connection string and never commit credentials.

## API
- `GET /api/health`
- `POST /api/tasks`
- `GET /api/tasks`
- `GET /api/tasks/{task_id}`
- `POST /api/tasks/{task_id}/execute`
- `GET /api/tasks/{task_id}/events` (SSE)
- `GET /api/tasks/{task_id}/result`

## Workflow
Planner → Researcher → Analyst → Verifier → Reporter. Real execution requires an LLM provider key and Firecrawl key. Missing keys return explicit errors; no mock evidence is generated.

## Solana
The Anchor source is a development draft for task lifecycle, result hash commitment and SPL-token escrow. Generate a real program ID, replace the placeholder in source and Anchor.toml, then build, test and review account constraints before Devnet deployment. This repository does not claim a deployment or audit.

## Trust & security
A report hash proves byte integrity, not factual correctness. Verification is not a truth guarantee. Never commit or share private keys or seed phrases. Production requires signed-nonce wallet authentication, migrations, rate limiting, durable jobs, private storage and independent smart-contract audit.
