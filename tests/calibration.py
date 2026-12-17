"""Supply the test WebGL cameras with the demo mesh in source coordinates."""

import json
from pathlib import Path
from face_relief import _topology
from portrait import decode, detect_face, _session, ROOT
from face_relief import landmarks

rgb = decode((ROOT / "assets/portrait.png").read_bytes())[:, :, :3]
face, _ = detect_face(rgb)
pts = landmarks(_session("face_landmarks"), rgb, face)
assert pts is not None
Path("build/studio/calibration.json").write_text(
    json.dumps(
        dict(
            xyz=pts.reshape(-1).tolist(),
            faces=_topology().reshape(-1).tolist(),
            shape=list(rgb.shape[:2]),
        )
    )
)
