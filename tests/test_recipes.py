"""docs/recipes/ shows exactly what `benchsane init-ci` writes: the pages regenerate byte for byte."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_recipe_pages_match_init_ci():
    r = subprocess.run([sys.executable, str(ROOT / "scripts/gen_recipes.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
