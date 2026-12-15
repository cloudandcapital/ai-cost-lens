(() => {
  "use strict";

  const state = { data: window.AI_COST_LENS_MODEL_ROUTE_DECISION, story: false };
  const byId = (id) => document.getElementById(id);
  const escapeHtml = (value) =>
    String(value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  const compact = (value) =>
    new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }).format(value);
  const money = (value, digits = 7) =>
    new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: "USD",
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(value);
  const recordedDate = (data) => {
    const value = data.as_of || data.recorded_at;
    return value ? String(value).slice(0, 10) : "DATE NOT RECORDED";
  };

  function validate(data) {
    if (!data || data.schema_version !== "ai-cost-lens-decision-record/0.1") {
      throw new Error("That file is not an AI Cost Lens Decision Record 0.1.");
    }
    if (!data.decision || !data.routes?.baseline || !data.routes?.proposed) {
      throw new Error("The decision is missing a route or approval record.");
    }
    if (!Array.isArray(data.evidence) || !Array.isArray(data.claims) || !Array.isArray(data.risk_cases)) {
      throw new Error("The decision is missing its evidence ledger.");
    }
  }

  function claimState(claimId) {
    const claim = state.data.claims.find((item) => item.claim_id === claimId);
    return claim ? claim.state.replaceAll("_", " ") : "NOT RECORDED";
  }

  function statusClass(value) {
    if (value === "VERIFIED_FACT") return "verified";
    if (value === "LIMITED_EVIDENCE") return "limited";
    if (value === "UNKNOWN") return "unknown";
    return "neutral";
  }

  function routeRow(route, key, maxCost) {
    const row = byId("route-template").content.firstElementChild.cloneNode(true);
    const cases = state.data.workload.case_count;
    const costWidth = (route.provider_cost_usd / maxCost) * 100;
    const qualityWidth = (route.exact_responses / cases) * 100;
    row.classList.add(key);
    row.querySelector(".kicker").textContent = route.role;
    row.querySelector("h3").textContent = route.label;
    row.querySelector("small").textContent = route.model;
    row.querySelector("header > span").textContent = `${route.exact_responses}/${cases} exact`;
    row.querySelector(".cost-measure strong").textContent = money(route.provider_cost_usd);
    row.querySelector(".measure-track span").style.width = `${costWidth.toFixed(2)}%`;
    row.querySelector(".quality-measure strong").textContent = `${qualityWidth.toFixed(0)}%`;

    const blocks = row.querySelector(".score-blocks");
    blocks.setAttribute("aria-label", `${route.exact_responses} of ${cases} exact responses`);
    for (let index = 0; index < cases; index += 1) {
      const block = document.createElement("i");
      if (index < route.exact_responses) block.classList.add("filled");
      block.setAttribute("aria-hidden", "true");
      blocks.appendChild(block);
    }

    row.querySelector(".exact-cost").textContent = money(route.cost_per_exact_response_usd);
    row.querySelector(".trust-count").textContent = `${route.rapid_trust_acceptance}/10`;
    row.querySelector(".error-count").textContent = route.accepted_with_material_error;
    row.querySelector(".token-count").textContent = `${compact(route.input_tokens)} / ${compact(route.output_tokens)}`;
    return row;
  }

  function render() {
    validate(state.data);
    const { decision, comparison, routes, workload } = state.data;

    byId("as-of-label").textContent = `AS OF ${recordedDate(state.data)}`;
    byId("mode-label").textContent = workload.evidence_label;
    byId("decision-question").textContent = state.data.question;
    byId("page-title").textContent = state.data.title;
    byId("workload-copy").textContent = `${workload.name}. ${workload.description}`;
    byId("decision-label").textContent = decision.label;
    byId("decision-reason").textContent = decision.reason;
    byId("provider-state").textContent = claimState("provider_cost_savings");
    byId("all-in-state").textContent = claimState("all_in_savings");
    byId("replacement-state").textContent = claimState("drop_in_replacement");
    byId("headline-cost").textContent = comparison.headline_metric;
    byId("headline-quality").textContent = comparison.quality_metric;
    byId("comparison-limit").textContent = comparison.limitation;

    const maxCost = Math.max(routes.baseline.provider_cost_usd, routes.proposed.provider_cost_usd);
    byId("route-comparison").replaceChildren(
      routeRow(routes.baseline, "baseline", maxCost),
      routeRow(routes.proposed, "proposed", maxCost),
    );

    byId("risk-ledger").innerHTML = state.data.risk_cases
      .map(
        (risk, index) => `
          <article>
            <span>${String(index + 1).padStart(2, "0")}</span>
            <div>
              <p class="risk-meta">${escapeHtml(risk.route)} · ${escapeHtml(risk.case_id)}</p>
              <h3>${escapeHtml(risk.headline)}</h3>
              <p>${escapeHtml(risk.detail)}</p>
            </div>
          </article>`,
      )
      .join("");

    byId("control-list").innerHTML = state.data.controls
      .map((control) => `<li>${escapeHtml(control)}</li>`)
      .join("");

    byId("evidence-ledger").innerHTML = state.data.evidence
      .map(
        (item) => `
          <article>
            <div class="evidence-topic">
              <span>${escapeHtml(item.topic)}</span>
              <strong class="state ${statusClass(item.state)}">${escapeHtml(item.state)}</strong>
            </div>
            <p class="evidence-value">${escapeHtml(item.value)}</p>
            <p class="evidence-detail">${escapeHtml(item.detail)}</p>
          </article>`,
      )
      .join("");

    byId("condition-list").innerHTML = workload.conditions
      .map((condition) => `<li>${escapeHtml(condition)}</li>`)
      .join("");
    byId("next-test-question").textContent = state.data.next_test.question;
    byId("next-test-copy").textContent = state.data.next_test.smallest_test;
    byId("next-test-metrics").innerHTML = state.data.next_test.metrics
      .map((metric) => `<li>${escapeHtml(metric)}</li>`)
      .join("");
    byId("next-test-cost").textContent = `Cash ceiling: ${money(state.data.next_test.cash_cost_ceiling_usd, 0)}`;
    byId("source-line").textContent = `Sources: ${state.data.sources.join(" · ")}`;
  }

  function showToast(message) {
    const toast = byId("toast");
    toast.textContent = message;
    toast.classList.add("active");
    window.setTimeout(() => toast.classList.remove("active"), 2800);
  }

  byId("story-toggle").addEventListener("click", () => {
    state.story = !state.story;
    document.body.classList.toggle("story-mode", state.story);
    byId("story-toggle").textContent = state.story ? "Operator view" : "Story view";
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  byId("decision-file").addEventListener("change", async (event) => {
    const [file] = event.target.files;
    if (!file) return;
    try {
      const data = JSON.parse(await file.text());
      validate(data);
      state.data = data;
      render();
      showToast("Decision opened locally. Nothing was uploaded.");
    } catch (error) {
      showToast(error instanceof Error ? error.message : "That decision could not be opened.");
    } finally {
      event.target.value = "";
    }
  });

  render();
})();
