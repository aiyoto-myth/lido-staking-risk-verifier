"""Output formatters for JSON, Prometheus/OpenMetrics, Alert reports, and terminal tables."""

from __future__ import annotations

import json
from typing import Any


def _prom_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def format_json(snapshot: dict[str, Any], indent: int = 2) -> str:
    return json.dumps(snapshot, indent=indent, sort_keys=False)


def format_prometheus(snapshot: dict[str, Any]) -> str:
    """Render Prometheus / OpenMetrics exposition text format."""
    steth = snapshot["steth"]
    wsteth = snapshot["wsteth"]
    wq = snapshot["withdrawal_queue"]
    sr = snapshot["staking_router"]
    stvaults = snapshot["stvaults"]
    apr = snapshot["implied_apr"]
    inv = snapshot["invariants"]
    risk = snapshot["risk_summary"]
    cross = snapshot["rpc_cross_check"]

    lines: list[str] = [
        "# HELP lido_block_number Pinned Ethereum Mainnet block number for this telemetry reading.",
        "# TYPE lido_block_number gauge",
        f"lido_block_number {snapshot['block_number']}",
        "# HELP lido_block_timestamp_seconds Unix timestamp of the pinned Ethereum Mainnet block.",
        "# TYPE lido_block_timestamp_seconds gauge",
        f"lido_block_timestamp_seconds {snapshot['block_timestamp']}",
        "# HELP lido_steth_total_pooled_ether Total ETH pooled in Lido stETH contract.",
        "# TYPE lido_steth_total_pooled_ether gauge",
        f"lido_steth_total_pooled_ether {steth['total_pooled_ether_eth']}",
        "# HELP lido_steth_total_shares Total stETH shares outstanding.",
        "# TYPE lido_steth_total_shares gauge",
        f"lido_steth_total_shares {steth['total_shares']}",
        "# HELP lido_steth_buffered_ether Buffered ETH currently held in Lido contract.",
        "# TYPE lido_steth_buffered_ether gauge",
        f"lido_steth_buffered_ether {steth['buffered_ether_eth']}",
        "# HELP lido_steth_staking_paused Whether stETH staking is paused (1=paused, 0=active).",
        "# TYPE lido_steth_staking_paused gauge",
        f"lido_steth_staking_paused {1 if steth['is_staking_paused'] else 0}",
        "# HELP lido_steth_stopped Whether stETH contract is stopped (1=stopped, 0=running).",
        "# TYPE lido_steth_stopped gauge",
        f"lido_steth_stopped {1 if steth['is_stopped'] else 0}",
        "# HELP lido_wsteth_steth_per_token Exchange rate of stETH per 1 wstETH.",
        "# TYPE lido_wsteth_steth_per_token gauge",
        f"lido_wsteth_steth_per_token {wsteth['steth_per_token']}",
        "# HELP lido_wsteth_tokens_per_steth Exchange rate of wstETH per 1 stETH.",
        "# TYPE lido_wsteth_tokens_per_steth gauge",
        f"lido_wsteth_tokens_per_steth {wsteth['tokens_per_steth']}",
        "# HELP lido_wsteth_total_supply Total wstETH token supply.",
        "# TYPE lido_wsteth_total_supply gauge",
        f"lido_wsteth_total_supply {wsteth['total_supply']}",
        "# HELP lido_wq_bunker_mode_active Whether WithdrawalQueue bunker mode is active (1=active, 0=normal).",
        "# TYPE lido_wq_bunker_mode_active gauge",
        f"lido_wq_bunker_mode_active {1 if wq['is_bunker_mode_active'] else 0}",
        "# HELP lido_wq_paused Whether WithdrawalQueue is paused (1=paused, 0=active).",
        "# TYPE lido_wq_paused gauge",
        f"lido_wq_paused {1 if wq['is_paused'] else 0}",
        "# HELP lido_wq_unfinalized_eth Unfinalized stETH backlog in the Withdrawal Queue (ETH).",
        "# TYPE lido_wq_unfinalized_eth gauge",
        f"lido_wq_unfinalized_eth {wq['unfinalized_steth_eth']}",
        "# HELP lido_wq_unfinalized_requests Number of unfinalized withdrawal requests.",
        "# TYPE lido_wq_unfinalized_requests gauge",
        f"lido_wq_unfinalized_requests {wq['unfinalized_request_number']}",
        "# HELP lido_wq_locked_eth ETH locked in WithdrawalQueue awaiting user claim.",
        "# TYPE lido_wq_locked_eth gauge",
        f"lido_wq_locked_eth {wq['locked_ether_eth']}",
        "# HELP lido_staking_router_total_active_validators Total active validators across all Lido modules.",
        "# TYPE lido_staking_router_total_active_validators gauge",
        f"lido_staking_router_total_active_validators {sr['total_active_validators']}",
        "# HELP lido_staking_router_total_fee_pct Total protocol staking fee percentage.",
        "# TYPE lido_staking_router_total_fee_pct gauge",
        f"lido_staking_router_total_fee_pct {sr['total_fee_pct']}",
        "# HELP lido_staking_module_active_validators Active validators per StakingRouter module.",
        "# TYPE lido_staking_module_active_validators gauge",
    ]
    for mod in sr["modules"]:
        name = _prom_escape(str(mod["name"]))
        lines.append(
            f'lido_staking_module_active_validators{{module_id="{mod["id"]}",module_name="{name}"}} '
            f"{mod['active_validators']}"
        )

    lines.extend(
        [
            "# HELP lido_staking_module_status StakingRouter module status (0=Active, 1=DepositsPaused, 2=Stopped).",
            "# TYPE lido_staking_module_status gauge",
        ]
    )
    for mod in sr["modules"]:
        name = _prom_escape(str(mod["name"]))
        lines.append(
            f'lido_staking_module_status{{module_id="{mod["id"]}",module_name="{name}"}} {mod["status"]}'
        )

    apr_24h = apr.get("window_24h", {})
    apr_7d = apr.get("window_7d", {})
    if apr_24h.get("verified") or apr_7d.get("verified"):
        lines.extend(
            [
                "# HELP lido_steth_implied_apr_pct Realized on-chain annualized stETH/wstETH APR (%).",
                "# TYPE lido_steth_implied_apr_pct gauge",
            ]
        )
        if apr_24h.get("verified") and apr_24h.get("apr_pct") is not None:
            lines.append(f'lido_steth_implied_apr_pct{{window="24h"}} {apr_24h["apr_pct"]}')
        if apr_7d.get("verified") and apr_7d.get("apr_pct") is not None:
            lines.append(f'lido_steth_implied_apr_pct{{window="7d"}} {apr_7d["apr_pct"]}')

    if stvaults.get("available"):
        lines.extend(
            [
                "# HELP lido_stvaults_external_ether Total ETH backed by Lido V3 stVaults.",
                "# TYPE lido_stvaults_external_ether gauge",
                f"lido_stvaults_external_ether {stvaults['external_ether_eth']}",
                "# HELP lido_stvaults_external_ratio_bp Current stVaults external share ratio in basis points.",
                "# TYPE lido_stvaults_external_ratio_bp gauge",
                f"lido_stvaults_external_ratio_bp {stvaults['external_ratio_bp']}",
                "# HELP lido_stvaults_external_cap_utilization_pct Utilization % of stVaults maxExternalRatioBP.",
                "# TYPE lido_stvaults_external_cap_utilization_pct gauge",
                f"lido_stvaults_external_cap_utilization_pct {stvaults['external_cap_utilization_pct']}",
            ]
        )
        if "vaults_count" in stvaults:
            lines.extend(
                [
                    "# HELP lido_stvaults_vaults_count Number of registered stVaults in VaultHub.",
                    "# TYPE lido_stvaults_vaults_count gauge",
                    f"lido_stvaults_vaults_count {stvaults['vaults_count']}",
                ]
            )
        if "bad_debt_to_internalize_eth" in stvaults:
            lines.extend(
                [
                    "# HELP lido_stvaults_bad_debt_eth VaultHub badDebtToInternalize in ETH.",
                    "# TYPE lido_stvaults_bad_debt_eth gauge",
                    f"lido_stvaults_bad_debt_eth {stvaults['bad_debt_to_internalize_eth']}",
                ]
            )

    lines.extend(
        [
            "# HELP lido_invariants_all_passed Whether all on-chain protocol invariants passed (1=pass, 0=fail).",
            "# TYPE lido_invariants_all_passed gauge",
            f"lido_invariants_all_passed {1 if inv['all_passed'] else 0}",
            "# HELP lido_rpc_cross_check_agreed Whether dual-RPC pinned-block cross-check agreed (1=agreed, 0=disagreed/unperformed).",
            "# TYPE lido_rpc_cross_check_agreed gauge",
            f"lido_rpc_cross_check_agreed {1 if cross.get('agreed') else 0}",
            "# HELP lido_risk_status_code Overall risk status exit code (0=OK, 1=WARN, 2=CRITICAL).",
            "# TYPE lido_risk_status_code gauge",
            f"lido_risk_status_code {risk['exit_code']}",
        ]
    )
    return "\n".join(lines) + "\n"


