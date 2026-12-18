"""Current rate coverage, deliberately missing history and route attribution."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[1]
COMMON = r"""
const assert = require("node:assert/strict");
const catalog = require("./web/data/pricing-catalog-v0.5.js");
const old = require("./docs/pricing-snapshots/pricing-catalog-2026-12-13.js");
const pricing = require("./web/pricing-engine.js");
const usage = require("./web/usage-event-engine.js");
const find = name => catalog.models.find(m => m.model === name);
const sol = find("gpt-5.6-sol"), argon = find("gemini-4-argon"), carbon = find("gemini-4-carbon");
const scenario = pricing_date => ({pricing_date, input_tokens:1000, output_tokens:100, calls_per_month:1000});
const quote = (m,d,mode="standard") => pricing.priceModel(m, scenario(d), {processing_mode:mode});
const row = (m,d,overrides={}) => ({timestamp:d+"T00:00:00Z", provider:m.provider, model:m.model,
  input_tokens:1000, output_tokens:100, cached_input_tokens:0, cache_write_tokens:0, tool_charges:0,
  cache_storage_token_hours:0, processing_mode:"standard", currency:"USD", ...overrides});
const price = (m,d,x={},c=catalog) => usage.normalizeRows([row(m,d,x)],{catalog:c})[0];
"""


def run_node(script):
    result = subprocess.run(
        ["node", "-e", COMMON + script], cwd=ROOT, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_refresh_preserves_previous_rates_and_date_limits():
    run_node(r"""
pricing.validateCatalog(catalog);
assert.equal(catalog.catalog_version,"2026-12-18");
assert.equal(catalog.review_by,"2026-12-31");
assert.equal(pricing.selectCatalog([catalog,old],"2026-12-17"),old);
assert.equal(catalog.models.filter(m=>!m.routed_to_model_id).length,26);
for(const prior of old.models) {
  const current=find(prior.model);
  for(const mode of pricing.availableProcessingModes(prior)) {
    assert.deepEqual(current===sol ? current.rate_change.prior_rates[mode] : current[mode], prior[mode]);
  }
  for(const field of ["geography_multipliers","long_context","input_token_limit","context_window_tokens","max_output_tokens"])
    assert.deepEqual(current[field],prior[field]);
}
for(const m of catalog.models) {
  assert.equal(price(m,"2026-12-31").cost_basis,"calculated",m.model);
  assert.equal(price(m,"2027-01-01").cost_basis,"unpriced",m.model);
  for(const cost of [0,0.013]) assert.equal(price(m,"2027-01-01",{provider_reported_cost:cost}).selected_cost,cost);
}
""")


def test_sol_separates_introductory_current_and_unknown_rates():
    run_node(r"""
for(const [mode,before,after,write] of [
 ["standard",6,8,6.25],["fast",12,16,12.5],["batch",3,4,3.125],["flex",3,4,3.125]
]) {
  const oldQuote=quote(sol,"2026-11-30",mode);
  assert.equal(oldQuote.estimated_monthly_cost_usd,before);
  assert.equal(oldQuote.estimated_annual_cost_usd,null);
  assert.equal(price(sol,"2026-11-30",{processing_mode:mode}).selected_cost,before/1000);
  for(let day=1; day<=17;day++){
    const d="2026-12-"+String(day).padStart(2,"0");
    assert.throws(()=>quote(sol,d,mode),/freshly verified/);
    assert.throws(()=>pricing.resolveRateProfile(sol,scenario(d)),/freshly verified/);
    assert.equal(price(sol,d,{processing_mode:mode}).selected_cost,null);
    assert.equal(price(sol,d,{processing_mode:mode,provider_reported_cost:0}).selected_cost,0);
  }
  const now=quote(sol,"2026-12-18",mode);
  assert.equal(now.estimated_monthly_cost_usd,after);
  assert.equal(now.rates_per_1m_tokens.cache_write,write);
  assert.equal(now.pricing_effective_at,"2026-12-18");
  assert.equal(price(sol,"2026-12-18",{processing_mode:mode}).selected_cost,after/1000);
}
assert.throws(()=>quote(sol,undefined),/needs a pricing date/);
""")


def test_rate_gap_requires_source_verification_and_complete_history():
    run_node(r"""
