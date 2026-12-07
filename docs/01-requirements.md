# 01 — Software Requirements Specification (SRS)

| | |
|---|---|
| Product | KisiKontrol — identity verification and real-time exam monitoring for e-Sınav |
| Requested by | ESTÜ IT Department (BİDB) |
| Developer | Furkan Selim Özkan |
| Version | 1.0 — 2026-12-07 (implemented in v1.0.0-rc1) |

> **Why this document exists.** Before writing code everyone must agree on *what* we build.
> Every requirement has an ID (e.g. `FR-MON-03`); tests and commits refer to these IDs.
> This is **traceability**: for any test we can say which requirement it proves.
> The "Verified by" column points to the tests that prove each requirement today.

## 1. Purpose and scope

Students take e-Sınav exams from their own laptops in a web browser. KisiKontrol is a
central service at the university that:

1. **Phase 1 — verifies** that the person at the camera is the registered student, by
   comparing the live face with the official registry photo (ADR-0010);
2. **Phase 2 — monitors** the exam at 2 frames per second and reports, with tolerances, when
   the student is missing, someone else is present, the identity changes, a photo or screen
   is held up, or the camera stream stops.

The system has three parts (ADR-0009): the **KisiKontrol server**, a **browser SDK**
embedded in the exam page, and the **protocol** between them and the e-Sınav backend.

**Out of scope:** cancelling exams or grading (the proctor decides, V-05); the proctor UI of
the real e-Sınav (we ship a demo); screen recording, browser lockdown, audio analysis;
mobile devices; virtual-camera deepfakes and 3D masks (reported as residual risk, V-09).

### Glossary
| Term | Meaning |
|---|---|
| Control channel | WebSocket between the e-Sınav backend and KisiKontrol (trusted, API key) |
| Stream channel | WebSocket between the student's browser and KisiKontrol (untrusted, stream token) |
| Official photo | The student's photo in the university registry (ÖBS) |
| Session template | Mean face embedding of the frames that passed verification; used while monitoring |
| Confidence | Calibrated match score 0–1 derived from SFace cosine similarity (ADR-0004) |
| Liveness | Telling a live person from a photo or a screen (ADR-0005) |
| Tolerance | How long a condition must last, uninterrupted, before it is reported (ADR-0007) |

## 2. Stakeholders

| Stakeholder | Needs |
|---|---|
| Student | Nothing to install, works on low-end laptops, no unfair alerts, data protected |
| Proctor | Reliable, timely alerts with few false alarms; the final decision stays human |
| e-Sınav developers | A clear, stable, documented API and an SDK that is easy to embed |
| BİDB operations | Measured capacity, simple deployment, health and metrics endpoints |
| KVKK officer (BİDB) | Biometric data processed minimally and never stored |

## 3. Functional requirements

### 3.1 Sessions — control channel (`FR-SES`)
| ID | Requirement | Verified by |
|---|---|---|
| FR-SES-01 | The control endpoint authenticates the e-Sınav backend with an API key. | `test_control_requires_the_api_key` |
| FR-SES-02 | One control connection carries many sessions; every message names its `session_id`. | `test_one_session_failure_does_not_affect_another` |
| FR-SES-03 | `session.create` returns `session_id`, stream URL and stream token; one active session per exam + candidate. | `test_happy_path…`, `test_one_active_session_per_candidate` |
| FR-SES-04 | `session.end` ends the session, wipes biometric data and closes the stream. | `test_biometrics_are_wiped_when_the_session_ends` |
| FR-SES-05 | Every state change is reported with `state.changed`. | `test_happy_path…` |
| FR-SES-06 | Events carry an increasing `seq`; after a reconnect `control.resume` replays missed events. | `test_resume_delivers_missed_events_in_order`, `test_resume_reports_lost_events` |
| FR-SES-07 | Invalid messages get `INVALID_MESSAGE`; the connection and other sessions are unaffected. | `test_bad_control_messages_get_errors_and_keep_the_connection` |
| FR-SES-08 | Sessions whose browser never connects, or stays disconnected too long, end with `IDLE_TIMEOUT`. | `test_unused_session_expires` |

### 3.2 Reference (`FR-REF`)
| ID | Requirement | Verified by |
|---|---|---|
| FR-REF-01 | Mode `OFFICIAL_PHOTO` (default) or `ENROLLMENT_ONLY` (fallback without a photo). | `test_enrollment_only_mode` |
| FR-REF-02 | The official photo is accepted only on the control channel, never from the browser. | protocol design, `STREAM_IN` registry |
| FR-REF-03 | The photo must contain exactly one sufficiently large and sharp face; else `REFERENCE_INVALID` with a subcode. | `test_invalid_reference_photo`, `test_reference_must_be_base64_and_present` |
| FR-REF-04 | Reference embedding and session template live only in memory. | `test_biometrics_are_wiped…` |

