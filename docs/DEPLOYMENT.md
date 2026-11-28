# Deployment checklist — single Vercel project

## 1. Vercel project settings
1. Open Project → Settings → Build and Development Settings.
2. Change **Root Directory** to the repository root (`.`), not `frontend`.
3. Use the root `vercel.json`. It installs frontend dependencies, builds Vite into `frontend/dist`, and deploys the FastAPI app from `api/index.py`.
4. Redeploy after changing the root directory.

## 2. Environment variables
Add these in Project → Settings → Environment Variables:
- `OPENAI_API_KEY`: OpenAI API key.
- `FIRECRAWL_API_KEY`: Firecrawl API key.
- `DATABASE_URL`: PostgreSQL connection string (recommended pooled URL).
- `VITE_SOLANA_RPC_URL`: `https://api.devnet.solana.com`.
- `VITE_API_BASE_URL`: leave unset/empty; frontend calls the same-origin `/api` routes.

After changing variables, create a new deployment. Do not put secrets in variables prefixed with `VITE_`; those are exposed to the browser bundle.

## 3. Verify
- Open `https://YOUR-VERCEL-DOMAIN/api/health`.
- Confirm `status` is `ok`.
- Confirm `database_persistent` is `true` after PostgreSQL is configured.
- Create a task from the frontend and confirm it appears after a page refresh.

## 4. Important serverless limits
The FastAPI app runs as a Vercel Python Function with `maxDuration=60`. A complete five-stage AI workflow may take longer than that. If execution times out, the workflow must be redesigned as resumable queued steps; do not assume the full run works until tested in the deployed environment.

Without `DATABASE_URL`, a temporary SQLite database under `/tmp` is used. It is not durable across serverless instances or redeployments.

## 5. Solana Devnet
1. Generate a program keypair and replace the placeholder ID in `declare_id!` and `Anchor.toml`.
2. Build and test locally, inspect the IDL and account constraints, then deploy only after review.
3. Use test tokens only. A user must approve wallet transactions; never send a private key or seed phrase to the backend.

The Vercel deployment does not deploy the Anchor program. Provider keys, PostgreSQL configuration and wallet approvals must be configured separately.
