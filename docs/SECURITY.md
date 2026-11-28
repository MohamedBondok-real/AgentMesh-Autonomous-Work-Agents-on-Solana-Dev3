# Security review notes

This is an experimental hackathon build, not an audited financial application.

- The API currently accepts a wallet address as task metadata; it does not authenticate wallet ownership. Do not use this field as authorization.
- The web app includes wallet connection UI, but signed nonce authentication and escrow transaction construction are not wired yet.
- The backend stores prompts, events, evidence metadata and report text. Configure a private managed database and access controls before exposing it publicly.
- The contract source is a draft. Build and test it, review all PDA and token-account constraints, test failure paths and obtain an independent audit before any mainnet use.
- A SHA-256 commitment binds the report bytes; it does not establish factual accuracy or authorship.
- Use Solana Devnet and test tokens only. Never store private keys or seed phrases in app configuration.
