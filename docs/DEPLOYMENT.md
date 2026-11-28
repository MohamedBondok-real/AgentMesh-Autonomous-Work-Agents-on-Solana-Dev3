# Deployment checklist

## Frontend (Vercel)
1. Import this GitHub repository and set the root/build configuration to use the root `vercel.json`.
2. Set `VITE_API_BASE_URL` to the deployed HTTPS backend URL.
3. Set `VITE_SOLANA_RPC_URL=https://api.devnet.solana.com`.
4. Deploy and verify the page loads and calls `/api/health`.

## Backend (Docker host)
1. Deploy `backend/Dockerfile` (Render blueprint is provided in `backend/render.yaml`).
2. Configure `DATABASE_URL`, `OPENAI_API_KEY`, `FIRECRAWL_API_KEY`, and `CORS_ORIGINS` as host secrets.
3. Use managed PostgreSQL for persistent hosting; SQLite is for local development.
4. Verify `/api/health`, task creation, execution and SSE from the deployed frontend.

## Solana Devnet
1. Install Rust, Solana CLI and Anchor.
2. Generate a program keypair and replace the placeholder ID in `declare_id!` and `Anchor.toml`.
3. Build and test locally, inspect the IDL and account constraints, then deploy only after review.
4. Use test tokens only. A user must approve wallet transactions; never send a private key or seed phrase to the backend.

No deployment is performed automatically by this repository. Provider keys, hosting authorization and wallet signatures must be configured by the owner.
