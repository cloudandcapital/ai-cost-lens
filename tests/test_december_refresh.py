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
assert.equal(catalog.catalog_version,"2026-12-27");
assert.equal(catalog.review_by,"2027-01-11");
assert(catalog.sources.every(s=>s.checked_at===catalog.catalog_version));
assert.equal(pricing.selectCatalog([catalog,old],"2026-12-17"),old);
assert.equal(pricing.selectCatalog([catalog,old],"2026-12-27"),catalog);
assert.equal(catalog.models.filter(m=>!m.routed_to_model_id).length,29);
for(const prior of old.models) {
  const current=find(prior.model);
  for(const mode of pricing.availableProcessingModes(prior)) {
    assert.deepEqual(current===sol ? current.rate_change.prior_rates[mode] : current[mode], prior[mode]);
  }
  for(const field of ["geography_multipliers","long_context","input_token_limit","context_window_tokens","max_output_tokens"])
    assert.deepEqual(current[field],prior[field]);
}
for(const m of catalog.models) {
  if(!m.routed_to_model_id) assert.equal(m.verified_at,catalog.catalog_version,m.model);
  assert.equal(price(m,"2026-12-31").cost_basis,"calculated",m.model);
  assert.equal(price(m,"2027-01-12").cost_basis,"unpriced",m.model);
  for(const cost of [0,0.013]) assert.equal(price(m,"2027-01-12",{provider_reported_cost:cost}).selected_cost,cost);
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


def test_gemini_4_does_not_project_through_the_cache_change():
    run_node(r"""
assert.equal(price(carbon,"2026-11-30").selected_cost,null);
assert.throws(()=>quote(carbon,"2026-11-30"),/before/);
assert.equal(quote(carbon,"2026-12-01").estimated_monthly_cost_usd,6);
assert.equal(quote(carbon,"2026-12-18").estimated_annual_cost_usd,null);
const extended={...catalog,review_by:"2027-01-31"};
for(const m of [carbon,argon,find("gemini-helium")]){
  assert.equal(price(m,"2027-01-11",{},extended).cost_basis,"calculated");
  assert.equal(price(m,"2027-01-12",{},extended).cost_basis,"unpriced");
}
assert.throws(()=>quote(carbon,"2027-01-12"),/freshly verified/);
assert.throws(()=>pricing.priceModel(carbon,{...scenario("2026-12-18"),cached_input_share:.5}),/4096/);
assert.throws(()=>pricing.priceModel(carbon,{...scenario("2026-12-18"),output_tokens:65537}),/65536/);
""")


def test_flash_estimates_switch_on_january_1_without_repricing_the_snapshot():
    run_node(r"""
const inputs={input_tokens:100000,output_tokens:10000,calls_per_month:1000,retry_rate:0,cached_input_share:0};
const dec="2026-12-31", jan="2027-01-01";
for(const name of ["gemini-3.8-flash","gemini-3.6-flash"]){
  const m=find(name);
  const estimate=(pricing_date,processing_mode="standard",extra={})=>
    pricing.compareModels(catalog,[m.id],{...inputs,pricing_date,processing_mode,...extra})[0];
  assert.throws(()=>pricing.priceModel(m,inputs),/needs a pricing date/);
  assert.throws(()=>pricing.resolveRateProfile(m,{...inputs,pricing_date:"2027-01-00"}),/real calendar date/);
  assert.equal(estimate(undefined).estimated_cost_per_call_usd,.1125);
  for(const [mode,input,read,output,usd] of [
    ["standard",.75,.075,3.75,.1125],["batch",.375,.0375,1.875,.05625],
    ["flex",.375,.0375,1.875,.05625],["priority",1.35,.135,6.75,.2025]
  ]){
    for(const [date,factor] of [[dec,1],[jan,2],["2027-01-11",2],[dec,1]]){
      const result=estimate(date,mode);
      assert.equal(result.estimated_cost_per_call_usd,usd*factor);
      assert.equal(result.estimated_monthly_cost_usd,usd*1000*factor);
      assert.equal(result.pricing_effective_at,factor===1?catalog.effective_at:jan);
      assert.deepEqual(result.rates_per_1m_tokens,{input:input*factor,cached_input:read*factor,
        cache_storage_per_1m_token_hour:.5*factor,output:output*factor});
      const cached=estimate(date,mode,{cached_input_share:.5,cache_storage_token_hours_per_month:1000000});
      assert.equal(cached.estimated_monthly_cost_usd,Number(((50*(input+read)+10*output+.5)*factor).toFixed(8)));
      if(date===dec){
        assert.equal(result.estimated_annual_cost_usd,null);
        assert.equal(result.promotional_rate_guaranteed_through,dec);
      }
    }
    assert.deepEqual(m[mode],old.models.find(x=>x.id===m.id)[mode]);
  }
  assert.throws(()=>estimate(jan,"fast"),/no published/);
  assert.throws(()=>estimate(jan,"standard",{geography:"us"}),/geography/);
  assert.throws(()=>estimate("2027-01-12"),/review date/);
}
""")


def test_flash_scenarios_and_evidence_follow_the_review_date():
    run_node(r"""
const m=find("gemini-3.8-flash");
const review={schema_version:"ai-cost-lens-review-result/1.0",currency:"USD",baseline:{
  model:{provider:m.provider,name:m.label},costs:{model_cost:.1125},evidence:{observed_at:"2026-12-27"},
  usage:{processed_input_tokens:100000,cached_input_tokens:0,cache_write_input_tokens:0,
    output_tokens:10000,requests:1,retries:0}
}};
const route={route:"baseline",model_id:m.id,output_reduction:0,retry_reduction:0,cached_input_share:0,batch:false};
assert.equal(quote(m,"2027-01-01").rates_per_1m_tokens.input,1.5);
const simulate=()=>require("./web/scenario-engine.js").simulateRoute(review,catalog,route);
const check=()=>require("./web/evidence-tools.js").priceSenseCheck(review,catalog);
for(const [date,amount] of [["2026-12-27",.1125],["2027-01-01",.225],["2026-12-31",.1125]]){
  review.baseline.evidence.observed_at=date;
  assert.equal(simulate().economics.estimated_provider_cost_usd,amount);
  assert.equal(check().estimated_cost,amount);
}
review.baseline.evidence.observed_at="2027-01-12";
assert.throws(simulate,/review date/);
assert.equal(check().available,false);
review.pricing_estimate={estimate_basis:{pricing_date:"2027-01-01"}};
assert.equal(simulate().pricing.effective_at,"2027-01-01");
assert.equal(check().catalog_date,"2027-01-01");
route.batch=true;
assert.equal(simulate().economics.estimated_provider_cost_usd,.1125);
""")


def test_flash_schedule_requires_verified_complete_profiles():
    run_node(r"""
for(const mutate of [
  s=>delete s.verified_at, s=>s.verified_at="2026-12-28", s=>s.source_url="https://example.invalid",
  s=>s.effective_at="2026-12-27", s=>s.effective_at="2027-01-12", s=>delete s.rates.flex,
  s=>delete s.rates.standard.cache_storage_per_1m_token_hour, s=>delete s.rates.priority.cached_input
]){
  const copy=structuredClone(catalog);
  const flash=copy.models.find(m=>m.model==="gemini-3.8-flash");
  mutate(flash.scheduled_rate_change);
  assert.throws(()=>pricing.validateCatalog(copy),/scheduled/);
  assert.equal(price(flash,"2027-01-01",{},copy).cost_basis,"unpriced");
  assert.equal(price(flash,"2027-01-01",{provider_reported_cost:0},copy).selected_cost,0);
}
const archived=old.models.find(m=>m.model==="gemini-3.8-flash");
assert.throws(()=>quote(archived,"2027-01-01"),/freshly verified/);
""")


def test_flash_request_logs_follow_utc_dates_modes_and_routed_ids():
    run_node(r"""
for(const [name,destination] of [["3.8","3.8"],["3.6","3.6"],["3.7","3.8"],["3.5","3.6"]]){
  const m=find("gemini-"+name+"-flash");
  const input={input_tokens:100000,output_tokens:10000};
  for(const [mode,amount] of [["standard",.1125],["batch",.05625],["flex",.05625],["priority",.2025]]){
    for(const [timestamp,factor] of [["2026-12-31T23:59:59.999Z",1],["2027-01-01T00:00:00Z",2],
        ["2026-12-31T16:00:00-08:00",2],["2027-01-01T00:15:00+01:00",1],["2027-01-11T23:59:59Z",2]]){
      const event=price(m,"2026-12-31",{...input,timestamp,processing_mode:mode});
      assert.equal(event.cost_basis,"calculated");
      assert.equal(event.selected_cost,amount*factor);
      assert.equal(event.model,m.model);
      assert.equal(event.routed_model_id,name===destination?null:"google/gemini-"+destination+"-flash");
    }
    const cached={...input,processing_mode:mode,cached_input_tokens:50000,cache_storage_token_hours:1000000};
    const target=find("gemini-"+destination+"-flash");
    for(const date of ["2026-12-31","2027-01-01"]){
      const expected=pricing.priceModel(target,{...scenario(date),...input,processing_mode:mode,
        calls_per_month:1,cached_input_share:.5,cache_storage_token_hours_per_month:1000000});
      assert.equal(price(m,date,cached).selected_cost,expected.estimated_cost_per_call_usd);
    }
  }
  for(const invalid of [{processing_mode:"fast"},{inference_geography:"us"},{timestamp:null},
    {cached_input_tokens:50000,cache_storage_token_hours:null},{cache_write_tokens:100,cache_write_duration_seconds:300},
    {timestamp:"2027-01-12T00:00:00Z"}]){
    const event=price(m,"2027-01-01",{...input,...invalid});
    assert.equal(event.cost_basis,"unpriced");
    assert.equal(event.selected_cost,null);
  }
  assert.equal(price(m,"2027-01-01",{...input,calculated_cost:.07}).selected_cost,.07);
  for(const cost of [0,.125]) assert.equal(price(m,"2027-01-01",{...input,provider_reported_cost:cost}).selected_cost,cost);
}
""")


def test_flash_report_attributes_only_the_verified_january_rate_change():
    run_node(r"""
for(const name of ["gemini-3.8-flash","gemini-3.7-flash","gemini-3.6-flash","gemini-3.5-flash"]){
  const m=find(name), target=catalog.models.find(x=>x.id===m.routed_to_model_id)||m;
  const rows=Array.from({length:14},(_,i)=>row(m,new Date(Date.UTC(2026,11,25+i)).toISOString().slice(0,10),
    {input_tokens:100000,output_tokens:10000,workload:"Example"}));
  const report=usage.buildReview(rows,{catalog,period_complete_confirmed:true});
  const bridge=report.spend.period_variance.cost_change_bridge;
  assert.equal(report.reconciliation.priced_rows,14);
  assert.equal(bridge.status,"AVAILABLE");
  assert.equal(bridge.starting_cost,.7875);
  assert.equal(bridge.ending_cost,1.575);
  assert.equal(bridge.verified_official_rate_effect,.7875);
  assert.equal(bridge.usage_and_mix_effect,0);
  assert.equal(bridge.unsupported_or_unproven_residual,0);
  assert.deepEqual(bridge.provenance.rate_changes,[{provider:"Google",model:target.label,
    effective_at:"2027-01-01",source_url:target.source_url}]);
  const csv=usage.normalizedCsv(report);
  for(const item of [m.model,"0.1125","0.225",m.routed_to_model_id||m.model]) assert(csv.includes(item));
  rows[7].provider_reported_cost=0;
  const supplied=usage.buildReview(rows,{catalog,period_complete_confirmed:true});
  assert.equal(supplied.spend.period_variance.cost_change_bridge.verified_official_rate_effect,null);
}
""")


def test_flash_usage_findings_use_the_event_date_for_both_models():
    run_node(r"""
// These two routes have the same uncached price in January. Using a December
// rate to reprice either one would suggest a cheaper model where none exists.
for(const [date,input,output] of [["2026-12-31",.0675,.03375],["2027-01-01",.135,.0675],["2027-01-12",null,null]]){
  const rows=Array.from({length:5},(_,i)=>row(find(i===0?"gemini-helium":"gemini-3.7-flash"),date,
    {input_tokens:i===4?100000:10000,output_tokens:i===4?10000:1000,workload:"Example"}));
  const {findings}=usage.buildReview(rows,{catalog});
  const byId=id=>findings.find(f=>f.id===id);
  assert.equal(byId("oversized-input-candidate").estimated_avoidable_cost,input);
  assert.equal(byId("excessive-output-candidate").estimated_avoidable_cost,output);
  assert.equal(byId("model-mismatch-candidate")?.estimated_avoidable_cost,date==="2026-12-31" ? .01125 : undefined);
}
""")


def test_custom_rate_after_expiry_does_not_unlock_official_rates():
    run_node(r"""
const custom={id:"custom/test",label:"Example",provider:"Local",effective_at:"2027-01-01",
  pricing_source_note:"Test contract",standard:{input:1,cached_input:0.1,output:2}};
const compare=(ids,d)=>pricing.compareModels(catalog,ids,scenario(d),{},[custom]);
assert.equal(compare([custom.id],"2027-01-01")[0].estimated_monthly_cost_usd,1.2);
assert.throws(()=>compare([custom.id],"2026-12-31"),/before/);
assert.equal(compare([custom.id,sol.id],"2027-01-01").length,2);
assert.equal(compare([custom.id],"2027-01-12")[0].pricing_basis,"user_supplied");
assert.throws(()=>compare([custom.id,sol.id],"2027-01-12"),/review date/);
assert.throws(()=>compare([sol.id],"2027-01-12"),/review date/);
""")


def test_direct_api_launch_dates_and_standard_reference_costs():
    run_node(r"""
const inputs={input_tokens:100000,output_tokens:10000,calls_per_month:1000,retry_rate:0,cached_input_share:0};
for(const [name,before,start,perCall] of [
  ["claude-opus-5-6","2026-12-20","2026-12-21",.60],
  ["claude-sonnet-5-6","2026-12-20","2026-12-21",.30],
  ["gemini-helium","2026-12-17","2026-12-18",.225],
  ["gpt-6.3-astra","2026-12-10","2026-12-11",1.20]
]){
  const m=find(name);
  assert.equal(m.released_at,start);
  assert.equal(m.effective_at,start);
  assert.throws(()=>quote(m,before),/before/);
  assert.equal(price(m,before,{timestamp:before+"T23:59:59.999Z"}).cost_basis,"unpriced");
  for(const date of [start,"2026-12-27","2027-01-11"]){
    const [result]=pricing.compareModels(catalog,[m.id],{...inputs,pricing_date:date});
    assert.equal(result.estimated_cost_per_call_usd,perCall);
    assert.equal(result.estimated_monthly_cost_usd,perCall*1000);
    assert.equal(price(m,date,inputs).selected_cost,perCall);
  }
  assert.equal(price(m,start,{model:name+"-unknown"}).cost_basis,"unpriced");
}
""")


def test_claude_56_direct_batch_cache_and_geography():
    run_node(r"""
for(const [name,base] of [["claude-opus-5-6",4],["claude-sonnet-5-6",2]]){
  const m=find(name), date=m.released_at;
  assert.deepEqual(pricing.availableProcessingModes(m),["standard","batch"]);
  for(const [mode,factor] of [["standard",1],["batch",.5]]){
    for(const [geo,location] of [["global",1],["us",1.1]]){
      const unit=base*factor*location;
      for(const [duration,seconds,write] of [["5m",300,1.25],["1h",3600,2]]){
        const result=pricing.priceModel(m,{...scenario(date),input_tokens:2048,cached_input_share:.5,
          calls_per_month:2,cache_refreshes_per_month:1,cache_write_duration:duration},
          {processing_mode:mode,geography:geo});
        const log=price(m,date,{processing_mode:mode,inference_geography:geo,input_tokens:2048,
          cached_input_tokens:512,cache_write_tokens:512,cache_write_duration_seconds:seconds});
        const expected=(1024+512*.05+512*write+100*5)*unit/1e6;
        assert.equal(result.estimated_cost_per_call_usd,Number(expected.toFixed(8)));
        assert.equal(log.selected_cost,Number(expected.toFixed(8)));
      }
    }
  }
  for(const mode of ["fast","flex","priority"]){
    assert.throws(()=>quote(m,date,mode),/no published/);
    assert.equal(price(m,date,{processing_mode:mode}).cost_basis,"unpriced");
  }
  assert.throws(()=>pricing.priceModel(m,{...scenario(date),geography:"eu"}),/geography/);
  assert.throws(()=>pricing.priceModel(m,{...scenario(date),cached_input_share:.5}),/512/);
  assert.equal(pricing.priceModel(m,{...scenario(date),input_tokens:900000}).rates_per_1m_tokens.input,base);
  assert.equal(price(m,date,{cache_write_tokens:512}).cost_basis,"unpriced");
  assert.equal(price(m,date,{output_tokens:128001}).cost_basis,"unpriced");
}
""")


def test_helium_implicit_cache_modes_and_limits():
    run_node(r"""
const m=find("gemini-helium"), d=m.released_at;
const input={...scenario(d),input_tokens:8192,cached_input_share:.5};
assert.deepEqual(pricing.availableProcessingModes(m),["standard","batch","flex","priority"]);
for(const [mode,uncached,read,output] of [
  ["standard",1.5,.075,7.5],["batch",.75,.0375,3.75],["flex",.75,.0375,3.75],["priority",2.7,.135,13.5]
]){
  const result=pricing.priceModel(m,input,{processing_mode:mode});
  assert.deepEqual(result.rates_per_1m_tokens,{input:uncached,cached_input:read,output});
  assert.equal(result.estimated_annual_cost_usd,null);
  assert.equal(price(m,d,{processing_mode:mode,input_tokens:8192,cached_input_tokens:4096}).selected_cost,
    Number(((4096*(uncached+read)+100*output)/1e6).toFixed(8)));
}
assert.throws(()=>pricing.priceModel(m,{...input,input_tokens:8190}),/4096/);
assert.throws(()=>pricing.priceModel(m,{...input,cache_refreshes_per_month:1}),/cache-write/);
assert.throws(()=>pricing.priceModel(m,{...input,geography:"us"}),/geography/);
assert.throws(()=>quote(m,d,"fast"),/no published/);
assert.throws(()=>quote(m,"2027-01-12"),/freshly verified/);
for(const values of [{inference_geography:"us"},{processing_mode:"fast"},{output_tokens:65537},
    {input_tokens:1048576},{cache_write_tokens:512,cache_write_duration_seconds:300}]){
  assert.equal(price(m,d,values).cost_basis,"unpriced");
  assert.equal(price(m,d,{...values,provider_reported_cost:0}).selected_cost,0);
}
""")
