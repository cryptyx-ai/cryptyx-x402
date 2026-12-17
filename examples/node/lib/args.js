/**
 * Flag parsing for slicer-demo.js. Accepts both `--asset BTC` and
 * `--asset=BTC`, and rejects bad input before any wallet key is read.
 */
import { parseArgs } from 'node:util';

export const OPERATORS = ['gt', 'lt', 'gte', 'lte', 'abs_gt'];
/** Machine default reading (its label is DEFAULT_METRIC_LABEL). IDs come from GET https://cryptyx.ai/api/v1/catalog. */
export const DEFAULT_METRIC = 'TR_RET_7D';
export const DEFAULT_METRIC_LABEL = '7-day return';

export class UsageError extends Error {}

/**
 * @param {string[]} argv  process.argv.slice(2)
 * @returns {{ asset: string, metric: string, threshold: number, operator: string, dryRun: boolean, help: boolean }}
 */
export function parseSlicerArgs(argv) {
  let values;
  try {
    ({ values } = parseArgs({
      args: argv,
      strict: true,
      allowPositionals: false,
      options: {
        asset: { type: 'string', default: 'BTC' },
        metric: { type: 'string', default: DEFAULT_METRIC },
        threshold: { type: 'string', default: '1.5' },
        operator: { type: 'string', default: 'gt' },
        'dry-run': { type: 'boolean', default: false },
        help: { type: 'boolean', short: 'h', default: false },
      },
    }));
  } catch (err) {
    throw new UsageError(err.message);
  }

  const asset = values.asset.trim().toUpperCase();
  if (!/^[A-Z0-9]{1,20}$/.test(asset)) throw new UsageError(`--asset must be an asset symbol such as BTC, got ${JSON.stringify(values.asset)}`);

  const metric = values.metric.trim();
  if (!/^[A-Za-z0-9_]{1,64}$/.test(metric)) throw new UsageError(`--metric must be a reading ID from the catalogue, got ${JSON.stringify(values.metric)}`);

  const operator = values.operator.trim();
  if (!OPERATORS.includes(operator)) throw new UsageError(`--operator must be one of ${OPERATORS.join(', ')}, got ${JSON.stringify(values.operator)}`);

  const raw = values.threshold.trim();
  const threshold = raw === '' ? NaN : Number(raw);
  if (!Number.isFinite(threshold)) throw new UsageError(`--threshold must be a finite number, got ${JSON.stringify(values.threshold)}`);

  return { asset, metric, threshold, operator, dryRun: values['dry-run'], help: values.help };
}

/** Human label for a reading; never echoes a raw ID. */
export function readingLabel(metric) {
  return metric.toUpperCase() === DEFAULT_METRIC ? DEFAULT_METRIC_LABEL : 'the reading set with --metric';
}
