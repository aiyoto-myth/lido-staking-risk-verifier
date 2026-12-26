"""Command-line interface for lido-staking-risk-verifier."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .contracts import DEFAULT_ARCHIVE_RPCS, DEFAULT_PUBLIC_RPCS
from .formatters import format_alert, format_json, format_prometheus, format_table
from .telemetry import RiskThresholds, collect_lido_telemetry


def _parse_block_arg(raw: str) -> str | int:
    val = raw.strip().lower()
    if val in ("latest", "safe", "finalized"):
        return val
    if val.startswith("0x"):
        return int(val, 16)
    return int(val)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lido-risk-verify",
        description=(
            "Zero-dependency, read-only Ethereum Mainnet Lido & V3 stVaults "
            "staking risk verifier (direct JSON-RPC, zero API keys, zero private keys)."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--format",
        choices=("table", "json", "prometheus", "alert"),
        default="table",
        help="Output format (default: table).",
    )
    parser.add_argument(
        "--rpc",
        action="append",
        dest="rpcs",
        help="Custom Ethereum Mainnet JSON-RPC URL (can be passed multiple times for failover & dual-RPC check).",
    )
    parser.add_argument(
        "--archive-rpc",
        action="append",
        dest="archive_rpcs",
        help="Custom archive-capable Ethereum Mainnet JSON-RPC URL for 24h/7d APR lookback.",
    )
    parser.add_argument(
        "--block",
        default="latest",
        help="Block number or tag (latest, safe, finalized, integer, or 0x hex). Default: latest.",
    )
    parser.add_argument(
        "--no-cross-check",
        action="store_true",
        help="Disable dual-RPC pinned-block cross-verification.",
    )
    parser.add_argument(
        "--no-apr",
        action="store_true",
        help="Skip historical 24h/7d archive eth_call APR calculation.",
    )
    parser.add_argument(
        "--wq-warn-eth",
        type=float,
        default=300_000.0,
        help="Warning threshold for unfinalized Withdrawal Queue ETH (default: 300000).",
    )
    parser.add_argument(
        "--wq-crit-eth",
        type=float,
        default=500_000.0,
        help="Critical threshold for unfinalized Withdrawal Queue ETH (default: 500000).",
    )
    parser.add_argument(
        "--ext-cap-warn-pct",
        type=float,
        default=80.0,
        help="Warning threshold for Lido V3 stVaults external share cap utilization %% (default: 80).",
    )
    parser.add_argument(
        "--ext-cap-crit-pct",
        type=float,
        default=95.0,
        help="Critical threshold for Lido V3 stVaults external share cap utilization %% (default: 95).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=15.0,
        help="HTTP timeout per JSON-RPC request in seconds (default: 15.0).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional file path to write output instead of stdout.",
    )
    parser.add_argument(
        "--strict-exit",
        action="store_true",
        help="Exit with risk code (0=OK, 1=WARN, 2=CRITICAL) even in table/json/prometheus modes.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    rpcs = tuple(args.rpcs) if args.rpcs else DEFAULT_PUBLIC_RPCS
    archive_rpcs = tuple(args.archive_rpcs) if args.archive_rpcs else DEFAULT_ARCHIVE_RPCS
    thresholds = RiskThresholds(
        wq_backlog_warn_eth=args.wq_warn_eth,
        wq_backlog_critical_eth=args.wq_crit_eth,
        external_cap_warn_pct=args.ext_cap_warn_pct,
        external_cap_critical_pct=args.ext_cap_crit_pct,
    )

    try:
        snapshot = collect_lido_telemetry(
            rpc_urls=rpcs,
            archive_rpc_urls=archive_rpcs,
            block_tag=_parse_block_arg(args.block),
            cross_check_rpc=not args.no_cross_check,
            include_apr=not args.no_apr,
            thresholds=thresholds,
            timeout_seconds=args.timeout,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 3

    if args.format == "json":
        rendered = format_json(snapshot)
    elif args.format == "prometheus":
        rendered = format_prometheus(snapshot)
    elif args.format == "alert":
        rendered = format_alert(snapshot)
    else:
        rendered = format_table(snapshot)

    if args.output is not None:
        args.output.write_text(rendered + ("" if rendered.endswith("\n") else "\n"), encoding="utf-8")
    else:
        print(rendered)

    if args.format == "alert" or args.strict_exit:
        return int(snapshot["risk_summary"]["exit_code"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
