"""Zero-dependency pure-Python Ethereum Keccak-256, ABI codec, and Multicall3 support."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

# Keccak-f[1600] round constants (24 rounds)
_KECCAK_RC: tuple[int, ...] = (
    0x0000000000000001,
    0x0000000000008082,
    0x800000000000808A,
    0x8000000080008000,
    0x000000000000808B,
    0x0000000080000001,
    0x8000000080008081,
    0x8000000000008009,
    0x000000000000008A,
    0x0000000000000088,
    0x0000000080008009,
    0x000000008000000A,
    0x000000008000808B,
    0x800000000000008B,
    0x8000000000008089,
    0x8000000000008003,
    0x8000000000008002,
    0x8000000000000080,
    0x000000000000800A,
    0x800000008000000A,
    0x8000000080008081,
    0x8000000000008080,
    0x0000000080000001,
    0x8000000080008008,
)

# Rotation offsets r[x][y]
_KECCAK_R: tuple[tuple[int, ...], ...] = (
    (0, 36, 3, 41, 18),
    (1, 44, 10, 45, 2),
    (62, 6, 43, 15, 61),
    (28, 55, 25, 21, 56),
    (27, 20, 39, 8, 14),
)

_MASK64 = (1 << 64) - 1


def _rotl64(value: int, shift: int) -> int:
    if shift == 0:
        return value & _MASK64
    return ((value << shift) | (value >> (64 - shift))) & _MASK64


def _keccak_f1600(state: list[list[int]]) -> None:
    for rc in _KECCAK_RC:
        # Theta
        c = [
            state[x][0] ^ state[x][1] ^ state[x][2] ^ state[x][3] ^ state[x][4]
            for x in range(5)
        ]
        d = [c[(x - 1) % 5] ^ _rotl64(c[(x + 1) % 5], 1) for x in range(5)]
        for x in range(5):
            dx = d[x]
            for y in range(5):
                state[x][y] ^= dx

        # Rho and Pi
        b = [[0, 0, 0, 0, 0] for _ in range(5)]
        for x in range(5):
            for y in range(5):
                b[y][(2 * x + 3 * y) % 5] = _rotl64(state[x][y], _KECCAK_R[x][y])

        # Chi
        for x in range(5):
            for y in range(5):
                state[x][y] = b[x][y] ^ ((~b[(x + 1) % 5][y]) & b[(x + 2) % 5][y])

        # Iota
        state[0][0] ^= rc


def keccak256(data: bytes) -> bytes:
    """Compute Ethereum Keccak-256 (0x01 domain separator, NOT NIST SHA3-256)."""
    rate = 136  # (1600 - 2*256) / 8
    padded = bytearray(data)
    padded.append(0x01)
    while len(padded) % rate != rate - 1:
        padded.append(0x00)
    padded.append(0x80)

    state = [[0, 0, 0, 0, 0] for _ in range(5)]
    for offset in range(0, len(padded), rate):
        block = padded[offset : offset + rate]
        for i in range(rate // 8):
            lane = int.from_bytes(block[8 * i : 8 * i + 8], "little")
            state[i % 5][i // 5] ^= lane
        _keccak_f1600(state)

    out = bytearray()
    for i in range(4):
        out.extend(state[i % 5][i // 5].to_bytes(8, "little"))
    return bytes(out)


def function_selector(signature: str) -> str:
    """Return 0x-prefixed 4-byte ABI selector for a canonical function signature."""
    return "0x" + keccak256(signature.encode("utf-8")).hex()[:8]


def event_topic(signature: str) -> str:
    """Return 0x-prefixed 32-byte event topic0 hash."""
    return "0x" + keccak256(signature.encode("utf-8")).hex()


def encode_uint256(value: int) -> str:
    """Encode an unsigned 256-bit integer as 64 lowercase hex chars (no 0x)."""
    if value < 0 or value >= (1 << 256):
        raise ValueError(f"uint256 out of range: {value}")
    return f"{value:064x}"


def encode_address(address: str) -> str:
    """Encode an Ethereum address as a 32-byte ABI word (no 0x)."""
    clean = address.lower().removeprefix("0x")
    if len(clean) != 40:
        raise ValueError(f"Invalid Ethereum address: {address}")
    int(clean, 16)
    return clean.rjust(64, "0")


def encode_call(signature: str, *uint256_args: int) -> str:
    """Encode a Solidity call with zero or more uint256 arguments."""
    return function_selector(signature) + "".join(encode_uint256(a) for a in uint256_args)


def strip_0x(hex_data: str) -> str:
    return hex_data[2:] if hex_data.startswith(("0x", "0X")) else hex_data


def decode_uint256(hex_data: str, word_index: int = 0) -> int:
    raw = strip_0x(hex_data)
    start = word_index * 64
    end = start + 64
    if len(raw) < end:
        raise ValueError(f"ABI payload too short for word {word_index}: {len(raw)} hex chars")
    return int(raw[start:end], 16)


def decode_bool(hex_data: str, word_index: int = 0) -> bool:
    return decode_uint256(hex_data, word_index) != 0


def decode_address(hex_data: str, word_index: int = 0) -> str:
    raw = strip_0x(hex_data)
    start = word_index * 64
    end = start + 64
    if len(raw) < end:
        raise ValueError(f"ABI payload too short for address at word {word_index}")
    return "0x" + raw[start + 24 : end].lower()


def decode_uint256_array(hex_data: str) -> list[int]:
    """Decode ABI-encoded dynamic uint256[] return value."""
    raw = strip_0x(hex_data)
    offset_bytes = int(raw[0:64], 16)
    pos = offset_bytes * 2
    length = int(raw[pos : pos + 64], 16)
    pos += 64
    return [int(raw[pos + 64 * i : pos + 64 * (i + 1)], 16) for i in range(length)]


def decode_staking_modules(hex_data: str) -> list[dict[str, object]]:
    """Decode StakingRouter.getStakingModules() dynamic StakingModule[] payload."""
    raw = strip_0x(hex_data)
    if len(raw) < 128:
        raise ValueError("StakingModules payload too short")
    arr_off = int(raw[0:64], 16) * 2
    arr_len = int(raw[arr_off : arr_off + 64], 16)
    arr_body = raw[arr_off + 64 :]

    modules: list[dict[str, object]] = []
    for idx in range(arr_len):
        el_off = int(arr_body[idx * 64 : (idx + 1) * 64], 16) * 2
        s = arr_body[el_off:]

        def word(i: int) -> int:
            return int(s[i * 64 : (i + 1) * 64], 16)

        name_off = word(6) * 2
        name_len = int(s[name_off : name_off + 64], 16)
        name_hex = s[name_off + 64 : name_off + 64 + name_len * 2]
        name = bytes.fromhex(name_hex).decode("utf-8", errors="replace")

        modules.append(
            {
                "id": word(0),
                "staking_module_address": "0x" + s[64 + 24 : 128].lower(),
                "staking_module_fee_bp": word(2),
                "treasury_fee_bp": word(3),
                "stake_share_limit_bp": word(4),
                "status": word(5),
                "name": name,
                "last_deposit_at": word(7),
                "last_deposit_block": word(8),
                "exited_validators_count": word(9),
                "priority_exit_share_threshold_bp": word(10),
                "max_deposits_per_block": word(11),
                "min_deposit_block_distance": word(12),
            }
        )
    return modules


@dataclass(frozen=True)
class Call3:
    """Single call item for Multicall3.aggregate3((address,bool,bytes)[])."""

    target: str
    allow_failure: bool
    call_data: str


@dataclass(frozen=True)
class Call3Result:
    """Single result item from Multicall3.aggregate3."""

    success: bool
    return_data: str


def encode_aggregate3(calls: Sequence[Call3]) -> str:
    """ABI-encode Multicall3.aggregate3((address,bool,bytes)[])."""
    selector = function_selector("aggregate3((address,bool,bytes)[])")
    # Outer tuple has 1 dynamic parameter: offset = 32 bytes
    parts: list[str] = [encode_uint256(32), encode_uint256(len(calls))]

    # Encode each Call3 tuple relative to the start of the array element area
    encoded_tuples: list[str] = []
    for c in calls:
        data_bytes = bytes.fromhex(strip_0x(c.call_data))
        pad_len = (32 - (len(data_bytes) % 32)) % 32
        padded_data = data_bytes.hex() + ("00" * pad_len)
        tuple_hex = (
            encode_address(c.target)
            + encode_uint256(1 if c.allow_failure else 0)
            + encode_uint256(96)  # dynamic bytes starts after 3 head words (3 * 32)
            + encode_uint256(len(data_bytes))
            + padded_data
        )
        encoded_tuples.append(tuple_hex)

    # Offsets for each element are relative to the start of the element head area
    head_size_bytes = len(calls) * 32
    cursor_bytes = head_size_bytes
    for t in encoded_tuples:
        parts.append(encode_uint256(cursor_bytes))
        cursor_bytes += len(t) // 2

    parts.extend(encoded_tuples)
    return selector + "".join(parts)


def decode_aggregate3(hex_data: str) -> list[Call3Result]:
    """ABI-decode Multicall3.aggregate3 return value (bool,bytes)[]."""
    raw = strip_0x(hex_data)
    if len(raw) < 128:
        raise ValueError("Multicall3 response too short")
    arr_off = int(raw[0:64], 16) * 2
    arr_len = int(raw[arr_off : arr_off + 64], 16)
    arr_body = raw[arr_off + 64 :]

    results: list[Call3Result] = []
    for idx in range(arr_len):
        el_off = int(arr_body[idx * 64 : (idx + 1) * 64], 16) * 2
        el = arr_body[el_off:]
        success = int(el[0:64], 16) != 0
        bytes_off = int(el[64:128], 16) * 2
        bytes_len = int(el[bytes_off : bytes_off + 64], 16)
        payload = el[bytes_off + 64 : bytes_off + 64 + bytes_len * 2]
        results.append(Call3Result(success=success, return_data="0x" + payload))
    return results
