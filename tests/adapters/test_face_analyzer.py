"""Real models on real (public-domain) faces - ADR-0004, ADR-0005."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from kisikontrol.app.analysis import FrameInterpreter, calibrated_confidence
from kisikontrol.domain.models import Tri
from kisikontrol.infra.config import Settings
from kisikontrol.vision.analyzer import FaceAnalyzer, FrameDecodeError, yaw_ratio
from support.frames import MODELS, blank, jpeg, side_by_side, webcam_frame

pytestmark = [pytest.mark.models, pytest.mark.assets]


@pytest.fixture(scope="module")
def analyzer() -> FaceAnalyzer:
    cv2.setNumThreads(1)
    return FaceAnalyzer(MODELS)


@pytest.fixture(scope="module")
def ref_a(analyzer):
    return analyzer.analyze(jpeg(webcam_frame("person_a_2.jpg"))).faces[0].embedding


def test_single_face_is_detected_with_landmarks(analyzer):
    obs = analyzer.analyze(jpeg(webcam_frame("person_a_1.jpg")))
    assert len(obs.faces) == 1
    face = obs.faces[0]
    assert 120 < face.box[2] < 220
    assert len(face.landmarks) == 5
    assert face.embedding is not None
    assert face.embedding.shape == (128,)
    assert np.linalg.norm(face.embedding) == pytest.approx(1.0, abs=1e-4)
    assert obs.primary == 0
    assert obs.spoof_probability is not None
    assert 0.0 <= obs.spoof_probability <= 1.0
    assert face.sharpness is not None
    assert face.sharpness > Settings().quality.min_face_sharpness


def test_group_photo_has_four_faces(analyzer):
    img = cv2.imread(str(MODELS.parent / "tests/assets/group_4.jpg"))
    img = cv2.resize(img, (640, int(640 * img.shape[0] / img.shape[1])))
    assert len(analyzer.analyze(jpeg(img)).faces) == 4


def test_empty_dark_frame(analyzer):
    obs = analyzer.analyze(jpeg(blank(5)))
    assert obs.faces == []
    assert obs.primary is None
    assert obs.brightness < 10


def test_garbage_bytes_raise_decode_error(analyzer):
    with pytest.raises(FrameDecodeError):
        analyzer.analyze(b"definitely not a jpeg")
    with pytest.raises(FrameDecodeError):
        analyzer.analyze(b"")


def test_large_images_are_downscaled(analyzer):
    big = cv2.resize(webcam_frame("person_a_1.jpg"), (1920, 1440))
    obs = analyzer.analyze(jpeg(big))
    assert obs.width == 640
    assert len(obs.faces) == 1


def test_same_person_matches_and_others_do_not(analyzer, ref_a):
    s = Settings().matching
    same = analyzer.analyze(jpeg(webcam_frame("person_a_1.jpg")), [ref_a]).faces[0].similarity
    other_b = analyzer.analyze(jpeg(webcam_frame("person_b.jpg")), [ref_a]).faces[0].similarity
    other_c = analyzer.analyze(jpeg(webcam_frame("person_c.jpg")), [ref_a]).faces[0].similarity
    assert same is not None
    assert other_b is not None
    assert other_c is not None
    assert same > 0.6
    assert max(other_b, other_c) < 0.3
    conf = lambda c: calibrated_confidence(c, s.calibration_k, s.calibration_c0)  # noqa: E731
    assert conf(same) >= s.threshold
    assert conf(other_b) < 0.6


def test_matching_survives_heavy_jpeg_and_motion(analyzer, ref_a):
    frame = webcam_frame("person_a_1.jpg", dx=40, dy=-15, zoom=0.85)
    sim = analyzer.analyze(jpeg(frame, quality=40), [ref_a]).faces[0].similarity
    assert sim is not None
    assert sim > 0.55


def test_primary_is_the_matching_face_when_two_people_are_visible(analyzer, ref_a):
    img = side_by_side(webcam_frame("person_b.jpg"), webcam_frame("person_a_1.jpg"))
    obs = analyzer.analyze(jpeg(img), [ref_a])
    assert len(obs.faces) == 2
    primary = obs.primary_face
    assert primary is not None
    assert primary.box[0] > 320  # person A is on the right
    assert (primary.similarity or 0) > 0.5


def test_yaw_ratio_is_signed_and_small_for_frontal_faces():
    frontal = ((100.0, 100.0), (160.0, 100.0), (130.0, 130.0))
    turned = ((100.0, 100.0), (160.0, 100.0), (155.0, 130.0))
    assert yaw_ratio(frontal) == pytest.approx(0.0)
    assert yaw_ratio(turned) == pytest.approx(25 / 60)


def test_interpreter_end_to_end(analyzer, ref_a):
    settings = Settings()
    interp = FrameInterpreter(settings)
    obs = analyzer.analyze(jpeg(webcam_frame("person_a_1.jpg")), [ref_a])
    a = interp.interpret(obs, 0.0, [ref_a]).analysis
    assert a.face_count == 1
    assert a.lit
    assert a.face_quality_ok
    assert a.identity is Tri.TRUE
    assert a.confidence is not None
    assert a.confidence >= 0.85

    obs_b = analyzer.analyze(jpeg(webcam_frame("person_b.jpg")), [ref_a])
    b = FrameInterpreter(settings).interpret(obs_b, 0.0, [ref_a]).analysis
    assert b.identity is Tri.FALSE

    dark = analyzer.analyze(jpeg(webcam_frame("person_a_1.jpg", brightness=0.15)), [ref_a])
    d = FrameInterpreter(settings).interpret(dark, 0.0, [ref_a]).analysis
    assert not d.lit


def test_frozen_identical_frames_are_flagged_as_spoof(analyzer, ref_a):
    """A perfectly still image (frozen virtual camera) is caught by the temporal signal."""
    interp = FrameInterpreter(Settings())
    data = jpeg(webcam_frame("person_a_1.jpg"))
    results = []
    for i in range(10):
        obs = analyzer.analyze(data, [ref_a])
        results.append(interp.interpret(obs, i * 0.5, [ref_a]).analysis.spoof)
    assert results[-1] is Tri.TRUE


def test_timing_budget(analyzer, ref_a):
    data = jpeg(webcam_frame("person_a_1.jpg"))
    analyzer.analyze(data, [ref_a])
    totals = [analyzer.analyze(data, [ref_a]).timings_ms["total"] for _ in range(5)]
    # Generous bound for slow CI machines; the real budget (p95 <= 150 ms) is
    # measured with tools/benchmark.py on the target hardware.
    assert sorted(totals)[2] < 1000
