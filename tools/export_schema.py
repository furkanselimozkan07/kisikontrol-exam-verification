"""Write (or check) docs/schema/protocol-v1.json from the pydantic protocol models.

uv run python tools/export_schema.py          # regenerate
uv run python tools/export_schema.py --check  # CI: fail if the file is stale
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from kisikontrol.infra.protocol import json_schema

TARGET = Path(__file__).resolve().parents[1] / "docs" / "schema" / "protocol-v1.json"


def render() -> str:
    return json.dumps(json_schema(), indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    content = render()
    if args.check:
        if not TARGET.is_file() or TARGET.read_text(encoding="utf-8") != content:
            print(f"{TARGET} is out of date: run uv run python tools/export_schema.py")
            return 1
        print("protocol schema is up to date")
        return 0
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(content, encoding="utf-8")
    print(f"wrote {TARGET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
