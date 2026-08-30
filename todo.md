# Fix checklist

## Follow-up verification

- [x] Use the newly supplied Razorpay Test Mode secret only for ephemeral local verification; do not persist or commit it.
- [x] Verify authenticated Razorpay order creation without exposing response secrets.
- [x] Verify signed webhook handling and rerun the final tests.
- [x] Confirm no secrets are tracked and push only code changes if needed.


- [x] Configure Grok and Razorpay Test Mode credentials locally without committing secrets.
- [x] Route diagnosis through the Grok-compatible OpenAI API and require real API use for evaluation.
- [x] Remove the scenario/ground-truth label from all AI timeline inputs.
- [x] Rewire evaluation to create cases, call diagnosis, execute the real deterministic repair gate, and re-verify outcomes.
- [x] Compute false repair rate from actual gate outcomes and post-repair invariant verification.
- [x] Add automated tests for blocked repairs and exact duplicate repair attempts.
- [x] Remove stale imports and modernize FastAPI startup lifecycle where practical.
- [x] Run tests and endpoint smoke checks, update README claims, commit, and push code only.