### 3.3 Frame stream (`FR-STR`)
| ID | Requirement | Verified by |
|---|---|---|
| FR-STR-01 | The browser authenticates with its stream token in the first message; invalid tokens are rejected. | `test_invalid_stream_hello_closes_the_socket` |
| FR-STR-02 | One stream per session; a new connection with the same token replaces the old one. | `test_new_stream_connection_replaces_the_old_one` |
| FR-STR-03 | The server tells the client fps, resolution and JPEG quality. | `test_happy_path…` (`stream.ready`) |
| FR-STR-04 | Frames over the size or rate limit are dropped; persistent flooding closes the stream. | `test_oversized_frame_is_rejected`, `test_flooding_client_is_disconnected` |
| FR-STR-05 | At most one frame per session is analysed at a time; a newer frame replaces a waiting one. | `ExamSession.submit_frame` (backpressure) |
| FR-STR-06 | The student gets guidance hints; violation names and spoof suspicion are never revealed. | `test_hint_for_each_problem` |
| FR-STR-07 | The SDK reports camera permission, camera loss and tab/window focus changes. | E2E, SDK |
| FR-STR-08 | After a stream reconnect the student is re-verified; on success monitoring resumes. | `test_stream_interruption_and_reverification` |

### 3.4 Phase 1 — verification (`FR-VER`)
| ID | Requirement | Verified by |
|---|---|---|
| FR-VER-01 | Verification starts when the stream connects. | `test_happy_path…` |
| FR-VER-02 | Brightness is checked on every frame; a dark room is reported to e-Sınav at once (`warning LOW_LIGHT`) and to the student as a hint. | `test_dark_room_during_verification_warns_e_sinav_and_student` |
| FR-VER-03 | `OFFICIAL_PHOTO`: **3 consecutive** frames with one face, confidence ≥ 0.85 and liveness → `VERIFIED`. | `test_three_consecutive_good_frames_verify` |
| FR-VER-04 | `ENROLLMENT_ONLY`: 3 consecutive good, live frames → `ENROLLED`. | `test_enrollment_only_mode` |
| FR-VER-05 | The good frames' embeddings form the session template. | `test_enrollment_only_mode` (template used for mismatch) |
| FR-VER-06 | Not verified within 60 s → `FAILED` with a reason; the proctor can allow a retry. | `test_a_photo_cannot_pass_verification`, `test_wrong_person_cannot_verify` |

### 3.5 Phase 2 — monitoring (`FR-MON`)
Tolerances are **starting values** to be calibrated with scenario tests (V-03).

| ID | Requirement | Start tolerance | Verified by |
|---|---|---|---|
| FR-MON-01 | Monitoring starts with `monitoring.start`. | — | `test_command_in_wrong_state` |
| FR-MON-02 | Analysis at 2 FPS; the achieved rate is reported. | — | `session.status.analysis_fps` |
| FR-MON-03 | `USER_MISSING`: no face in a lit frame. | 3 s | `test_user_missing_after_three_seconds`, `test_pencil_drop…` |
| FR-MON-04 | `MULTIPLE_FACES`: two or more faces. | 2 s | `test_each_violation_is_raised` |
| FR-MON-05 | `IDENTITY_MISMATCH`: no face matches the template / official photo. | 0.5 s (2 frames) | `test_each_violation_is_raised` |
| FR-MON-06 | `SPOOFING_ATTEMPT`: the matched face fails liveness. | 5 s | `test_each_violation_is_raised` (texture and frozen image) |
| FR-MON-07 | `STREAM_INTERRUPTED`: no frames arrive. | 5 s | `test_stream_interruption_and_reverification` |
| FR-MON-08 | Each violation is one episode: one `started`, one `ended` with duration. | — | `test_reports_a_long_absence_once…` |
| FR-MON-09 | Frames that cannot be judged (dark, blurry, turned) are UNKNOWN: they never create or reset a violation. | — | `test_unknown_freezes…`, `test_blurry_frames_never_cause_identity_mismatch` |
| FR-MON-10 | Warnings: `LOW_LIGHT` and `LOOKING_AWAY`. | 5 s | `test_looking_away_warning`, `test_user_missing_not_raised_in_the_dark` |
| FR-MON-11 | Every threshold and tolerance is configurable without code changes. | — | `test_environment_overrides_toml…` |
| FR-MON-12 | An explainable risk score (0–100) helps the proctor prioritise; it never decides. | — | `test_session_liveness_scoring.py` |

## 4. Non-functional requirements

