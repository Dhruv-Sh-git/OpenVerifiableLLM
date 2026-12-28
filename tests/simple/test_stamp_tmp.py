"""stamp.py when two writers stamp the same entry at the same time (#500)."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "simple"))
import stamp  # noqa: E402

GOOD = b"\x30\x0a\x30\x03\x02\x01\x00\x30\x03\x02\x01\x03"  # TimeStampResp: PKIStatus 0 (granted), then a token
DAMAGED = GOOD[:4]  # cut off before the status


class TwoWritersTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        for patch in (mock.patch.dict(stamp.TSA, {"freetsa": "https://tsa.invalid"}, clear=True),
                      mock.patch.object(stamp.time, "sleep"), mock.patch("builtins.print")):
            patch.start()
            self.addCleanup(patch.stop)

    def files(self):
        return {p.name: p.read_bytes() for p in (self.run_dir / "timestamps").iterdir()}

    def stamp(self, *replies):
        """Stamp entry 0 with these replies, in order; returns how many requests were made."""
        with mock.patch.object(stamp.urllib.request, "urlopen") as ask:
            ask.return_value.read.side_effect = replies
            stamp.stamp_entry(self.run_dir, {"index": 0})
        return ask.call_count

    def stamp_twice(self, *replies):
        """Like stamp(), with a whole second stamp_entry between the first one's write and rename."""
        write, calls = Path.write_bytes, []

        def write_then_let_another_writer_run(path, data):
            size = write(path, data)
            calls.append(path.name)
            if len(calls) == 1:
                stamp.stamp_entry(self.run_dir, {"index": 0})
            return size

        with mock.patch.object(Path, "write_bytes", write_then_let_another_writer_run):
            return self.stamp(*replies)

    def test_two_honest_writers_do_not_share_a_temporary_file(self):
        self.assertEqual(self.stamp_twice(GOOD, GOOD, GOOD), 2)  # a third request means a rename failed
        self.assertEqual(self.files(), {"entry-00000.freetsa.tsr": GOOD})

    def test_a_second_writer_with_a_damaged_reply_does_not_disturb_the_first(self):
        self.assertEqual(self.stamp_twice(GOOD, DAMAGED, DAMAGED, DAMAGED), 4)
        self.assertEqual(self.files(), {"entry-00000.freetsa.tsr": GOOD})

    def test_a_damaged_reply_leaves_no_file(self):
        self.assertEqual(self.stamp(DAMAGED, DAMAGED, DAMAGED), 3)
        self.assertEqual(self.files(), {})

    def test_a_failed_rename_leaves_no_temporary_file(self):
        with mock.patch.object(Path, "replace", side_effect=OSError("disk full")):
            self.assertEqual(self.stamp(GOOD, GOOD, GOOD), 3)
        self.assertEqual(self.files(), {})


if __name__ == "__main__":
    unittest.main()
