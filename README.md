# CRYPTYX x402

Quickstart examples for the CRYPTYX x402 API in Node and Python. It is agent-native: you pay per call in USDC on Base, with no sign-up.

Full documentation: https://cryptyx.ai/docs/x402

## 1. First call, no wallet

The catalogue is free. It lists every route with its price, the covered assets and the readings a rule can use, with their IDs.

```bash
curl https://cryptyx.ai/api/v1/catalog
```

To print the priced routes with their inputs, run the catalogue script. No wallet is needed and nothing is paid.

```bash
node examples/node/catalog-browse.js
```

## 2. Install

Install the dependencies before you provide any wallet key.

Node 20 or later:

```bash
cd examples/node
npm ci
```

Python 3.10 or later:

```bash
cd examples/python
python3 -m venv .venv && . .venv/bin/activate
pip install --require-hashes -r requirements.txt
```

`npm ci` installs the exact versions in `package-lock.json`. `--require-hashes` checks every Python package against the hashes in `requirements.txt`.

## 3. See the offer, no key

`--dry-run` asks for the route's payment offer and checks it against the spend guard. Nothing is signed.

```bash
node slicer-demo.js --dry-run        # or: python slicer-demo.py --dry-run
```

Expected output:

```
POST https://cryptyx.ai/api/metrics/slicer
Rule:           7-day return gt 1.5 on BTC (cooldown 7d)
Spend cap:      $0.05 USDC on Base, to 0x0cD2c9724F185a029101b4AEACf3F114415c394f only

Offer:          $0.05 USDC on Base to 0x0cD2c9724F185a029101b4AEACf3F114415c394f, valid 300s
Spend guard:    passes. Dry run: nothing was signed or paid.
```

## 4. Paid call

Use a dedicated wallet that holds only a few USDC on Base, never your main wallet. The demos read its key from `WALLET_PRIVATE_KEY`. Entering it with `read -s` keeps it off the screen and out of your shell history:

```bash
read -rs WALLET_PRIVATE_KEY && export WALLET_PRIVATE_KEY
node slicer-demo.js --asset ETH --threshold 2        # or: python slicer-demo.py --asset ETH --threshold 2
```

The demo accepts these flags:
- `--asset` takes an asset symbol.
- `--metric` takes a reading ID from the catalogue. The default is the 7-day return.
- `--threshold` takes a z-score threshold.
- `--operator` takes `gt`, `lt`, `gte`, `lte` or `abs_gt`.

Both `--asset ETH` and `--asset=ETH` work. In Node, write a negative threshold as `--threshold=-1.5`.

### Spend guard

Before anything is signed, the demo checks the server's offer. It refuses to sign unless all of these hold:

- Network: Base mainnet (`eip155:8453`)
- Token: USDC on Base (`0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913`)
- Recipient: the CRYPTYX treasury (`0x0cD2c9724F185a029101b4AEACf3F114415c394f`)
- Amount: at most the demo's cap, which is $0.05 for this route
- Validity window: 600 seconds or less

The demo signs at most one payment per run. To call another route, change the demo's spend cap to that route's price from the catalogue.

### Expected output

The demo prints the settlement receipt first, then the result:

```
Settled:        tx 0x…
==========================================================================
  SLICER RESULT: 7-day return gt 2  on  ETH
==========================================================================
  Observations:     …
  Triggers (raw):   …
  Triggers active:  …  (cooldown 7d)
  Trigger rate:     …

  Per-horizon forward-return stats:
    1d     n=…  mean=…  hit_rate=…  sharpe=…
    …
```

Any value the server does not return prints as `n/a`.

Sometimes no receipt comes back, or the request fails after signing. In that case the demo reports that settlement is unknown. Check the wallet's USDC transfers on Base before you retry: a transfer to the CRYPTYX treasury means the payment went through.

## Supported runtimes

- Node 20 or later, tested on 20 and 22
- Python 3.10 or later, tested on 3.10 and 3.12
- Payments use x402 v2, in USDC on Base mainnet

## Tests

```bash
cd examples/node && npm test
cd examples/python && python -m unittest discover -s tests
```

The tests use a fake signer, so they need no keys, no network and no payments.

Not investment advice.
