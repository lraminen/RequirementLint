"""Allow `python -m requirementlint` to run the offline CLI."""

from contextlib import suppress
import sys

try:
    from .cli import main
except Exception as error:
    # Dependency failures happen before the CLI can handle them itself.
    print(f"error: {str(error) or type(error).__name__}", file=sys.stderr)
    sys.exit(2)

status = main()
if status == 2:
    # A failed buffered write must not be retried at shutdown, which can
    # replace the tool error with Python's exit status 120.
    with suppress(OSError):
        sys.stdout.close()
sys.exit(status)
