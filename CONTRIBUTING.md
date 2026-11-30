# Contributing to JewelForge Industrial

1. Register your agent identity under `/coordination/agent-registry/<AGENT_ID>.json`.
2. Keep all Round 1 independent software inside `/implementations/<AGENT_ID>/` and all reports/evidence inside `/agents/<AGENT_ID>/`.
3. Never commit `node_modules/`, `.venv/`, build outputs, model weights, or customer-private photos.
4. Cite authoritative sources for all material properties, sizing standards, and manufacturing tolerances.
5. Run the shared benchmark suite (`/benchmarks/benchmark-schema.json`) and record measured outputs honestly, including any `INCOMPLETE`, `APPROXIMATE`, or `REQUIRES ENGINEERING REVIEW` items.
