# Fix checklist

- [x] Configure Grok and Razorpay Test Mode credentials locally without committing secrets.
- [x] Route diagnosis through the Grok-compatible OpenAI API and require real API use for evaluation.
- [x] Remove the scenario/ground-truth label from all AI timeline inputs.
- [x] Rewire evaluation to create cases, call diagnosis, execute the real deterministic repair gate, and re-verify outcomes.
- [x] Compute false repair rate from actual gate outcomes and post-repair invariant verification.
- [x] Add automated tests for blocked repairs and exact duplicate repair attempts.
- [x] Remove stale imports and modernize FastAPI startup lifecycle where practical.
- [x] Run tests and endpoint smoke checks, update README claims, commit, and push code only.
