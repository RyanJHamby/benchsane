"""`python3 -m benchsane`: the same CLI, for runs from a source checkout (PYTHONPATH=src) with nothing installed."""
import sys

from .cli import main

sys.exit(main())