def format_alert(snapshot: dict[str, Any]) -> str:
    """Render concise alert report suitable for cron, CI gates, or PagerDuty/Telegram webhooks."""
    risk = snapshot["risk_summary"]
    wq = snapshot["withdrawal_queue"]
    wsteth = snapshot["wsteth"]
    apr_7d = snapshot["implied_apr"].get("window_7d", {})
    inv = snapshot["invariants"]
    cross = snapshot["rpc_cross_check"]

    apr_str = f"{apr_7d['apr_pct']:.3f}%" if apr_7d.get("verified") else "UNVERIFIED"
    cross_str = (
        f"AGREED ({cross['primary_rpc']} == {cross['secondary_rpc']})"
        if cross.get("performed") and cross.get("agreed")
        else ("DISAGREED" if cross.get("performed") else "SKIPPED")
    )

    lines = [
        f"[{risk['status']}] Lido Mainnet Risk Check | block={snapshot['block_number']} ({snapshot['block_timestamp_utc']})",
        f"  stETH/wstETH={wsteth['steth_per_token']:.8f} | 7d_APR={apr_str} | WQ_unfinalized={wq['unfinalized_steth_eth']:,.2f} ETH ({wq['unfinalized_request_number']} reqs) | bunker={wq['is_bunker_mode_active']}",
        f"  Invariants={inv['passed_count']}/{inv['total_count']} PASS | DualRPC={cross_str}",
    ]
    if not risk["alerts"]:
        lines.append("  Alerts: NONE (all thresholds nominal)")
    else:
        for alert in risk["alerts"]:
            lines.append(
                f"  - [{alert['severity']}] {alert['code']}: {alert['message']} "
                f"(value={alert['value']}, threshold={alert['threshold']})"
            )
    return "\n".join(lines)


