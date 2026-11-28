# Architecture

## Execution flow
Planner creates a bounded plan; Researcher retrieves source records through Firecrawl; Analyst synthesizes only supplied material; Verifier challenges claims and identifies gaps; Reporter emits Markdown and SHA-256 digest.

## Data boundary
SQLite is the local default and SQLAlchemy accepts PostgreSQL URLs. Task metadata, event history, evidence metadata and result are stored by the API. Production needs migrations, access control and private object storage.

## Chain boundary
The Anchor program is intended to hold task state, escrow SPL tokens and store a report digest. Report contents and source evidence remain off-chain. A digest proves integrity of submitted bytes, not correctness. Creator approval is required for settlement.

## Limitations
Wallet connection UI is present, but signed-nonce authentication and frontend transaction construction are not yet integrated. Contract source is a draft and must be built, tested and audited before any deployment.
