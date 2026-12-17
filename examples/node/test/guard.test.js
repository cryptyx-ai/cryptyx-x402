// Spend-guard tests: a FAKE signer, no keys, no network.
// They drive the real @x402 client and EVM scheme, and count signatures.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ExactEvmScheme } from '@x402/evm';
import {
  BASE_MAINNET, USDC_BASE, CRYPTYX_PAY_TO, createGuardedClient, readReceipt, formatUsdc, pct, num, count,
} from '../lib/guard.js';

const RESOURCE = 'https://cryptyx.ai/api/metrics/slicer';
const MAX = 50000n;

function fakeSigner() {
  const signer = {
    address: '0x1111111111111111111111111111111111111111',
    calls: 0,
    async signTypedData() {
      signer.calls += 1;
      return `0x${'ab'.repeat(65)}`;
    },
  };
  return signer;
}

function goodOffer(overrides = {}) {
  return {
    scheme: 'exact',
    network: BASE_MAINNET,
    amount: '50000',
    asset: USDC_BASE,
    payTo: CRYPTYX_PAY_TO,
    maxTimeoutSeconds: 300,
    extra: { name: 'USD Coin', version: '2' },
    ...overrides,
  };
}

function challenge(accepts, overrides = {}) {
  return { x402Version: 2, resource: { url: RESOURCE }, accepts, ...overrides };
}

async function attempt(paymentRequired) {
  const signer = fakeSigner();
  const client = createGuardedClient(new ExactEvmScheme(signer), { maxAmount: MAX, resourceUrl: RESOURCE });
  let payload = null;
  let error = null;
  try {
    payload = await client.createPaymentPayload(paymentRequired);
  } catch (err) {
    error = err;
  }
  return { signatures: signer.calls, payload, error, client, signer };
}

test('a matching offer is signed exactly once', async () => {
  const { signatures, payload, error } = await attempt(challenge([goodOffer()]));
  assert.equal(error, null);
  assert.equal(signatures, 1);
  assert.equal(payload.accepted.amount, '50000');
  assert.equal(payload.payload.authorization.value, '50000');
  assert.equal(payload.payload.authorization.to.toLowerCase(), CRYPTYX_PAY_TO.toLowerCase());
});

test('an amount below the cap is signed (cap, not exact match)', async () => {
  const { signatures } = await attempt(challenge([goodOffer({ amount: '10000' })]));
  assert.equal(signatures, 1);
});

const refused = {
  'amount above the cap': challenge([goodOffer({ amount: '50001' })]),
  'a much larger amount': challenge([goodOffer({ amount: '5000000' })]),
  'zero amount': challenge([goodOffer({ amount: '0' })]),
  'wrong token': challenge([goodOffer({ asset: '0x036CbD53842c5426634e7929541eC2318f3dCF7e' })]),
  'wrong recipient': challenge([goodOffer({ payTo: '0x000000000000000000000000000000000000dEaD' })]),
  'wrong network (Ethereum mainnet)': challenge([goodOffer({ network: 'eip155:1' })]),
  'wrong network (Base Sepolia)': challenge([goodOffer({ network: 'eip155:84532' })]),
  'expired window (0s)': challenge([goodOffer({ maxTimeoutSeconds: 0 })]),
  'negative window': challenge([goodOffer({ maxTimeoutSeconds: -60 })]),
  'unbounded window (1 day)': challenge([goodOffer({ maxTimeoutSeconds: 86400 })]),
  'wrong scheme': challenge([goodOffer({ scheme: 'upto' })]),
  'permit2 transfer method': challenge([goodOffer({ extra: { name: 'USD Coin', version: '2', assetTransferMethod: 'permit2' } })]),
  'wrong token domain': challenge([goodOffer({ extra: { name: 'Fake', version: '1' } })]),
  'malformed: amount not a string': challenge([goodOffer({ amount: 50000 })]),
  'malformed: amount not numeric': challenge([goodOffer({ amount: '5e4' })]),
  'malformed: missing extra': challenge([goodOffer({ extra: undefined })]),
  'malformed: empty offers list': challenge([]),
  'malformed: no offers field': challenge(undefined),
  'malformed: wrong resource': challenge([goodOffer()], { resource: { url: 'https://evil.example/pay' } }),
};

for (const [name, paymentRequired] of Object.entries(refused)) {
  test(`zero signatures for ${name}`, async () => {
    const { signatures, error } = await attempt(paymentRequired);
    assert.equal(signatures, 0);
    assert.ok(error, 'expected a refusal');
  });
}

test('a bad first offer is skipped and only the good one is signed', async () => {
  const { signatures, payload } = await attempt(challenge([goodOffer({ amount: '999999' }), goodOffer()]));
  assert.equal(signatures, 1);
  assert.equal(payload.accepted.amount, '50000');
});

test('at most one signature per run', async () => {
  const { client, signer } = await attempt(challenge([goodOffer()]));
  await assert.rejects(client.createPaymentPayload(challenge([goodOffer()])));
  assert.equal(signer.calls, 1);
});

test('receipt: settled only with success and a transaction hash', () => {
  const enc = (o) => Buffer.from(JSON.stringify(o)).toString('base64');
  const tx = `0x${'cd'.repeat(32)}`;
  assert.deepEqual(readReceipt(enc({ success: true, transaction: tx, network: BASE_MAINNET })), { status: 'settled', transaction: tx });
  assert.equal(readReceipt(enc({ success: false, errorReason: 'insufficient_funds' })).status, 'failed');
  assert.equal(readReceipt(enc({ success: true })).status, 'unknown');
  assert.equal(readReceipt(undefined).status, 'unknown');
  assert.equal(readReceipt('not base64 json').status, 'unknown');
});

test('missing values print as n/a, never 0', () => {
  assert.equal(pct(undefined), 'n/a');
  assert.equal(pct(null), 'n/a');
  assert.equal(num(null), 'n/a');
  assert.equal(count(undefined), 'n/a');
  assert.equal(pct(0.0123), '1.23%');
  assert.equal(num(1.5), '1.50');
  assert.equal(count(0), '0');
  assert.equal(formatUsdc(50000n), '$0.05');
  assert.equal(formatUsdc('100000'), '$0.10');
  assert.equal(formatUsdc('1500000'), '$1.50');
});
