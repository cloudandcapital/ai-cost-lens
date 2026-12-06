"""Verified prices, date boundaries and unsupported-route guards for November 29."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
COMMON = r"""
const assert = require('node:assert/strict');
const c = require('./docs/pricing-snapshots/pricing-catalog-2026-11-29.js');
const old = require('./docs/pricing-snapshots/pricing-catalog-2026-11-15.js');
const p = require('./web/pricing-engine.js');
const u = require('./web/usage-event-engine.js');
const byId = Object.fromEntries(c.models.map(m => [m.id, m]));
const scenario = {input_tokens:1000,output_tokens:500,calls_per_month:1000,
 cached_input_share:.5,cache_refreshes_per_month:100,pricing_date:'2026-11-29'};
"""


def run_node(script):
    result = subprocess.run(
        ["node", "-e", COMMON + script], cwd=ROOT, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("name,factor", [("sol", 1), ("astra", 4)])
@pytest.mark.parametrize(
    "mode,multiplier", [("standard", 1), ("batch", 0.5), ("fast", 2)]
)
def test_new_model_costs_and_full_request_context_boundary(
    name, factor, mode, multiplier
):
    run_node(f"""
const m=byId['openai/gpt-6.2-{name}'];
const result=p.priceModel(m,scenario,{{processing_mode:'{mode}'}});
assert.equal(result.estimated_monthly_cost_usd,Number((6.17*{factor}*{multiplier}).toFixed(8)));
const base={{...scenario,calls_per_month:1,cached_input_share:1,cache_refreshes_per_month:0,output_tokens:1000}};
const at=p.priceModel(m,{{...base,input_tokens:272000}},{{processing_mode:'{mode}'}});
const over=p.priceModel(m,{{...base,input_tokens:272001}},{{processing_mode:'{mode}'}});
assert.equal(at.pricing_adjustment,'standard_context');
assert.equal(over.pricing_adjustment,'long_context');
assert.equal(at.estimated_monthly_cost_usd,Number((.0372*{factor}*{multiplier}).toFixed(8)));
assert.equal(over.estimated_monthly_cost_usd,Number((.0694002*{factor}*{multiplier}).toFixed(8)));
assert.equal(over.rates_per_1m_tokens.cache_write,5*{factor}*{multiplier});
""")


@pytest.mark.parametrize("name", ["sol", "astra"])
def test_new_models_reject_unverified_dates_modes_geographies_and_limits(name):
    run_node(f"""
const m=byId['openai/gpt-6.2-{name}'];
assert.throws(()=>p.priceModel(m,{{...scenario,pricing_date:'2026-11-28'}}),/before/);
assert.throws(()=>p.priceModel(m,scenario,{{processing_mode:'flex'}}),/no published flex/);
assert.throws(()=>p.priceModel(m,scenario,{{geography:'us'}}),/geography rate/);
assert.throws(()=>p.priceModel(m,{{...scenario,input_tokens:922001}}),/922000/);
assert.throws(()=>p.priceModel(m,{{...scenario,output_tokens:128001}}),/128000/);
assert.throws(()=>p.priceModel(m,{{...scenario,input_tokens:1050000,output_tokens:1}}),/context window/);
const row={{provider:'OpenAI',model:m.model,input_tokens:1000,output_tokens:500,
 cached_input_tokens:0,cache_write_tokens:0,processing_mode:'standard',currency:'USD',tool_charges:0}};
assert.equal(u.normalizeRows([{{...row,timestamp:'2026-11-28T23:59:59.999Z'}}],{{catalog:c}})[0].cost_basis,'unpriced');
assert.equal(u.normalizeRows([{{...row,timestamp:'2026-11-29T00:00:00Z'}}],{{catalog:c}})[0].calculated_cost,
 m.id.endsWith('astra')?.028:.007);
""")


@pytest.mark.parametrize(
    "mode,amount",
    [("standard", 2.05), ("batch", 1.025), ("flex", 1.025), ("priority", 3.69)],
)
def test_argon_estimates_and_usage_switch_on_december_1_without_repricing_november(
    mode, amount
):
    run_node(f"""
const m=byId['google/gemini-4-argon'];
const input={{input_tokens:10000,output_tokens:1000,calls_per_month:100,
 cached_input_share:.5,cache_refreshes_per_month:0,processing_mode:'{mode}'}};
const before=p.priceModel(m,{{...input,pricing_date:'2026-11-30'}});
const after=p.priceModel(m,{{...input,pricing_date:'2026-12-01'}});
assert.equal(before.estimated_monthly_cost_usd,{amount});
assert.equal(after.estimated_monthly_cost_usd,Number(({amount}*2).toFixed(8)));
assert.equal(before.estimated_annual_cost_usd,null);
assert.equal(after.pricing_effective_at,'2026-12-01');
const row={{provider:'Google',model:m.model,input_tokens:10000,output_tokens:1000,
 cached_input_tokens:5000,cache_write_tokens:0,processing_mode:'{mode}',currency:'USD',tool_charges:0}};
