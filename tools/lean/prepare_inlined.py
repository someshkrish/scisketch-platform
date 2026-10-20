"""Write the golden documents with their pictures inlined (the same placeholders capture_reference.py uses), as the input
of the Java translator (KonvaGoldenExportTest). Spring does this inlining itself in production (ImageInliner)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from golden import INLINED_DIR, load_docs, with_inlined_images  # noqa: E402

INLINED_DIR.mkdir(parents=True, exist_ok=True)
for kind in ("slides", "poster"):
    for name, doc in load_docs(kind).items():
        (INLINED_DIR / f"{name}.json").write_text(json.dumps(with_inlined_images(doc)))
        print("inlined", name)
