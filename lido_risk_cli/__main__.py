"""Allow `python3 -m lido_risk_cli` execution."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
