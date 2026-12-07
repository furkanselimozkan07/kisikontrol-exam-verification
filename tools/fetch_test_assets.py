"""Download the public-domain test portraits into tests/assets (not committed).

    uv run python tools/fetch_test_assets.py

The images are official NASA astronaut portraits from images.nasa.gov. NASA imagery is
generally not subject to copyright in the United States; it is used here only to test
face detection and matching, without implying any endorsement. No image of a real
student or volunteer is ever stored in the repository (ADR-0006).
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

BASE = "https://images-assets.nasa.gov/image/{id}/{id}~medium.jpg"

# name: (NASA id, sha256, who)
ASSETS: dict[str, tuple[str, str, str]] = {
    "person_a_1.jpg": (
        "jsc2013e059969",
        "5008f25a0b9bb69048b0a08f7cb7d7d45d952a25c69ad737169ec7e1fc68c9ef",
        "Alexander Gerst",
    ),
    "person_a_2.jpg": (
        "jsc2013e069169",
        "54f84b2302a40cc1fd75a92b89cf58dfa06568f35737db05feeb5f5da6f03001",
        "Alexander Gerst, second portrait",
    ),
    "person_b.jpg": (
        "jsc2013e079278",
        "4ada4bc74620e7d6e0c232c309662002bffa9cdb6347d84e5ed162d020bbd95a",
        "Timothy Peake",
    ),
    "person_c.jpg": (
        "jsc2003e41874",
        "b5321a6f012748377fc4a1d25854427b2a46bbb95021cce9c697ae62d2d656fe",
        "Terrence W. Wilcutt",
    ),
    "group_4.jpg": (
        "jsc2025e041955",
        "05e007d755d4d71f7f12fefbc8fe850030f888aec04fc51a1f3122f7ef26ed9f",
        "SpaceX Crew-11, four people",
    ),
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", default="tests/assets")
    args = parser.parse_args(argv)
    out = Path(args.dir)
    out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for name, (nasa_id, expected, _who) in ASSETS.items():
        target = out / name
        if target.is_file():
            print(f"  ok       {name}")
            continue
        url = BASE.format(id=nasa_id)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "kisikontrol-tests/1.0"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
            digest = hashlib.sha256(data).hexdigest()
            if expected and digest != expected:
                raise RuntimeError(f"SHA-256 mismatch {digest}")
            target.write_bytes(data)
            print(f"  download {name} <- {nasa_id}")
        except Exception as exc:
            failed += 1
            print(f"  FAILED   {name}: {exc}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
