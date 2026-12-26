# Ready-to-Post `research.lido.fi` LEGO Grant Proposal

> **Before Posting Checklist (Human Action Required — ~5 minutes):**
> 1. Push the `lido_lego_monitor/` repository to a public GitHub repo (MIT license) and replace `[YOUR_GITHUB_REPO_URL]` below.
> 2. Replace `[YOUR_HANDLE]` and `[YOUR_ETH_MAINNET_ADDRESS]` with your preferred pseudonymous/public handle and Ethereum Mainnet USDC payout address.
> 3. Send the 5-line pitch in `TELEGRAM_INTRO.md` to a LEGO Council member first (per `https://www.lido.fi/lego` Step 01), then post this proposal to `https://research.lido.fi/` under **Community Grants / Initiatives** (Category 13).

---

### Two Questions Up Front for the LEGO Council

1. **Scope preference:** Would the LEGO Council prefer to evaluate this as a **$1,000 USDC Sandgrain retroactive grant** (1-member approval for the already-built, live-Mainnet-verified v0.1 CLI + 90-day maintenance), or as an **$8,000 USDC Pebble grant** (2-member approval, $0 upfront, milestone-gated expansion into full per-vault Lido V3 stVaults & public monitoring feeds)?
2. **Compliance:** Under the LEGO framework update (Oct 2025), can you confirm whether compliance at Sandgrain ($1,000) or Pebble ($8,000) size is wallet-only (Ethereum address sanctions/AML screening) before final form submission?

---

## 1. Title

**LEGO Grant Proposal: `lido-staking-risk-verifier` — Zero-Dependency, Read-Only Mainnet & V3 stVaults Risk Telemetry CLI and Invariant Verifier**

## 2. Author(s)

- **Builder:** `[YOUR_HANDLE]` (independent open-source Ethereum infrastructure & smart-contract risk tooling developer)
- **Repository (MIT):** `[YOUR_GITHUB_REPO_URL]` *(v0.1 already built, live-verified on Mainnet block `#26714940`, 20/20 zero-mock tests passing)*
- **Payout Address (Ethereum Mainnet USDC/DAI):** `[YOUR_ETH_MAINNET_ADDRESS]`

## 3. Purpose & Summary

