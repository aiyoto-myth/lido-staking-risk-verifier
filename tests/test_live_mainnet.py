"""Zero-mock live Ethereum Mainnet integration & security audit tests."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import unittest
from pathlib import Path

from lido_risk_cli.contracts import (
    DEFAULT_ARCHIVE_RPCS,
    DEFAULT_PUBLIC_RPCS,
    LIDO_LOCATOR_ADDRESS,
    STAKING_ROUTER_ADDRESS,
    STETH_ADDRESS,
    WITHDRAWAL_QUEUE_ADDRESS,
    WSTETH_ADDRESS,
)
from lido_risk_cli.telemetry import RiskThresholds, collect_lido_telemetry

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class TestSecurityAndZeroMockAudit(unittest.TestCase):
    """Static AST audit enforcing zero mocks, zero third-party deps, and zero signing APIs."""

    BANNED_IMPORTS = {
        "unittest.mock",
        "mock",
        "pytest_mock",
        "responses",
        "requests_mock",
        "web3",
        "eth_account",
        "eth_keys",
        "requests",
        "httpx",
        "aiohttp",
    }
    BANNED_RPC_LITERALS = (
        "eth_sendTransaction",
        "eth_sendRawTransaction",
        "eth_sign",
        "personal_sign",
        "eth_signTypedData",
    )

    def test_ast_zero_mock_and_zero_external_deps(self) -> None:
        py_files = list((PROJECT_ROOT / "lido_risk_cli").glob("*.py")) + list(
            (PROJECT_ROOT / "tests").glob("*.py")
        )
        self.assertGreaterEqual(len(py_files), 6)

        for path in py_files:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(
                            alias.name,
                            self.BANNED_IMPORTS,
                            f"Banned import '{alias.name}' found in {path.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(
                        node.module,
                        self.BANNED_IMPORTS,
                        f"Banned from-import '{node.module}' found in {path.name}",
                    )
                    if node.module == "unittest":
                        for alias in node.names:
                            self.assertNotEqual(
                                alias.name,
                                "mock",
                                f"unittest.mock import found in {path.name}",
                            )

    def test_read_only_boundary_no_signing_or_tx_methods(self) -> None:
        for path in (PROJECT_ROOT / "lido_risk_cli").glob("*.py"):
            source = path.read_text(encoding="utf-8")
            for literal in self.BANNED_RPC_LITERALS:
                self.assertNotIn(
                    literal,
                    source,
                    f"Non-read-only RPC method '{literal}' found in {path.name}",
                )


class TestLiveEthereumMainnet(unittest.TestCase):
    """Live Ethereum Mainnet tests executing real JSON-RPC calls against deployed Lido contracts."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.snapshot = collect_lido_telemetry(
            rpc_urls=DEFAULT_PUBLIC_RPCS,
            archive_rpc_urls=DEFAULT_ARCHIVE_RPCS,
            block_tag="latest",
            cross_check_rpc=True,
            include_apr=True,
            thresholds=RiskThresholds(),
            timeout_seconds=20.0,
        )

    def test_mainnet_block_and_multicall_transport(self) -> None:
        s = self.snapshot
        self.assertEqual(s["chain_id"], 1)
        self.assertGreater(s["block_number"], 26_000_000)
        self.assertGreater(s["block_timestamp"], 1_750_000_000)
        self.assertEqual(s["transport_mode"], "multicall3")
        self.assertTrue(s["block_hash"].startswith("0x"))
        self.assertEqual(len(s["block_hash"]), 66)

    def test_steth_and_wsteth_live_economics(self) -> None:
        steth = self.snapshot["steth"]
        wsteth = self.snapshot["wsteth"]
        self.assertEqual(steth["address"], STETH_ADDRESS)
        self.assertEqual(wsteth["address"], WSTETH_ADDRESS)
        self.assertGreater(steth["total_pooled_ether_eth"], 5_000_000.0)
        self.assertGreater(steth["total_shares"], 4_000_000.0)
        self.assertGreater(wsteth["steth_per_token"], 1.15)
        self.assertLess(wsteth["steth_per_token"], 3.0)
        self.assertGreater(wsteth["tokens_per_steth"], 0.3)
        self.assertLess(wsteth["tokens_per_steth"], 0.9)
        self.assertAlmostEqual(
            wsteth["steth_per_token"] * wsteth["tokens_per_steth"],
            1.0,
            places=6,
        )

    def test_live_onchain_archive_implied_apr(self) -> None:
        apr_24h = self.snapshot["implied_apr"]["window_24h"]
        apr_7d = self.snapshot["implied_apr"]["window_7d"]
        self.assertTrue(apr_24h["verified"], f"24h archive APR failed: {apr_24h}")
        self.assertTrue(apr_7d["verified"], f"7d archive APR failed: {apr_7d}")
        self.assertGreater(apr_7d["apr_pct"], 0.0)
        self.assertLess(apr_7d["apr_pct"], 20.0)
        self.assertGreater(apr_7d["elapsed_seconds"], 500_000)

    def test_withdrawal_queue_live_state(self) -> None:
        wq = self.snapshot["withdrawal_queue"]
        self.assertEqual(wq["address"], WITHDRAWAL_QUEUE_ADDRESS)
        self.assertIsInstance(wq["is_bunker_mode_active"], bool)
        self.assertIsInstance(wq["is_paused"], bool)
        self.assertGreaterEqual(wq["unfinalized_steth_eth"], 0.0)
        self.assertGreaterEqual(wq["last_request_id"], wq["last_finalized_request_id"])
        self.assertEqual(
            wq["last_request_id"] - wq["last_finalized_request_id"],
            wq["unfinalized_request_number"],
        )

    def test_staking_router_live_modules(self) -> None:
        sr = self.snapshot["staking_router"]
        self.assertEqual(sr["address"], STAKING_ROUTER_ADDRESS)
        self.assertGreaterEqual(sr["modules_count"], 3)
        self.assertEqual(len(sr["modules"]), sr["modules_count"])
        self.assertGreater(sr["total_active_validators"], 100_000)
        names = {m["name"] for m in sr["modules"]}
        self.assertIn("curated-onchain-v1", names)
        self.assertIn("Community Staking", names)

    def test_lido_v3_stvaults_vaulthub_live(self) -> None:
        sv = self.snapshot["stvaults"]
        self.assertTrue(sv["available"])
        self.assertGreater(sv["max_external_ratio_bp"], 0)
        self.assertGreaterEqual(sv["vaults_count"], 1)
        self.assertIsInstance(sv["vaulthub_is_paused"], bool)
        self.assertEqual(int(sv["bad_debt_to_internalize_wei"]), 0)

    def test_all_live_protocol_invariants_pass(self) -> None:
        inv = self.snapshot["invariants"]
        self.assertGreaterEqual(inv["total_count"], 8)
        self.assertTrue(inv["all_passed"], f"Failed invariants: {inv}")
        self.assertEqual(
            self.snapshot["contract_wiring"]["steth_locator_address"].lower(),
            LIDO_LOCATOR_ADDRESS.lower(),
        )

    def test_live_dual_rpc_pinned_block_agreement(self) -> None:
        cross = self.snapshot["rpc_cross_check"]
        self.assertTrue(cross["performed"], f"Dual-RPC check did not run: {cross}")
        self.assertTrue(cross["agreed"], f"Dual-RPC check disagreed: {cross}")
        self.assertNotEqual(cross["primary_rpc"], cross["secondary_rpc"])
        self.assertEqual(cross["discrepancies"], [])
        self.assertEqual(cross["block_number"], self.snapshot["block_number"])

    def test_live_rpc_failover_from_dead_primary(self) -> None:
        snap = collect_lido_telemetry(
            rpc_urls=("http://127.0.0.1:1", DEFAULT_PUBLIC_RPCS[0], DEFAULT_PUBLIC_RPCS[1]),
            archive_rpc_urls=DEFAULT_ARCHIVE_RPCS,
            block_tag="latest",
            cross_check_rpc=True,
            include_apr=False,
            timeout_seconds=10.0,
        )
        self.assertEqual(snap["primary_rpc"], DEFAULT_PUBLIC_RPCS[0])
        self.assertTrue(snap["invariants"]["all_passed"])
        self.assertTrue(snap["rpc_cross_check"]["agreed"])

    def test_cli_subprocesses_all_output_formats(self) -> None:
        # 1. JSON mode
        proc_json = subprocess.run(
            [sys.executable, "-m", "lido_risk_cli", "--format", "json", "--no-apr"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        parsed = json.loads(proc_json.stdout)
        self.assertEqual(parsed["chain_id"], 1)
        self.assertTrue(parsed["invariants"]["all_passed"])

        # 2. Prometheus mode
        proc_prom = subprocess.run(
            [sys.executable, "-m", "lido_risk_cli", "--format", "prometheus", "--no-apr"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        self.assertIn("lido_steth_total_pooled_ether ", proc_prom.stdout)
        self.assertIn("lido_invariants_all_passed 1", proc_prom.stdout)
        self.assertIn("lido_rpc_cross_check_agreed 1", proc_prom.stdout)

        # 3. Alert mode with deliberately low threshold to verify non-zero exit code
        proc_alert = subprocess.run(
            [
                sys.executable,
                "-m",
                "lido_risk_cli",
                "--format",
                "alert",
                "--no-apr",
                "--wq-warn-eth",
                "1",
                "--wq-crit-eth",
                "10000000",
            ],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        # Live WQ unfinalized ETH is > 1 ETH, so WARN (exit 1) is triggered unless bunker/critical
        self.assertIn(proc_alert.returncode, (1, 2))
        self.assertIn("WQ_BACKLOG_HIGH", proc_alert.stdout)


if __name__ == "__main__":
    unittest.main()
