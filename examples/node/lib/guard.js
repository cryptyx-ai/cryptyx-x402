/**
 * Spend guard for the CRYPTYX x402 examples.
 *
 * The server's 402 challenge says what to sign: network, token contract,
 * recipient, amount and validity window. A client that signs whatever it is
 * offered can be talked into paying more, in another token or to someone
 * else. Every check below runs BEFORE the SDK is allowed to sign.
 */
import { x402Client } from '@x402/axios';

export const BASE_MAINNET = 'eip155:8453';
export const USDC_BASE = '0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913';
/** CRYPTYX treasury: the only recipient these examples will pay. */
export const CRYPTYX_PAY_TO = '0x0cD2c9724F185a029101b4AEACf3F114415c394f';
/** EIP-712 domain of USDC on Base. */
export const USDC_DOMAIN = { name: 'USD Coin', version: '2' };
/** Longest validity window (seconds) we will sign for. */
export const MAX_TIMEOUT_SECONDS = 600;
/** USDC has 6 decimals: 50000 atomic units = $0.05. */
export const USDC_DECIMALS = 6;

const sameAddress = (a, b) => typeof a === 'string' && typeof b === 'string' && a.toLowerCase() === b.toLowerCase();

/**
 * Checks one payment offer (an entry of the challenge's `accepts` list).
 *
 * @param {unknown} offer
 * @param {{ maxAmount: bigint }} limits  maxAmount in USDC atomic units
 * @returns {string[]} problems; empty means the offer may be signed
 */
export function checkOffer(offer, { maxAmount }) {
  if (offer === null || typeof offer !== 'object' || Array.isArray(offer)) return ['offer is not an object'];
  const problems = [];
  if (offer.scheme !== 'exact') problems.push(`scheme ${JSON.stringify(offer.scheme)} is not "exact"`);
  if (offer.network !== BASE_MAINNET) problems.push(`network ${JSON.stringify(offer.network)} is not Base mainnet (${BASE_MAINNET})`);
  if (!sameAddress(offer.asset, USDC_BASE)) problems.push(`token ${JSON.stringify(offer.asset)} is not USDC on Base`);
  if (!sameAddress(offer.payTo, CRYPTYX_PAY_TO)) problems.push(`recipient ${JSON.stringify(offer.payTo)} is not the CRYPTYX treasury`);

  if (typeof offer.amount !== 'string' || !/^\d+$/.test(offer.amount)) {
    problems.push(`amount ${JSON.stringify(offer.amount)} is not a whole number of atomic units`);
  } else {
    const amount = BigInt(offer.amount);
    if (amount <= 0n) problems.push('amount is zero');
    if (amount > maxAmount) problems.push(`amount ${offer.amount} is above this demo's cap of ${maxAmount} (${formatUsdc(maxAmount)})`);
  }

  const t = offer.maxTimeoutSeconds;
  if (!Number.isInteger(t) || t < 1 || t > MAX_TIMEOUT_SECONDS) {
    problems.push(`validity window ${JSON.stringify(t)}s is outside 1-${MAX_TIMEOUT_SECONDS}s`);
  }

  const extra = offer.extra;
  if (extra === null || typeof extra !== 'object') {
    problems.push('missing token domain (extra)');
  } else {
    if (extra.name !== USDC_DOMAIN.name || extra.version !== USDC_DOMAIN.version) {
      problems.push(`token domain ${JSON.stringify([extra.name, extra.version])} is not USDC's`);
    }
    if (extra.assetTransferMethod !== undefined && extra.assetTransferMethod !== 'eip3009') {
      problems.push(`transfer method ${JSON.stringify(extra.assetTransferMethod)} is not eip3009`);
    }
    if (extra.paymentFlow !== undefined && extra.paymentFlow !== 'authorization') {
      problems.push(`payment flow ${JSON.stringify(extra.paymentFlow)} is not supported`);
    }
  }
  return problems;
}

/**
 * Checks a whole 402 challenge and returns the first acceptable offer.
 * Throws with every reason when nothing can be signed.
 *
 * @param {unknown} challenge  decoded PAYMENT-REQUIRED object
 * @param {{ maxAmount: bigint, resourceUrl?: string }} limits
 */
export function selectOffer(challenge, { maxAmount, resourceUrl }) {
  if (challenge === null || typeof challenge !== 'object') throw new SpendGuardError('challenge is not an object');
  if (challenge.x402Version !== 2) throw new SpendGuardError(`unsupported x402 version ${JSON.stringify(challenge.x402Version)}`);
  if (resourceUrl && challenge.resource?.url !== undefined && challenge.resource.url !== resourceUrl) {
    throw new SpendGuardError(`challenge is for ${JSON.stringify(challenge.resource.url)}, not ${resourceUrl}`);
  }
  if (!Array.isArray(challenge.accepts) || challenge.accepts.length === 0) {
    throw new SpendGuardError('challenge has no payment offers');
  }
  const reasons = [];
  for (const [i, offer] of challenge.accepts.entries()) {
    const problems = checkOffer(offer, { maxAmount });
    if (problems.length === 0) return offer;
    reasons.push(`offer ${i}: ${problems.join('; ')}`);
  }
  throw new SpendGuardError(`no acceptable offer, nothing signed. ${reasons.join(' | ')}`);
}

