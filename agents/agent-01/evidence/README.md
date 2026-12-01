# Evidence index

Files here were produced by running the code, not written by hand. Each one says
what produced it and how to reproduce it.

| file | what it is | produced by |
|---|---|---|
| `render_pierced_shield.png` | The actual pierced shield, rendered by `core/render/headless.py` (numpy z-buffer, PBR-ish gold). 35 quatrefoil apertures, 7 rows x 5 columns. | job `2dcf11892e2f`, `GET /api/job/{id}/render_0.png` |
| `job_2dcf11892e2f_report.json` | Full report for a draft-quality pierced shield: 28 apertures planned, 28 open, 0 blocked; preparation `solid_count 1`, `brep_valid true`, 496.14 mm3; mesh watertight `FAIL` (DEF-009). | `GET /api/job/{id}/report` |
| `job_2dcf11892e2f_verify.json` | Export read-back verification for the same job. | `GET /api/job/{id}/verify` |
| `benchmarks.json` | All 17 benchmark categories, machine-written. | `benchmarks/run_benchmarks.py` |
| `BENCHMARKS.md` | The same, rendered as a table. | `benchmarks/make_table.py` |
| `tests_last_run.json` | The last fast test run (26 tests, 0 failures). | `tests/run_tests.py fast` |

## How to regenerate everything

```
cd implementations/agent-01/jewelforge
../../../.venv/bin/python tests/run_tests.py fast
for c in A B C D E F G H I K L M N O P Q R; do
  ../../../.venv/bin/python benchmarks/run_benchmarks.py --only $c --out benchmarks/results
done
../../../.venv/bin/python benchmarks/make_table.py
```

## What is deliberately NOT here

* No screenshot of the web UI. The headless-browser download fails in this
  sandbox, and a fabricated or hand-drawn UI image would be a lie. The UI was
  verified by HTTP status codes, `node --check`, and a route-order test instead
  (`tests/test_api_routes.py`).
* No "before/after from the photograph" render. The photo pipeline is a
  measurement front-end, not a reconstruction (ADR-003), so such a picture would
  misrepresent what the software does.
