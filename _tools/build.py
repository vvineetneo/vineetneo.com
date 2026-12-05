#!/usr/bin/env python3
"""Build the blog: python3 _tools/build.py [--drafts] [--check]. See _tools/README.md."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from blog.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
