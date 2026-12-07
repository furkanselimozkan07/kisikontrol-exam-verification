# models/

ONNX model files live here but are **not** committed. Download and verify them with:

```bash
uv run python tools/download_models.py
```

| File | Purpose | Licence |
|---|---|---|
| `face_detection_yunet_2023mar.onnx` | face detection + 5 landmarks | MIT (OpenCV Zoo) |
| `face_recognition_sface_2021dec.onnx` | 128-d face embedding | Apache-2.0 (OpenCV Zoo) |
| `minifasnet_v2.onnx`, `minifasnet_v1se.onnx` | presentation-attack detection | Apache-2.0 (Silent-Face-Anti-Spoofing) |

SHA-256 hashes are pinned in `src/kisikontrol/vision/registry.py`.
