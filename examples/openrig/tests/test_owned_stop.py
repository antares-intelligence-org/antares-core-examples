"""Synthetic Linux process identity controls. Standard library only."""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

HELPER = pathlib.Path(__file__).resolve().parents[1] / 'scripts/process_identity.py'

def run(*args):
    return subprocess.run([sys.executable, str(HELPER), *map(str,args)], capture_output=True, text=True)

class OwnedStopTest(unittest.TestCase):
    def test_stale_receipts_refuse_signal_and_valid_receipt_stops(self):
        with tempfile.TemporaryDirectory() as d:
            child = subprocess.Popen(['sleep','45'])
            path = pathlib.Path(d)/'pid'
            try:
                path.write_text(str(child.pid))
                self.assertEqual(run('stop',path).returncode,2)
                self.assertIsNone(child.poll())
                self.assertTrue(path.exists())
                path.unlink()
                self.assertEqual(run('record',path,child.pid).returncode,0)
                good = path.read_text()
                stale = json.loads(good)
                stale['startTicks'] += 1
                path.write_text(json.dumps(stale))
                self.assertEqual(run('stop',path).returncode,2)
                self.assertIsNone(child.poll())
                self.assertTrue(path.exists())
                path.write_text(good)
                self.assertEqual(run('stop',path).returncode,0)
                self.assertEqual(child.wait(timeout=2),-15)
                self.assertFalse(path.exists())
            finally:
                if child.poll() is None:
                    child.terminate()
                    child.wait(timeout=3)

if __name__=='__main__':
    unittest.main()
