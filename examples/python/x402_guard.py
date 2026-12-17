"""
x402_guard.py — spend guard and payment builder for the CRYPTYX x402 examples.

The server's 402 challenge says what to sign: network, token contract,
recipient, amount and validity window. A client that signs whatever it is
offered can be talked into paying more, in another token or to someone else.
`sign_payment` checks every one of those BEFORE it calls the signer, and the
signer is passed in, so tests can use a fake one (no keys, no network).

Standard library only.
"""
from __future__ import annotations

import base64
import binascii
import json
import os
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

BASE_MAINNET = "eip155:8453"
CHAIN_ID = 8453
USDC_BASE = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
# CRYPTYX treasury: the only recipient these examples will pay.
CRYPTYX_PAY_TO = "0x0cD2c9724F185a029101b4AEACf3F114415c394f"
# EIP-712 domain of USDC on Base.
USDC_DOMAIN_NAME = "USD Coin"
USDC_DOMAIN_VERSION = "2"
# Longest validity window (seconds) we will sign for.
MAX_TIMEOUT_SECONDS = 600
USDC_DECIMALS = 6

_DIGITS = re.compile(r"^[0-9]+$")
_TX_HASH = re.compile(r"^0x[0-9a-fA-F]{64}$")


class SpendGuardError(Exception):
    """Raised when a challenge must not be signed. Nothing has been signed."""

    def __init__(self, message: str) -> None:
        super().__init__(f"Spend guard refused to sign: {message}")


def _same_address(a: Any, b: str) -> bool:
    return isinstance(a, str) and a.lower() == b.lower()


def check_offer(offer: Any, max_amount: int) -> List[str]:
    """Problems with one entry of the challenge's `accepts` list; empty means it may be signed."""
    if not isinstance(offer, dict):
        return ["offer is not an object"]
    problems = []
    if offer.get("scheme") != "exact":
        problems.append(f"scheme {offer.get('scheme')!r} is not 'exact'")
    if offer.get("network") != BASE_MAINNET:
        problems.append(f"network {offer.get('network')!r} is not Base mainnet ({BASE_MAINNET})")
    if not _same_address(offer.get("asset"), USDC_BASE):
        problems.append(f"token {offer.get('asset')!r} is not USDC on Base")
    if not _same_address(offer.get("payTo"), CRYPTYX_PAY_TO):
        problems.append(f"recipient {offer.get('payTo')!r} is not the CRYPTYX treasury")

    amount = offer.get("amount")
    if not isinstance(amount, str) or not _DIGITS.match(amount):
        problems.append(f"amount {amount!r} is not a whole number of atomic units")
    else:
        value = int(amount)
        if value <= 0:
            problems.append("amount is zero")
        if value > max_amount:
            problems.append(f"amount {amount} is above this demo's cap of {max_amount} ({format_usdc(max_amount)})")

    timeout = offer.get("maxTimeoutSeconds")
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= MAX_TIMEOUT_SECONDS:
        problems.append(f"validity window {timeout!r}s is outside 1-{MAX_TIMEOUT_SECONDS}s")

    extra = offer.get("extra")
    if not isinstance(extra, dict):
        problems.append("missing token domain (extra)")
    else:
        if extra.get("name") != USDC_DOMAIN_NAME or extra.get("version") != USDC_DOMAIN_VERSION:
            problems.append(f"token domain {(extra.get('name'), extra.get('version'))!r} is not USDC's")
        if extra.get("assetTransferMethod", "eip3009") != "eip3009":
            problems.append(f"transfer method {extra.get('assetTransferMethod')!r} is not eip3009")
        if extra.get("paymentFlow", "authorization") != "authorization":
            problems.append(f"payment flow {extra.get('paymentFlow')!r} is not supported")
    return problems


def select_offer(challenge: Any, max_amount: int, resource_url: Optional[str] = None) -> Dict[str, Any]:
    """Validates the whole challenge and returns the first acceptable offer, or raises SpendGuardError."""
    if not isinstance(challenge, dict):
        raise SpendGuardError("challenge is not an object")
    if challenge.get("x402Version") != 2:
        raise SpendGuardError(f"unsupported x402 version {challenge.get('x402Version')!r}")
    resource = challenge.get("resource")
    if resource_url and isinstance(resource, dict) and "url" in resource and resource["url"] != resource_url:
        raise SpendGuardError(f"challenge is for {resource['url']!r}, not {resource_url}")
    accepts = challenge.get("accepts")
    if not isinstance(accepts, list) or not accepts:
        raise SpendGuardError("challenge has no payment offers")
    reasons = []
    for i, offer in enumerate(accepts):
        problems = check_offer(offer, max_amount)
        if not problems:
            return offer
        reasons.append(f"offer {i}: {'; '.join(problems)}")
    raise SpendGuardError("no acceptable offer, nothing signed. " + " | ".join(reasons))


def decode_header_json(value: Optional[str]) -> Optional[Dict[str, Any]]:
    """Decodes a base64 JSON header (PAYMENT-REQUIRED / PAYMENT-RESPONSE); None if absent or malformed."""
    if not value:
        return None
    try:
        parsed = json.loads(base64.b64decode(value, validate=True).decode("utf-8"))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def parse_challenge(headers: Any, body_text: str) -> Dict[str, Any]:
    """Reads the 402 challenge: the PAYMENT-REQUIRED header (x402 v2), else a JSON body."""
    challenge = decode_header_json(headers.get("payment-required"))
    if challenge is not None:
        return challenge
    try:
        body = json.loads(body_text)
    except ValueError:
        raise SpendGuardError("the 402 response has no readable challenge (no PAYMENT-REQUIRED header, body is not JSON)")
    if not isinstance(body, dict):
        raise SpendGuardError("the 402 response body is not a challenge object")
    return body


