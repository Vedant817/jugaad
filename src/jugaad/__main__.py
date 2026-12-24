"""Allow ``python -m jugaad`` to run the CLI."""
from .cli import main

raise SystemExit(main())
