"""Zero-dependency Ethereum JSON-RPC client with failover, pinned-block Multicall3, and dual-RPC cross-check."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Sequence

from .abi import Call3, Call3Result, decode_aggregate3, encode_aggregate3
from .contracts import DEFAULT_PUBLIC_RPCS, MULTICALL3_ADDRESS

USER_AGENT = "lido-staking-risk-verifier/0.1.0 (+https://research.lido.fi)"


class RpcError(RuntimeError):
    """Raised when an Ethereum JSON-RPC request fails."""


@dataclass(frozen=True)
class BlockHeader:
    number: int
    timestamp: int
    block_hash: str


class EthRpcClient:
    """Minimal read-only JSON-RPC 2.0 client using Python stdlib urllib only."""

    def __init__(
        self,
        endpoints: Sequence[str] = DEFAULT_PUBLIC_RPCS,
        timeout_seconds: float = 15.0,
    ) -> None:
        if not endpoints:
            raise ValueError("At least one RPC endpoint URL is required")
        self.endpoints = tuple(endpoints)
        self.timeout_seconds = timeout_seconds
        self._req_id = 0
        self.last_used_endpoint: str | None = None

    def _next_id(self) -> int:
        self._req_id += 1
        return self._req_id

    def call_single_endpoint(
        self,
        endpoint: str,
        method: str,
        params: list[Any],
    ) -> Any:
        """Execute one JSON-RPC call against a specific endpoint."""
        payload = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": method,
                "params": params,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RpcError(f"RPC transport error on {endpoint} ({method}): {exc}") from exc

        try:
            body = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RpcError(f"Invalid JSON from {endpoint} ({method}): {raw[:160]}") from exc

        if not isinstance(body, dict):
            raise RpcError(f"Unexpected JSON-RPC response type from {endpoint}: {type(body).__name__}")
        if "error" in body and body["error"] is not None:
            raise RpcError(f"JSON-RPC error on {endpoint} ({method}): {body['error']}")
        if "result" not in body:
            raise RpcError(f"Missing result field from {endpoint} ({method})")
        return body["result"]

    def call(
        self,
        method: str,
        params: list[Any],
        preferred_endpoint: str | None = None,
    ) -> tuple[Any, str]:
        """Execute a JSON-RPC call with ordered failover across configured endpoints."""
        ordered = list(self.endpoints)
        if preferred_endpoint:
            ordered = [preferred_endpoint] + [u for u in ordered if u != preferred_endpoint]

        errors: list[str] = []
        for url in ordered:
            try:
                result = self.call_single_endpoint(url, method, params)
                self.last_used_endpoint = url
                return result, url
            except RpcError as exc:
                errors.append(str(exc))

        raise RpcError("All RPC endpoints failed:\n  - " + "\n  - ".join(errors))

    def get_chain_id(self, endpoint: str | None = None) -> tuple[int, str]:
        res, used = self.call("eth_chainId", [], preferred_endpoint=endpoint)
        return int(res, 16), used

    def get_block_number(self, endpoint: str | None = None) -> tuple[int, str]:
        res, used = self.call("eth_blockNumber", [], preferred_endpoint=endpoint)
        return int(res, 16), used

    def get_block_header(
        self,
        block_tag: str | int = "latest",
        endpoint: str | None = None,
    ) -> tuple[BlockHeader, str]:
        tag = hex(block_tag) if isinstance(block_tag, int) else block_tag
        res, used = self.call("eth_getBlockByNumber", [tag, False], preferred_endpoint=endpoint)
        if not isinstance(res, dict) or not res.get("number"):
            raise RpcError(f"Block {tag} not found on {used}")
        header = BlockHeader(
            number=int(res["number"], 16),
            timestamp=int(res["timestamp"], 16),
            block_hash=str(res.get("hash", "")),
        )
        return header, used

    def eth_call(
        self,
        to: str,
        data: str,
        block_tag: str | int = "latest",
        endpoint: str | None = None,
    ) -> tuple[str, str]:
        tag = hex(block_tag) if isinstance(block_tag, int) else block_tag
        res, used = self.call("eth_call", [{"to": to, "data": data}, tag], preferred_endpoint=endpoint)
        if not isinstance(res, str) or not res.startswith("0x"):
            raise RpcError(f"Unexpected eth_call response on {used}: {res!r}")
        return res, used

    def multicall3(
        self,
        calls: Sequence[Call3],
        block_tag: str | int = "latest",
        endpoint: str | None = None,
        fallback_individual: bool = True,
    ) -> tuple[list[Call3Result], str, str]:
        """Execute atomic Multicall3.aggregate3 at a pinned block, with optional per-call fallback."""
        encoded = encode_aggregate3(calls)
        try:
            raw, used = self.eth_call(
                MULTICALL3_ADDRESS,
                encoded,
                block_tag=block_tag,
                endpoint=endpoint,
            )
            if len(raw) <= 2:
                raise RpcError(f"Empty Multicall3 response from {used}")
            return decode_aggregate3(raw), used, "multicall3"
        except (RpcError, ValueError):
            if not fallback_individual:
                raise

        # Graceful fallback: pinned-block individual calls on the same endpoint
        results: list[Call3Result] = []
        used_ep = endpoint
        for call in calls:
            try:
                res, ep = self.eth_call(
                    call.target,
                    call.call_data,
                    block_tag=block_tag,
                    endpoint=used_ep,
                )
                used_ep = ep
                results.append(Call3Result(success=True, return_data=res))
            except RpcError:
                if call.allow_failure:
                    results.append(Call3Result(success=False, return_data="0x"))
                else:
                    raise
        return results, used_ep or self.endpoints[0], "individual_eth_call"
