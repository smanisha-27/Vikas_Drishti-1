"""Run the project's original script-style checks as part of pytest."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("script", ["test_ngo_viewer_permissions.py", "test_groq.py", "test_automatic.py"])
def test_original_script(script):
    run = subprocess.run([sys.executable, str(ROOT / "tests" / script)], cwd=ROOT,
                         capture_output=True, text=True, timeout=900)
    assert run.returncode == 0, run.stdout[-3000:] + run.stderr[-3000:]
