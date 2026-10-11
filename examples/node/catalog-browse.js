#!/usr/bin/env node
/**
 * catalog-browse.js — zero-wallet discovery of the CRYPTYX x402 catalog.
 *
 * Reads https://cryptyx.ai/.well-known/x402 and prints every priced
 * endpoint with its price, method, input schema, and output example.
 *
 * Nothing is signed, nothing is paid. Just a GET + a parse.
 *
 * Usage:
 *   npm install
 *   node catalog-browse.js
 */

const ORIGIN = 'https://cryptyx.ai';
const WELL_KNOWN = `${ORIGIN}/.well-known/x402`;

async function main() {
  console.log(`GET ${WELL_KNOWN}\n`);
  const res = await fetch(WELL_KNOWN);
  if (!res.ok) {
    console.error(`Failed: HTTP ${res.status}`);
    process.exit(1);
  }
  const manifest = await res.json();

  console.log('='.repeat(72));
  console.log(`  ${manifest.serviceName} — ${(manifest.description || '').slice(0, 120)}...`);
  console.log(`  Category: ${manifest.category}`);
  console.log(`  Network:  ${manifest.network}  (asset: ${manifest.asset})`);
  console.log(`  Endpoints: ${manifest.endpoints}`);
  console.log(`  Provider: ${manifest.providerUrl}`);
  console.log('='.repeat(72));

  const resources = manifest.resources || [];
  const byTier = {};
  for (const r of resources) {
    const amount = String(r.price.amount);
    (byTier[amount] = byTier[amount] || []).push(r);
  }

  for (const tier of Object.keys(byTier).sort((a, b) => Number(a) - Number(b))) {
    const routes = byTier[tier];
    console.log(`\n──── $${tier} USDC (${routes.length} endpoints) ────`);
    for (const route of routes) {
      const path = route.url.replace(ORIGIN, '');
      console.log(`\n  ${route.method.padEnd(4)}  ${path}`);
      console.log(`        ${route.agentWhenToUse}`);
      if (route.inputSchema) {
        const props = (route.inputSchema.properties || {});
        for (const [name, spec] of Object.entries(props)) {
          const desc = (spec.description || '').slice(0, 70);
          console.log(`          • ${name.padEnd(16)} ${(spec.type || '?').padEnd(8)}  ${desc}`);
        }
      }
    }
  }

  console.log(`\n${'='.repeat(72)}`);
  console.log(`  Canonical error responses: ${Object.keys(manifest.canonicalErrors || {}).sort().join(', ')}`);
  console.log(`  Docs: ${manifest.docs}`);
  console.log('='.repeat(72));
  console.log(`\nNext: run \`node slicer-demo.js\` to make a paid call ($0.05 USDC).`);
}

main().catch((e) => { console.error(e); process.exit(2); });
