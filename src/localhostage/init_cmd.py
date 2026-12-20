import os
import sys
from pathlib import Path

CONFIG_PATH = Path("localhostage.yaml")
FLOW_PATH = Path("flows") / "example.flow.yaml"

CONFIG_TEXT = """\
local_url: http://localhost:5173
live_url: https://my-app.example.com
expected_api_host: api.example.com   # host (or host:port) the LIVE frontend should call
flow: flows/example.flow.yaml
slow_ms: 5000                        # live API calls slower than this get flagged
"""

FLOW_TEXT = """\
name: ask a question
steps:
  - goto: /
  - fill: {selector: "#q", value: "${q}"}
  - click: "#ask"
  - wait_for: "#answer"
  - capture: {name: answer, selector: "#answer"}
variants:
  - {name: a, values: {q: "What is the capital of France?"}}
  - {name: b, values: {q: "How do magnets work?"}}
"""

NEXT_STEPS = """\
Next steps:
  1. Edit localhostage.yaml: set local_url, live_url and expected_api_host.
  2. Edit flows/example.flow.yaml so the selectors match your app.
  3. Run: localhostage check
"""


def _write_new(path: Path, text: str) -> None:
    # mode "x" fails instead of overwriting if the file appeared since the check
    with open(path, "x", encoding="utf-8", newline="\n") as f:
        f.write(text)


def run_init() -> int:
    existing = [path.as_posix() for path in (CONFIG_PATH, FLOW_PATH) if path.exists()]
    if existing:
        print(
            f"error: {' and '.join(existing)} already {'exist' if len(existing) > 1 else 'exists'}. "
            "Nothing was written. Move or delete it first.",
            file=sys.stderr,
        )
        return 2
    created: list[Path] = []
    try:
        FLOW_PATH.parent.mkdir(exist_ok=True)
        for path, text in ((CONFIG_PATH, CONFIG_TEXT), (FLOW_PATH, FLOW_TEXT)):
            _write_new(path, text)
            created.append(path)
    except OSError as e:
        for path in created:
            os.remove(path)
        print(f"error: cannot write {e.filename}: {e.strerror}. Check the folder permissions.", file=sys.stderr)
        return 2
    print(f"Created {CONFIG_PATH.as_posix()} and {FLOW_PATH.as_posix()}.")
    print(NEXT_STEPS, end="")
    return 0
