"""Execute model and callback tests in temporary directories, not demo data."""
import argparse
import subprocess
import sys
from pathlib import Path
import unittest
import test_full
parser = argparse.ArgumentParser()
parser.add_argument("--live-gui", action="store_true")
args = parser.parse_args()
names = unittest.defaultTestLoader.getTestCaseNames(test_full.Tests)
suite = unittest.TestSuite(test_full.Tests(n) for n in names
                           if n != "test_gui" or args.live_gui)
result = unittest.TextTestRunner(verbosity=2).run(suite)
if not result.wasSuccessful():
    sys.exit(1)
subprocess.run([sys.executable, str(Path(__file__).with_name("gui_stub.py"))], check=True)
