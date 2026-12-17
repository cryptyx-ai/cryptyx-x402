#!/usr/bin/env node
/**
 * slicer-demo.js — paid x402 call to CRYPTYX's single-reading z-score backtest.
 *
 * Uses @x402/axios for the 402 -> sign -> settle flow, behind a spend guard:
 * the SDK may only sign an offer on Base mainnet, in USDC, to the CRYPTYX
 * treasury, for at most MAX_AMOUNT (the slicer's listed price), once per run.
 * Anything else is refused before a signature is made.
 *
 * Usage (Node 20+). Install first, then provide the key:
 *   npm ci
 *   node slicer-demo.js --dry-run          # shows the live offer; no key, nothing signed
 *   export WALLET_PRIVATE_KEY=0x...         # a dedicated wallet holding only a few USDC on Base
 *   node slicer-demo.js [--asset BTC] [--metric <reading id>] [--threshold 1.5] [--operator gt]
 *
 * Flags take `--flag value` or `--flag=value` (negative numbers: --threshold=-1.5).
 *   --asset      Asset symbol (default: BTC)
 *   --metric     Reading ID (default: the 7-day return reading). Reading IDs are
 *                listed in the free catalogue: GET https://cryptyx.ai/api/v1/catalog
 *   --threshold  Z-score threshold (default: 1.5)
 *   --operator   gt | lt | gte | lte | abs_gt (default: gt)
 *   --dry-run    Fetch and check the payment offer, sign nothing
 */

import axios from 'axios';
import { privateKeyToAccount } from 'viem/accounts';
import { wrapAxiosWithPayment } from '@x402/axios';
import { ExactEvmScheme } from '@x402/evm';
import { parseSlicerArgs, readingLabel, UsageError } from './lib/args.js';
import {
  CRYPTYX_PAY_TO, createGuardedClient, selectOffer, decodeHeaderJson, readReceipt, reconcileHint,
  formatUsdc, pct, num, count,
} from './lib/guard.js';

const ORIGIN = 'https://cryptyx.ai';
const ENDPOINT = `${ORIGIN}/api/metrics/slicer`;
/** Spend cap in USDC atomic units (6 decimals): 50000 = $0.05, the slicer's listed price. */
const MAX_AMOUNT = 50000n;
// Identifies this quickstart in CRYPTYX's request log (a client class, nothing about you or your wallet).
const HEADERS = { 'User-Agent': 'cryptyx-x402-client/0.3.0 (cryptyx-x402 example; node)' };

function usage() {
  return `Usage: node slicer-demo.js [--asset BTC] [--metric <reading id>] [--threshold 1.5] [--operator gt] [--dry-run]
Reading IDs: GET ${ORIGIN}/api/v1/catalog (free). Default reading: 7-day return.`;
}

// 1. Validate flags BEFORE touching the wallet key.
let opts;
try {
  opts = parseSlicerArgs(process.argv.slice(2));
} catch (err) {
  if (!(err instanceof UsageError)) throw err;
  console.error(`ERROR: ${err.message}\n${usage()}`);
  process.exit(64);
}
if (opts.help) {
  console.log(usage());
  process.exit(0);
}

const { asset, metric, threshold, operator } = opts;
const label = readingLabel(metric);
const body = { asset, metric_id: metric, threshold, operator, cooldown_days: 7 };

console.log(`POST ${ENDPOINT}`);
console.log(`Rule:           ${label} ${operator} ${threshold} on ${asset} (cooldown 7d)`);
console.log(`Spend cap:      ${formatUsdc(MAX_AMOUNT)} USDC on Base, to ${CRYPTYX_PAY_TO} only\n`);

const http = axios.create({ headers: HEADERS, timeout: 30_000 });

function describeOffer(offer) {
  return `${formatUsdc(offer.amount)} USDC on Base to ${offer.payTo}, valid ${offer.maxTimeoutSeconds}s`;
}

// 2. Dry run: fetch the live challenge, run the guard, sign nothing.
if (opts.dryRun) {
  try {
    const res = await http.post(ENDPOINT, body, { validateStatus: () => true });
    if (res.status !== 402) {
      console.error(`Expected a 402 payment challenge, got HTTP ${res.status}.`);
      process.exit(2);
    }
    // x402 v2 puts the challenge in the PAYMENT-REQUIRED header (base64 JSON).
    const challenge = decodeHeaderJson(res.headers['payment-required']);
    if (!challenge) throw new Error('the 402 response has no readable PAYMENT-REQUIRED header');
    const offer = selectOffer(challenge, { maxAmount: MAX_AMOUNT, resourceUrl: ENDPOINT });
    console.log(`Offer:          ${describeOffer(offer)}`);
    console.log('Spend guard:    passes. Dry run: nothing was signed or paid.');
    process.exit(0);
  } catch (err) {
    console.error(`Dry run failed: ${err.message}`);
    process.exit(2);
  }
}

