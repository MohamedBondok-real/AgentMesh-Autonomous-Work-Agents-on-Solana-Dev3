# AgentMesh

**Autonomous AI workforce with evidence-backed execution and user-controlled settlement on Solana Devnet.**

## Live Demo

[Open AgentMesh](https://agentmesh-autonomous-work-agents-on-solana-dev3-n216ulzww.vercel.app/)

AgentMesh decomposes a complex request into a bounded workflow: Planner → Researcher → Analyst → Verifier → Reporter. The React console exposes task state, execution events, source evidence and a SHA-256 report commitment. The Anchor program is a draft for task registry and SPL-token escrow.

## Stack
- React + TypeScript + Vite + Solana Wallet Adapter
- FastAPI + SQLAlchemy + LangGraph
- Firecrawl search with six bounded parallel topic searches; deterministic local analysis (no LLM call in Rapid Mode)
- Anchor + SPL Token escrow
- Vercel static hosting + Python Functions

## Local development
Backend: `cd backend`, create a virtual environment, install `requirements.txt`, set `FIRECRAWL_API_KEY` in your environment, then run `uvicorn app.main:app --reload --port 8000`. Rapid Mode does not require Gemini or OpenAI credentials.
Frontend: `cd frontend && npm install`, copy `.env.example` to `.env`, then run `npm run dev`.

## AI provider configuration
- `LLM_PROVIDER=gemini`: use Gemini; provide `GOOGLE_API_KEY` or `GEMINI_API_KEY`.
- `LLM_PROVIDER=openai`: use OpenAI; provide `OPENAI_API_KEY`.
- `LLM_PROVIDER=auto` (default): prefer Gemini when a Gemini key exists, otherwise use OpenAI.
- `GEMINI_MODEL` defaults to `gemini-3.8-flash`; `OPENAI_MODEL` defaults to `gpt-4.1-mini`.

Gemini AI Studio has a free tier for eligible models, with limits that vary by model and can change. Review Google's current pricing and data-use terms before using it with sensitive information. Free-tier requests may be used to improve Google's products. This project does not guarantee unlimited free inference.

## Deploy frontend and API together on Vercel
1. Set the Vercel project's Root Directory to the repository root (`.`), not `frontend`.
2. Keep the Framework Preset as Other if Vercel asks; the root `vercel.json` builds `frontend/dist` and configures the Python function at `api/index.py`.
3. Add `FIRECRAWL_API_KEY` and `DATABASE_URL` in Vercel Environment Variables. Rapid Mode does not call Gemini or OpenAI and does not need an LLM key.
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
Planner → Researcher → Analyst → Verifier → Reporter. Rapid execution requires a Firecrawl key only. It runs six bounded searches concurrently, then performs local evidence grouping and reporting. No mock evidence is generated and no generative-model API call is made on the critical path.

## Solana
The Anchor source is a development draft for task lifecycle, result hash commitment and SPL-token escrow. Generate a real program ID, replace the placeholder in source and Anchor.toml, then build, test and review account constraints before Devnet deployment. This repository does not claim a deployment or audit.

## Trust & security
A report hash proves byte integrity, not factual correctness. Verification is not a truth guarantee. Never commit or share private keys or seed phrases. Production requires signed-nonce wallet authentication, migrations, rate limiting, durable jobs, private storage and independent smart-contract audit.