export class SpendGuardError extends Error {
  constructor(message) {
    super(`Spend guard refused to sign: ${message}`);
    this.name = 'SpendGuardError';
  }
}

/**
 * Builds an x402Client that can only pay on Base, in USDC, to CRYPTYX, up to
 * `maxAmount`, and at most once per process.
 *
 * Verified against @x402/core 2.32.0: policies run before the selector, and
 * onBeforePaymentCreation hooks run after selection and before the scheme
 * signs; an `{ abort: true }` result throws before any signature is made.
 *
 * @param {import('@x402/axios').SchemeNetworkClient} scheme e.g. new ExactEvmScheme(account)
 * @param {{ maxAmount: bigint, resourceUrl: string, onSigned?: (offer: object) => void }} opts
 */
export function createGuardedClient(scheme, { maxAmount, resourceUrl, onSigned }) {
  let signatures = 0;
  const client = new x402Client();
  // Base mainnet only (never the eip155:* wildcard).
  client.register(BASE_MAINNET, scheme);
  // Drop every offer that fails the guard; refuse clearly if none is left.
  client.registerPolicy((_version, offers) => {
    const ok = offers.filter((o) => checkOffer(o, { maxAmount }).length === 0);
    if (ok.length === 0) {
      const reasons = offers.map((o, i) => `offer ${i}: ${checkOffer(o, { maxAmount }).join('; ')}`);
      throw new SpendGuardError(`no acceptable offer. ${reasons.join(' | ')}`);
    }
    return ok;
  });
  // Final gate on the offer the SDK is about to sign, plus the whole challenge.
  client.onBeforePaymentCreation(async ({ paymentRequired, selectedRequirements }) => {
    if (signatures >= 1) return { abort: true, reason: 'this demo signs at most one payment per run' };
    try {
      const chosen = selectOffer({ ...paymentRequired, accepts: [selectedRequirements] }, { maxAmount, resourceUrl });
      if (chosen !== selectedRequirements) return { abort: true, reason: 'offer changed during selection' };
    } catch (err) {
      return { abort: true, reason: err.message };
    }
    signatures += 1;
    return undefined;
  });
  client.onAfterPaymentCreation(async ({ selectedRequirements }) => {
    onSigned?.(selectedRequirements);
  });
  return client;
}

/** Decodes a base64 JSON header value (PAYMENT-REQUIRED or PAYMENT-RESPONSE); null if absent or malformed. */
export function decodeHeaderJson(value) {
  if (typeof value !== 'string' || value.length === 0) return null;
  try {
    const parsed = JSON.parse(Buffer.from(value, 'base64').toString('utf8'));
    return parsed !== null && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

/**
 * Reads the settlement receipt (PAYMENT-RESPONSE header).
 * @returns {{ status: 'settled' | 'failed' | 'unknown', transaction?: string, reason?: string }}
 */
export function readReceipt(headerValue) {
  const receipt = decodeHeaderJson(headerValue);
  if (!receipt) return { status: 'unknown', reason: 'no readable payment receipt in the response' };
  if (receipt.success === true && typeof receipt.transaction === 'string' && /^0x[0-9a-fA-F]{64}$/.test(receipt.transaction)) {
    return { status: 'settled', transaction: receipt.transaction };
  }
  if (receipt.success === false) {
    return { status: 'failed', reason: typeof receipt.errorReason === 'string' ? receipt.errorReason : 'no reason given' };
  }
  return { status: 'unknown', reason: 'the receipt has no success flag or transaction hash' };
}

/** How to check an uncertain payment before retrying. */
export function reconcileHint(wallet) {
  return [
    'Settlement unknown: do not retry yet.',
    `Check the wallet's USDC transfers on Base first: https://basescan.org/address/${wallet}#tokentxns`,
    'If a transfer to the CRYPTYX treasury appears, the payment went through.',
  ].join('\n  ');
}

export function formatUsdc(atomic) {
  try {
    const n = BigInt(atomic);
    const whole = n / 10n ** BigInt(USDC_DECIMALS);
    const frac = (n % 10n ** BigInt(USDC_DECIMALS)).toString().padStart(USDC_DECIMALS, '0').replace(/0+$/, '').padEnd(2, '0');
    return `$${whole}.${frac}`;
  } catch {
    return 'n/a';
  }
}

const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
/** Percent from a decimal fraction (0.05 -> "5.00%"); "n/a" when missing. */
export const pct = (v, digits = 2) => (isNum(v) ? `${(v * 100).toFixed(digits)}%` : 'n/a');
/** Plain number; "n/a" when missing. */
export const num = (v, digits = 2) => (isNum(v) ? v.toFixed(digits) : 'n/a');
/** Integer count; "n/a" when missing. */
export const count = (v) => (Number.isInteger(v) ? String(v) : 'n/a');
