#!/usr/bin/env python3
"""
slicer-demo.py — paid x402 call to CRYPTYX's single-metric z-score backtest.

Signs an EIP-3009 USDC authorization on Base mainnet, pays $0.05, gets back
a full backtest of the specified metric + z-score condition over 5+ years
of history for the specified asset, with per-horizon forward returns.

Walks through the whole x402 flow explicitly (no magic SDK) so you can see
what each step does. In production, use the official x402 client library.

Usage:
    export WALLET_PRIVATE_KEY=0x...
    pip install -r requirements.txt
    python slicer-demo.py

Flags:
    --asset BTC            Asset symbol (default: BTC)
    --metric TR_ROC_180D   Metric id (default: TR_ROC_180D — 180d momentum)
    --threshold 1.5        Z-score threshold (default: 1.5)
    --operator gt          gt | lt | gte | lte | abs_gt (default: gt)
"""
import argparse
import base64
import json
import os
import sys
import time

import requests
from eth_account import Account
from eth_account.messages import encode_typed_data

ORIGIN = "https://cryptyx.ai"
# Identifies this quickstart in CRYPTYX's request log (a client class, nothing about you or your wallet).
USER_AGENT = "cryptyx-x402-client/0.2.1 (cryptyx-x402 example; python)"
HEADERS = {"User-Agent": USER_AGENT}
ENDPOINT = f"{ORIGIN}/api/metrics/slicer"
USDC_BASE = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
CHAIN_ID = 8453  # Base mainnet


def build_payload(asset: str, metric: str, threshold: float, operator: str) -> dict:
    return {
        "asset": asset,
        "metric_id": metric,
        "threshold": threshold,
        "operator": operator,
        "cooldown_days": 7,
    }


