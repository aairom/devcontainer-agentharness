"""harness_core.io_utils: recursive input reading and timestamped output."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from harness_core.io_utils import iter_input_files, read_input_texts, timestamped_name, write_output


class InputTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "a" / "b").mkdir(parents=True)
        (self.root / ".gitkeep").write_text("")
        (self.root / "top.md").write_text("top")
        (self.root / "a" / "mid.txt").write_text("mid")
        (self.root / "a" / "b" / "deep.MD").write_text("deep")
        (self.root / "a" / ".hidden").write_text("no")
        (self.root / "a" / "bin.dat").write_bytes(b"\xff\xfe\x00\x80")

    def tearDown(self):
        self.tmp.cleanup()

    def test_reads_recursively_skipping_placeholders_and_hidden(self):
        names = [p.relative_to(self.root).as_posix() for p in iter_input_files(self.root)]
        self.assertEqual(names, ["a/b/deep.MD", "a/bin.dat", "a/mid.txt", "top.md"])

    def test_suffix_filter_is_case_insensitive(self):
        names = [p.name for p in iter_input_files(self.root, {".md"})]
        self.assertEqual(names, ["deep.MD", "top.md"])

    def test_texts_skip_undecodable(self):
        texts = read_input_texts(self.root)
        self.assertEqual(texts["a/b/deep.MD"], "deep")
        self.assertNotIn("a/bin.dat", texts)

    def test_missing_dir_is_empty(self):
        self.assertEqual(iter_input_files(self.root / "nope"), [])


class OutputTest(unittest.TestCase):
    def test_timestamped_name_format_and_sanitising(self):
        now = datetime(2026, 1, 2, 3, 4, 5)
        self.assertEqual(timestamped_name("my report/../x y.md", now), "20260102_030405_x_y.md")
        self.assertEqual(timestamped_name("///", now), "20260102_030405_result")

    def test_write_creates_folder_and_writes_text_and_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "output"
            now = datetime(2026, 1, 2, 3, 4, 5)
            p = write_output("r.txt", "hello", out, now)
            self.assertEqual(p.name, "20260102_030405_r.txt")
            self.assertEqual(p.read_text(), "hello")
            q = write_output("b.bin", b"\x00\x01", out, now)
            self.assertEqual(q.read_bytes(), b"\x00\x01")


if __name__ == "__main__":
    unittest.main()