def format_table(snapshot: dict[str, Any]) -> str:
    """Render a clean human-readable terminal report."""
    steth = snapshot["steth"]
    wsteth = snapshot["wsteth"]
    wq = snapshot["withdrawal_queue"]
    sr = snapshot["staking_router"]
    stvaults = snapshot["stvaults"]
    apr = snapshot["implied_apr"]
    inv = snapshot["invariants"]
    risk = snapshot["risk_summary"]
    cross = snapshot["rpc_cross_check"]

    apr_24 = apr.get("window_24h", {})
    apr_7 = apr.get("window_7d", {})
    apr_24_s = f"{apr_24['apr_pct']:.4f}%" if apr_24.get("verified") else "UNVERIFIED"
    apr_7_s = f"{apr_7['apr_pct']:.4f}%" if apr_7.get("verified") else "UNVERIFIED"

    lines = [
        "=" * 78,
        f"LIDO STAKING RISK VERIFIER  |  Status: {risk['status']}  |  Block #{snapshot['block_number']}",
        f"Block UTC: {snapshot['block_timestamp_utc']}  |  Primary RPC: {snapshot['primary_rpc']} ({snapshot['transport_mode']})",
        "=" * 78,
        "[Core stETH / wstETH]",
        f"  Total Pooled ETH : {steth['total_pooled_ether_eth']:>14,.4f} ETH   (Total Shares: {steth['total_shares']:,.4f})",
        f"  Buffered ETH     : {steth['buffered_ether_eth']:>14,.4f} ETH   (Stake Limit:  {steth['current_stake_limit_eth']:,.2f} / {steth['max_stake_limit_eth']:,.2f} ETH)",
        f"  stETH / wstETH   : {wsteth['steth_per_token']:>14.8f}       (wstETH / stETH: {wsteth['tokens_per_steth']:.8f})",
        f"  Implied APR      : 24h={apr_24_s}  |  7d={apr_7_s}  (live on-chain archive)",
        "",
        "[Withdrawal Queue ERC721]",
        f"  Bunker Mode      : {wq['is_bunker_mode_active']}   |  Paused: {wq['is_paused']}",
        f"  Unfinalized ETH  : {wq['unfinalized_steth_eth']:>14,.4f} ETH   ({wq['unfinalized_pct_of_tvl']:.3f}% of TVL, {wq['unfinalized_request_number']} requests)",
        f"  Locked ETH       : {wq['locked_ether_eth']:>14,.4f} ETH   (Request IDs: {wq['last_finalized_request_id']} -> {wq['last_request_id']})",
        "",
        f"[StakingRouter — {sr['modules_count']} Modules | Total Active Validators: {sr['total_active_validators']:,} | Protocol Fee: {sr['total_fee_pct']:.2f}%]",
    ]
    for mod in sr["modules"]:
        lines.append(
            f"  #{mod['id']} {mod['name']:<24s} status={mod['status_label']:<14s} "
            f"active={mod['active_validators']:>7,} ({mod['active_share_pct']:>6.2f}%)  "
            f"depositable={mod['depositable_validators']:>6,}  shareCap={mod['stake_share_limit_bp']/100:>6.2f}%"
        )

    if stvaults.get("available"):
        lines.extend(
            [
                "",
                "[Lido V3 stVaults / VaultHub]",
                f"  Vaults Count     : {stvaults.get('vaults_count', 'N/A')}   |  VaultHub Paused: {stvaults.get('vaulthub_is_paused', 'N/A')}  |  Bad Debt: {stvaults.get('bad_debt_to_internalize_eth', 0.0):.6f} ETH",
                f"  External ETH     : {stvaults['external_ether_eth']:>14,.4f} ETH   (External Ratio: {stvaults['external_ratio_bp']:.2f} bp / {stvaults['max_external_ratio_bp']} bp cap = {stvaults['external_cap_utilization_pct']:.2f}%)",
            ]
        )

    lines.extend(
        [
            "",
            f"[Invariants: {inv['passed_count']}/{inv['total_count']} PASSED]",
        ]
    )
    for chk in inv["checks"]:
        mark = "PASS" if chk["passed"] else "FAIL"
        lines.append(f"  [{mark}] {chk['name']}: {chk['detail']}")

    lines.append("")
    if cross.get("performed"):
        lines.append(
            f"[Dual-RPC Cross-Check] agreed={cross['agreed']} at block #{cross['block_number']} "
            f"({cross['primary_rpc']} vs {cross['secondary_rpc']})"
        )
    else:
        lines.append("[Dual-RPC Cross-Check] skipped or unavailable")

    lines.append(f"[Alerts: {risk['alert_count']} total | critical={risk['critical_count']} | warn={risk['warn_count']}]")
    for alert in risk["alerts"]:
        lines.append(f"  [{alert['severity']}] {alert['code']}: {alert['message']}")
    lines.append("=" * 78)
    return "\n".join(lines)
