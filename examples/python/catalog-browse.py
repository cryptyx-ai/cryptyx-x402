#!/usr/bin/env python3
"""
catalog-browse.py — zero-wallet discovery of the CRYPTYX x402 catalog.

Reads https://cryptyx.ai/.well-known/x402 and pretty-prints every priced
endpoint with its price, method, input schema, and output example.

Nothing is signed, nothing is paid. Just a GET + a parse. Agents use this
as the first call when they land on CRYPTYX for the first time.

Usage:
    pip install -r requirements.txt
    python catalog-browse.py
"""
import json
import sys
import requests

ORIGIN = "https://cryptyx.ai"
WELL_KNOWN = f"{ORIGIN}/.well-known/x402"


def main() -> int:
    print(f"GET {WELL_KNOWN}\n")
    r = requests.get(WELL_KNOWN, timeout=10)
    r.raise_for_status()
    manifest = r.json()

    print("=" * 72)
    print(f"  {manifest['serviceName']} — {manifest.get('description', '')[:120]}...")
    print(f"  Category: {manifest['category']}")
    print(f"  Network:  {manifest['network']}  (asset: {manifest['asset']})")
    print(f"  Endpoints: {manifest['endpoints']}")
    print(f"  Provider: {manifest['providerUrl']}")
    print("=" * 72)

    resources = manifest.get("resources", [])
    # Group by price tier for a scannable view
    by_tier = {}
    for r in resources:
        amount = str(r["price"]["amount"])
        by_tier.setdefault(amount, []).append(r)

    for tier in sorted(by_tier.keys(), key=lambda t: float(t)):
        tier_routes = by_tier[tier]
        print(f"\n──── ${tier} USDC ({len(tier_routes)} endpoints) ────")
        for route in tier_routes:
            path = route["url"].replace(ORIGIN, "")
            print(f"\n  {route['method']:4s}  {path}")
            print(f"        {route['agentWhenToUse']}")
            if "inputSchema" in route:
                props = (route["inputSchema"] or {}).get("properties", {})
                if props:
                    for name, spec in props.items():
                        desc = (spec.get("description") or "")[:70]
                        print(f"          • {name:16s} {spec.get('type','?'):8s}  {desc}")

    print(f"\n{'=' * 72}")
    print(f"  Canonical error responses: {', '.join(sorted(manifest.get('canonicalErrors', {}).keys()))}")
    print(f"  Docs: {manifest.get('docs')}")
    print("=" * 72)
    print(f"\nNext: run `python slicer-demo.py` to make a paid call ($0.05 USDC).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