### 4.1 Performance and capacity (`NFR-PERF`)
| ID | Requirement | Status |
|---|---|---|
| NFR-PERF-01 | Student side: SDK adds ≤ 5 % CPU and ≤ 50 MB on a 2-core, 4 GB laptop. | design: canvas capture only; to be measured (M6) |
| NFR-PERF-02 | Upload per student ≤ 1 Mbit/s (target 0.5). | 640×480 JPEG q0.75 ≈ 25–50 kB × 2/s ≈ 0.4–0.8 Mbit/s |
| NFR-PERF-03 | Server: analysis p95 ≤ 150 ms per frame on one core. | **measured p95 80 ms, p50 43 ms** (`tools/benchmark.py`) |
| NFR-PERF-04 | v1 sizing: 300 concurrent students on one node; over the limit new sessions get `CAPACITY_EXCEEDED`. | `08-capacity-plan.md`, ADR-0011, `test_capacity_limit` |
| NFR-PERF-05 | Violation reaches e-Sınav within tolerance + 1.5 s under normal load. | E2E: observed < 1 s after tolerance |
| NFR-PERF-06 | Overload degrades gracefully: frames are dropped, never queued without bound. | backpressure, `frames_dropped` metric |
| NFR-PERF-07 | Verification p95 ≤ 10 s in good conditions. | E2E: 3.6 s |

### 4.2 Accuracy (`NFR-ACC`)
| ID | Requirement | Status |
|---|---|---|
| NFR-ACC-01 | Face verification FAR ≤ 0.1 %, FRR ≤ 3 % at the chosen threshold. | adapter tests: same person cos 0.77–0.92, others < 0.26; full ROC in M6 |
| NFR-ACC-02 | Liveness: ≥ 90 % of print/screen attacks caught within 5 s; ≤ 1 % false alarms on live users. | to be measured with recorded attacks (M6) |
| NFR-ACC-03 | Every scenario in the catalogue produces the expected event timeline. | `05-test-strategy.md` §2.6 |

### 4.3 Reliability (`NFR-REL`)
| ID | Requirement |
|---|---|
| NFR-REL-01 | A bad frame never crashes a session; a failing session never affects others. |
| NFR-REL-02 | A crashed worker pool is restarted; affected frames count as UNKNOWN. |
| NFR-REL-03 | No memory growth over an 8-hour run (to be soak-tested, M7). |
| NFR-REL-04 | `/health` reports readiness (models loaded). |

### 4.4 Security and privacy (`NFR-SEC`)
| ID | Requirement | Verified by |
|---|---|---|
| NFR-SEC-01 | TLS (wss) in production, terminated at the reverse proxy. | `docs/deployment.md` |
| NFR-SEC-02 | Control channel protected by an API key (constant-time comparison). | `test_control_requires_the_api_key` |
| NFR-SEC-03 | Stream tokens: ≥ 128 random bits, bound to one session, stored only as SHA-256, never logged. | `test_tokens_are_unique_long_and_hashed`, `test_logs_never_contain…` |
| NFR-SEC-04 | Stream channel checks the browser `Origin`. | `test_stream_rejects_foreign_origins` |
| NFR-SEC-05 | All input is schema-validated; size and rate limits apply. | contract + security tests |
| NFR-SEC-06 | **No frame, face crop, photo or embedding is written to disk, logs, metrics or third parties.** | ADR-0006, `test_logs_never_contain_tokens_or_images` |
| NFR-SEC-07 | Biometric data is wiped from memory when the session ends. | `test_biometrics_are_wiped…` |
| NFR-SEC-08 | All decisions and timestamps are made on the server. | ADR-0009 |

### 4.5 Maintainability and operations (`NFR-MNT`)
| ID | Requirement |
|---|---|
| NFR-MNT-01 | SDK works in current desktop Chrome, Edge and Firefox. |
| NFR-MNT-02 | Server ships as a Docker image; configuration by file and environment. |
| NFR-MNT-03 | Domain coverage ≥ 90 %, overall ≥ 80 %. |
| NFR-MNT-04 | `mypy --strict` and `ruff` clean; domain layer import rules enforced. |
| NFR-MNT-05 | Changing a model means writing an adapter; business rules stay unchanged. |
| NFR-MNT-06 | Structured logs with `session_id`; Prometheus metrics. |

## 5. Constraints
- Nothing may be installed on student machines; the client is JavaScript in the exam page.
- Student laptops may be low-end, so heavy work happens on the server.
- Models must have licences that allow institutional use (ADR-0004).
- Facial images are special-category personal data under KVKK; BİDB owns the notice and consent.

## 6. Acceptance criteria for 1.0
1. Every "Verified by" entry above is a passing automated test.
2. The scenario catalogue passes with real recordings (M6).
3. Accuracy, capacity and bandwidth report shared with BİDB.
4. Live demo with the demo e-Sınav and proctor dashboard.

## 7. Change history
| Version | Date | Change |
|---|---|---|
| 0.1 | 2026-10-22 | First draft (local-service assumption) |
| 0.2 | 2026-10-22 | BİDB answers: web-based, central server, two channels, STREAM_INTERRUPTED |
| 0.3 | 2026-10-22 | V-06: official photo by default; V-15: 300 concurrent students |
| 1.0 | 2026-12-07 | Implemented; traceability column; measured performance |