const price=(timestamp,extra={{}})=>u.normalizeRows([{{...row,timestamp,...extra}}],{{catalog:c}})[0];
assert.equal(price('2026-11-30T23:59:59.999Z').calculated_cost,Number(({amount}/100).toFixed(8)));
assert.equal(price('2026-12-01T00:00:00Z').calculated_cost,Number(({amount}/50).toFixed(8)));
// UTC date normalization, including an explicit Pacific offset.
assert.equal(price('2026-11-30T16:00:00-08:00').calculated_cost,Number(({amount}/50).toFixed(8)));
const billed=price('2026-12-01T00:00:00Z',{{provider_reported_cost:.123}});
assert.equal(billed.cost_basis,'provider_reported');
assert.equal(billed.provider_reported_cost,.123);
""")


def test_future_rate_changes_need_complete_verified_provenance():
    run_node(r"""
p.validateCatalog(c); p.validateCatalog(old);
for(const change of [
 m=>delete m.rate_change.verified_at,
 m=>m.rate_change.verified_at='2026-11-30',
 m=>m.rate_change.source_url='https://example.com/unverified',
 m=>m.rate_change.effective_at='2026-12-08',
 m=>delete m.rate_change.prior_rates.batch,
 m=>delete m.rate_change.prior_rates.standard.cached_input,
]) {
 const broken=JSON.parse(JSON.stringify(c));
 change(broken.models.find(m=>m.id==='google/gemini-4-argon'));
 assert.throws(()=>p.validateCatalog(broken));
}
assert.equal(p.selectCatalog([old,c],'2026-11-28'),old);
assert.equal(p.selectCatalog([old,c],'2026-11-29'),c);
p.requireCatalogDateCoverage(c,'2026-12-06');
assert.throws(()=>p.requireCatalogDateCoverage(c,'2026-12-07'),/review date/);
assert.throws(()=>p.priceModel(byId['openai/gpt-5.6-sol'],{...scenario,pricing_date:'2026-12-01'}),/freshly verified/);
const flash=byId['google/gemini-3.8-flash'];
assert.throws(()=>p.priceModel(flash,{...scenario,cache_refreshes_per_month:0,pricing_date:'2027-01-01'}),/freshly verified/);
""")


def test_missing_date_cannot_apply_future_prices_to_a_current_estimate():
    run_node(r"""
const m=byId['google/gemini-4-argon'];
const input={input_tokens:10000,output_tokens:1000,calls_per_month:100,
 cached_input_share:.5,cache_refreshes_per_month:0};
assert.throws(()=>p.priceModel(m,input),/needs a pricing date/);
const comparison=p.compareModels(c,[m.id],input);
assert.equal(comparison[0].pricing_date,'2026-11-29');
assert.equal(comparison[0].estimated_monthly_cost_usd,2.05);
const record=p.buildEstimateRecord(c,comparison,input,{tokens:10000,method:'manual'});
assert.equal(record.estimate_basis.pricing_date,comparison[0].pricing_date);
""")


def test_flash_lite_batch_cache_correction_is_dated_and_flex_stays_distinct():
    run_node(r"""
const m=byId['google/gemini-3.5-flash-lite'];
assert.equal(old.models.find(m=>m.id==='google/gemini-3.5-flash-lite').batch.cached_input,.02);
assert.equal(m.batch.cached_input,.015);
assert.equal(m.flex.cached_input,.02);
assert.throws(()=>p.priceModel(m,{...scenario,cache_refreshes_per_month:0,pricing_date:'2026-11-28'}),/before/);
const base={...scenario,calls_per_month:1,cache_refreshes_per_month:0};
assert.equal(p.priceModel(m,base,{processing_mode:'batch'}).estimated_monthly_cost_usd,.0007075);
assert.equal(p.priceModel(m,base,{processing_mode:'flex'}).estimated_monthly_cost_usd,.00071);
const comparison=p.compareModels(c,['openai/gpt-6.2-sol'],scenario);
const record=p.buildEstimateRecord(c,comparison,scenario,{tokens:1000,method:'manual'});
assert.equal(record.evidence_gate.savings_claim_allowed,false);
assert.equal(record.evidence_gate.decision,'TEST_FIRST');
assert.equal(record.estimate_basis.prompt_text_stored,false);
assert.equal(record.catalog.version,'2026-11-29');
""")
