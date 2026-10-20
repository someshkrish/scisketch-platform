#!/bin/bash
# Full parity run: editor reference -> Java translation -> lean render -> pixel + measurement diff.
#   tools/lean/run_parity.sh [name-filter]        (needs the local client on :3000 and the golden documents, see LEAN_EXPORT_PLAN.md)
set -euo pipefail
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
FILTER=${1:-}
ONLY=(); [ -n "$FILTER" ] && ONLY=(--only "$FILTER")
$PY tools/lean/capture_reference.py "${ONLY[@]}" | tail -n 3
$PY tools/lean/prepare_inlined.py > /dev/null
(cd ../scisketch-server && ./mvnw -q -o test -Dtest=KonvaGoldenExportTest 2>&1 | grep -E "golden|ERROR|FAIL" | head -20)
$PY tools/lean/compare.py "${ONLY[@]}" | tail -n 25
$PY tools/lean/compare_measure.py "${ONLY[@]}" | tail -n 8
