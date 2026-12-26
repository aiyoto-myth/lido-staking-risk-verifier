"""Core Lido Mainnet + V3 stVaults telemetry collector, invariant verifier, and risk alert engine."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Sequence

from .abi import (
    Call3,
    decode_address,
    decode_bool,
    decode_staking_modules,
    decode_uint256,
    decode_uint256_array,
    encode_call,
)
from .contracts import (
    BLOCKS_PER_DAY,
    BLOCKS_PER_WEEK,
    CHAIN_ID_MAINNET,
    DEFAULT_ARCHIVE_RPCS,
    DEFAULT_PUBLIC_RPCS,
    LIDO_LOCATOR_ADDRESS,
    SECONDS_PER_YEAR,
    STAKING_MODULE_STATUS,
    STAKING_ROUTER_ADDRESS,
    STETH_ADDRESS,
    UINT256_MAX,
    WEI_PER_ETH,
    WITHDRAWAL_QUEUE_ADDRESS,
    WSTETH_ADDRESS,
)
from .rpc import EthRpcClient, RpcError


@dataclass(frozen=True)
class RiskThresholds:
    """Configurable alert thresholds for Lido Mainnet risk telemetry."""

    wq_backlog_warn_eth: float = 300_000.0
    wq_backlog_critical_eth: float = 500_000.0
    external_cap_warn_pct: float = 80.0
    external_cap_critical_pct: float = 95.0
    apr_min_warn_pct: float = 1.0
    apr_max_warn_pct: float = 12.0


@dataclass(frozen=True)
class InvariantCheck:
    name: str
    passed: bool
    expected: str
    actual: str
    detail: str


@dataclass(frozen=True)
class AlertItem:
    severity: str  # "WARN" | "CRITICAL"
    code: str
    message: str
    metric: str
    value: Any
    threshold: Any


def compute_implied_apr_pct(
    current_rate_wei: int,
    previous_rate_wei: int,
    elapsed_seconds: int,
) -> float:
    """Compute annualized implied APR (%) from two wstETH/stETH exchange rate readings."""
    if previous_rate_wei <= 0:
        raise ValueError("previous_rate_wei must be positive")
    if elapsed_seconds <= 0:
        raise ValueError("elapsed_seconds must be positive")
    ratio = current_rate_wei / previous_rate_wei
    return (ratio - 1.0) * (SECONDS_PER_YEAR / float(elapsed_seconds)) * 100.0


def evaluate_invariants(snapshot: dict[str, Any]) -> list[InvariantCheck]:
    """Run deterministic exact-integer protocol invariant checks on a snapshot."""
    steth = snapshot["steth"]
    wsteth = snapshot["wsteth"]
    wq = snapshot["withdrawal_queue"]
    wiring = snapshot["contract_wiring"]
    stvaults = snapshot["stvaults"]

    total_pooled = int(steth["total_pooled_ether_wei"])
    total_shares = int(steth["total_shares_wei"])
    total_supply = int(steth["total_supply_wei"])
    pooled_per_share = int(steth["pooled_eth_per_1e18_shares_wei"])
    steth_per_wsteth = int(wsteth["steth_per_token_wei"])

    # Exact integer formula used on-chain by StETH.getPooledEthByShares(1e18)
    expected_rate = (total_pooled * WEI_PER_ETH) // total_shares if total_shares > 0 else 0
    rate_diff = abs(steth_per_wsteth - expected_rate)
    method_diff = abs(steth_per_wsteth - pooled_per_share)

    checks: list[InvariantCheck] = [
        InvariantCheck(
            name="steth_supply_equals_pooled_eth",
            passed=(total_supply == total_pooled and total_pooled > 0 and total_shares > 0),
            expected=str(total_pooled),
            actual=str(total_supply),
            detail=f"totalSupply - getTotalPooledEther = {total_supply - total_pooled} wei",
        ),
        InvariantCheck(
            name="wsteth_rate_matches_share_ratio",
            passed=(rate_diff <= 1 and method_diff == 0),
            expected=str(expected_rate),
            actual=str(steth_per_wsteth),
            detail=(
                f"|wstETH.stEthPerToken() - floor(totalPooled*1e18/totalShares)| = {rate_diff} wei; "
                f"|wstETH.stEthPerToken() - stETH.getPooledEthByShares(1e18)| = {method_diff} wei"
            ),
        ),
        InvariantCheck(
            name="wsteth_points_to_canonical_steth",
            passed=(str(wiring["wsteth_steth_address"]).lower() == STETH_ADDRESS.lower()),
            expected=STETH_ADDRESS.lower(),
            actual=str(wiring["wsteth_steth_address"]).lower(),
            detail="wstETH.stETH() matches canonical Ethereum Mainnet stETH proxy",
        ),
        InvariantCheck(
            name="locator_wiring_matches_canonical",
            passed=(
                str(wiring["steth_locator_address"]).lower() == LIDO_LOCATOR_ADDRESS.lower()
                and str(wiring["locator_staking_router"]).lower() == STAKING_ROUTER_ADDRESS.lower()
                and str(wiring["locator_withdrawal_queue"]).lower() == WITHDRAWAL_QUEUE_ADDRESS.lower()
            ),
            expected=f"SR={STAKING_ROUTER_ADDRESS.lower()}, WQ={WITHDRAWAL_QUEUE_ADDRESS.lower()}",
            actual=(
                f"locator={str(wiring['steth_locator_address']).lower()}, "
                f"SR={str(wiring['locator_staking_router']).lower()}, "
                f"WQ={str(wiring['locator_withdrawal_queue']).lower()}"
            ),
            detail="LidoLocator resolves canonical StakingRouter and WithdrawalQueueERC721",
        ),
        InvariantCheck(
            name="wq_request_counter_consistent",
            passed=(
                int(wq["last_request_id"]) - int(wq["last_finalized_request_id"])
                == int(wq["unfinalized_request_number"])
            ),
            expected=str(int(wq["last_request_id"]) - int(wq["last_finalized_request_id"])),
            actual=str(int(wq["unfinalized_request_number"])),
            detail="getLastRequestId() - getLastFinalizedRequestId() == unfinalizedRequestNumber()",
        ),
    ]

    if stvaults.get("available"):
        ext_shares = int(stvaults["external_shares_wei"])
        max_ext_bp = int(stvaults["max_external_ratio_bp"])
        actual_ext_bp = (ext_shares * 10_000) // total_shares if total_shares > 0 else 0
        checks.append(
            InvariantCheck(
                name="stvaults_external_ratio_within_cap",
                passed=(actual_ext_bp <= max_ext_bp),
                expected=f"<= {max_ext_bp} bp",
                actual=f"{actual_ext_bp} bp",
                detail="Lido V3 stVaults external shares ratio vs getMaxExternalRatioBP()",
            )
        )
        if stvaults.get("vaulthub_lido_address"):
            checks.append(
                InvariantCheck(
                    name="vaulthub_points_to_canonical_steth",
                    passed=(str(stvaults["vaulthub_lido_address"]).lower() == STETH_ADDRESS.lower()),
                    expected=STETH_ADDRESS.lower(),
                    actual=str(stvaults["vaulthub_lido_address"]).lower(),
                    detail="VaultHub.LIDO() points to canonical stETH contract",
                )
            )
            bad_debt = int(stvaults["bad_debt_to_internalize_wei"])
            checks.append(
                InvariantCheck(
                    name="vaulthub_zero_bad_debt",
                    passed=(bad_debt == 0),
                    expected="0 wei",
                    actual=f"{bad_debt} wei",
                    detail="VaultHub.badDebtToInternalize() == 0",
                )
            )

    return checks


def evaluate_alerts(
    snapshot: dict[str, Any],
    invariants: Sequence[InvariantCheck],
    thresholds: RiskThresholds = RiskThresholds(),
) -> list[AlertItem]:
    """Evaluate deterministic WARN and CRITICAL operational risk alerts."""
    alerts: list[AlertItem] = []
    steth = snapshot["steth"]
    wq = snapshot["withdrawal_queue"]
    sr = snapshot["staking_router"]
    stvaults = snapshot["stvaults"]
    apr = snapshot["implied_apr"]
    cross = snapshot["rpc_cross_check"]

    if wq["is_bunker_mode_active"]:
        alerts.append(
            AlertItem(
                severity="CRITICAL",
                code="WQ_BUNKER_MODE_ACTIVE",
                message="Lido WithdrawalQueue is in BUNKER MODE (withdrawals delayed due to negative rebase / slashing).",
                metric="withdrawal_queue.is_bunker_mode_active",
                value=True,
                threshold=False,
            )
        )

    if wq["is_paused"]:
        alerts.append(
            AlertItem(
                severity="CRITICAL",
                code="WQ_PAUSED",
                message="Lido WithdrawalQueueERC721 is paused.",
                metric="withdrawal_queue.is_paused",
                value=True,
                threshold=False,
            )
        )

    if steth["is_stopped"]:
        alerts.append(
            AlertItem(
                severity="CRITICAL",
                code="STETH_PROTOCOL_STOPPED",
                message="Lido stETH contract reports isStopped() == true.",
                metric="steth.is_stopped",
                value=True,
                threshold=False,
            )
        )

    if steth["is_staking_paused"]:
        alerts.append(
            AlertItem(
                severity="WARN",
                code="STETH_STAKING_PAUSED",
                message="Lido stETH staking submissions are currently paused.",
                metric="steth.is_staking_paused",
                value=True,
                threshold=False,
            )
        )

    unfin_eth = float(wq["unfinalized_steth_eth"])
    if unfin_eth >= thresholds.wq_backlog_critical_eth:
        alerts.append(
            AlertItem(
                severity="CRITICAL",
                code="WQ_BACKLOG_CRITICAL",
                message=f"Withdrawal Queue unfinalized backlog ({unfin_eth:,.2f} ETH) exceeds critical threshold.",
                metric="withdrawal_queue.unfinalized_steth_eth",
                value=round(unfin_eth, 4),
                threshold=thresholds.wq_backlog_critical_eth,
            )
        )
    elif unfin_eth >= thresholds.wq_backlog_warn_eth:
        alerts.append(
            AlertItem(
                severity="WARN",
                code="WQ_BACKLOG_HIGH",
                message=f"Withdrawal Queue unfinalized backlog ({unfin_eth:,.2f} ETH) exceeds warning threshold.",
                metric="withdrawal_queue.unfinalized_steth_eth",
                value=round(unfin_eth, 4),
                threshold=thresholds.wq_backlog_warn_eth,
            )
        )

    for mod in sr["modules"]:
        status_code = int(mod["status"])
        if status_code == 2:
            alerts.append(
                AlertItem(
                    severity="CRITICAL",
                    code=f"STAKING_MODULE_STOPPED_{mod['id']}",
                    message=f"StakingRouter module {mod['id']} ({mod['name']}) is STOPPED.",
                    metric=f"staking_router.module_{mod['id']}.status",
                    value=mod["status_label"],
                    threshold="Active",
                )
            )
        elif status_code == 1:
            alerts.append(
                AlertItem(
                    severity="WARN",
                    code=f"STAKING_MODULE_DEPOSITS_PAUSED_{mod['id']}",
                    message=f"StakingRouter module {mod['id']} ({mod['name']}) has deposits paused.",
                    metric=f"staking_router.module_{mod['id']}.status",
                    value=mod["status_label"],
                    threshold="Active",
                )
            )

    if stvaults.get("available"):
        if stvaults.get("vaulthub_is_paused"):
            alerts.append(
                AlertItem(
                    severity="CRITICAL",
                    code="VAULTHUB_PAUSED",
                    message="Lido V3 VaultHub is paused.",
                    metric="stvaults.vaulthub_is_paused",
                    value=True,
                    threshold=False,
                )
            )
        bad_debt_wei = int(stvaults.get("bad_debt_to_internalize_wei", 0))
        if bad_debt_wei > 0:
            alerts.append(
                AlertItem(
                    severity="CRITICAL",
                    code="VAULTHUB_BAD_DEBT_NONZERO",
                    message=f"Lido V3 VaultHub reports non-zero badDebtToInternalize ({bad_debt_wei / WEI_PER_ETH:.6f} ETH).",
                    metric="stvaults.bad_debt_to_internalize_wei",
                    value=bad_debt_wei,
                    threshold=0,
                )
            )
        cap_util = float(stvaults.get("external_cap_utilization_pct", 0.0))
        if cap_util >= thresholds.external_cap_critical_pct:
            alerts.append(
                AlertItem(
                    severity="CRITICAL",
                    code="STVAULTS_EXTERNAL_CAP_CRITICAL",
                    message=f"Lido V3 stVaults external share cap utilization ({cap_util:.2f}%) exceeds critical threshold.",
                    metric="stvaults.external_cap_utilization_pct",
                    value=round(cap_util, 4),
                    threshold=thresholds.external_cap_critical_pct,
                )
            )
        elif cap_util >= thresholds.external_cap_warn_pct:
            alerts.append(
                AlertItem(
                    severity="WARN",
                    code="STVAULTS_EXTERNAL_CAP_HIGH",
                    message=f"Lido V3 stVaults external share cap utilization ({cap_util:.2f}%) exceeds warning threshold.",
                    metric="stvaults.external_cap_utilization_pct",
                    value=round(cap_util, 4),
                    threshold=thresholds.external_cap_warn_pct,
                )
            )

    apr_7d = apr.get("window_7d", {})
    if apr_7d.get("verified") and apr_7d.get("apr_pct") is not None:
        apr_val = float(apr_7d["apr_pct"])
        if apr_val < thresholds.apr_min_warn_pct or apr_val > thresholds.apr_max_warn_pct:
            alerts.append(
                AlertItem(
                    severity="WARN",
                    code="STETH_APR_OUT_OF_RANGE",
                    message=f"7-day realized stETH/wstETH APR ({apr_val:.4f}%) is outside [{thresholds.apr_min_warn_pct}%, {thresholds.apr_max_warn_pct}%].",
                    metric="implied_apr.window_7d.apr_pct",
                    value=round(apr_val, 4),
                    threshold=f"[{thresholds.apr_min_warn_pct}, {thresholds.apr_max_warn_pct}]",
                )
            )

    for inv in invariants:
        if not inv.passed:
            alerts.append(
                AlertItem(
                    severity="CRITICAL",
                    code=f"INVARIANT_FAILED_{inv.name.upper()}",
                    message=f"Protocol invariant '{inv.name}' failed: expected {inv.expected}, got {inv.actual}.",
                    metric=f"invariants.{inv.name}",
                    value=inv.actual,
                    threshold=inv.expected,
                )
            )

    if cross.get("performed") and not cross.get("agreed"):
        alerts.append(
            AlertItem(
                severity="CRITICAL",
                code="RPC_STATE_DISAGREEMENT",
                message=(
                    f"Dual-RPC cross-check disagreed at block {cross.get('block_number')} between "
                    f"{cross.get('primary_rpc')} and {cross.get('secondary_rpc')}."
                ),
                metric="rpc_cross_check.agreed",
                value=False,
                threshold=True,
            )
        )

    return alerts


def overall_status_from_alerts(alerts: Sequence[AlertItem]) -> tuple[str, int]:
    """Return (status_label, process_exit_code) from alert list."""
    if any(a.severity == "CRITICAL" for a in alerts):
        return "CRITICAL", 2
    if any(a.severity == "WARN" for a in alerts):
        return "WARN", 1
    return "OK", 0


def compare_dual_rpc_readings(
    primary_values: dict[str, Any],
    secondary_values: dict[str, Any],
    primary_rpc: str,
    secondary_rpc: str,
    block_number: int,
) -> dict[str, Any]:
    """Compare two exact pinned-block RPC readings and publish both values on any mismatch."""
    discrepancies: list[dict[str, Any]] = []
    for key in sorted(primary_values.keys()):
        p_val = primary_values[key]
        s_val = secondary_values.get(key)
        if p_val != s_val:
            discrepancies.append(
                {
                    "field": key,
                    "primary_value": p_val,
                    "secondary_value": s_val,
                }
            )
    return {
        "performed": True,
        "agreed": len(discrepancies) == 0,
        "block_number": block_number,
        "primary_rpc": primary_rpc,
        "secondary_rpc": secondary_rpc,
        "checked_fields": sorted(primary_values.keys()),
        "discrepancies": discrepancies,
    }


def _fetch_historical_apr_window(
    archive_client: EthRpcClient,
    current_block: int,
    current_ts: int,
    current_rate_wei: int,
    blocks_back: int,
    label: str,
) -> dict[str, Any]:
    target_block = max(1, current_block - blocks_back)
    errors: list[str] = []
    for ep in archive_client.endpoints:
        try:
            prev_hdr, _ = archive_client.get_block_header(target_block, endpoint=ep)
            raw_rate, _ = archive_client.eth_call(
                WSTETH_ADDRESS,
                encode_call("stEthPerToken()"),
                block_tag=target_block,
                endpoint=ep,
            )
            if len(raw_rate) < 66:
                raise RpcError(f"Empty historical eth_call response on {ep}")
            prev_rate_wei = decode_uint256(raw_rate)
            dt = current_ts - prev_hdr.timestamp
            apr_pct = compute_implied_apr_pct(current_rate_wei, prev_rate_wei, dt)
            return {
                "window": label,
                "verified": True,
                "lookback_blocks": blocks_back,
                "lookback_block": prev_hdr.number,
                "lookback_timestamp": prev_hdr.timestamp,
                "elapsed_seconds": dt,
                "prev_steth_per_token_wei": str(prev_rate_wei),
                "prev_steth_per_token": round(prev_rate_wei / WEI_PER_ETH, 10),
                "apr_pct": round(apr_pct, 6),
                "rpc_endpoint": ep,
            }
        except (RpcError, ValueError) as exc:
            errors.append(f"{ep}: {exc}")

    return {
        "window": label,
        "verified": False,
        "lookback_blocks": blocks_back,
        "lookback_block": target_block,
        "apr_pct": None,
        "error": "; ".join(errors[:3]),
    }


def collect_lido_telemetry(
    rpc_urls: Sequence[str] = DEFAULT_PUBLIC_RPCS,
    archive_rpc_urls: Sequence[str] = DEFAULT_ARCHIVE_RPCS,
    block_tag: str | int = "latest",
    cross_check_rpc: bool = True,
    include_apr: bool = True,
    thresholds: RiskThresholds = RiskThresholds(),
    timeout_seconds: float = 15.0,
) -> dict[str, Any]:
    """Collect live, pinned-block Lido protocol telemetry directly from Ethereum Mainnet."""
    client = EthRpcClient(endpoints=rpc_urls, timeout_seconds=timeout_seconds)

    # 1. Resolve exact block header and confirm Mainnet chainId == 1
    chain_id, primary_rpc = client.get_chain_id()
    if chain_id != CHAIN_ID_MAINNET:
        raise RpcError(f"Expected Ethereum Mainnet (chainId=1), got chainId={chain_id} on {primary_rpc}")

    header, primary_rpc = client.get_block_header(block_tag, endpoint=primary_rpc)
    pinned_block = header.number

    # 2. Primary atomic Multicall3 batch at pinned_block
    core_calls = [
        Call3(STETH_ADDRESS, False, encode_call("getTotalPooledEther()")),          # 0
        Call3(STETH_ADDRESS, False, encode_call("getTotalShares()")),               # 1
        Call3(STETH_ADDRESS, False, encode_call("totalSupply()")),                  # 2
        Call3(STETH_ADDRESS, False, encode_call("getBufferedEther()")),             # 3
        Call3(STETH_ADDRESS, False, encode_call("getPooledEthByShares(uint256)", WEI_PER_ETH)),  # 4
        Call3(STETH_ADDRESS, False, encode_call("isStakingPaused()")),              # 5
        Call3(STETH_ADDRESS, False, encode_call("isStopped()")),                    # 6
        Call3(STETH_ADDRESS, True, encode_call("getCurrentStakeLimit()")),          # 7
        Call3(STETH_ADDRESS, True, encode_call("getStakeLimitFullInfo()")),         # 8
        Call3(STETH_ADDRESS, False, encode_call("getLidoLocator()")),               # 9
        Call3(STETH_ADDRESS, True, encode_call("getExternalShares()")),             # 10 (Lido V3 stVaults)
        Call3(STETH_ADDRESS, True, encode_call("getExternalEther()")),              # 11 (Lido V3 stVaults)
        Call3(STETH_ADDRESS, True, encode_call("getMaxExternalRatioBP()")),         # 12 (Lido V3 stVaults)
        Call3(WSTETH_ADDRESS, False, encode_call("stEthPerToken()")),               # 13
        Call3(WSTETH_ADDRESS, False, encode_call("tokensPerStEth()")),              # 14
        Call3(WSTETH_ADDRESS, False, encode_call("totalSupply()")),                 # 15
        Call3(WSTETH_ADDRESS, False, encode_call("stETH()")),                       # 16
        Call3(WITHDRAWAL_QUEUE_ADDRESS, False, encode_call("isBunkerModeActive()")),        # 17
        Call3(WITHDRAWAL_QUEUE_ADDRESS, False, encode_call("bunkerModeSinceTimestamp()")),  # 18
        Call3(WITHDRAWAL_QUEUE_ADDRESS, False, encode_call("isPaused()")),                  # 19
        Call3(WITHDRAWAL_QUEUE_ADDRESS, False, encode_call("unfinalizedStETH()")),          # 20
        Call3(WITHDRAWAL_QUEUE_ADDRESS, False, encode_call("unfinalizedRequestNumber()")),  # 21
        Call3(WITHDRAWAL_QUEUE_ADDRESS, False, encode_call("getLastRequestId()")),          # 22
        Call3(WITHDRAWAL_QUEUE_ADDRESS, False, encode_call("getLastFinalizedRequestId()")), # 23
        Call3(WITHDRAWAL_QUEUE_ADDRESS, False, encode_call("getLockedEtherAmount()")),      # 24
        Call3(STAKING_ROUTER_ADDRESS, False, encode_call("getStakingModulesCount()")),      # 25
        Call3(STAKING_ROUTER_ADDRESS, False, encode_call("getStakingModuleIds()")),         # 26
        Call3(STAKING_ROUTER_ADDRESS, False, encode_call("getStakingModules()")),           # 27
        Call3(STAKING_ROUTER_ADDRESS, False, encode_call("getTotalFeeE4Precision()")),      # 28
        Call3(LIDO_LOCATOR_ADDRESS, False, encode_call("stakingRouter()")),                 # 29
        Call3(LIDO_LOCATOR_ADDRESS, False, encode_call("withdrawalQueue()")),               # 30
        Call3(LIDO_LOCATOR_ADDRESS, True, encode_call("accountingOracle()")),               # 31
        Call3(LIDO_LOCATOR_ADDRESS, True, encode_call("vaultHub()")),                       # 32
        Call3(LIDO_LOCATOR_ADDRESS, True, encode_call("lazyOracle()")),                     # 33
    ]

    core_res, primary_rpc, transport_mode = client.multicall3(
        core_calls,
        block_tag=pinned_block,
        endpoint=primary_rpc,
    )

    total_pooled_wei = decode_uint256(core_res[0].return_data)
    total_shares_wei = decode_uint256(core_res[1].return_data)
    total_supply_wei = decode_uint256(core_res[2].return_data)
    buffered_eth_wei = decode_uint256(core_res[3].return_data)
    pooled_per_1e18_shares = decode_uint256(core_res[4].return_data)
    is_staking_paused = decode_bool(core_res[5].return_data)
    is_stopped = decode_bool(core_res[6].return_data)
    current_stake_limit_wei = decode_uint256(core_res[7].return_data) if core_res[7].success else 0

    max_stake_limit_wei = 0
    is_stake_limit_set = False
    if core_res[8].success and len(core_res[8].return_data) >= 2 + 64 * 4:
        is_stake_limit_set = decode_bool(core_res[8].return_data, 1)
        max_stake_limit_wei = decode_uint256(core_res[8].return_data, 3)

    steth_locator = decode_address(core_res[9].return_data)

    # Lido V3 stVaults fields on stETH
    has_v3_external = core_res[10].success and core_res[11].success and core_res[12].success
    external_shares_wei = decode_uint256(core_res[10].return_data) if has_v3_external else 0
    external_ether_wei = decode_uint256(core_res[11].return_data) if has_v3_external else 0
    max_external_ratio_bp = decode_uint256(core_res[12].return_data) if has_v3_external else 0

    # wstETH
    steth_per_token_wei = decode_uint256(core_res[13].return_data)
    tokens_per_steth_wei = decode_uint256(core_res[14].return_data)
    wsteth_supply_wei = decode_uint256(core_res[15].return_data)
    wsteth_steth_addr = decode_address(core_res[16].return_data)

    # Withdrawal Queue
    bunker_active = decode_bool(core_res[17].return_data)
    bunker_since_raw = decode_uint256(core_res[18].return_data)
    bunker_since = None if bunker_since_raw == UINT256_MAX else bunker_since_raw
    wq_paused = decode_bool(core_res[19].return_data)
    unfinalized_steth_wei = decode_uint256(core_res[20].return_data)
    unfinalized_req_num = decode_uint256(core_res[21].return_data)
    last_req_id = decode_uint256(core_res[22].return_data)
    last_fin_req_id = decode_uint256(core_res[23].return_data)
    locked_eth_wei = decode_uint256(core_res[24].return_data)

    # StakingRouter
    sr_module_count = decode_uint256(core_res[25].return_data)
    sr_module_ids = decode_uint256_array(core_res[26].return_data)
    sr_modules_meta = decode_staking_modules(core_res[27].return_data)
    sr_total_fee_e4 = decode_uint256(core_res[28].return_data)

    # LidoLocator wiring
    loc_sr = decode_address(core_res[29].return_data)
    loc_wq = decode_address(core_res[30].return_data)
    loc_ao = decode_address(core_res[31].return_data) if core_res[31].success else None
    loc_vaulthub = decode_address(core_res[32].return_data) if core_res[32].success else None
    loc_lazy_oracle = decode_address(core_res[33].return_data) if core_res[33].success else None

    # 3. Secondary atomic Multicall3 batch at the SAME pinned_block: module summaries + VaultHub
    detail_calls: list[Call3] = [
        Call3(
            STAKING_ROUTER_ADDRESS,
            False,
            encode_call("getStakingModuleSummary(uint256)", mid),
        )
        for mid in sr_module_ids
    ]
    vh_start_idx = len(detail_calls)
    if loc_vaulthub:
        detail_calls.extend(
            [
                Call3(loc_vaulthub, True, encode_call("vaultsCount()")),
                Call3(loc_vaulthub, True, encode_call("isPaused()")),
                Call3(loc_vaulthub, True, encode_call("badDebtToInternalize()")),
                Call3(loc_vaulthub, True, encode_call("LIDO()")),
                Call3(loc_vaulthub, True, encode_call("MAX_RELATIVE_SHARE_LIMIT_BP()")),
            ]
        )

    detail_res, _, _ = client.multicall3(
        detail_calls,
        block_tag=pinned_block,
        endpoint=primary_rpc,
    )

    meta_by_id = {int(m["id"]): m for m in sr_modules_meta}
    modules_out: list[dict[str, Any]] = []
    total_active_validators = 0
    total_deposited_validators = 0
    total_exited_validators = 0
    total_depositable_validators = 0

    for idx, mid in enumerate(sr_module_ids):
        r = detail_res[idx].return_data
        exited = decode_uint256(r, 0)
        deposited = decode_uint256(r, 1)
        depositable = decode_uint256(r, 2)
        active = max(0, deposited - exited)
        total_active_validators += active
        total_deposited_validators += deposited
        total_exited_validators += exited
        total_depositable_validators += depositable

        meta = meta_by_id.get(mid, {})
        status_code = int(meta.get("status", 0))
        modules_out.append(
            {
                "id": mid,
                "name": str(meta.get("name", f"module-{mid}")),
                "address": str(meta.get("staking_module_address", "")),
                "status": status_code,
                "status_label": STAKING_MODULE_STATUS.get(status_code, f"Unknown({status_code})"),
                "staking_module_fee_bp": int(meta.get("staking_module_fee_bp", 0)),
                "treasury_fee_bp": int(meta.get("treasury_fee_bp", 0)),
                "stake_share_limit_bp": int(meta.get("stake_share_limit_bp", 0)),
                "priority_exit_share_threshold_bp": int(meta.get("priority_exit_share_threshold_bp", 0)),
                "deposited_validators": deposited,
                "exited_validators": exited,
                "active_validators": active,
                "depositable_validators": depositable,
            }
        )

    for mod in modules_out:
        mod["active_share_pct"] = (
            round((mod["active_validators"] / total_active_validators) * 100.0, 4)
            if total_active_validators > 0
            else 0.0
        )

    # Decode VaultHub results
    vaulthub_info: dict[str, Any] = {"available": has_v3_external}
    if has_v3_external:
        ext_ratio_bp = (external_shares_wei * 10_000) / total_shares_wei if total_shares_wei > 0 else 0.0
        cap_util_pct = (ext_ratio_bp / max_external_ratio_bp) * 100.0 if max_external_ratio_bp > 0 else 0.0
        vaulthub_info.update(
            {
                "external_shares_wei": str(external_shares_wei),
                "external_shares": round(external_shares_wei / WEI_PER_ETH, 6),
                "external_ether_wei": str(external_ether_wei),
                "external_ether_eth": round(external_ether_wei / WEI_PER_ETH, 6),
                "external_ratio_bp": round(ext_ratio_bp, 4),
                "max_external_ratio_bp": max_external_ratio_bp,
                "external_cap_utilization_pct": round(cap_util_pct, 4),
                "vaulthub_address": loc_vaulthub,
                "lazy_oracle_address": loc_lazy_oracle,
            }
        )
        if loc_vaulthub and len(detail_res) >= vh_start_idx + 5:
            vh_count, vh_paused, vh_bad_debt, vh_lido, vh_max_rel = detail_res[vh_start_idx : vh_start_idx + 5]
            if vh_count.success and len(vh_count.return_data) >= 66:
                vaulthub_info["vaults_count"] = decode_uint256(vh_count.return_data)
            if vh_paused.success and len(vh_paused.return_data) >= 66:
                vaulthub_info["vaulthub_is_paused"] = decode_bool(vh_paused.return_data)
            if vh_bad_debt.success and len(vh_bad_debt.return_data) >= 66:
                bd = decode_uint256(vh_bad_debt.return_data)
                vaulthub_info["bad_debt_to_internalize_wei"] = str(bd)
                vaulthub_info["bad_debt_to_internalize_eth"] = round(bd / WEI_PER_ETH, 6)
            if vh_lido.success and len(vh_lido.return_data) >= 66:
                vaulthub_info["vaulthub_lido_address"] = decode_address(vh_lido.return_data)
            if vh_max_rel.success and len(vh_max_rel.return_data) >= 66:
                vaulthub_info["max_relative_share_limit_bp"] = decode_uint256(vh_max_rel.return_data)

    # 4. Historical realized APR (24h & 7d) directly from on-chain archive state
    if include_apr:
        archive_client = EthRpcClient(endpoints=archive_rpc_urls, timeout_seconds=timeout_seconds)
        apr_24h = _fetch_historical_apr_window(
            archive_client, pinned_block, header.timestamp, steth_per_token_wei, BLOCKS_PER_DAY, "24h"
        )
        apr_7d = _fetch_historical_apr_window(
            archive_client, pinned_block, header.timestamp, steth_per_token_wei, BLOCKS_PER_WEEK, "7d"
        )
    else:
        apr_24h = {"window": "24h", "verified": False, "apr_pct": None, "skipped": True}
        apr_7d = {"window": "7d", "verified": False, "apr_pct": None, "skipped": True}

    # 5. Dual-RPC cross-verification at the EXACT same pinned block
    primary_fingerprint = {
        "steth_total_pooled_ether_wei": str(total_pooled_wei),
        "steth_total_shares_wei": str(total_shares_wei),
        "wsteth_steth_per_token_wei": str(steth_per_token_wei),
        "wq_is_bunker_mode_active": bunker_active,
        "wq_unfinalized_steth_wei": str(unfinalized_steth_wei),
    }
    cross_check: dict[str, Any] = {
        "performed": False,
        "agreed": None,
        "block_number": pinned_block,
        "primary_rpc": primary_rpc,
        "secondary_rpc": None,
        "discrepancies": [],
    }
    if cross_check_rpc:
        secondary_candidates = [u for u in rpc_urls if u != primary_rpc]
        verify_calls = [
            Call3(STETH_ADDRESS, False, encode_call("getTotalPooledEther()")),
            Call3(STETH_ADDRESS, False, encode_call("getTotalShares()")),
            Call3(WSTETH_ADDRESS, False, encode_call("stEthPerToken()")),
            Call3(WITHDRAWAL_QUEUE_ADDRESS, False, encode_call("isBunkerModeActive()")),
            Call3(WITHDRAWAL_QUEUE_ADDRESS, False, encode_call("unfinalizedStETH()")),
        ]
        last_err = None
        for sec_url in secondary_candidates:
            try:
                sec_client = EthRpcClient(endpoints=(sec_url,), timeout_seconds=timeout_seconds)
                sec_res, _, _ = sec_client.multicall3(
                    verify_calls,
                    block_tag=pinned_block,
                    endpoint=sec_url,
                )
                sec_fingerprint = {
                    "steth_total_pooled_ether_wei": str(decode_uint256(sec_res[0].return_data)),
                    "steth_total_shares_wei": str(decode_uint256(sec_res[1].return_data)),
                    "wsteth_steth_per_token_wei": str(decode_uint256(sec_res[2].return_data)),
                    "wq_is_bunker_mode_active": decode_bool(sec_res[3].return_data),
                    "wq_unfinalized_steth_wei": str(decode_uint256(sec_res[4].return_data)),
                }
                cross_check = compare_dual_rpc_readings(
                    primary_fingerprint,
                    sec_fingerprint,
                    primary_rpc=primary_rpc,
                    secondary_rpc=sec_url,
                    block_number=pinned_block,
                )
                break
            except (RpcError, ValueError) as exc:
                last_err = str(exc)
        if not cross_check["performed"] and last_err:
            cross_check["error"] = last_err

    # 6. Assemble canonical snapshot
    buffered_coverage_ratio = (
        round(buffered_eth_wei / unfinalized_steth_wei, 6)
        if unfinalized_steth_wei > 0
        else None
    )
    unfinalized_pct_of_tvl = (
        round((unfinalized_steth_wei / total_pooled_wei) * 100.0, 4)
        if total_pooled_wei > 0
        else 0.0
    )

    snapshot: dict[str, Any] = {
        "schema_version": "1.0.0",
        "tool": "lido-staking-risk-verifier",
        "chain": "ethereum-mainnet",
        "chain_id": chain_id,
        "block_number": pinned_block,
        "block_timestamp": header.timestamp,
        "block_timestamp_utc": datetime.fromtimestamp(header.timestamp, tz=timezone.utc).isoformat(),
        "block_hash": header.block_hash,
        "observed_at_utc": datetime.now(tz=timezone.utc).isoformat(),
        "primary_rpc": primary_rpc,
        "transport_mode": transport_mode,
        "steth": {
            "address": STETH_ADDRESS,
            "total_pooled_ether_wei": str(total_pooled_wei),
            "total_pooled_ether_eth": round(total_pooled_wei / WEI_PER_ETH, 6),
            "total_shares_wei": str(total_shares_wei),
            "total_shares": round(total_shares_wei / WEI_PER_ETH, 6),
            "total_supply_wei": str(total_supply_wei),
            "total_supply_eth": round(total_supply_wei / WEI_PER_ETH, 6),
            "buffered_ether_wei": str(buffered_eth_wei),
            "buffered_ether_eth": round(buffered_eth_wei / WEI_PER_ETH, 6),
            "pooled_eth_per_1e18_shares_wei": str(pooled_per_1e18_shares),
            "is_staking_paused": is_staking_paused,
            "is_stopped": is_stopped,
            "is_stake_limit_set": is_stake_limit_set,
            "current_stake_limit_eth": round(current_stake_limit_wei / WEI_PER_ETH, 4),
            "max_stake_limit_eth": round(max_stake_limit_wei / WEI_PER_ETH, 4),
        },
        "wsteth": {
            "address": WSTETH_ADDRESS,
            "steth_per_token_wei": str(steth_per_token_wei),
            "steth_per_token": round(steth_per_token_wei / WEI_PER_ETH, 10),
            "tokens_per_steth_wei": str(tokens_per_steth_wei),
            "tokens_per_steth": round(tokens_per_steth_wei / WEI_PER_ETH, 10),
            "total_supply_wei": str(wsteth_supply_wei),
            "total_supply": round(wsteth_supply_wei / WEI_PER_ETH, 6),
            "wrapped_share_of_steth_pct": round(
                ((wsteth_supply_wei * steth_per_token_wei / WEI_PER_ETH) / total_pooled_wei) * 100.0, 4
            )
            if total_pooled_wei > 0
            else 0.0,
        },
        "implied_apr": {
            "method": "onchain_archive_wsteth_exchange_rate",
            "window_24h": apr_24h,
            "window_7d": apr_7d,
        },
        "withdrawal_queue": {
            "address": WITHDRAWAL_QUEUE_ADDRESS,
            "is_bunker_mode_active": bunker_active,
            "bunker_mode_since_timestamp": bunker_since,
            "is_paused": wq_paused,
            "unfinalized_steth_wei": str(unfinalized_steth_wei),
            "unfinalized_steth_eth": round(unfinalized_steth_wei / WEI_PER_ETH, 6),
            "unfinalized_pct_of_tvl": unfinalized_pct_of_tvl,
            "unfinalized_request_number": unfinalized_req_num,
            "last_request_id": last_req_id,
            "last_finalized_request_id": last_fin_req_id,
            "locked_ether_wei": str(locked_eth_wei),
            "locked_ether_eth": round(locked_eth_wei / WEI_PER_ETH, 6),
            "buffered_eth_coverage_ratio": buffered_coverage_ratio,
        },
        "staking_router": {
            "address": STAKING_ROUTER_ADDRESS,
            "modules_count": sr_module_count,
            "total_fee_e4": sr_total_fee_e4,
            "total_fee_pct": round(sr_total_fee_e4 / 100.0, 2),
            "total_active_validators": total_active_validators,
            "total_deposited_validators": total_deposited_validators,
            "total_exited_validators": total_exited_validators,
            "total_depositable_validators": total_depositable_validators,
            "modules": modules_out,
        },
        "stvaults": vaulthub_info,
        "contract_wiring": {
            "steth_locator_address": steth_locator,
            "wsteth_steth_address": wsteth_steth_addr,
            "locator_staking_router": loc_sr,
            "locator_withdrawal_queue": loc_wq,
            "locator_accounting_oracle": loc_ao,
            "locator_vaulthub": loc_vaulthub,
            "locator_lazy_oracle": loc_lazy_oracle,
        },
        "rpc_cross_check": cross_check,
    }

    invariants = evaluate_invariants(snapshot)
    alerts = evaluate_alerts(snapshot, invariants, thresholds=thresholds)
    status_label, exit_code = overall_status_from_alerts(alerts)

    snapshot["invariants"] = {
        "all_passed": all(i.passed for i in invariants),
        "passed_count": sum(1 for i in invariants if i.passed),
        "total_count": len(invariants),
        "checks": [asdict(i) for i in invariants],
    }
    snapshot["risk_summary"] = {
        "status": status_label,
        "exit_code": exit_code,
        "alert_count": len(alerts),
        "critical_count": sum(1 for a in alerts if a.severity == "CRITICAL"),
        "warn_count": sum(1 for a in alerts if a.severity == "WARN"),
        "alerts": [asdict(a) for a in alerts],
    }

    return snapshot
