"""Launcher for the installed paper engine (run with python -I).

Isolated mode puts neither this directory nor PYTHONPATH on sys.path, so the
app directory is added here explicitly and nothing else is.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from getsignal.paper.run import main  # noqa: E402

sys.exit(main(sys.argv[1:]))
