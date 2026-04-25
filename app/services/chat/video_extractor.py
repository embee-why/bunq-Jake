import os
import tempfile
import cv2
import numpy as np


def _sharpness(frame: np.ndarray) -> float:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def extract_best_frame(video_bytes: bytes, n_samples: int = 8) -> bytes:
    """
    Sample n_samples frames from the middle 80% of a video and return the
    sharpest one as JPEG bytes. Works on Windows without system ffmpeg.
    Raises ValueError if no frame can be read.

    Skipping the first and last 10% avoids black frames, title cards, and
    the moment the user stopped recording — where the damage is rarely visible.
    """
    with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp:
        tmp.write(video_bytes)
        tmp_path = tmp.name

    try:
        cap = cv2.VideoCapture(tmp_path)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total == 0:
            raise ValueError("Video has 0 readable frames")

        # Sample within [10%, 90%] of the video to skip edge frames
        start = int(total * 0.10)
        end = int(total * 0.90)
        span = max(end - start, 1)
        indices = [
            start + int(span * i / (n_samples + 1))
            for i in range(1, n_samples + 1)
        ]

        best_frame: np.ndarray | None = None
        best_score = -1.0

        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ret, frame = cap.read()
            if not ret:
                continue
            score = _sharpness(frame)
            if score > best_score:
                best_score = score
                best_frame = frame

        cap.release()
    finally:
        os.unlink(tmp_path)

    if best_frame is None:
        raise ValueError("Could not extract any frame from video")

    ok, buf = cv2.imencode(".jpg", best_frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise ValueError("JPEG encoding of video frame failed")

    return buf.tobytes()
