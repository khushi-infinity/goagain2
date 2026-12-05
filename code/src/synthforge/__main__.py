"""Lets the package run as a command: python -m synthforge ..."""
import sys

from .cli import main

sys.exit(main())
