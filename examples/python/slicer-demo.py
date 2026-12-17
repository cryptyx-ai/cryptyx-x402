#!/usr/bin/env python3
"""
slicer-demo.py — paid x402 call to CRYPTYX's single-reading z-score backtest.

Walks through the x402 flow explicitly (no SDK) so you can see each step:
ask, check the offer, sign an EIP-3009 USDC authorization on Base mainnet,
send it, read the settlement receipt. A spend guard (x402_guard.py) refuses
to sign anything that is not USDC on Base, to the CRYPTYX treasury, for at
most MAX_AMOUNT (the slicer's listed price), with a short validity window.

Usage (Python 3.10+). Install first, then provide the key:
    python3 -m venv .venv && . .venv/bin/activate
    pip install --require-hashes -r requirements.txt
    python slicer-demo.py --dry-run          # shows the live offer; no key, nothing signed
    export WALLET_PRIVATE_KEY=0x...           # a dedicated wallet holding only a few USDC on Base
    python slicer-demo.py

Flags (`--flag value` or `--flag=value`):
    --asset BTC            Asset symbol (default: BTC)
    --metric <reading id>  Reading ID (default: the 7-day return reading). Reading IDs
                           are listed in the free catalogue: GET https://cryptyx.ai/api/v1/catalog
    --threshold 1.5        Z-score threshold (default: 1.5)
    --operator gt          gt | lt | gte | lte | abs_gt (default: gt)
    --dry-run              Fetch and check the payment offer, sign nothing
"""
import argparse
import json
import math
import os
import re
import sys

import requests

from x402_guard import (
    CRYPTYX_PAY_TO,
    SpendGuardError,
    count,
    format_usdc,
    num,
    parse_challenge,
    pct,
    read_receipt,
    reconcile_hint,
    select_offer,
    sign_payment,
)

ORIGIN = "https://cryptyx.ai"
# Identifies this quickstart in CRYPTYX's request log (a client class, nothing about you or your wallet).
USER_AGENT = "cryptyx-x402-client/0.3.0 (cryptyx-x402 example; python)"
HEADERS = {"User-Agent": USER_AGENT}
ENDPOINT = f"{ORIGIN}/api/metrics/slicer"
# Spend cap in USDC atomic units (6 decimals): 50000 = $0.05, the slicer's listed price.
MAX_AMOUNT = 50000
# Machine default reading; shown to people by its label, never by the ID.
DEFAULT_METRIC = "TR_RET_7D"
DEFAULT_METRIC_LABEL = "7-day return"
OPERATORS = ["gt", "lt", "gte", "lte", "abs_gt"]


def reading_label(metric: str) -> str:
    return DEFAULT_METRIC_LABEL if metric.upper() == DEFAULT_METRIC else "the reading set with --metric"


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Paid x402 backtest of one reading on one asset, behind a spend guard.",
        epilog=f"Reading IDs: GET {ORIGIN}/api/v1/catalog (free). Default reading: {DEFAULT_METRIC_LABEL}.",
    )
    parser.add_argument("--asset", default="BTC", help="asset symbol (default: BTC)")
    parser.add_argument("--metric", default=DEFAULT_METRIC, metavar="READING_ID",
                        help=f"reading ID from the free catalogue (default: {DEFAULT_METRIC_LABEL})")
    parser.add_argument("--threshold", type=float, default=1.5, help="z-score threshold (default: 1.5)")
    parser.add_argument("--operator", default="gt", choices=OPERATORS)
    parser.add_argument("--dry-run", action="store_true", help="fetch and check the offer, sign nothing")
    args = parser.parse_args(argv)

    args.asset = args.asset.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{1,20}", args.asset):
        parser.error(f"--asset must be an asset symbol such as BTC, got {args.asset!r}")
    args.metric = args.metric.strip()
    if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", args.metric):
        parser.error("--metric must be a reading ID from the catalogue")
    if not math.isfinite(args.threshold):
        parser.error("--threshold must be a finite number")
    return args


