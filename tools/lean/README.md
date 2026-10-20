# Lean renderer parity harness

Proves the lean export renderer draws exactly what the editor draws. See `LEAN_EXPORT_PLAN.md` (workspace root) and DOCUMENTATION.md §17.

Golden documents are real sketches exported from the local dev stack into a folder **outside the git repos** (`<workspace>/tmp/golden`, override with `LEAN_GOLDEN_DIR`): `slides_*.json` (illustrations) and `poster_*.json`. Synthetic ones are generated:

```bash
.venv/bin/python tools/lean/make_synthetic.py          # every shape / line / text / image effect
.venv/bin/python tools/lean/make_synthetic_poster.py   # a poster with all block kinds
```

Needs the local client running on `:3000` (the editor's own export page is the reference) and the Java translator:

```bash
tools/lean/run_parity.sh            # all documents; or: tools/lean/run_parity.sh synth
```

| Step | Script |
| :-- | :-- |
| editor reference: PNG, Konva stage JSON, lint measurement, PPTX XML | `capture_reference.py` (`--kind poster` for posters) |
| golden documents with pictures inlined, as Spring sends them | `prepare_inlined.py` |
| Java translation (`KonvaGoldenExportTest` in scisketch-server) | `./mvnw -o test -Dtest=KonvaGoldenExportTest` |
| lean render vs reference, pixels | `compare.py` (tolerance 0.2% changed pixels) |
| lint measurement, field by field | `compare_measure.py` |
| PPTX slide XML | `compare_pptx.py` |
| through the platform's own code (pool, offline guard, tiling, stitching) | `e2e_platform.py` |

Rebuild the lean bundle after changing `scisketch-client/src/lean`: `npm run build:lean` (in scisketch-client).

Last run: 45 slides, pixels and measurements identical, PPTX XML identical; posters 0.05% (font version anti-aliasing).
