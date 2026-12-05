from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ["UCHENIK_HOME"] = tempfile.mkdtemp(prefix="uchenik-cap-")

from uchenik.capture import capture_once, save_frame, start_recording, stop_recording  # noqa: E402
from uchenik.store import connect, search  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"frame"


class CaptureTests(unittest.TestCase):
    def setUp(self):
        os.environ["UCHENIK_HOME"] = tempfile.mkdtemp(prefix="uchenik-cap-case-")

    def test_frame_is_saved_without_reading_the_picture(self):
        db = connect()
        result = capture_once(db, grab=lambda: PNG)
        self.assertEqual(result["status"], "completed")
        self.assertTrue(search(db, "кадр урока"))
        body = db.execute("SELECT body FROM documents").fetchone()[0]
        self.assertIn("не распознавался", body)
        self.assertTrue(list((Path(os.environ["UCHENIK_HOME"]) / "captures").glob("urok-*.png")))
        db.close()

    def test_bad_frame_is_rejected(self):
        db = connect()
        with self.assertRaises(ValueError):
            save_frame(db, b"not a picture")
        db.close()

    def test_recording_stops(self):
        calls = {"n": 0}

        def grab():
            calls["n"] += 1
            return PNG

        start_recording(connect, grab=grab, interval=0.01, limit=3)
        stop_recording()
        self.assertLessEqual(calls["n"], 3)


if __name__ == "__main__":
    unittest.main()