def build_typed_data(offer: Dict[str, Any], payer: str, valid_before: int, nonce: bytes) -> Dict[str, Any]:
    """EIP-3009 TransferWithAuthorization for USDC on Base. Domain values are ours, not the server's."""
    return {
        "types": {
            "EIP712Domain": [
                {"name": "name", "type": "string"},
                {"name": "version", "type": "string"},
                {"name": "chainId", "type": "uint256"},
                {"name": "verifyingContract", "type": "address"},
            ],
            "TransferWithAuthorization": [
                {"name": "from", "type": "address"},
                {"name": "to", "type": "address"},
                {"name": "value", "type": "uint256"},
                {"name": "validAfter", "type": "uint256"},
                {"name": "validBefore", "type": "uint256"},
                {"name": "nonce", "type": "bytes32"},
            ],
        },
        "primaryType": "TransferWithAuthorization",
        "domain": {
            "name": USDC_DOMAIN_NAME,
            "version": USDC_DOMAIN_VERSION,
            "chainId": CHAIN_ID,
            "verifyingContract": USDC_BASE,
        },
        "message": {
            "from": payer,
            "to": CRYPTYX_PAY_TO,
            "value": int(offer["amount"]),
            "validAfter": 0,
            "validBefore": valid_before,
            "nonce": nonce,
        },
    }


def sign_payment(
    challenge: Any,
    *,
    payer: str,
    sign_typed_data: Callable[[Dict[str, Any]], str],
    max_amount: int,
    resource_url: Optional[str] = None,
    now: Optional[int] = None,
) -> Tuple[str, Dict[str, Any]]:
    """
    Checks the challenge, then signs once. Returns (PAYMENT-SIGNATURE header value, the offer signed).

    `sign_typed_data` receives the EIP-712 typed data and returns a 0x-hex signature.
    It is called only after every check passes, and at most once.
    """
    offer = select_offer(challenge, max_amount, resource_url)
    issued_at = int(time.time()) if now is None else now
    valid_before = issued_at + offer["maxTimeoutSeconds"]
    nonce = os.urandom(32)

    signature = sign_typed_data(build_typed_data(offer, payer, valid_before, nonce))
    if isinstance(signature, (bytes, bytearray)):
        signature = signature.hex()
    signature = "0x" + str(signature).removeprefix("0x")  # str.removeprefix needs Python 3.9+

    # x402 v2 payload: echo the resource and the exact offer signed as `accepted`.
    payload = {
        "x402Version": 2,
        "resource": challenge.get("resource"),
        "accepted": offer,
        "payload": {
            "signature": signature,
            "authorization": {
                "from": payer,
                "to": CRYPTYX_PAY_TO,
                "value": offer["amount"],
                "validAfter": "0",
                "validBefore": str(valid_before),
                "nonce": "0x" + nonce.hex(),
            },
        },
    }
    return base64.b64encode(json.dumps(payload).encode()).decode(), offer


def read_receipt(header_value: Optional[str]) -> Dict[str, str]:
    """Settlement receipt from PAYMENT-RESPONSE: status is 'settled', 'failed' or 'unknown'."""
    receipt = decode_header_json(header_value)
    if receipt is None:
        return {"status": "unknown", "reason": "no readable payment receipt in the response"}
    tx = receipt.get("transaction")
    if receipt.get("success") is True and isinstance(tx, str) and _TX_HASH.match(tx):
        return {"status": "settled", "transaction": tx}
    if receipt.get("success") is False:
        reason = receipt.get("errorReason")
        return {"status": "failed", "reason": reason if isinstance(reason, str) else "no reason given"}
    return {"status": "unknown", "reason": "the receipt has no success flag or transaction hash"}


def reconcile_hint(wallet: str) -> str:
    return (
        "Settlement unknown: do not retry yet.\n"
        f"  Check the wallet's USDC transfers on Base first: https://basescan.org/address/{wallet}#tokentxns\n"
        "  If a transfer to the CRYPTYX treasury appears, the payment went through."
    )


def format_usdc(atomic: Any) -> str:
    try:
        value = int(atomic)
    except (TypeError, ValueError):
        return "n/a"
    whole, frac = divmod(value, 10 ** USDC_DECIMALS)
    frac_text = str(frac).rjust(USDC_DECIMALS, "0").rstrip("0").ljust(2, "0")
    return f"${whole}.{frac_text}"


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v not in (float("inf"), float("-inf"))


def pct(v: Any, digits: int = 2, signed: bool = False) -> str:
    """Percent from a decimal fraction; 'n/a' when missing."""
    if not _is_num(v):
        return "n/a"
    return f"{v * 100:{'+' if signed else ''}.{digits}f}%"


def num(v: Any, digits: int = 2) -> str:
    return f"{v:+.{digits}f}" if _is_num(v) else "n/a"


def count(v: Any) -> str:
    return str(v) if isinstance(v, int) and not isinstance(v, bool) else "n/a"
