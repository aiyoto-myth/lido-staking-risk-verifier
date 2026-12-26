"""Deterministic pure unit tests for lido-staking-risk-verifier (zero mocks)."""

from __future__ import annotations

import json
import unittest

from lido_risk_cli.abi import (
    Call3,
    decode_address,
    decode_aggregate3,
    decode_bool,
    decode_uint256,
    decode_uint256_array,
    encode_address,
    encode_aggregate3,
    encode_call,
    encode_uint256,
    event_topic,
    function_selector,
    keccak256,
)
from lido_risk_cli.contracts import (
    LIDO_LOCATOR_ADDRESS,
    STAKING_ROUTER_ADDRESS,
    STETH_ADDRESS,
    WEI_PER_ETH,
    WITHDRAWAL_QUEUE_ADDRESS,
    WSTETH_ADDRESS,
)
from lido_risk_cli.formatters import format_alert, format_json, format_prometheus, format_table
from lido_risk_cli.telemetry import (
    RiskThresholds,
    compare_dual_rpc_readings,
    compute_implied_apr_pct,
    evaluate_alerts,
    evaluate_invariants,
    overall_status_from_alerts,
)


def _sample_snapshot() -> dict:
    total_pooled = 9_600_000 * WEI_PER_ETH
    total_shares = 7_680_000 * WEI_PER_ETH
    rate = (total_pooled * WEI_PER_ETH) // total_shares  # exactly 1.25e18
    return {
        "schema_version": "1.0.0",
        "tool": "lido-staking-risk-verifier",
        "chain": "ethereum-mainnet",
        "chain_id": 1,
        "block_number": 26_700_000,
        "block_timestamp": 1_798_000_000,
        "block_timestamp_utc": "2026-12-23T04:26:40+00:00",
        "block_hash": "0x" + "ab" * 32,
        "observed_at_utc": "2026-12-23T04:26:45+00:00",
        "primary_rpc": "https://ethereum-rpc.publicnode.com",
        "transport_mode": "multicall3",
        "steth": {
            "address": STETH_ADDRESS,
            "total_pooled_ether_wei": str(total_pooled),
            "total_pooled_ether_eth": 9_600_000.0,
            "total_shares_wei": str(total_shares),
            "total_shares": 7_680_000.0,
            "total_supply_wei": str(total_pooled),
            "total_supply_eth": 9_600_000.0,
            "buffered_ether_wei": str(100 * WEI_PER_ETH),
            "buffered_ether_eth": 100.0,
            "pooled_eth_per_1e18_shares_wei": str(rate),
            "is_staking_paused": False,
            "is_stopped": False,
            "is_stake_limit_set": True,
            "current_stake_limit_eth": 150_000.0,
            "max_stake_limit_eth": 150_000.0,
        },
        "wsteth": {
            "address": WSTETH_ADDRESS,
            "steth_per_token_wei": str(rate),
            "steth_per_token": 1.25,
            "tokens_per_steth_wei": str(8 * 10**17),
            "tokens_per_steth": 0.8,
            "total_supply_wei": str(3_500_000 * WEI_PER_ETH),
            "total_supply": 3_500_000.0,
            "wrapped_share_of_steth_pct": 45.5729,
        },
        "implied_apr": {
            "method": "onchain_archive_wsteth_exchange_rate",
            "window_24h": {"window": "24h", "verified": True, "apr_pct": 2.3},
            "window_7d": {"window": "7d", "verified": True, "apr_pct": 2.35},
        },
        "withdrawal_queue": {
            "address": WITHDRAWAL_QUEUE_ADDRESS,
            "is_bunker_mode_active": False,
            "bunker_mode_since_timestamp": None,
            "is_paused": False,
            "unfinalized_steth_wei": str(50_000 * WEI_PER_ETH),
            "unfinalized_steth_eth": 50_000.0,
            "unfinalized_pct_of_tvl": 0.5208,
            "unfinalized_request_number": 100,
            "last_request_id": 145_100,
            "last_finalized_request_id": 145_000,
            "locked_ether_wei": str(10_000 * WEI_PER_ETH),
            "locked_ether_eth": 10_000.0,
            "buffered_eth_coverage_ratio": 0.002,
        },
        "staking_router": {
            "address": STAKING_ROUTER_ADDRESS,
            "modules_count": 2,
            "total_fee_e4": 1000,
            "total_fee_pct": 10.0,
            "total_active_validators": 120_000,
            "total_deposited_validators": 150_000,
            "total_exited_validators": 30_000,
            "total_depositable_validators": 500,
            "modules": [
                {
                    "id": 1,
                    "name": "curated-onchain-v1",
                    "address": "0x55032650b14df07b85bf18a3a3ec8e0af2e028d5",
                    "status": 0,
                    "status_label": "Active",
                    "staking_module_fee_bp": 500,
                    "treasury_fee_bp": 500,
                    "stake_share_limit_bp": 10000,
                    "priority_exit_share_threshold_bp": 10000,
                    "deposited_validators": 120_000,
                    "exited_validators": 20_000,
                    "active_validators": 100_000,
                    "depositable_validators": 400,
                    "active_share_pct": 83.3333,
                },
                {
                    "id": 3,
                    "name": "Community Staking",
                    "address": "0xda7de2ecddfccc6c3af10108db212acbbf9ea83f",
                    "status": 0,
                    "status_label": "Active",
                    "staking_module_fee_bp": 600,
                    "treasury_fee_bp": 400,
                    "stake_share_limit_bp": 900,
                    "priority_exit_share_threshold_bp": 1080,
                    "deposited_validators": 30_000,
                    "exited_validators": 10_000,
                    "active_validators": 20_000,
                    "depositable_validators": 100,
                    "active_share_pct": 16.6667,
                },
            ],
        },
        "stvaults": {
            "available": True,
            "external_shares_wei": str(4_000 * WEI_PER_ETH),
            "external_shares": 4_000.0,
            "external_ether_wei": str(5_000 * WEI_PER_ETH),
            "external_ether_eth": 5_000.0,
            "external_ratio_bp": 5.2083,
            "max_external_ratio_bp": 3000,
            "external_cap_utilization_pct": 0.1736,
            "vaulthub_address": "0x1d201be093d847f6446530efb0e8fb426d176709",
            "lazy_oracle_address": "0x5db427080200c235f2ae8cd17a7be87921f7ad6c",
            "vaults_count": 24,
            "vaulthub_is_paused": False,
            "bad_debt_to_internalize_wei": "0",
            "bad_debt_to_internalize_eth": 0.0,
            "vaulthub_lido_address": STETH_ADDRESS.lower(),
            "max_relative_share_limit_bp": 1000,
        },
        "contract_wiring": {
            "steth_locator_address": LIDO_LOCATOR_ADDRESS.lower(),
            "wsteth_steth_address": STETH_ADDRESS.lower(),
            "locator_staking_router": STAKING_ROUTER_ADDRESS.lower(),
            "locator_withdrawal_queue": WITHDRAWAL_QUEUE_ADDRESS.lower(),
            "locator_accounting_oracle": "0x852ded011285fe67063a08005c71a85690503cee",
            "locator_vaulthub": "0x1d201be093d847f6446530efb0e8fb426d176709",
            "locator_lazy_oracle": "0x5db427080200c235f2ae8cd17a7be87921f7ad6c",
        },
        "rpc_cross_check": {
            "performed": True,
            "agreed": True,
            "block_number": 26_700_000,
            "primary_rpc": "https://ethereum-rpc.publicnode.com",
            "secondary_rpc": "https://eth.drpc.org",
            "checked_fields": [
                "steth_total_pooled_ether_wei",
                "steth_total_shares_wei",
                "wq_is_bunker_mode_active",
                "wq_unfinalized_steth_wei",
                "wsteth_steth_per_token_wei",
            ],
            "discrepancies": [],
        },
    }


