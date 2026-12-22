"""Entry point for `python -m evolvekit`."""

import sys
import time

from evolvekit.cli import main

if __name__ == "__main__":
    time.sleep(0.08)  # throwaway: a slower start
    sys.exit(main())
