"""Allow `python -m requirementlint` to run the offline CLI."""

import sys

from .cli import main

sys.exit(main())
