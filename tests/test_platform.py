from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from support import loop
from loop_platform import process_options, terminate_tree


class PlatformTests(unittest.TestCase):
    def test_timeout_cleanup_stops_descendant_writes(self):
        with tempfile.TemporaryDirectory() as temp:
            heartbeat = Path(temp) / "heartbeat"
            child = "import pathlib,signal,sys,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); p=pathlib.Path(sys.argv[1]);\nwhile True: p.write_text(str(time.time_ns())); time.sleep(.05)"
            parent = "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',sys.argv[1],sys.argv[2]]); time.sleep(30)"
            process = subprocess.Popen([sys.executable, "-c", parent, child, str(heartbeat)], **process_options())
            try:
                deadline = time.monotonic() + 10
                while not heartbeat.exists() and time.monotonic() < deadline:
                    time.sleep(.05)
                self.assertTrue(heartbeat.exists())
            finally:
                terminate_tree(process)
            stamp = heartbeat.read_text()
            time.sleep(.3)
            self.assertEqual(heartbeat.read_text(), stamp)