for(const edit of [
  change=>delete change.unconfirmed_transition,
  change=>change.prior_through="2026-12-18",
  change=>change.verified_at="2026-12-17",
  change=>change.source_url="https://example.invalid",
  change=>delete change.prior_rates.flex.cache_write
]){
  const copy=structuredClone(catalog);
  edit(copy.models.find(m=>m.id===sol.id).rate_change);
  assert.throws(()=>pricing.validateCatalog(copy),/rate history|complete prior/);
}
const rows=[row(sol,"2026-11-01"),row(sol,"2026-12-18")];
const change=usage.buildReview(rows,{catalog,period_complete_confirmed:true}).spend.period_variance.cost_change_bridge;
assert.equal(change.verified_official_rate_effect,null);
assert.deepEqual(change.provenance.rate_changes,[]);
assert.match(change.limitations.join(" "),/unconfirmed rate transition/);
""")


def test_argon_routing_retains_requested_id_in_records_and_exports():
    run_node(r"""
assert.equal(price(argon,"2026-11-30").selected_cost,.003);
assert.equal(price(argon,"2026-12-14").routed_model_id,null);
assert.equal(price(argon,"2026-12-14").selected_cost,.006);
assert.throws(()=>quote(argon,"2026-12-15"),/historical route/);
for(const [mode,monthly] of [["standard",6],["batch",3],["flex",3],["priority",10.8]]) {
  const routed=price(argon,"2026-12-15",{processing_mode:mode});
  assert.equal(routed.model,argon.model);
  assert.equal(routed.routed_model_id,carbon.id);
  assert.equal(routed.selected_cost,monthly/1000);
  assert.equal(quote(carbon,"2026-12-15",mode).estimated_monthly_cost_usd,monthly);
}
const report=usage.buildReview([row(argon,"2026-12-15")],{catalog});
const csv=usage.normalizedCsv(report);
for(const id of [argon.model,carbon.id]) assert(csv.includes(id));
assert.equal(price(argon,"2026-12-15",{provider_reported_cost:0}).selected_cost,0);
assert.equal(price(argon,"2026-12-15",{cache_write_tokens:5}).selected_cost,null);
assert.equal(price(argon,"2026-12-15",{inference_geography:"regional"}).selected_cost,null);
assert.equal(price(find("gemini-3.7-flash"),"2026-10-08").cost_basis,"unpriced");
""")


def test_carbon_and_flash_do_not_project_through_announced_changes():
    run_node(r"""
assert.equal(price(carbon,"2026-11-30").selected_cost,null);
assert.throws(()=>quote(carbon,"2026-11-30"),/before/);
assert.equal(quote(carbon,"2026-12-01").estimated_monthly_cost_usd,6);
assert.equal(quote(carbon,"2026-12-18").estimated_annual_cost_usd,null);
const extended={...catalog,review_by:"2027-01-31"};
for(const id of ["gemini-3.8-flash","gemini-3.6-flash","gemini-3.7-flash","gemini-3.5-flash"])
  assert.equal(price(find(id),"2027-01-01",{},extended).cost_basis,"unpriced");
for(const m of [carbon,argon]){
  assert.equal(price(m,"2027-01-11",{},extended).cost_basis,"calculated");
  assert.equal(price(m,"2027-01-12",{},extended).cost_basis,"unpriced");
}
assert.throws(()=>quote(carbon,"2027-01-12"),/freshly verified/);
assert.throws(()=>pricing.priceModel(carbon,{...scenario("2026-12-18"),cached_input_share:.5}),/4096/);
assert.throws(()=>pricing.priceModel(carbon,{...scenario("2026-12-18"),output_tokens:65537}),/65536/);
""")


def test_custom_rate_after_expiry_does_not_unlock_official_rates():
    run_node(r"""
const custom={id:"custom/test",label:"Example",provider:"Local",effective_at:"2027-01-01",
  pricing_source_note:"Test contract",standard:{input:1,cached_input:0.1,output:2}};
const compare=(ids,d)=>pricing.compareModels(catalog,ids,scenario(d),{},[custom]);
assert.equal(compare([custom.id],"2027-01-01")[0].estimated_monthly_cost_usd,1.2);
assert.throws(()=>compare([custom.id],"2026-12-31"),/before/);
assert.throws(()=>compare([custom.id,sol.id],"2027-01-01"),/review date/);
assert.throws(()=>compare([sol.id],"2027-01-01"),/review date/);
""")