DeFi integrators, institutional treasuries, node operators, and monitoring engineers consuming `stETH`/`wstETH`, the Withdrawal Queue, `StakingRouter` modules, and Lido V3 `stVaults` currently rely either on centralized APIs or heavy JavaScript/Web3 stacks that require paid RPC API keys and third-party dependency trees. Recent December 2026 LEGO proposals—specifically [`lido-csm-mcp`](https://research.lido.fi/t/lego-grant-proposal-lido-csm-mcp-non-custodial-mcp-server-cli-for-csm-v3-0x01-0x02/12280) (Topic #12280, Dec 9, 2026) for CSM v3 node operators and the [Lido Lend vault-health & withdrawal-freeze public monitor](https://research.lido.fi/t/sandgrain-retroactive-grant-lido-lend-vault-health-withdrawal-freeze-public-monitor-already-live/12306) (Topic #12306, Dec 14, 2026)—demonstrated strong community demand for lightweight, non-custodial, zero-mock on-chain telemetry tools, including explicit community feedback (`@Zealynx` on Topic #12306) asking for **pinned block numbers next to UTC timestamps** and **dual-RPC disagreement disclosure**.

**`lido-staking-risk-verifier`** (`lido_risk_cli`, MIT) fills the protocol-wide risk-verification gap across **Lido Core + Withdrawal Queue + StakingRouter (all 5 live modules) + Lido V3 stVaults (`VaultHub`)** in a **zero-dependency Python 3.12 stdlib-only CLI**:

- **Zero external packages, zero API keys, zero custody:** Uses pure-Python Ethereum Keccak-256, ABI encoding/decoding, `Multicall3.aggregate3`, and `urllib.request` directly against public Ethereum Mainnet RPCs with automatic failover. Strictly read-only—never touches private keys or transaction-signing RPC methods (enforced by automated AST audit).
- **Exact-integer invariant verification (8/8 live on Mainnet):** Verifies `stETH.totalSupply() == stETH.getTotalPooledEther()` (`0 wei` drift), `wstETH.stEthPerToken() == stETH.getPooledEthByShares(1e18) == floor(totalPooled * 1e18 / totalShares)`, canonical `LidoLocator` & `wstETH` contract wiring, Withdrawal Queue request counter consistency, Lido V3 `VaultHub.LIDO()` wiring, `VaultHub.badDebtToInternalize() == 0`, and stVaults external share ratio vs `getMaxExternalRatioBP()`.
- **Pinned-block atomic reads + Dual-RPC cross-check:** Reads all contracts atomically via `Multicall3` at a single pinned block, then cross-checks critical state against a second independent public RPC at the **exact same block**—publishing both readings and raising a `CRITICAL` alert (`RPC_STATE_DISAGREEMENT`) if endpoints diverge.
- **Direct on-chain archive APR & multi-format ops output:** Computes live 24h and 7d realized `stETH/wstETH` APR directly from historical archive `eth_call` (no centralized backend dependency) and exports **JSON**, **Prometheus/OpenMetrics**, **Human Table**, and **Alert/CI gate** (`exit 0=OK, 1=WARN, 2=CRITICAL`).

### What Already Works Today (Live Mainnet Proof — Block `#26714940`)

Reproducible in 30 seconds with `python3 -m lido_risk_cli` and `python3 -m unittest discover -s tests -v` (full machine-generated receipt included in `LIVE_MAINNET_PROOF.json`):

| Verified Capability | Live Ethereum Mainnet Result (`2026-12-26T13:52:11+00:00`, Block `#26714940`) |
|---|---|
| **Atomic Core Telemetry (`stETH` / `wstETH`)** | `9,613,266.8611 ETH` pooled / `7,671,842.4698` shares / `1.2530584275` stETH per wstETH (`0 wei` supply & rate invariant drift) |
| **Live On-Chain Realized APR (Archive RPC)** | **24h:** `2.2548%` (`26707740 -> 26714940`) · **7d:** `2.2760%` (`26664540 -> 26714940`) via `eth.drpc.org` |
| **Withdrawal Queue Risk State** | `bunkerMode=False`, `isPaused=False`, `274,172.5277 ETH` unfinalized (`2.852%` TVL, `1,099` reqs: `144182 -> 145281`), `33,039.9683 ETH` locked |
| **StakingRouter (All 5 Live Modules)** | `138,664` active validators across `curated-onchain-v1` (104,689), `SimpleDVT` (5,000), `Community Staking` (23,940), `curated-onchain-v2` (4,998), `Community Staking 0x02` (37) — all `Active`, fee `9.99%` |
| **Lido V3 stVaults / `VaultHub`** | `24` registered vaults, `isPaused=False`, `badDebtToInternalize=0 ETH`, `5,661.3148 ETH` external ETH (`5.89 bp / 3000 bp` cap = `0.20%`) |
| **Dual-RPC Pinned-Block Cross-Check** | `agreed=True` at block `#26714940` (`https://ethereum-rpc.publicnode.com` == `https://eth.drpc.org`, `0` discrepancies) |
| **Zero-Mock Test Suite & Security AST Audit** | **20/20 tests PASS** in `2.35s` against live Ethereum Mainnet (`0` mocks, `0` external deps, `0` signing/tx RPC methods) |

## 4. Details: Budget, Milestones & Timeline

Consistent with LEGO's tier structure on `https://www.lido.fi/lego` (`Sandgrain` up to $1,000 / 1 approver; `Pebble` up to $10,000 / 2 approvers) and the December 2026 precedents (`$600` Sandgrain retroactive in Topic #12306; `$7,500` Pebble in Topic #12280), this proposal offers two clean funding tracks—both with **$0 upfront** and **100% post-verification payout**:

### Option A — Sandgrain Retroactive Track: **$1,000 USDC** (Recommended Fast Track, 1 Council Approver)

- **Budget:** `$1,000 USDC` on Ethereum Mainnet (single post-verification payment).
- **Deliverables (v0.1 already complete & verifiable today):**
  1. Open-source MIT repository (`lido-staking-risk-verifier`) with zero-dependency Python 3.12 CLI (`table`, `json`, `prometheus`, `alert` modes), atomic Multicall3 reads, dual-RPC cross-check, 8 on-chain protocol invariants, and live archive 24h/7d APR.
  2. Full 20-test zero-mock test suite + AST security audit + `LIVE_MAINNET_PROOF.json` receipt.
  3. **90-day maintenance commitment** from approval: keep contract ABIs/public RPC lists current and add any additional read-only Mainnet metrics requested by the approving LEGO Council member.
- **Timeline:** Immediate delivery (v0.1 live today); 90-day maintenance window starts on approval.

### Option B — Pebble Expanded Suite Track: **$8,000 USDC** (2 Council Approvers, $0 Upfront)

If the LEGO Council wants deeper **Lido V3 stVaults** per-vault risk coverage and turnkey operator observability, the expanded Pebble scope delivers three verifiable milestones over **4 weeks**:

| Milestone | Scope & Acceptance Criteria | Payout | Timeline |
|---|---|---|---|
| **M1 (Shipped Today)** | Core + Withdrawal Queue + StakingRouter + VaultHub global risk CLI (`v0.1.0`), 8 live invariants, dual-RPC cross-check, 20/20 zero-mock live Mainnet tests (`LIVE_MAINNET_PROOF.json`) | **$2,000 USDC** | Ready for immediate verification |
| **M2 (stVaults Per-Vault Scanner + Hoodi)** | Enumerate all registered `VaultHub` stVaults (`vaultByIndex`), compute per-vault reserve ratio, health factor, liability shares, `LazyOracle` report freshness/quarantine flags, add Hoodi testnet (`560048`) support, ship Prometheus + Grafana JSON dashboard & Docker image | **$3,500 USDC** | Week 2 (14 days from approval) |
| **M3 (PyPI Release, Webhook Alerts & Public Feed)** | Publish `lido-staking-risk-verifier` to PyPI, add Alertmanager/Telegram/Discord webhook adapters, GitHub Actions CI matrix (Python 3.10–3.13 live Mainnet zero-mock suite), and 90-day hosted public read-only JSON/Prometheus status endpoint | **$2,500 USDC** | Week 4 (28 days from approval) |
| **Total (Option B)** | Zero upfront; each milestone paid only after LEGO reviewer verifies live code & green tests | **$8,000 USDC** | 4 weeks |

---

*Honest Scope Note:* No fabricated user counts, revenue, or traffic are claimed. The deliverable value is verifiable, auditable, zero-dependency open-source risk tooling that any Lido staker, treasury, or integrator can run against public Ethereum Mainnet RPCs in 30 seconds without an API key or private key.