def sign_x402_payment(private_key: str, challenge: dict) -> str:
    """
    Signs an EIP-3009 TransferWithAuthorization and returns the base64-encoded
    PAYMENT-SIGNATURE header value expected by the x402 server.

    This is a simplified implementation. The official x402 python client
    (https://github.com/x402-foundation/x402/tree/main/python) handles edge
    cases, extensions, and version negotiation properly — prefer it in
    production.
    """
    accepts = challenge["accepts"][0]
    account = Account.from_key(private_key)

    valid_after = 0
    valid_before = int(time.time()) + accepts.get("maxTimeoutSeconds", 300)
    nonce = os.urandom(32).hex()

    typed_data = {
        "types": {
            "EIP712Domain": [
                {"name": "name",    "type": "string"},
                {"name": "version", "type": "string"},
                {"name": "chainId", "type": "uint256"},
                {"name": "verifyingContract", "type": "address"},
            ],
            "TransferWithAuthorization": [
                {"name": "from",        "type": "address"},
                {"name": "to",          "type": "address"},
                {"name": "value",       "type": "uint256"},
                {"name": "validAfter",  "type": "uint256"},
                {"name": "validBefore", "type": "uint256"},
                {"name": "nonce",       "type": "bytes32"},
            ],
        },
        "primaryType": "TransferWithAuthorization",
        "domain": {
            "name":              accepts["extra"]["name"],
            "version":           accepts["extra"]["version"],
            "chainId":           CHAIN_ID,
            "verifyingContract": accepts["asset"],
        },
        "message": {
            "from":        account.address,
            "to":          accepts["payTo"],
            "value":       int(accepts["amount"]),
            "validAfter":  valid_after,
            "validBefore": valid_before,
            "nonce":       bytes.fromhex(nonce),
        },
    }

    signed = Account.sign_message(encode_typed_data(full_message=typed_data), private_key=private_key)

    # x402 v2 payload: echo the resource and the exact `accepts` entry you signed for as `accepted`.
    # Without `accepted` the server matches no payment option and answers 402 again (nothing is charged).
    payload = {
        "x402Version": challenge["x402Version"],
        "resource":    challenge.get("resource"),
        "accepted":    accepts,
        "payload": {
            # hexbytes >= 1.0 (eth-account >= 0.13) drops the 0x prefix from .hex(); the facilitator needs it.
            "signature":    "0x" + signed.signature.hex().removeprefix("0x"),
            "authorization": {
                "from":        account.address,
                "to":          accepts["payTo"],
                "value":       str(accepts["amount"]),
                "validAfter":  str(valid_after),
                "validBefore": str(valid_before),
                "nonce":       f"0x{nonce}",
            },
        },
    }
    return base64.b64encode(json.dumps(payload).encode()).decode()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--asset", default="BTC")
    parser.add_argument("--metric", default="TR_ROC_180D")
    parser.add_argument("--threshold", type=float, default=1.5)
    parser.add_argument("--operator", default="gt", choices=["gt", "lt", "gte", "lte", "abs_gt"])
    args = parser.parse_args()

    private_key = os.environ.get("WALLET_PRIVATE_KEY")
    if not private_key:
        print("ERROR: set WALLET_PRIVATE_KEY env var (Base-mainnet-funded USDC wallet)", file=sys.stderr)
        return 1
    if not private_key.startswith("0x"):
        private_key = "0x" + private_key

    account = Account.from_key(private_key)
    body = build_payload(args.asset, args.metric, args.threshold, args.operator)

    print(f"Paying wallet:  {account.address}")
    print(f"POST {ENDPOINT}")
    print(f"Body:           {json.dumps(body)}\n")

    # Step 1: Hit the endpoint without payment, get the 402 challenge
    r1 = requests.post(ENDPOINT, json=body, headers=HEADERS, timeout=15)
    if r1.status_code != 402:
        print(f"Unexpected status {r1.status_code}: {r1.text[:400]}", file=sys.stderr)
        return 2
    challenge = r1.json()
    print(f"Got 402 challenge, scheme={challenge['accepts'][0]['scheme']}, "
          f"amount={challenge['accepts'][0]['amount']} atomic USDC "
          f"→ ${int(challenge['accepts'][0]['amount']) / 1e6:.2f}\n")

    # Step 2: Sign the challenge
    payment_signature = sign_x402_payment(private_key, challenge)
    print(f"Signed EIP-3009 authorization ({len(payment_signature)} chars base64)\n")

    # Step 3: Re-POST with the PAYMENT-SIGNATURE header
    print("POST with payment …")
    r2 = requests.post(
        ENDPOINT,
        json=body,
        headers={**HEADERS, "PAYMENT-SIGNATURE": payment_signature},
        timeout=30,
    )
    if r2.status_code != 200:
        print(f"Payment failed, status={r2.status_code}: {r2.text[:500]}", file=sys.stderr)
        return 3

    response = r2.json()
    tx_response = r2.headers.get("payment-response", "")
    print(f"\nSettled successfully. payment-response (first 60 chars): {tx_response[:60]}…")

    print("\n" + "=" * 72)
    print(f"  SLICER RESULT: {args.metric} {args.operator} {args.threshold}  on  {args.asset}")
    print("=" * 72)
    summary = response.get("summary", {})
    print(f"  Observations:     {summary.get('n_observations', 0)}")
    print(f"  Triggers (raw):   {summary.get('n_triggers_raw', 0)}")
    print(f"  Triggers active:  {summary.get('n_triggers', 0)}  (cooldown 7d applied)")
    print(f"  Trigger rate:     {summary.get('trigger_rate', 0):.1%}")

    print("\n  Per-horizon forward-return stats:")
    for horizon, stats in (summary.get("horizons") or {}).items():
        if not stats:
            continue
        print(f"    {horizon:5s}  n={stats.get('n', 0):4d}  "
              f"mean={stats.get('mean', 0) * 100:+6.2f}%  "
              f"hit_rate={stats.get('hit_rate', 0):.1%}  "
              f"sharpe={stats.get('sharpe', 0):+.2f}")

    # Suggested next calls (chain)
    next_block = response.get("_next", {})
    hints = next_block.get("hints", [])
    if hints:
        print("\n  SUGGESTED NEXT CALLS (from response _next block):")
        for hint in hints[:3]:
            print(f"    • {hint['method']} {hint['path']}  (${hint['price_usd']})")
            print(f"      {hint['reason'][:100]}")

    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
