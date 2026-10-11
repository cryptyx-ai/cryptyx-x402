# cryptyx-x402

Working quickstarts for calling [CRYPTYX](https://cryptyx.ai) via [x402](https://x402.org) — pay-per-call, no accounts, no API keys.

CRYPTYX ships 66 agent-native priced endpoints on Base mainnet, settled in USDC via the Coinbase Developer Platform facilitator. Standard calls cost $0.01-$0.05. Full catalog + per-endpoint schemas: <https://cryptyx.ai/.well-known/x402>

This repo gives you two things you can run right now:

1. **No-wallet discovery** — browse the catalog, read per-endpoint input/output schemas, and inspect pricing without spending a cent.
2. **Paid calls** — template code that signs an EIP-3009 USDC authorization and gets real responses back.

## Prerequisites

- Python 3.10+ or Node 18+
- (For paid calls only) A Base mainnet wallet with ≥ $1 USDC. For a $0.05 call like the slicer, $0.10 is enough for a few probes.

## Quickstart — no wallet needed

Browse CRYPTYX's full catalog and pick what you want to call:

**Python:**
```bash
pip install -r examples/python/requirements.txt
python examples/python/catalog-browse.py
```

**Node:**
```bash
cd examples/node && npm install
node catalog-browse.js
```

Either script prints every priced endpoint, its price, method, input schema, and output example. No payment, no wallet — just a `GET /.well-known/x402` and a parse.

## Quickstart — paid call

The slicer family is CRYPTYX's top-converting primitive: single-metric z-score backtest over 5+ years of history, with per-horizon forward returns and walk-forward out-of-sample validation.

**Python:**
```bash
export WALLET_PRIVATE_KEY=0x...   # Base-mainnet-funded USDC wallet
pip install -r examples/python/requirements.txt
python examples/python/slicer-demo.py
```

**Node:**
```bash
export WALLET_PRIVATE_KEY=0x...
cd examples/node && npm install
node slicer-demo.js
```

Both scripts call `POST /api/metrics/slicer` with a sample z-score query on BTC/ETH, signs the x402 payment challenge, and prints the full backtest response — triggers, per-horizon stats, walk-forward IS/OOS block.

## Response shape

Every priced CRYPTYX response includes a `_next` block with suggested next-call endpoints — price + rationale per hint. Agents use this to chain calls without hardcoded knowledge of the catalog. See [docs/response-shape.md](docs/response-shape.md).

## What else is in the catalog

Browse the full menu by category:

- **Grounding** — `/api/v1/agent-context` ($0.01) — one-call state snapshot for prompt priming
- **Signals** — `/api/signals/catalog`, `/api/signals/top`, `/api/signals/backtest` ($0.01-$0.05)
- **Factors** — `/api/metrics/slicer`, `/api/metrics/slicer/composite` ($0.05) — the quant primitive
- **Per-asset deep view** — `/api/asset/thesis`, `/api/asset/asymmetry`, `/api/asset/top-predictors` ($0.05)
- **Natural language** — `/api/intelligence/query` ($0.05) — ask anything in English, 60+ intent classes
- **Trade ideas** — `/api/v1/ai/trade-ideas` ($0.10) — fully-bundled ranked pack

See <https://cryptyx.ai/.well-known/x402> for the complete catalog with per-endpoint schemas.

## Why x402, why CRYPTYX

- **No accounts.** No signups, no email verification, no API keys that rotate. Your wallet IS your identity.
- **No prepaid credits.** Pay per call. Stop calling, stop paying.
- **Agent-native from day one.** Every response includes `_next` hints so your agent chains calls intelligently.
- **Real quantitative data.** 670+ metrics across 8 factor classes, 160+ walk-forward-validated signals, 5+ years of backtested history on 200+ digital assets.

## Beyond the quickstart

- Full docs: <https://cryptyx.ai/docs/x402>
- MCP server (for Claude Code / Cursor): [`@cryptyx/mcp-server`](https://github.com/cryptyx-ai/cryptyx-mcp-server) on npm
- x402 protocol: <https://x402.org>
- Issues or feature requests: file here on this repo.

## License

MIT. See [LICENSE](LICENSE).