class TestAbiAndKeccak(unittest.TestCase):
    def test_keccak256_known_ethereum_vectors(self) -> None:
        self.assertEqual(
            keccak256(b"").hex(),
            "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470",
        )
        self.assertEqual(
            keccak256(b"abc").hex(),
            "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45",
        )
        # Canonical Solidity selectors
        self.assertEqual(function_selector("totalSupply()"), "0x18160ddd")
        self.assertEqual(function_selector("stEthPerToken()"), "0x035faf82")
        self.assertEqual(function_selector("aggregate3((address,bool,bytes)[])"), "0x82ad56cb")
        self.assertEqual(
            event_topic("Transfer(address,address,uint256)"),
            "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef",
        )

    def test_abi_encoders_and_decoders(self) -> None:
        self.assertEqual(encode_uint256(42), "0" * 62 + "2a")
        self.assertEqual(decode_uint256("0x" + encode_uint256(123456789)), 123456789)
        self.assertTrue(decode_bool("0x" + encode_uint256(1)))
        self.assertFalse(decode_bool("0x" + encode_uint256(0)))
        enc_addr = encode_address(STETH_ADDRESS)
        self.assertEqual(decode_address("0x" + enc_addr), STETH_ADDRESS.lower())

        # Dynamic uint256[] decode: [1, 2, 5]
        arr_hex = "0x" + "".join(encode_uint256(x) for x in (32, 3, 1, 2, 5))
        self.assertEqual(decode_uint256_array(arr_hex), [1, 2, 5])

        with self.assertRaises(ValueError):
            encode_uint256(-1)
        with self.assertRaises(ValueError):
            encode_address("0x1234")

    def test_multicall3_encode_and_decode(self) -> None:
        calls = [
            Call3(STETH_ADDRESS, False, encode_call("getTotalPooledEther()")),
            Call3(WSTETH_ADDRESS, True, encode_call("stEthPerToken()")),
        ]
        encoded = encode_aggregate3(calls)
        self.assertTrue(encoded.startswith("0x82ad56cb"))
        self.assertEqual((len(encoded) - 2) % 64, 8)  # 4-byte selector + N*32 bytes

        # Construct synthetic (bool,bytes)[] return payload and decode it
        elem0 = encode_uint256(1) + encode_uint256(64) + encode_uint256(32) + encode_uint256(999)
        elem1 = encode_uint256(0) + encode_uint256(64) + encode_uint256(0)
        head_size = 64
        off0 = head_size
        off1 = head_size + len(elem0) // 2
        payload = "0x" + encode_uint256(32) + encode_uint256(2) + encode_uint256(off0) + encode_uint256(off1) + elem0 + elem1

        decoded = decode_aggregate3(payload)
        self.assertEqual(len(decoded), 2)
        self.assertTrue(decoded[0].success)
        self.assertEqual(decode_uint256(decoded[0].return_data), 999)
        self.assertFalse(decoded[1].success)
        self.assertEqual(decoded[1].return_data, "0x")