def main() -> int:
    # 1. Validate flags BEFORE touching the wallet key.
    args = parse_args()
    label = reading_label(args.metric)
    body = {
        "asset": args.asset,
        "metric_id": args.metric,
        "threshold": args.threshold,
        "operator": args.operator,
        "cooldown_days": 7,
    }

    print(f"POST {ENDPOINT}")
    print(f"Rule:           {label} {args.operator} {args.threshold:g} on {args.asset} (cooldown 7d)")
    print(f"Spend cap:      {format_usdc(MAX_AMOUNT)} USDC on Base, to {CRYPTYX_PAY_TO} only\n")

    private_key = None
    if not args.dry_run:
        private_key = (os.environ.get("WALLET_PRIVATE_KEY") or "").strip()
        if not re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", private_key):
            print("ERROR: set WALLET_PRIVATE_KEY to the 32-byte hex key of a dedicated, low-balance Base wallet.",
                  file=sys.stderr)
            return 1

    # 2. Ask without paying; the 402 answer carries the offer.
    try:
        r1 = requests.post(ENDPOINT, json=body, headers=HEADERS, timeout=15, allow_redirects=False)
    except requests.RequestException as exc:
        print(f"Request failed: {exc}. Nothing was signed.", file=sys.stderr)
        return 2
    if r1.status_code != 402:
        print(f"Expected a 402 payment challenge, got HTTP {r1.status_code}: {r1.text[:400]}", file=sys.stderr)
        return 2

    try:
        challenge = parse_challenge(r1.headers, r1.text)
        offer = select_offer(challenge, MAX_AMOUNT, ENDPOINT)
    except SpendGuardError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Offer:          {format_usdc(offer['amount'])} USDC on Base to {offer['payTo']}, "
          f"valid {offer['maxTimeoutSeconds']}s")

    if args.dry_run:
        print("Spend guard:    passes. Dry run: nothing was signed or paid.")
        return 0

    # 3. Sign (only after the guard passes) and send.
    from eth_account import Account
    from eth_account.messages import encode_typed_data

    if not private_key.startswith("0x"):
        private_key = "0x" + private_key
    account = Account.from_key(private_key)
    print(f"Paying wallet:  {account.address}")

    def sign_typed_data(typed_data: dict) -> str:
        signed = Account.sign_message(encode_typed_data(full_message=typed_data), private_key=private_key)
        return signed.signature.hex()

    try:
        payment_signature, offer = sign_payment(
            challenge,
            payer=account.address,
            sign_typed_data=sign_typed_data,
            max_amount=MAX_AMOUNT,
            resource_url=ENDPOINT,
        )
    except SpendGuardError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"Signed:         {format_usdc(offer['amount'])} USDC authorization\n")

    try:
        r2 = requests.post(
            ENDPOINT,
            json=body,
            headers={**HEADERS, "PAYMENT-SIGNATURE": payment_signature},
            timeout=30,
            allow_redirects=False,
        )
    except requests.RequestException as exc:
        print(f"Paid request failed after signing: {exc}", file=sys.stderr)
        print(f"  {reconcile_hint(account.address)}", file=sys.stderr)
        return 3

    # 4. Receipt first, then the result.
    receipt = read_receipt(r2.headers.get("payment-response") or r2.headers.get("x-payment-response"))
    if r2.status_code != 200:
        print(f"Payment not accepted (HTTP {r2.status_code}): {r2.text[:300]}", file=sys.stderr)
        if receipt["status"] == "failed":
            print(f"  Settlement failed: {receipt['reason']}. No charge was made.", file=sys.stderr)
        elif receipt["status"] == "settled":
            print(f"  A receipt was returned anyway: tx {receipt['transaction']}", file=sys.stderr)
        else:
            print(f"  {reconcile_hint(account.address)}", file=sys.stderr)
        return 3

    if receipt["status"] == "settled":
        print(f"Settled:        tx {receipt['transaction']}\n"
              f"                https://basescan.org/tx/{receipt['transaction']}")
    elif receipt["status"] == "failed":
        print(f"Settlement reported failed: {receipt['reason']}")
    else:
        print(f"Settlement:     unknown ({receipt['reason']}).\n  {reconcile_hint(account.address)}")

    try:
        response = r2.json()
    except ValueError:
        print("The response body is not JSON; no result to show.", file=sys.stderr)
        return 3
    if not isinstance(response, dict):
        response = {}

    # Missing values print as n/a, never as zero.
    print("\n" + "=" * 72)
    print(f"  SLICER RESULT: {label} {args.operator} {args.threshold:g}  on  {args.asset}")
    print("=" * 72)
    summary = response.get("summary") if isinstance(response.get("summary"), dict) else {}
    print(f"  Observations:     {count(summary.get('n_observations'))}")
    print(f"  Triggers (raw):   {count(summary.get('n_triggers_raw'))}")
    print(f"  Triggers active:  {count(summary.get('n_triggers'))}  (cooldown 7d applied)")
    print(f"  Trigger rate:     {pct(summary.get('trigger_rate'), 1)}")

    print("\n  Per-horizon forward-return stats:")
    horizons = summary.get("horizons") if isinstance(summary.get("horizons"), dict) else {}
    for horizon, stats in horizons.items():
        if not isinstance(stats, dict):
            continue
        mean = stats.get("mean_return", stats.get("mean"))
        print(f"    {horizon:5s}  n={count(stats.get('n')):>4}  "
              f"mean={pct(mean, 2, signed=True):>7}  "
              f"hit_rate={pct(stats.get('hit_rate'), 1)}  "
              f"sharpe={num(stats.get('sharpe'))}")
    if isinstance(summary.get("sharpe_withheld"), str):
        print(f"  Note: {summary['sharpe_withheld']}")

    next_block = response.get("_next") if isinstance(response.get("_next"), dict) else {}
    hints = next_block.get("hints") if isinstance(next_block.get("hints"), list) else []
    if hints:
        print("\n  SUGGESTED NEXT CALLS (from response _next block):")
        for hint in hints[:3]:
            if not isinstance(hint, dict):
                continue
            price = hint.get("price_usd")
            price_text = f"${price:.2f}" if isinstance(price, (int, float)) else "price n/a"
            print(f"    • {hint.get('method', '?')} {hint.get('path', '?')}  ({price_text})")
            print(f"      {str(hint.get('reason', ''))[:100]}")

    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
