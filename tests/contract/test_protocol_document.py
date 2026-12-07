"""Contract tests: docs/04-protocol.md and the code must describe the same protocol."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

from kisikontrol.infra import protocol as p

ROOT = Path(__file__).resolve().parents[2]
DOC = (ROOT / "docs" / "04-protocol.md").read_text(encoding="utf-8")
EXAMPLES = [json.loads(block) for block in re.findall(r"```json\n(.*?)```", DOC, re.S)]


def models_for(msg_type: str) -> list[type]:
    return [reg[msg_type] for reg in p.REGISTRIES.values() if msg_type in reg]


def test_the_document_has_examples():
    assert len(EXAMPLES) >= 20


@pytest.mark.parametrize("example", EXAMPLES, ids=[e["type"] for e in EXAMPLES])
def test_example_matches_the_models(example):
    env = p.Envelope.model_validate(example)
    assert set(example) == {"v", "type", "id", "ts", "session_id", "seq", "payload"}
    assert env.v == p.PROTOCOL_VERSION
    models = models_for(env.type)
    assert models, f"{env.type} is documented but not implemented"
    for model in models:
        payload = model.model_validate(env.payload)
        unknown = set(env.payload) - set(model.model_fields)
        assert not unknown, (
            f"{env.type}: documented fields {unknown} do not exist in {model.__name__}"
        )
        # Round trip: what the code would send looks like the document.
        assert set(payload.model_dump(mode="json")) >= set(env.payload)


def test_every_message_type_is_documented():
    documented = {e["type"] for e in EXAMPLES}
    headings = set(re.findall(r"`([a-z]+(?:\.[a-z]+)+|ack|error|pong|ping|hint)`", DOC))
    for registry in p.REGISTRIES.values():
        for msg_type in registry:
            assert msg_type in documented or msg_type in headings, f"{msg_type} missing from docs"


def test_every_error_code_is_in_the_table():
    for code in p.ErrorCode.__args__:  # type: ignore[attr-defined]
        assert f"`{code}`" in DOC, code


def test_committed_schema_is_up_to_date():
    sys.path.insert(0, str(ROOT / "tools"))
    import export_schema

    assert export_schema.TARGET.read_text(encoding="utf-8") == export_schema.render(), (
        "run: uv run python tools/export_schema.py"
    )
