"""Fictional requests at the release, verification and expiry boundaries."""

import subprocess
from pathlib import Path


def test_claude_52_rates_history_and_coverage():
    script = r"""
const assert = require('node:assert/strict');
const catalog = require('./web/data/pricing-catalog-v0.5.js');
const prior = require('./docs/pricing-snapshots/pricing-catalog-2026-11-29.js');
const pricing = require('./web/pricing-engine.js');
const usage = require('./web/usage-event-engine.js');

assert.equal(pricing.selectCatalog([prior,catalog], '2026-12-05'), prior);
assert.equal(pricing.selectCatalog([prior,catalog], '2026-12-06'), catalog);
for (const original of prior.models) {
  const current = catalog.models.find(model => model.id === original.id);
  assert.deepEqual({...current, verified_at:original.verified_at}, original);
}
for (const family of ['fable','mythos']) {
  const model = catalog.models.find(model => model.model === 'claude-' + family + '-5-2');
  assert.equal(model.released_at, '2026-11-09');
  assert.equal(model.effective_at, model.released_at);
  assert.equal(model.verified_at, '2026-12-06');
  const scenario = {pricing_date:model.released_at, input_tokens:1000, output_tokens:100,
    calls_per_month:1000, cached_input_share:0};
  const event = {provider:'Anthropic', model:model.model, input_tokens:1000, output_tokens:100,
    cached_input_tokens:250, cache_write_tokens:100, cache_write_duration_seconds:300,
    processing_mode:'standard', currency:'USD', tool_charges:0};
  const price = (date, fields = {}) => usage.normalizeRows([{
    ...event, timestamp:date + 'T00:00:00Z', ...fields
  }], {catalog})[0];

  for (const [mode,factor] of [['standard',1],['batch',0.5],['fast',2]]) {
    for (const [geo,uplift] of [['global',1],['us',1.1]]) {
      const result = pricing.priceModel(model, scenario, {processing_mode:mode, geography:geo});
      assert.equal(result.estimated_monthly_cost_usd, Number((12*factor*uplift).toFixed(8)));
      for (const [duration,writeRate] of [[300,10],[3600,16]]) {
        const priced = price(model.released_at, {processing_mode:mode, inference_geography:geo,
          cache_write_duration_seconds:duration});
        const expected = (650*8 + 250*0.2 + 100*writeRate + 100*40)*factor*uplift/1e6;
        assert.equal(priced.calculated_cost, Number(expected.toFixed(8)));
      }
    }
  }
  assert.throws(() => pricing.priceModel(model, {...scenario, pricing_date:'2026-11-08'}), /before/);
  assert.throws(() => pricing.priceModel(model, scenario, {processing_mode:'flex'}), /no published/);
  assert.throws(() => pricing.priceModel(model, scenario, {geography:'eu'}), /geography/);
  assert.equal(price('2026-12-13').calculated_cost, 0.01025);
  for (const row of [price('2026-11-08'), price('2026-12-14'),
    price('2026-12-06', {model:model.model+'-unknown'}), price('2026-12-06', {processing_mode:'flex'}),
    price('2026-12-06', {cache_write_duration_seconds:null})]) {
    assert.equal(row.cost_basis, 'unpriced');
    assert.equal(row.calculated_cost, null);
  }
}
"""
    subprocess.run(
        ["node", "-e", script], cwd=Path(__file__).resolve().parents[1], check=True
    )
