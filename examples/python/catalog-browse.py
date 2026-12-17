#!/usr/bin/env python3
"""
catalog-browse.py — wallet-free discovery of the CRYPTYX x402 routes.

Reads https://cryptyx.ai/.well-known/x402 and prints every priced route with
its price (as listed by the server), method, when to use it, its input fields
and the top-level fields of its example output.

Nothing is signed, nothing is paid. Just a GET + a parse. Agents use this as
a first call. For the asset list, the readings a rule can use and their IDs,
see the free catalogue: GET https://cryptyx.ai/api/v1/catalog

Usage (Python 3.10+):
    pip install --require-hashes -r requirements.txt
    python catalog-browse.py
"""
import sys

import requests

ORIGIN = "https://cryptyx.ai"
WELL_KNOWN = f"{ORIGIN}/.well-known/x402"
SLICER_URL = f"{ORIGIN}/api/metrics/slicer"


def usd(amount) -> str:
    return f"${amount:.2f}" if isinstance(amount, (int, float)) and not isinstance(amount, bool) else "price n/a"


def main() -> int:
    print(f"GET {WELL_KNOWN}\n")
    r = requests.get(WELL_KNOWN, headers={"Accept": "application/json"}, timeout=15)
    r.raise_for_status()
    manifest = r.json()

    print("=" * 72)
    print(f"  {manifest.get('serviceName', 'n/a')} — {(manifest.get('description') or '')[:120]}...")
    print(f"  Category: {manifest.get('category', 'n/a')}")
    print(f"  Network:  {manifest.get('network', 'n/a')}  (asset: {manifest.get('asset', 'n/a')})")
    print(f"  Routes:   {manifest.get('endpoints', 'n/a')}")
    print(f"  Provider: {manifest.get('providerUrl', 'n/a')}")
    print("=" * 72)

    resources = manifest.get("resources") or []
    # Group by listed price for a scannable view.
    by_tier = {}
    for res in resources:
        amount = (res.get("price") or {}).get("amount")
        key = float(amount) if isinstance(amount, (int, float)) else float("nan")
        by_tier.setdefault(key, []).append(res)

    for tier in sorted(by_tier, key=lambda t: (t != t, t)):
        routes = by_tier[tier]
        plural = "" if len(routes) == 1 else "s"
        print(f"\n──── {usd(tier if tier == tier else None)} USDC ({len(routes)} route{plural}) ────")
        for route in routes:
            path = str(route.get("url", "")).replace(ORIGIN, "")
            print(f"\n  {str(route.get('method', '?')):4s}  {path}")
            print(f"        {route.get('agentWhenToUse') or route.get('description') or ''}")
            props = (route.get("inputSchema") or {}).get("properties") or {}
            for name, spec in props.items():
                spec = spec or {}
                desc = (spec.get("description") or "")[:70]
                print(f"          • {name:16s} {str(spec.get('type', '?')):8s}  {desc}")
            example = route.get("outputExample")
            if isinstance(example, dict) and example:
                keys = list(example)
                more = ", …" if len(keys) > 10 else ""
                print(f"          returns: {', '.join(keys[:10])}{more}")

    print(f"\n{'=' * 72}")
    print(f"  Canonical error responses: {', '.join(sorted((manifest.get('canonicalErrors') or {}).keys()))}")
    print(f"  Docs: {manifest.get('docs', 'n/a')}")
    print("=" * 72)
    slicer = next((res for res in resources if res.get("url") == SLICER_URL), {})
    price = usd((slicer.get("price") or {}).get("amount"))
    print(f"\nNext: `python slicer-demo.py --dry-run` shows the live offer for a backtest "
          f"(listed at {price} USDC); drop --dry-run to pay it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
