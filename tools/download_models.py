"""Download the ONNX models into ./models and verify their SHA-256.

    uv run python tools/download_models.py [--dir models]

Models are not stored in git (size and licence hygiene). Every file is checked against
the hash pinned in ``kisikontrol.vision.registry``; a mismatch is an error, never a warning.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

from kisikontrol.vision.registry import MODELS, ModelSpec


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(spec: ModelSpec, target: Path) -> None:
    tmp = target.with_suffix(target.suffix + ".part")
    req = urllib.request.Request(spec.url, headers={"User-Agent": "kisikontrol-model-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, tmp.open("wb") as out:
        while chunk := resp.read(1 << 20):
            out.write(chunk)
    digest = sha256(tmp)
    if digest != spec.sha256:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"{spec.filename}: SHA-256 mismatch ({digest})")
    tmp.replace(target)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", default="models", help="target directory (default: models)")
    args = parser.parse_args(argv)
    target_dir = Path(args.dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    failures = 0
    for spec in MODELS:
        target = target_dir / spec.filename
        if target.is_file() and sha256(target) == spec.sha256:
            print(f"  ok       {spec.filename}")
            continue
        print(f"  download {spec.filename} ({spec.size / 1e6:.1f} MB, {spec.license})")
        try:
            fetch(spec, target)
        except Exception as exc:  # report every failure, then exit non-zero
            failures += 1
            print(f"  FAILED   {spec.filename}: {exc}", file=sys.stderr)
    if failures:
        return 1
    print(f"All {len(MODELS)} models are present and verified in {target_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
