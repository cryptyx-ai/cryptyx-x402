#!/usr/bin/env node
/**
 * catalog-browse.js — wallet-free discovery of the CRYPTYX x402 routes.
 *
 * Reads https://cryptyx.ai/.well-known/x402 and prints every priced route
 * with its price (as listed by the server), method, when to use it, its input
 * fields and the top-level fields of its example output.
 *
 * Nothing is signed, nothing is paid. Just a GET + a parse. For the asset list,
 * the readings a rule can use and their IDs, see the free catalogue:
 *   GET https://cryptyx.ai/api/v1/catalog
 *
 * Usage (Node 20+, no install needed):
 *   node catalog-browse.js
 */

const ORIGIN = 'https://cryptyx.ai';
const WELL_KNOWN = `${ORIGIN}/.well-known/x402`;
const SLICER_URL = `${ORIGIN}/api/metrics/slicer`;

const usd = (amount) => (typeof amount === 'number' && Number.isFinite(amount) ? `$${amount.toFixed(2)}` : 'price n/a');

async function main() {
  console.log(`GET ${WELL_KNOWN}\n`);
  const res = await fetch(WELL_KNOWN, { signal: AbortSignal.timeout(15_000) });
  if (!res.ok) {
    console.error(`Failed: HTTP ${res.status}`);
    process.exit(1);
  }
  const manifest = await res.json();

  console.log('='.repeat(72));
  console.log(`  ${manifest.serviceName ?? 'n/a'} — ${(manifest.description || '').slice(0, 120)}...`);
  console.log(`  Category: ${manifest.category ?? 'n/a'}`);
  console.log(`  Network:  ${manifest.network ?? 'n/a'}  (asset: ${manifest.asset ?? 'n/a'})`);
  console.log(`  Routes:   ${manifest.endpoints ?? 'n/a'}`);
  console.log(`  Provider: ${manifest.providerUrl ?? 'n/a'}`);
  console.log('='.repeat(72));

  const resources = Array.isArray(manifest.resources) ? manifest.resources : [];
  const byTier = new Map();
  for (const r of resources) {
    const amount = r?.price?.amount;
    const key = typeof amount === 'number' ? amount : NaN;
    if (!byTier.has(key)) byTier.set(key, []);
    byTier.get(key).push(r);
  }

  for (const tier of [...byTier.keys()].sort((a, b) => a - b)) {
    const routes = byTier.get(tier);
    console.log(`\n──── ${usd(tier)} USDC (${routes.length} route${routes.length === 1 ? '' : 's'}) ────`);
    for (const route of routes) {
      const path = String(route.url ?? '').replace(ORIGIN, '');
      console.log(`\n  ${String(route.method ?? '?').padEnd(4)}  ${path}`);
      console.log(`        ${route.agentWhenToUse ?? route.description ?? ''}`);
      const props = route.inputSchema?.properties || {};
      for (const [name, spec] of Object.entries(props)) {
        const desc = (spec?.description || '').slice(0, 70);
        console.log(`          • ${name.padEnd(16)} ${String(spec?.type ?? '?').padEnd(8)}  ${desc}`);
      }
      const example = route.outputExample;
      if (example && typeof example === 'object' && !Array.isArray(example)) {
        const keys = Object.keys(example);
        console.log(`          returns: ${keys.slice(0, 10).join(', ')}${keys.length > 10 ? ', …' : ''}`);
      }
    }
  }

  console.log(`\n${'='.repeat(72)}`);
  console.log(`  Canonical error responses: ${Object.keys(manifest.canonicalErrors || {}).sort().join(', ')}`);
  console.log(`  Docs: ${manifest.docs ?? 'n/a'}`);
  console.log('='.repeat(72));
  const slicer = resources.find((r) => r?.url === SLICER_URL);
  console.log(`\nNext: \`node slicer-demo.js --dry-run\` shows the live offer for a backtest (listed at ${usd(slicer?.price?.amount)} USDC); drop --dry-run to pay it.`);
}

main().catch((e) => { console.error(e); process.exit(2); });
