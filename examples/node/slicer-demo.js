#!/usr/bin/env node
/**
 * slicer-demo.js — paid x402 call to CRYPTYX's single-metric z-score backtest.
 *
 * Uses @x402/axios to auto-handle the 402 → sign → settle flow. In 10 lines
 * of real code you get a full 5-year backtest with per-horizon forward
 * returns on a $0.05 payment.
 *
 * Usage:
 *   export WALLET_PRIVATE_KEY=0x...
 *   npm install
 *   node slicer-demo.js [--asset BTC] [--metric TR_ROC_180D] [--threshold 1.5] [--operator gt]
 */

import axios from 'axios';
import { privateKeyToAccount } from 'viem/accounts';
import { wrapAxiosWithPaymentFromConfig } from '@x402/axios';
import { ExactEvmScheme } from '@x402/evm';

const ORIGIN = 'https://cryptyx.ai';
const ENDPOINT = `${ORIGIN}/api/metrics/slicer`;

// Parse flags
const args = Object.fromEntries(
  process.argv.slice(2).reduce((acc, a) => {
    if (a.startsWith('--')) {
      const [k, v] = a.slice(2).split('=');
      acc.push([k, v ?? true]);
    }
    return acc;
  }, []),
);
const asset = args.asset || 'BTC';
const metric = args.metric || 'TR_ROC_180D';
const threshold = Number(args.threshold ?? 1.5);
const operator = args.operator || 'gt';

const KEY = process.env.WALLET_PRIVATE_KEY;
if (!KEY) {
  console.error('ERROR: set WALLET_PRIVATE_KEY env var');
  process.exit(1);
}
const privateKey = KEY.startsWith('0x') ? KEY : `0x${KEY}`;
const account = privateKeyToAccount(privateKey);

// Wrapped axios auto-handles 402 responses: signs EIP-3009, re-POSTs with
// PAYMENT-SIGNATURE header, surfaces the paid response to the caller.
// The user agent identifies this quickstart in CRYPTYX's request log (a client class, nothing about you or your wallet).
const api = wrapAxiosWithPaymentFromConfig(
  axios.create({ headers: { 'User-Agent': 'cryptyx-x402-client/0.2.1 (cryptyx-x402 example; node)' } }),
  { schemes: [{ network: 'eip155:*', client: new ExactEvmScheme(account) }] },
);

const body = { asset, metric_id: metric, threshold, operator, cooldown_days: 7 };

console.log(`Paying wallet:  ${account.address}`);
console.log(`POST ${ENDPOINT}`);
console.log(`Body:           ${JSON.stringify(body)}\n`);

try {
  const res = await api.post(ENDPOINT, body);
  const paymentResponse = res.headers['payment-response'];
  console.log(`Settled. payment-response (first 60 chars): ${(paymentResponse || '').slice(0, 60)}…\n`);

  const r = res.data;
  const s = r.summary || {};
  console.log('='.repeat(72));
  console.log(`  SLICER RESULT: ${metric} ${operator} ${threshold}  on  ${asset}`);
  console.log('='.repeat(72));
  console.log(`  Observations:     ${s.n_observations ?? 0}`);
  console.log(`  Triggers (raw):   ${s.n_triggers_raw ?? 0}`);
  console.log(`  Triggers active:  ${s.n_triggers ?? 0}  (cooldown 7d)`);
  console.log(`  Trigger rate:     ${((s.trigger_rate || 0) * 100).toFixed(1)}%`);

  console.log(`\n  Per-horizon forward-return stats:`);
  for (const [horizon, stats] of Object.entries(s.horizons || {})) {
    if (!stats || !stats.n) continue;
    console.log(`    ${horizon.padEnd(5)}  n=${String(stats.n).padStart(4)}  ` +
      `mean=${((stats.mean || 0) * 100).toFixed(2).padStart(6)}%  ` +
      `hit_rate=${((stats.hit_rate || 0) * 100).toFixed(1)}%  ` +
      `sharpe=${(stats.sharpe || 0).toFixed(2)}`);
  }

  const hints = (r._next || {}).hints || [];
  if (hints.length) {
    console.log(`\n  SUGGESTED NEXT CALLS (from response _next block):`);
    for (const h of hints.slice(0, 3)) {
      console.log(`    • ${h.method} ${h.path}  ($${h.price_usd})`);
      console.log(`      ${(h.reason || '').slice(0, 100)}`);
    }
  }
  console.log();
} catch (err) {
  console.error('Failed:', err.response?.status || '', err.response?.data || err.message);
  process.exit(2);
}
