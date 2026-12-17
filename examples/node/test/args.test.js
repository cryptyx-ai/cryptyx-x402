import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseSlicerArgs, readingLabel, UsageError, DEFAULT_METRIC } from '../lib/args.js';

test('defaults', () => {
  const o = parseSlicerArgs([]);
  assert.deepEqual(
    { asset: o.asset, metric: o.metric, threshold: o.threshold, operator: o.operator, dryRun: o.dryRun },
    { asset: 'BTC', metric: DEFAULT_METRIC, threshold: 1.5, operator: 'gt', dryRun: false },
  );
});

test('space-separated flags keep their values', () => {
  const o = parseSlicerArgs(['--asset', 'eth', '--metric', 'SOME_READING', '--threshold', '2.25', '--operator', 'lte']);
  assert.equal(o.asset, 'ETH');
  assert.equal(o.metric, 'SOME_READING');
  assert.equal(o.threshold, 2.25);
  assert.equal(o.operator, 'lte');
});

test('equals-form flags work, including negative thresholds', () => {
  const o = parseSlicerArgs(['--asset=SOL', '--threshold=-1.5', '--operator=abs_gt']);
  assert.equal(o.asset, 'SOL');
  assert.equal(o.threshold, -1.5);
  assert.equal(o.operator, 'abs_gt');
});

for (const [name, argv] of Object.entries({
  'empty asset': ['--asset='],
  'flag with no value': ['--asset'],
  'empty metric': ['--metric='],
  'unsupported operator': ['--operator', 'eq'],
  'non-numeric threshold': ['--threshold', 'abc'],
  'empty threshold': ['--threshold='],
  'infinite threshold': ['--threshold=Infinity'],
  'NaN threshold': ['--threshold=NaN'],
  'unknown flag': ['--amount', '1'],
  'positional argument': ['BTC'],
})) {
  test(`rejects ${name}`, () => {
    assert.throws(() => parseSlicerArgs(argv), UsageError);
  });
}

test('labels never echo a raw ID', () => {
  assert.equal(readingLabel(DEFAULT_METRIC), '7-day return');
  assert.ok(!readingLabel('SOME_READING').includes('SOME_READING'));
});
