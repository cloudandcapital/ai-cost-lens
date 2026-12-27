"""The actual catalog renderer must use the selected date's verified prices."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_catalog_cards_select_history_and_hide_unverified_date_prices():
    script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('./web/app.js','utf8');
const start = source.indexOf('  function modelRate(');
const end = source.indexOf('  function initializePromptPricing()',start);
assert(start >= 0 && end > start);
const elements = new Map();
const element = id => {
 if (!elements.has(id)) elements.set(id,{value:'',innerHTML:'',textContent:''});
 return elements.get(id);
};
const context = {pricingCatalog:require('./web/data/pricing-catalog-v0.5.js'),
 pricingEngine:require('./web/pricing-engine.js'),
 document:{getElementById:element,querySelectorAll:()=>[]},
 wholeNumber:n=>Number(n).toLocaleString('en-US'),
 escapeHtml:s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;'),
 modeLabel:s=>s};
vm.runInNewContext(source.slice(start,end)+';globalThis.render=renderModelCatalog;',context);
const render = date => {
 element('prompt-pricing-date').value=date;
 context.render();
 return element('model-catalog-rows').innerHTML;
};
const card = (html,label) => {
 const found=html.match(/<article\b[\s\S]*?<\/article>/g).find(x=>x.includes('>'+label+'</a>'));
 assert(found,'Missing catalog card '+label);return found;
};
const rate = (html,label,value) => assert(html.includes('<span>'+label+'</span><strong>$'+value+'</strong>'));
const november=card(render('2026-11-30'),'Gemini 4 Argon');
rate(november,'Input','2.00');rate(november,'Cached input','0.10');rate(november,'Output','10.00');
assert(november.includes('2026-11-30'));
const december=card(render('2026-12-01'),'Gemini 4 Argon');
rate(december,'Input','4.00');rate(december,'Cached input','0.20');rate(december,'Output','20.00');
rate(card(render('2026-11-30'),'Gemini 4 Argon'),'Input','2.00');
const earlySonnet=card(render('2026-10-06'),'Claude Sonnet 5.5');
const laterSonnet=card(render('2026-10-07'),'Claude Sonnet 5.5');
rate(earlySonnet,'Cached input','0.20');rate(laterSonnet,'Cached input','0.10');
for(const [date,label] of [
 ['2026-11-28','GPT-6.2 Astra'],['2026-11-28','Gemini 3.5 Flash-Lite'],
 ['2026-12-01','GPT-5.6 Sol'],['2026-12-17','GPT-5.6 Sol'],['2026-11-30','Gemini 4 Carbon'],
 ['2026-12-10','GPT-6.3 Astra'],['2027-01-12','GPT-6.3 Astra'],
 ['2026-12-20','Claude Opus 5.6'],['2026-12-20','Claude Sonnet 5.6'],
 ['2026-12-17','Gemini Helium'],['2027-01-12','Gemini 3.8 Flash']
]) {
 const html=card(render(date),label);
 assert(html.includes('disabled>Add</button>'),label+' date must not be addable');
 assert(!html.includes('class="model-catalog-rates"'),label+' displayed an unverified rate');
}
assert(!render('2026-12-15').includes('Gemini 4 Argon</a>'));
rate(card(render('2026-12-15'),'Gemini 4 Carbon'),'Input','4.00');
rate(card(render('2026-12-18'),'GPT-5.6 Sol'),'Output','30.00');
rate(card(render('2026-12-31'),'GPT-5.6 Sol'),'Input','5.00');
for(const [date,label,input,read,output] of [
 ['2026-12-21','Claude Opus 5.6','4.00','0.20','20.00'],
 ['2026-12-21','Claude Sonnet 5.6','2.00','0.10','10.00'],
 ['2026-12-18','Gemini Helium','1.50','0.075','7.50'],
 ['2026-12-31','Gemini 3.8 Flash','0.75','0.075','3.75'],
 ['2027-01-01','Gemini 3.8 Flash','1.50','0.15','7.50'],
 ['2026-12-31','Gemini 3.8 Flash','0.75','0.075','3.75']
]) {
 const html=card(render(date),label);
 assert(!html.includes('disabled>Add</button>'));
 rate(html,'Input',input);rate(html,'Cached input',read);rate(html,'Output',output);
}
const launch=card(render('2026-12-11'),'GPT-6.3 Astra');
rate(launch,'Input','8.00');rate(launch,'Cached input','0.40');rate(launch,'Output','40.00');
assert(!launch.includes('disabled>Add</button>'));
rate(card(render('2026-12-14'),'Gemini 4 Argon'),'Input','4.00');
const astra=card(render('2026-11-30'),'GPT-6.2 Astra');
rate(astra,'Input','8.00');rate(astra,'Output','40.00');
"""
    result = subprocess.run(
        ["node", "-e", script], cwd=ROOT, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
