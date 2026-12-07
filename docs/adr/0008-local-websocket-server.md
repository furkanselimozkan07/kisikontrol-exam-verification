# ADR-0008: KisiKontrol as a local WebSocket server on each exam PC

- **Status:** Rejected — superseded by [ADR-0009](0009-central-server-browser-stream.md) (2026-10-22)
- **Date:** 2026-10-22

## Context
The first reading of the specification ("e-Sınav opens a WebSocket to KisiKontrol") suggested a
service installed on every exam PC, listening on `127.0.0.1`.

## Decision (original)
Run KisiKontrol locally on each student PC; e-Sınav connects to `ws://127.0.0.1:8765`.

## Why it was rejected
BİDB confirmed that students use their **own laptops through the web** and that **nothing may
be installed** (V-01, V-12). A local service is impossible. This record is kept to show why
the design changed — and that the change happened on paper, before any code.