// 3. Paid call. Only now is the key read.
const KEY = process.env.WALLET_PRIVATE_KEY;
if (!KEY || !/^(0x)?[0-9a-fA-F]{64}$/.test(KEY.trim())) {
  console.error('ERROR: set WALLET_PRIVATE_KEY to the 32-byte hex key of a dedicated, low-balance Base wallet.');
  process.exit(1);
}
const account = privateKeyToAccount(KEY.trim().startsWith('0x') ? KEY.trim() : `0x${KEY.trim()}`);
console.log(`Paying wallet:  ${account.address}`);

let signedOffer = null;
const client = createGuardedClient(new ExactEvmScheme(account), {
  maxAmount: MAX_AMOUNT,
  resourceUrl: ENDPOINT,
  onSigned: (offer) => {
    signedOffer = offer;
    console.log(`Signed:         ${describeOffer(offer)}`);
  },
});
const api = wrapAxiosWithPayment(http, client);

let res;
try {
  res = await api.post(ENDPOINT, body);
} catch (err) {
  const status = err.response?.status ?? 'no response';
  console.error(`Request failed (${status}): ${err.message}`);
  if (!signedOffer) {
    console.error('Nothing was signed, so nothing was paid.');
    process.exit(2);
  }
  const receipt = readReceipt(err.response?.headers?.['payment-response']);
  if (receipt.status === 'failed') {
    console.error(`Settlement failed: ${receipt.reason}. No charge was made.`);
  } else {
    console.error(`  ${reconcileHint(account.address)}`);
  }
  process.exit(3);
}

const receipt = readReceipt(res.headers['payment-response']);
if (res.status !== 200) {
  console.error(`Payment not accepted (HTTP ${res.status}).`);
  if (receipt.status === 'settled') console.error(`  A receipt was returned anyway: tx ${receipt.transaction}`);
  else if (receipt.status === 'unknown' && signedOffer) console.error(`  ${reconcileHint(account.address)}`);
  process.exit(3);
}
if (receipt.status === 'settled') {
  console.log(`Settled:        tx ${receipt.transaction}\n                https://basescan.org/tx/${receipt.transaction}\n`);
} else if (receipt.status === 'failed') {
  console.log(`Settlement reported failed: ${receipt.reason}\n`);
} else {
  console.log(`Settlement:     unknown (${receipt.reason}).\n  ${reconcileHint(account.address)}\n`);
}

// 4. Results. Missing values print as n/a, never as zero.
const r = res.data && typeof res.data === 'object' ? res.data : {};
const s = r.summary && typeof r.summary === 'object' ? r.summary : {};
console.log('='.repeat(72));
console.log(`  SLICER RESULT: ${label} ${operator} ${threshold}  on  ${asset}`);
console.log('='.repeat(72));
console.log(`  Observations:     ${count(s.n_observations)}`);
console.log(`  Triggers (raw):   ${count(s.n_triggers_raw)}`);
console.log(`  Triggers active:  ${count(s.n_triggers)}  (cooldown 7d)`);
console.log(`  Trigger rate:     ${pct(s.trigger_rate, 1)}`);

console.log('\n  Per-horizon forward-return stats:');
for (const [horizon, stats] of Object.entries(s.horizons || {})) {
  if (!stats || typeof stats !== 'object') continue;
  console.log(`    ${horizon.padEnd(5)}  n=${count(stats.n).padStart(4)}  ` +
    `mean=${pct(stats.mean_return ?? stats.mean).padStart(7)}  ` +
    `hit_rate=${pct(stats.hit_rate, 1)}  ` +
    `sharpe=${num(stats.sharpe)}`);
}
if (typeof s.sharpe_withheld === 'string') console.log(`  Note: ${s.sharpe_withheld}`);

const hints = Array.isArray(r._next?.hints) ? r._next.hints : [];
if (hints.length) {
  console.log('\n  SUGGESTED NEXT CALLS (from response _next block):');
  for (const h of hints.slice(0, 3)) {
    const price = typeof h.price_usd === 'number' ? `$${h.price_usd.toFixed(2)}` : 'price n/a';
    console.log(`    • ${h.method ?? '?'} ${h.path ?? '?'}  (${price})`);
    console.log(`      ${String(h.reason ?? '').slice(0, 100)}`);
  }
}
console.log();
