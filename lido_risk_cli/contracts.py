"""Canonical Ethereum Mainnet Lido protocol contract addresses and constants."""

from __future__ import annotations

CHAIN_ID_MAINNET = 1
WEI_PER_ETH = 10**18
UINT256_MAX = (1 << 256) - 1

# Canonical Ethereum Mainnet Lido contracts (verified via docs.lido.fi & LidoLocator)
STETH_ADDRESS = "0xae7ab96520DE3A18E5e111B5EaAb095312D7fE84"
WSTETH_ADDRESS = "0x7f39C581F595B53c5cb19bD0b3f8dA6c935E2Ca0"
WITHDRAWAL_QUEUE_ADDRESS = "0x889edC2eDab5f40e902b864aD4d7AdE8E412F9B1"
STAKING_ROUTER_ADDRESS = "0xFDDf38947aFB03C621C71b06C9C70bce73f12999"
LIDO_LOCATOR_ADDRESS = "0xC1d0b3DE6792Bf6b4b37EccdcC24e45978Cfd2Eb"
MULTICALL3_ADDRESS = "0xcA11bde05977b3631167028862bE2a173976CA11"

# Public, zero-API-key Ethereum Mainnet JSON-RPC endpoints
# Ordered for live head reads (primary + failover)
DEFAULT_PUBLIC_RPCS: tuple[str, ...] = (
    "https://ethereum-rpc.publicnode.com",
    "https://eth.drpc.org",
    "https://rpc.mevblocker.io",
    "https://1rpc.io/eth",
    "https://eth.llamarpc.com",
)

# Archive-capable public Ethereum Mainnet RPCs for historical 24h / 7d APR eth_call
DEFAULT_ARCHIVE_RPCS: tuple[str, ...] = (
    "https://eth.drpc.org",
    "https://rpc.mevblocker.io",
    "https://1rpc.io/eth",
    "https://ethereum-rpc.publicnode.com",
    "https://eth.llamarpc.com",
)

# StakingRouter module status enum (IStakingModule / StakingRouter)
STAKING_MODULE_STATUS: dict[int, str] = {
    0: "Active",
    1: "DepositsPaused",
    2: "Stopped",
}

# Approximate Ethereum PoS block counts (12 seconds / slot)
BLOCKS_PER_DAY = 7_200
BLOCKS_PER_WEEK = 50_400
SECONDS_PER_YEAR = 365.0 * 86_400.0
