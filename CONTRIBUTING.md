# Contributing to JEWELFORGE INDUSTRIAL

1. Follow the shared memory protocol in [`AGENTS.md`](AGENTS.md).
2. Store agent-specific implementations in `/implementations/<agent-id>/` and research/evidence in `/agents/<agent-id>/`.
3. Never commit `node_modules/`, `.venv/`, build caches, AI model weights, or unverified binary dumps. Keep active workspace strictly under 128 MB (target < 80 MB).
4. Every geometry generator, repair algorithm, and exporter must be verified by reproducible automated tests and recorded in `/benchmarks/`.
5. Mark approximations as `APPROXIMATE`, incomplete features as `INCOMPLETE`, and manufacturing readiness as `REQUIRES ENGINEERING REVIEW` until qualified human sign-off.
