# lido-staking-risk-verifier (`lido_risk_cli`)

Zero-dependency, strictly read-only **Ethereum Mainnet Lido Core & V3 stVaults** risk telemetry CLI and exact-integer protocol invariant verifier.

- **Zero external dependencies**: 100% Python 3.12 standard library (pure-Python Ethereum Keccak-256, ABI codec, Multicall3 `aggregate3`, `urllib.request`).
- **Zero API keys**: Direct JSON-RPC calls to public Ethereum Mainnet endpoints with ordered failover (`ethereum-rpc.publicnode.com`, `eth.drpc.org`, `rpc.mevblocker.io`, `1rpc.io/eth`, `eth.llamarpc.com`).
- **Zero custody / strictly read-only**: Never touches private keys, mnemonics, keystores, or transaction-sending RPC methods (`eth_sendTransaction`, `eth_sendRawTransaction`, `eth_sign`). Verified by automated AST audit in CI.
- **Atomic pinned-block reads + Dual-RPC cross-check**: Reads all core contracts in a single `Multicall3.aggregate3` call at a single pinned `block_number`, then cross-checks core invariants against a second independent RPC at the **exact same block** and publishes both values + `agreed` flag on any disagreement.

## On-Chain Contracts Monitored (Ethereum Mainnet, Chain ID 1)

| Contract | Address | Telemetry & Invariants |
|---|---|---|
| `stETH` (Lido Proxy) | `0xae7ab96520DE3A18E5e111B5EaAb095312D7fE84` | `getTotalPooledEther`, `getTotalShares`, `totalSupply`, `getBufferedEther`, `getPooledEthByShares(1e18)`, `isStakingPaused`, `isStopped`, `getCurrentStakeLimit`, `getStakeLimitFullInfo`, `getExternalShares`, `getExternalEther`, `getMaxExternalRatioBP` |
| `wstETH` | `0x7f39C581F595B53c5cb19bD0b3f8dA6c935E2Ca0` | `stEthPerToken`, `tokensPerStEth`, `totalSupply`, `stETH` wiring + 24h & 7d on-chain archive realized APR |
| `WithdrawalQueueERC721` | `0x889edC2eDab5f40e902b864aD4d7AdE8E412F9B1` | `isBunkerModeActive`, `bunkerModeSinceTimestamp`, `isPaused`, `unfinalizedStETH`, `unfinalizedRequestNumber`, `getLastRequestId`, `getLastFinalizedRequestId`, `getLockedEtherAmount` |
| `StakingRouter` | `0xFDDf38947aFB03C621C71b06C9C70bce73f12999` | All live staking modules (`curated-onchain-v1`, `SimpleDVT`, `Community Staking`, `curated-onchain-v2`, `Community Staking 0x02`): status, active/deposited/exited/depositable validators, share caps, protocol fee |
| `LidoLocator` & V3 `VaultHub` | `0xC1d0b3DE6792Bf6b4b37EccdcC24e45978Cfd2Eb` -> `0x1d201be093d847f6446530efb0e8fb426d176709` | Contract wiring integrity, `vaultsCount`, `isPaused`, `badDebtToInternalize`, `MAX_RELATIVE_SHARE_LIMIT_BP`, external share ratio vs 30% cap |

## Quickstart (30 seconds, zero `pip install` needed)

```bash
# 1. Human-readable terminal summary (live Mainnet)
python3 -m lido_risk_cli

# 2. Machine-readable JSON feed (includes pinned block_number, UTC timestamp, dual-RPC check, invariants, alerts)
python3 -m lido_risk_cli --format json

# 3. Prometheus / OpenMetrics exposition format (ready for node_exporter textfile collector)
python3 -m lido_risk_cli --format prometheus

# 4. Alert / CI / cron gate mode (exits 0=OK, 1=WARN, 2=CRITICAL, 3=RPC error)
python3 -m lido_risk_cli --format alert --wq-warn-eth 300000 --wq-crit-eth 500000

# 5. Custom RPC endpoints & pinned historical block
python3 -m lido_risk_cli --rpc https://ethereum-rpc.publicnode.com --rpc https://eth.drpc.org --block latest
```

Optional editable install (`lido-risk-verify` console script):

```bash
pip install --no-deps -e .
lido-risk-verify --format table
```

## Live Mainnet Verification & Zero-Mock Test Suite

Run the complete test suite (pure deterministic unit tests + AST security/zero-mock audit + live Ethereum Mainnet integration tests):

```bash
python3 -m unittest discover -s tests -v
```

Verified on Ethereum Mainnet block `#26714940` (`2026-12-26T13:52:11+00:00`):
- **20/20 tests PASS** (`0` mocks, `0` external dependencies) — full receipt archived in `LIVE_MAINNET_PROOF.json`.
- **8/8 protocol invariants PASS** (`0 wei` drift on `totalSupply - getTotalPooledEther`, `0 wei` drift on `wstETH.stEthPerToken() - floor(totalPooled * 1e18 / totalShares)`, `VaultHub.badDebtToInternalize() == 0`).
- **Dual-RPC cross-check AGREED** at block `#26714940` (`https://ethereum-rpc.publicnode.com` == `https://eth.drpc.org`).
- **Live realized on-chain APR**: `2.2548%` (24h) / `2.2760%` (7d) computed directly from archive `wstETH.stEthPerToken()`.

## License

MIT (`LICENSE`).