class TestTelemetryMathAndAlerts(unittest.TestCase):
    def test_implied_apr_calculation(self) -> None:
        # Exactly +3.65% over 1 full year (365 days)
        prev = 10**18
        curr = int(1.0365 * 10**18)
        apr = compute_implied_apr_pct(curr, prev, 365 * 86_400)
        self.assertAlmostEqual(apr, 3.65, places=6)

        with self.assertRaises(ValueError):
            compute_implied_apr_pct(curr, 0, 86_400)
        with self.assertRaises(ValueError):
            compute_implied_apr_pct(curr, prev, 0)

    def test_invariants_nominal_and_fault_detection(self) -> None:
        snap = _sample_snapshot()
        invs = evaluate_invariants(snap)
        self.assertEqual(len(invs), 8)
        self.assertTrue(all(i.passed for i in invs))

        # Inject supply drift + bad debt -> both invariants must fail
        snap["steth"]["total_supply_wei"] = str(int(snap["steth"]["total_supply_wei"]) + 5)
        snap["stvaults"]["bad_debt_to_internalize_wei"] = str(10**18)
        invs_bad = {i.name: i for i in evaluate_invariants(snap)}
        self.assertFalse(invs_bad["steth_supply_equals_pooled_eth"].passed)
        self.assertFalse(invs_bad["vaulthub_zero_bad_debt"].passed)

    def test_alert_engine_severities_and_exit_codes(self) -> None:
        snap = _sample_snapshot()
        invs = evaluate_invariants(snap)
        alerts = evaluate_alerts(snap, invs, RiskThresholds())
        self.assertEqual(alerts, [])
        self.assertEqual(overall_status_from_alerts(alerts), ("OK", 0))

        # Trigger WARN via high WQ backlog
        snap["withdrawal_queue"]["unfinalized_steth_eth"] = 350_000.0
        alerts_warn = evaluate_alerts(snap, invs, RiskThresholds())
        self.assertEqual(overall_status_from_alerts(alerts_warn), ("WARN", 1))
        self.assertEqual(alerts_warn[0].code, "WQ_BACKLOG_HIGH")

        # Trigger CRITICAL via bunker mode & dual-RPC disagreement
        snap["withdrawal_queue"]["is_bunker_mode_active"] = True
        snap["rpc_cross_check"]["agreed"] = False
        alerts_crit = evaluate_alerts(snap, invs, RiskThresholds())
        self.assertEqual(overall_status_from_alerts(alerts_crit), ("CRITICAL", 2))
        codes = {a.code for a in alerts_crit}
        self.assertIn("WQ_BUNKER_MODE_ACTIVE", codes)
        self.assertIn("RPC_STATE_DISAGREEMENT", codes)

    def test_dual_rpc_comparison_discloses_both_values_on_mismatch(self) -> None:
        primary = {"steth_total_pooled_ether_wei": "1000", "wq_is_bunker_mode_active": False}
        secondary_same = {"steth_total_pooled_ether_wei": "1000", "wq_is_bunker_mode_active": False}
        secondary_diff = {"steth_total_pooled_ether_wei": "999", "wq_is_bunker_mode_active": True}

        ok_res = compare_dual_rpc_readings(primary, secondary_same, "rpc-a", "rpc-b", 123)
        self.assertTrue(ok_res["agreed"])
        self.assertEqual(ok_res["discrepancies"], [])

        bad_res = compare_dual_rpc_readings(primary, secondary_diff, "rpc-a", "rpc-b", 123)
        self.assertFalse(bad_res["agreed"])
        self.assertEqual(len(bad_res["discrepancies"]), 2)
        self.assertEqual(bad_res["discrepancies"][0]["primary_value"], "1000")
        self.assertEqual(bad_res["discrepancies"][0]["secondary_value"], "999")

    def test_formatters_output_valid_payloads(self) -> None:
        snap = _sample_snapshot()
        invs = evaluate_invariants(snap)
        alerts = evaluate_alerts(snap, invs)
        status, code = overall_status_from_alerts(alerts)
        snap["invariants"] = {
            "all_passed": True,
            "passed_count": len(invs),
            "total_count": len(invs),
            "checks": [i.__dict__ for i in invs],
        }
        snap["risk_summary"] = {
            "status": status,
            "exit_code": code,
            "alert_count": len(alerts),
            "critical_count": 0,
            "warn_count": 0,
            "alerts": [a.__dict__ for a in alerts],
        }

        parsed = json.loads(format_json(snap))
        self.assertEqual(parsed["block_number"], 26_700_000)

        prom = format_prometheus(snap)
        self.assertIn("lido_steth_total_pooled_ether 9600000.0", prom)
        self.assertIn("lido_wq_bunker_mode_active 0", prom)
        self.assertIn('lido_staking_module_active_validators{module_id="1",module_name="curated-onchain-v1"} 100000', prom)
        self.assertIn("lido_stvaults_bad_debt_eth 0.0", prom)
        self.assertIn("lido_rpc_cross_check_agreed 1", prom)

        alert_txt = format_alert(snap)
        self.assertIn("[OK]", alert_txt)
        self.assertIn("DualRPC=AGREED", alert_txt)

        table_txt = format_table(snap)
        self.assertIn("LIDO STAKING RISK VERIFIER", table_txt)
        self.assertIn("curated-onchain-v1", table_txt)


if __name__ == "__main__":
    unittest.main()
