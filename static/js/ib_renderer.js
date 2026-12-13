window.IBRenderer = (() => {
  let activeSummary = null;
  let activeInDepth = null;
  let activeCharts = [];

  // =========================================================
  // HELPERS
  // =========================================================
  function esc(val) {
    if (val === null || val === undefined) return "";
    return String(val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtNum(val, decimals = 0) {
    if (val === null || val === undefined || isNaN(Number(val))) return "--";
    return Number(val).toLocaleString("en-IN", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    });
  }

  function destroyCharts() {
    activeCharts.forEach((c) => {
      try {
        c.destroy();
      } catch (_) {}
    });
    activeCharts = [];
  }

  function recClass(rec) {
    const r = String(rec || "").toUpperCase();
    if (r === "PROCEED") return "rating-buy";
    if (r === "DO NOT PROCEED") return "rating-sell";
    return "rating-hold";
  }

  function badgeClass(tag) {
    const t = String(tag || "").toLowerCase();
    if (["low", "proceed", "balanced", "selected", "strategic"].includes(t))
      return "good";
    if (["high", "very high", "do not proceed", "risk"].includes(t))
      return "bad";
    if (["financial"].includes(t)) return "brand";
    return "mid";
  }

  function renderSensitivityGrid(grid) {
    if (!grid || !grid.rows || !grid.rows.length) return "";
    const headers = (grid.col_headers || [])
      .map((h) => `<th class="num">${esc(h)}</th>`)
      .join("");
    const rows = grid.rows
      .map((r) => {
        const isBase = String(r.row_header || "")
          .toLowerCase()
          .includes("base");
        const cells = (r.values || [])
          .map((v) => `<td class="num">${esc(v)}</td>`)
          .join("");
        return `<tr class="${isBase ? "row-highlight" : ""}"><td><strong>${esc(r.row_header)}</strong></td>${cells}</tr>`;
      })
      .join("");

    return `
            <div class="eq-subsection-title">${esc(grid.title)}</div>
            <div class="eq-table-wrap">
                <table class="eq-table eq-table-compact">
                    <thead>
                        <tr>
                            <th>${esc(grid.row_label)} ↓ / ${esc(grid.col_label)} →</th>
                            ${headers}
                        </tr>
                    </thead>
                    <tbody>${rows}</tbody>
                </table>
            </div>
            ${grid.footnote ? `<p class="eq-prose" style="font-size:0.75rem;color:var(--ink-muted);">${esc(grid.footnote)}</p>` : ""}
        `;
  }

  // =========================================================
  // STEP 1: RENDER PAGE 1 EXECUTIVE DEAL TEAR-SHEET
  // =========================================================
  function renderSummary(summary, containerEl) {
    destroyCharts();
    activeSummary = summary;
    activeInDepth = null;

    if (window.ReportTheme && summary.brand_theme) {
      window.ReportTheme.apply(summary.brand_theme);
    }
    const theme = (window.ReportTheme && window.ReportTheme.current) || {};
    const snap = summary.deal_snapshot || {};
    const cap = summary.capital_structure || {};
    const bp = summary.target_blueprint || {};
    const capacityCards = summary.buyer_capacity_strip || [];
    const rationales = summary.three_bullet_rationale || [];
    const warnings = summary.validator_warnings || [];

    const recCls = recClass(snap.recommendation);
    const recShort =
      snap.recommendation === "PROCEED WITH CONDITIONS"
        ? "PROCEED*"
        : snap.recommendation === "DO NOT PROCEED"
          ? "PASS"
          : snap.recommendation || "REVIEW";

    const rationaleHtml = rationales
      .map((r) => {
        const p = String(r.pillar || "").toLowerCase();
        const cls =
          p === "strategic" ? "bull" : p === "risk" ? "bear" : "debate";
        return `
                    <div class="eq-thesis-row ${cls}">
                        <span class="eq-thesis-tag">${esc(r.pillar)}:</span>
                        <strong>${esc(r.headline)}</strong> — ${esc(r.detail)}
                    </div>`;
      })
      .join("");

    const capacityHtml = capacityCards
      .map(
        (c) => `
                <div class="eq-score-card">
                    <div class="eq-score-top">
                        <span class="eq-score-name">${esc(c.label)}</span>
                    </div>
                    <div class="eq-score-num" style="font-size:1.05rem;margin-bottom:3px;">${esc(c.value)}</div>
                    <div class="eq-score-sub">${esc(c.subtext)}</div>
                </div>`,
      )
      .join("");

    const warningsHtml = warnings.length
      ? `<div class="eq-callout" style="border-left-color:var(--brand-danger);background:#FEF2F2;">
                    <strong>Deal Validator Flags:</strong> ${warnings.map((w) => esc(w)).join(" · ")}
               </div>`
      : "";

    containerEl.innerHTML = `
            <!-- TOP TOOLBAR (Hidden in Print) -->
            <div class="eq-toolbar no-print">
                <div class="eq-toolbar-left">
                    <div class="eq-tier-tabs">
                        <button type="button" class="eq-tab-btn active" id="ibTabSummary">Page 1: Deal Tear-Sheet</button>
                        <button type="button" class="eq-tab-btn" id="ibTabInDepth">In-Depth M&amp;A Deal Memo (5 Sections)</button>
                    </div>
                    <span class="eq-theme-pill" title="Auto-matched company brand palette">
                        <span class="eq-theme-dot" style="background:${esc(theme.primary || "#182940")};"></span>
                        <span class="eq-theme-dot" style="background:${esc(theme.secondary || "#2A7B76")};"></span>
                        ${esc(theme.name || "Brand Theme")}
                    </span>
                </div>
                <div class="eq-toolbar-right">
                    <button type="button" class="eq-btn" id="ibExportSummaryPdfBtn">Export Page 1 PDF</button>
                    <button type="button" class="eq-btn eq-btn-primary hidden" id="ibExportFullPdfBtn">Export Full Deal Memo PDF</button>
                </div>
            </div>

            <!-- PAPER SHEET -->
            <div class="eq-paper">
                <!-- PAGE 1: IB DEAL TEAR-SHEET -->
                <div id="ibPage1">
                    <header class="eq-masthead">
                        <div>
                            <div class="eq-kicker">Investment Banking · M&amp;A Strategic Deal Brief</div>
                            <h1 class="eq-company-title">${esc(summary.company_name)}</h1>
                            <div class="eq-subtitle-meta">${esc(summary.sector_and_industry)} · ${esc(bp.selected_deal_type || "Strategic M&A")}</div>
                        </div>
                        <div class="eq-masthead-right">
                            <span class="eq-ticker-badge">${esc(summary.ticker_symbol)}</span>
                            <div class="eq-date-stamp">As of ${esc(summary.report_date)} · ${esc(summary.fx_rate_label || "Live FX")}</div>
                        </div>
                    </header>

                    <!-- UPFRONT DEAL SNAPSHOT STRIP -->
                    <section class="eq-verdict-strip">
                        <div class="eq-rating-box ${recCls}" title="${esc(snap.recommendation)}">
                            <div class="eq-rating-label">Verdict</div>
                            <div class="eq-rating-val" style="font-size:1.02rem;">${esc(recShort)}</div>
                        </div>
                        <div class="eq-kpi-item">
                            <div class="eq-kpi-label">Indicative Deal EV</div>
                            <div class="eq-kpi-val brand" style="font-size:0.92rem;">${esc(snap.deal_ev_display || "--")}</div>
                        </div>
                        <div class="eq-kpi-item">
                            <div class="eq-kpi-label">Entry Multiple</div>
                            <div class="eq-kpi-val" style="font-size:0.92rem;">${esc(snap.ev_ebitda_multiple || "--")} EBITDA</div>
                        </div>
                        <div class="eq-kpi-item">
                            <div class="eq-kpi-label">Funding Mix</div>
                            <div class="eq-kpi-val" style="font-size:0.92rem;">${esc(snap.funding_mix_label || "--")}</div>
                        </div>
                        <div class="eq-kpi-item">
                            <div class="eq-kpi-label">7-Yr IRR / Payback</div>
                            <div class="eq-kpi-val pos" style="font-size:0.92rem;">${esc(snap.irr_and_payback || "--")}</div>
                        </div>
                        <div class="eq-kpi-item">
                            <div class="eq-kpi-label">Walk-Away Ceiling</div>
                            <div class="eq-kpi-val" style="font-size:0.9rem;">${esc(snap.walk_away_price_display || "--")}</div>
                        </div>
                    </section>

                    ${warningsHtml}

                    <!-- TWO-COLUMN DEAL TEAR-SHEET BODY -->
                    <div class="eq-page1-grid">
                        <!-- LEFT COLUMN -->
                        <div>
                            <div class="eq-block">
                                <h3 class="eq-block-title">Proposed Transaction Perimeter</h3>
                                <p class="eq-prose" style="margin-bottom:6px;">
                                    <strong>${esc(snap.transaction_title)}</strong>
                                </p>
                                <p class="eq-prose">
                                    <strong>Target Archetype:</strong> ${esc(bp.target_archetype_name)}
                                    <span class="eq-badge mid" style="margin-left:4px;">Illustrative Target</span>
                                    · <strong>Geography:</strong> ${esc(bp.geography)} (${bp.is_cross_border ? "Cross-Border" : "Domestic"})
                                </p>
                                <p class="eq-prose">${esc(bp.strategic_fit_summary)}</p>
                            </div>

                            <div class="eq-block">
                                <h3 class="eq-block-title">Three-Pillar Deal Rationale (Strategic · Financial · Risk)</h3>
                                <div class="eq-thesis-stack">
                                    ${rationaleHtml || '<p class="eq-prose">Deal rationale unavailable.</p>'}
                                </div>
                            </div>

                            <div class="eq-callout">
                                <strong>EPS Accretion / (Dilution) &amp; Mandate Status:</strong>
                                ${esc(snap.accretion_y1_y2)} · Recommendation: <strong>${esc(snap.recommendation)}</strong>
                                · Entry EV/Rev: ${esc(snap.ev_revenue_multiple)} · Python-verified math.
                            </div>
                        </div>

                        <!-- RIGHT SIDEBAR: BUYER CAPITAL STRUCTURE -->
                        <aside>
                            <div class="eq-sidebar-card">
                                <div class="eq-sidebar-card-title">
                                    <span>Buyer Capital Structure</span>
                                    <span>True EV</span>
                                </div>
                                <div class="eq-kv-grid">
                                    <span class="eq-kv-k">Market Cap</span><span class="eq-kv-v">${esc(cap.market_cap_display)}</span>
                                    <span class="eq-kv-k">(+) Gross Debt</span><span class="eq-kv-v">${esc(cap.gross_debt_display)}</span>
                                    <span class="eq-kv-k">(−) Cash &amp; Liquid Inv.</span><span class="eq-kv-v">${esc(cap.cash_display)}</span>
                                    <span class="eq-kv-k">Net Debt / (Cash)</span><span class="eq-kv-v">${esc(cap.net_debt_or_cash_display)}</span>
                                    <span class="eq-kv-k"><strong>Enterprise Value</strong></span><span class="eq-kv-v" style="color:var(--brand-primary);">${esc(cap.enterprise_value_display)}</span>
                                    <span class="eq-kv-k">EV / EBITDA (TTM)</span><span class="eq-kv-v">${esc(cap.ev_ebitda_ttm)}</span>
                                    <span class="eq-kv-k">Net Debt / EBITDA</span><span class="eq-kv-v">${esc(cap.nd_ebitda)}</span>
                                    <span class="eq-kv-k">Est. Annual FCF</span><span class="eq-kv-v">${esc(cap.fcf_annual_display)}</span>
                                </div>
                                ${cap.fx_stamp ? `<div style="margin-top:8px;padding-top:6px;border-top:1px solid #E2E8F0;font-size:0.7rem;color:var(--ink-muted);">Unified FX Rate: ${esc(cap.fx_stamp)}</div>` : ""}
                            </div>

                            <div class="eq-sidebar-card">
                                <div class="eq-sidebar-card-title">
                                    <span>Sector Playbook</span>
                                    <span>${esc(bp.sector_bucket || "General")}</span>
                                </div>
                                <div class="eq-kv-grid">
                                    <span class="eq-kv-k">Selected Maneuver</span><span class="eq-kv-v">${esc(bp.selected_deal_type)}</span>
                                    <span class="eq-kv-k">Transaction Scope</span><span class="eq-kv-v">${bp.is_cross_border ? "Cross-Border ODI" : "Domestic M&A"}</span>
                                    <span class="eq-kv-k">Hurdle Rate</span><span class="eq-kv-v">12.0% IRR</span>
                                    <span class="eq-kv-k">Walk-Away Price</span><span class="eq-kv-v">${esc(snap.walk_away_price_display)}</span>
                                </div>
                            </div>
                        </aside>
                    </div>

                    <!-- 4-CARD BUYER CAPACITY STRIP (Replaces Equity Scorecards) -->
                    <section class="ib-capacity-strip">
                        ${capacityHtml}
                    </section>

                    <!-- UPGRADE CTA TO STEP 2 IN-DEPTH M&A DEAL MEMO -->
                    <div class="eq-indepth-cta no-print" id="ibInDepthCtaBanner">
                        <div>
                            <h4>Want the Full 5-Section Institutional M&amp;A Deal Memo?</h4>
                            <p>Expand into Target Profile &amp; Valuation Football Field, Filing Precedents, Balanced Sources &amp; Uses, 3 Financing Alternatives, 3-Year Accretion Bridge, 7-Year Cash Flow &amp; 2D IRR Sensitivity, Scored Alternatives Matrix (incl. Do Nothing), Risk Matrix, FEMA ODI / CCI Regulatory Roadmap &amp; Walk-Away Verdict — zero PDF re-upload.</p>
                        </div>
                        <button type="button" class="eq-cta-btn" id="btnGenerateIBInDepth">Generate Deal Memo →</button>
                    </div>
                </div>

                <!-- STEP 2 IN-DEPTH LOADING & CONTAINER -->
                <div id="ibInDepthLoading" class="hidden no-print" style="margin-top:24px;padding:28px;text-align:center;border:1px dashed var(--brand-border);border-radius:10px;background:var(--brand-tint);">
                    <div style="font-weight:800;color:var(--brand-primary);font-size:1.05rem;margin-bottom:6px;">
                        Building 5-Section M&amp;A Deal Memo for ${esc(summary.company_name)}...
                    </div>
                    <div style="font-size:0.84rem;color:var(--ink-muted);">
                        Pulling filing Business Combinations precedents, FEMA/CCI roadmap, deal terms, and locking Python Accretion, 7-Yr IRR &amp; Walk-Away tables (~20-35 seconds).
                    </div>
                </div>
                <div id="ibInDepthContainer" class="eq-indepth-wrapper hidden"></div>

                <!-- DISCLAIMER FOOTER -->
                <footer class="eq-footer-disclaimer">
                    <span>${esc(summary.disclaimer_footer)} · ${esc(summary.fx_rate_label)}</span>
                    <span><strong>${esc(summary.company_name)}</strong> · Architected by Mihir Madkaikar</span>
                </footer>
            </div>
        `;

    // Bind Toolbar & CTA Controls
    const tabSummary = document.getElementById("ibTabSummary");
    const tabInDepth = document.getElementById("ibTabInDepth");
    const ctaBtn = document.getElementById("btnGenerateIBInDepth");
    const exportSumBtn = document.getElementById("ibExportSummaryPdfBtn");
    const exportFullBtn = document.getElementById("ibExportFullPdfBtn");

    const openInDepth = () => {
      if (activeInDepth) {
        showInDepthView();
      } else {
        triggerInDepthGeneration();
      }
    };

    if (ctaBtn) ctaBtn.addEventListener("click", openInDepth);
    if (tabInDepth) tabInDepth.addEventListener("click", openInDepth);
    if (tabSummary) {
      tabSummary.addEventListener("click", () => {
        tabSummary.classList.add("active");
        tabInDepth.classList.remove("active");
        const c = document.getElementById("ibInDepthContainer");
        if (c) c.classList.add("hidden");
        const banner = document.getElementById("ibInDepthCtaBanner");
        if (banner) banner.classList.remove("hidden");
      });
    }
    if (exportSumBtn)
      exportSumBtn.addEventListener("click", () => exportPDF(true));
    if (exportFullBtn)
      exportFullBtn.addEventListener("click", () => exportPDF(false));
  }

  function showInDepthView() {
    const tabSummary = document.getElementById("ibTabSummary");
    const tabInDepth = document.getElementById("ibTabInDepth");
    const container = document.getElementById("ibInDepthContainer");
    const banner = document.getElementById("ibInDepthCtaBanner");
    const exportFullBtn = document.getElementById("ibExportFullPdfBtn");

    if (tabSummary) tabSummary.classList.remove("active");
    if (tabInDepth) tabInDepth.classList.add("active");
    if (container) container.classList.remove("hidden");
    if (banner) banner.classList.add("hidden");
    if (exportFullBtn) exportFullBtn.classList.remove("hidden");
  }

  async function triggerInDepthGeneration() {
    if (!activeSummary || !activeSummary.report_id) {
      alert("Missing IB session ID. Please run Page 1 first.");
      return;
    }

    const loadingBox = document.getElementById("ibInDepthLoading");
    const ctaBtn = document.getElementById("btnGenerateIBInDepth");
    const tabInDepth = document.getElementById("ibTabInDepth");

    if (loadingBox) loadingBox.classList.remove("hidden");
    if (ctaBtn) {
      ctaBtn.disabled = true;
      ctaBtn.textContent = "Building M&A Deal Memo...";
    }
    if (tabInDepth) tabInDepth.disabled = true;

    try {
      const response = await fetch("/api/analyze/in-depth", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          report_id: activeSummary.report_id,
          report_type: "investment_banking",
        }),
      });

      const rawText = await response.text();
      let data;
      try {
        data = JSON.parse(rawText);
      } catch (_) {
        throw new Error(
          `Server returned HTTP ${response.status}: ${rawText.slice(0, 140)}`,
        );
      }
      if (!response.ok) {
        throw new Error(
          data.detail ||
            `Deal memo generation failed (HTTP ${response.status}).`,
        );
      }

      activeInDepth = data;
      renderInDepthSections(data);
      showInDepthView();
      const target = document.getElementById("ibInDepthContainer");
      if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err) {
      alert(`M&A Deal Memo Error: ${err.message}`);
    } finally {
      if (loadingBox) loadingBox.classList.add("hidden");
      if (ctaBtn) {
        ctaBtn.disabled = false;
        ctaBtn.textContent = activeInDepth
          ? "View Deal Memo →"
          : "Generate Deal Memo →";
      }
      if (tabInDepth) tabInDepth.disabled = false;
    }
  }

  // =========================================================
  // STEP 2: RENDER 5-SECTION M&A DEAL MEMO + BRANDED CHARTS
  // =========================================================
  function renderInDepthSections(data) {
    destroyCharts();
    const container = document.getElementById("ibInDepthContainer");
    if (!container) return;

    const tv = data.target_and_valuation || {};
    const tp = tv.target_profile || {};
    const df = data.deal_financials || {};
    const su = df.sources_and_uses || {};
    const ar = data.alternatives_and_regulatory || {};
    const dt = data.deal_terms_and_verdict || {};
    const recBox = dt.recommendation_box || {};
    const isIndian =
      String((data.summary && data.summary.ticker_symbol) || "")
        .toUpperCase()
        .endsWith(".NS") ||
      String((data.summary && data.summary.ticker_symbol) || "")
        .toUpperCase()
        .endsWith(".BO");
    const unitLabel = isIndian ? "₹ Cr" : "$M";

    container.innerHTML = `
            <!-- SECTION 02: TARGET PROFILE, VALUATION FOOTBALL FIELD & PRECEDENTS -->
            <section class="eq-section">
                <div class="eq-section-head">
                    <span class="eq-section-num">SECTION 02</span>
                    <h2 class="eq-section-title">Target Profile, Valuation Football Field &amp; Filing Precedents</h2>
                </div>

                <div class="eq-chart-grid-2">
                    <div class="eq-chart-card">
                        <div class="eq-chart-title" style="display:flex;justify-content:space-between;align-items:center;">
                            <span>Target Financial Profile</span>
                            <span class="eq-badge mid">${esc(tp.label_notice || "Illustrative Target")}</span>
                        </div>
                        <div class="eq-kv-grid" style="margin-top:6px;">
                            <span class="eq-kv-k">Target Archetype</span><span class="eq-kv-v">${esc(tp.archetype_name)}</span>
                            <span class="eq-kv-k">Geography</span><span class="eq-kv-v">${esc(tp.geography)}</span>
                            <span class="eq-kv-k">Sector Playbook</span><span class="eq-kv-v">${esc(tp.sector_playbook)}</span>
                            <span class="eq-kv-k">Target Revenue (Y0)</span><span class="eq-kv-v">${esc(tp.revenue_display)}</span>
                            <span class="eq-kv-k">Target EBITDA (Y0)</span><span class="eq-kv-v">${esc(tp.ebitda_display)}</span>
                            <span class="eq-kv-k">EBITDA Margin · Growth</span><span class="eq-kv-v">${esc(tp.ebitda_margin_pct)} · ${esc(tp.revenue_growth_pct)}</span>
                            <span class="eq-kv-k"><strong>Implied Offer EV</strong></span><span class="eq-kv-v" style="color:var(--brand-primary);">${esc(tp.implied_ev_display)}</span>
                            <span class="eq-kv-k">Implied Multiples</span><span class="eq-kv-v">${esc(tp.ev_revenue)} Rev · ${esc(tp.ev_ebitda)} EBITDA</span>
                        </div>
                        ${tp.strategic_fit ? `<p class="eq-prose" style="margin-top:8px;font-size:0.78rem;">${esc(tp.strategic_fit)}</p>` : ""}
                    </div>

                    <div class="eq-chart-card">
                        <div class="eq-chart-title">Valuation Football Field — Implied Enterprise Value (${esc(unitLabel)})</div>
                        <div class="eq-chart-canvas-wrap"><canvas id="ibChartFootball"></canvas></div>
                        ${tv.football_field_commentary ? `<p class="eq-prose" style="margin-top:8px;font-size:0.78rem;">${esc(tv.football_field_commentary)}</p>` : ""}
                    </div>
                </div>

                <div class="eq-subsection-title">Filing-Grounded Precedent Transactions (Business Combinations Notes)</div>
                ${
                  (tv.precedent_transactions || []).length
                    ? `
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead>
                                <tr>
                                    <th>Date</th>
                                    <th>Target</th>
                                    <th>Acquirer</th>
                                    <th class="num">Disclosed EV</th>
                                    <th class="num">EV/Rev</th>
                                    <th class="num">EV/EBITDA</th>
                                    <th>Filing Citation</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${tv.precedent_transactions
                                  .map(
                                    (p) => `
                                    <tr>
                                        <td>${esc(p.date)}</td>
                                        <td><strong>${esc(p.target)}</strong></td>
                                        <td>${esc(p.acquirer)}</td>
                                        <td class="num">${esc(p.ev_display)}</td>
                                        <td class="num">${esc(p.ev_revenue)}</td>
                                        <td class="num">${esc(p.ev_ebitda)}</td>
                                        <td><span class="eq-badge brand">${esc(p.source_ref)}</span></td>
                                    </tr>`,
                                  )
                                  .join("")}
                            </tbody>
                        </table>
                    </div>`
                    : `<div class="eq-callout">${esc(tv.precedent_note || "No recent M&A business combinations with disclosed multiples were reported in the uploaded annual report. External unverified comps are intentionally omitted.")}</div>`
                }
                ${(tv.precedent_transactions || []).length && tv.precedent_note ? `<p class="eq-prose" style="font-size:0.76rem;color:var(--ink-muted);">${esc(tv.precedent_note)}</p>` : ""}
            </section>

            <!-- SECTION 03: SOURCES & USES, FINANCING ALTERNATIVES, ACCRETION BRIDGE & 7-YR IRR -->
            <section class="eq-section">
                <div class="eq-section-head">
                    <span class="eq-section-num">SECTION 03</span>
                    <h2 class="eq-section-title">Transaction Financials: Sources &amp; Uses, Accretion Bridge &amp; 7-Year IRR</h2>
                </div>

                <!-- BALANCED SOURCES & USES -->
                <div class="eq-subsection-title">
                    Sources &amp; Uses of Funds
                    <span class="eq-badge ${su.is_balanced ? "good" : "bad"}" style="margin-left:8px;">${su.is_balanced ? "Balanced ✓ (Sources = Uses)" : "Check Balance"}</span>
                </div>
                <div class="eq-chart-grid-2">
                    <div class="eq-table-wrap">
                        <table class="eq-table eq-table-compact">
                            <thead>
                                <tr><th>Uses of Funds</th><th class="num">Local</th><th class="num">USD Equiv.</th><th class="num">%</th></tr>
                            </thead>
                            <tbody>
                                ${(su.uses || [])
                                  .map(
                                    (u) => `
                                    <tr>
                                        <td>${esc(u.item)}</td>
                                        <td class="num">${esc(u.amount_local)}</td>
                                        <td class="num">${esc(u.amount_usd)}</td>
                                        <td class="num">${esc(u.pct_of_total)}</td>
                                    </tr>`,
                                  )
                                  .join("")}
                                <tr class="row-highlight">
                                    <td><strong>Total Uses</strong></td>
                                    <td class="num"><strong>${esc(su.uses_total_local)}</strong></td>
                                    <td class="num"><strong>${esc(su.uses_total_usd)}</strong></td>
                                    <td class="num"><strong>100.0%</strong></td>
                                </tr>
                            </tbody>
                        </table>
                    </div>

                    <div class="eq-table-wrap">
                        <table class="eq-table eq-table-compact">
                            <thead>
                                <tr><th>Sources of Funds</th><th class="num">Local</th><th class="num">USD Equiv.</th><th class="num">%</th></tr>
                            </thead>
                            <tbody>
                                ${(su.sources || [])
                                  .map(
                                    (s) => `
                                    <tr>
                                        <td>${esc(s.item)}</td>
                                        <td class="num">${esc(s.amount_local)}</td>
                                        <td class="num">${esc(s.amount_usd)}</td>
                                        <td class="num">${esc(s.pct_of_total)}</td>
                                    </tr>`,
                                  )
                                  .join("")}
                                <tr class="row-highlight">
                                    <td><strong>Total Sources</strong></td>
                                    <td class="num"><strong>${esc(su.sources_total_local)}</strong></td>
                                    <td class="num"><strong>${esc(su.sources_total_usd)}</strong></td>
                                    <td class="num"><strong>100.0%</strong></td>
                                </tr>
                            </tbody>
                        </table>
                    </div>
                </div>

                <!-- 3 FINANCING ALTERNATIVES -->
                ${
                  (df.financing_alternatives || []).length
                    ? `
                    <div class="eq-subsection-title">Financing Alternatives Comparison (Python-Computed)</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead>
                                <tr>
                                    <th>Funding Structure</th>
                                    <th class="num">Cash Used</th>
                                    <th class="num">Cash Remaining</th>
                                    <th class="num">Pro Forma ND/EBITDA</th>
                                    <th class="num">Y1 EPS</th>
                                    <th class="num">Y2 EPS</th>
                                    <th>Banker Trade-off</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${df.financing_alternatives
                                  .map((f) => {
                                    const isSel =
                                      data.summary &&
                                      data.summary.deal_snapshot &&
                                      data.summary.deal_snapshot
                                        .funding_mix_label === f.structure;
                                    return `
                                        <tr class="${isSel ? "row-highlight" : ""}">
                                            <td><strong>${esc(f.structure)}</strong> ${isSel ? '<span class="eq-badge good">Selected</span>' : ""}</td>
                                            <td class="num">${esc(f.cash_used_display)}</td>
                                            <td class="num">${esc(f.cash_remaining_display)}</td>
                                            <td class="num">${esc(f.pro_forma_nd_ebitda)}</td>
                                            <td class="num">${esc(f.y1_eps_impact_pct)}</td>
                                            <td class="num">${esc(f.y2_eps_impact_pct)}</td>
                                            <td>${esc(f.banker_tradeoff)}</td>
                                        </tr>`;
                                  })
                                  .join("")}
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }

                <!-- 3-YEAR ACCRETION / DILUTION BRIDGE -->
                ${
                  (df.accretion_bridge || []).length
                    ? `
                    <div class="eq-subsection-title">3-Year EPS Accretion / (Dilution) Bridge (${esc(data.summary.deal_snapshot.funding_mix_label)})</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Bridge Component</th><th class="num">Year 1</th><th class="num">Year 2</th><th class="num">Year 3</th></tr></thead>
                            <tbody>
                                ${df.accretion_bridge
                                  .map(
                                    (r) => `
                                    <tr class="${r.is_total ? "row-highlight" : ""}">
                                        <td>${r.is_total ? `<strong>${esc(r.line_item)}</strong>` : esc(r.line_item)}</td>
                                        <td class="num">${r.is_total ? `<strong>${esc(r.year_1)}</strong>` : esc(r.year_1)}</td>
                                        <td class="num">${r.is_total ? `<strong>${esc(r.year_2)}</strong>` : esc(r.year_2)}</td>
                                        <td class="num">${r.is_total ? `<strong>${esc(r.year_3)}</strong>` : esc(r.year_3)}</td>
                                    </tr>`,
                                  )
                                  .join("")}
                            </tbody>
                        </table>
                    </div>
                    ${df.accretion_commentary ? `<div class="eq-callout"><strong>Accretion Analysis:</strong> ${esc(df.accretion_commentary)}</div>` : ""}`
                    : ""
                }

                <!-- 7-YEAR CASH FLOW, IRR / NPV / WALK-AWAY & CHART -->
                <div class="eq-subsection-title">7-Year Acquisition Cash Flows, Exact IRR &amp; Walk-Away Price Solver</div>
                <div class="ib-capacity-strip" style="margin-top:6px;margin-bottom:12px;">
                    <div class="eq-score-card"><div class="eq-score-top"><span class="eq-score-name">7-Year Deal IRR</span></div><div class="eq-score-num">${esc(df.irr_pct_display)}</div><div class="eq-score-sub">Hurdle Rate: ${esc(df.hurdle_rate_pct)}</div></div>
                    <div class="eq-score-card"><div class="eq-score-top"><span class="eq-score-name">Net Present Value</span></div><div class="eq-score-num" style="font-size:1rem;">${esc(df.npv_display)}</div><div class="eq-score-sub">Discounted @ ${esc(df.hurdle_rate_pct)}</div></div>
                    <div class="eq-score-card"><div class="eq-score-top"><span class="eq-score-name">Undiscounted Payback</span></div><div class="eq-score-num">${esc(df.payback_years_display)}</div><div class="eq-score-sub">From Year 0 cash outlay</div></div>
                    <div class="eq-score-card"><div class="eq-score-top"><span class="eq-score-name">Walk-Away Ceiling</span></div><div class="eq-score-num" style="font-size:0.95rem;">${esc(df.walk_away_ev_display)}</div><div class="eq-score-sub">${esc(df.walk_away_multiple_display)} (IRR = ${esc(df.hurdle_rate_pct)})</div></div>
                </div>

                ${
                  (df.cash_flow_schedule || []).length
                    ? `
                    <div class="eq-table-wrap">
                        <table class="eq-table eq-table-compact">
                            <thead>
                                <tr>
                                    <th>Cash Flow Line (${esc(unitLabel)})</th>
                                    ${df.cash_flow_schedule.map((c) => `<th class="num">${esc(c.year_label)}</th>`).join("")}
                                </tr>
                            </thead>
                            <tbody>
                                <tr><td>Target Revenue</td>${df.cash_flow_schedule.map((c) => `<td class="num">${c.revenue ? fmtNum(c.revenue, 0) : "--"}</td>`).join("")}</tr>
                                <tr><td>Standalone EBITDA</td>${df.cash_flow_schedule.map((c) => `<td class="num">${c.ebitda ? fmtNum(c.ebitda, 0) : "--"}</td>`).join("")}</tr>
                                <tr><td>Phased Synergies</td>${df.cash_flow_schedule.map((c) => `<td class="num">${c.synergies ? fmtNum(c.synergies, 0) : "--"}</td>`).join("")}</tr>
                                <tr><td>Unlevered FCF</td>${df.cash_flow_schedule.map((c) => `<td class="num">${c.unlevered_fcf ? fmtNum(c.unlevered_fcf, 0) : "--"}</td>`).join("")}</tr>
                                <tr><td>Terminal Value (Y7)</td>${df.cash_flow_schedule.map((c) => `<td class="num">${c.terminal_value ? fmtNum(c.terminal_value, 0) : "--"}</td>`).join("")}</tr>
                                <tr class="row-highlight"><td><strong>Net Acquisition Cash Flow</strong></td>${df.cash_flow_schedule.map((c) => `<td class="num"><strong>${fmtNum(c.net_cash_flow, 0)}</strong></td>`).join("")}</tr>
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }

                <div class="eq-chart-grid-2">
                    <div class="eq-chart-card">
                    <div class="eq-chart-title">Unlevered FCF vs. Synergy Ramp (${esc(unitLabel)})</div>
                    <div class="eq-chart-canvas-wrap"><canvas id="ibChartCashFlows"></canvas></div>
                </div>
                    <div class="eq-chart-card">
                        ${renderSensitivityGrid(df.irr_sensitivity_grid)}
                    </div>
                </div>
                ${df.returns_commentary ? `<div class="eq-callout"><strong>Returns &amp; Walk-Away Read:</strong> ${esc(df.returns_commentary)}</div>` : ""}
            </section>

            <!-- SECTION 04: SCORED ALTERNATIVES MATRIX, RISK MATRIX & REGULATORY ROADMAP -->
            <section class="eq-section">
                <div class="eq-section-head">
                    <span class="eq-section-num">SECTION 04</span>
                    <h2 class="eq-section-title">Strategic Alternatives Matrix, Risk Assessment &amp; Regulatory Roadmap</h2>
                </div>

                ${
                  (ar.alternatives_matrix || []).length
                    ? `
                    <div class="eq-subsection-title">Scored Strategic Alternatives (40% Value + 30% Feasibility + 30% Speed — Includes 'Do Nothing')</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead>
                                <tr>
                                    <th>Strategic Alternative</th>
                                    <th class="num">Value Created</th>
                                    <th>Timeline</th>
                                    <th>Risk</th>
                                    <th class="num">Val / Feas / Spd</th>
                                    <th class="num">Score</th>
                                    <th>Boardroom Rationale</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${ar.alternatives_matrix
                                  .map(
                                    (a) => `
                                    <tr class="${a.is_selected ? "row-highlight" : ""}">
                                        <td><strong>${esc(a.alternative)}</strong> ${a.is_selected ? '<span class="eq-badge good">Top Pick</span>' : ""}</td>
                                        <td class="num">${esc(a.value_created_display)}</td>
                                        <td>${esc(a.execution_time)}</td>
                                        <td><span class="eq-badge ${badgeClass(a.risk_level)}">${esc(a.risk_level)}</span></td>
                                        <td class="num">${esc(a.value_score)} / ${esc(a.feasibility_score)} / ${esc(a.speed_score)}</td>
                                        <td class="num"><strong>${fmtNum(a.weighted_score, 1)}</strong></td>
                                        <td>${esc(a.rationale)}</td>
                                    </tr>`,
                                  )
                                  .join("")}
                            </tbody>
                        </table>
                    </div>
                    <div class="eq-chart-card">
                        <div class="eq-chart-title">Weighted Strategic Score Comparison (Out of 100)</div>
                        <div class="eq-chart-canvas-wrap mini"><canvas id="ibChartAlternatives"></canvas></div>
                    </div>`
                    : ""
                }
                ${ar.selection_explanation ? `<p class="eq-prose">${esc(ar.selection_explanation)}</p>` : ""}

                ${
                  (ar.risk_matrix || []).length
                    ? `
                    <div class="eq-subsection-title">Transaction Risk &amp; Mitigation Matrix</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Deal Risk</th><th>Probability</th><th>Impact</th><th>Actionable Mitigation</th></tr></thead>
                            <tbody>
                                ${ar.risk_matrix
                                  .map(
                                    (r) => `
                                    <tr>
                                        <td><strong>${esc(r.risk)}</strong></td>
                                        <td><span class="eq-badge ${badgeClass(r.probability)}">${esc(r.probability)}</span></td>
                                        <td><span class="eq-badge ${badgeClass(r.impact)}">${esc(r.impact)}</span></td>
                                        <td>${esc(r.mitigation)}</td>
                                    </tr>`,
                                  )
                                  .join("")}
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }

                ${
                  (ar.regulatory_roadmap || []).length
                    ? `
                    <div class="eq-subsection-title">Regulatory Execution Roadmap (T+0 to T+12 Months)</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Step</th><th>Authority / Framework</th><th>Trigger / Legal Condition</th><th>Indicative Timing</th></tr></thead>
                            <tbody>
                                ${ar.regulatory_roadmap
                                  .map(
                                    (r) => `
                                    <tr>
                                        <td><strong>${esc(r.step)}</strong></td>
                                        <td>${esc(r.authority)}</td>
                                        <td>${esc(r.trigger_or_condition)}</td>
                                        <td><span class="eq-badge brand">${esc(r.indicative_timing)}</span></td>
                                    </tr>`,
                                  )
                                  .join("")}
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }
                ${ar.regulatory_notes ? `<p class="eq-prose" style="font-size:0.79rem;">${esc(ar.regulatory_notes)}</p>` : ""}
            </section>

            <!-- SECTION 05: KEY DEAL TERMS, DILIGENCE, WALK-AWAY VERDICT & AUDIT TRAIL -->
            <section class="eq-section">
                <div class="eq-section-head">
                    <span class="eq-section-num">SECTION 05</span>
                    <h2 class="eq-section-title">Key Deal Terms, Diligence Priorities, Walk-Away Verdict &amp; Audit Trail</h2>
                </div>

                <div class="eq-chart-grid-2">
                    <div class="eq-chart-card">
                        <div class="eq-chart-title">Indicative Key Deal Terms</div>
                        ${
                          (dt.key_deal_terms || []).length
                            ? `
                            <table class="eq-table eq-table-compact">
                                <thead><tr><th>Term</th><th>Proposed Structure</th></tr></thead>
                                <tbody>
                                    ${dt.key_deal_terms.map((t) => `<tr><td><strong>${esc(t.term)}</strong></td><td>${esc(t.proposed_clause)}</td></tr>`).join("")}
                                </tbody>
                            </table>`
                            : ""
                        }
                    </div>

                    <div class="eq-chart-card">
                        <div class="eq-chart-title">Top 5 Commercial, Financial &amp; Legal Diligence Priorities</div>
                        <ul class="eq-bullets" style="margin-top:6px;">
                            ${(dt.top_five_diligence_items || []).map((item) => `<li>${esc(item)}</li>`).join("")}
                        </ul>
                    </div>
                </div>

                <!-- BOARDROOM RECOMMENDATION BOX -->
                <div class="eq-callout" style="border-left-width:5px;border-left-color:var(--brand-primary);padding:14px 16px;">
                    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;flex-wrap:wrap;gap:8px;">
                        <strong style="font-size:0.92rem;color:var(--brand-primary);">BOARDROOM RECOMMENDATION &amp; WALK-AWAY DIRECTIVE</strong>
                        <span class="eq-badge ${badgeClass(recBox.verdict_badge)}">${esc(recBox.verdict_badge)}</span>
                    </div>
                    <p class="eq-prose" style="margin-bottom:8px;"><strong>${esc(recBox.headline_directive)}</strong></p>
                    ${
                      (recBox.three_key_conditions || []).length
                        ? `
                        <div style="font-size:0.78rem;font-weight:700;margin-bottom:4px;color:var(--ink-dark);">Three Binding Conditions to Proceed:</div>
                        <ul class="eq-bullets">${recBox.three_key_conditions.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>`
                        : ""
                    }
                </div>

                <!-- AUDIT TRAIL -->
                <div class="eq-subsection-title">Audit Trail &amp; Model Metadata (${esc(dt.model_version || "IB Deal Engine v2.0")})</div>
                ${
                  (dt.how_to_check_my_work || []).length
                    ? `
                    <div class="eq-table-wrap">
                        <table class="eq-table eq-table-compact">
                            <thead><tr><th>Figure / Input</th><th>Source &amp; Verification Reference</th></tr></thead>
                            <tbody>
                                ${dt.how_to_check_my_work.map((a) => `<tr><td><strong>${esc(a.item)}</strong></td><td>${esc(a.where_to_look)}</td></tr>`).join("")}
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }
                ${(dt.data_limits || []).length ? `<ul class="eq-bullets">${dt.data_limits.map((d) => `<li>${esc(d)}</li>`).join("")}</ul>` : ""}
            </section>
        `;

    drawAllIBCharts(data);
  }

  // =========================================================
  // CHART.JS VISUALS (DYNAMIC COMPANY BRAND PALETTE)
  // =========================================================
  function makeChart(canvasId, config) {
    if (!window.Chart) return;
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;
    config.options = config.options || {};
    config.options.responsive = true;
    config.options.maintainAspectRatio = false;
    const instance = new Chart(canvas.getContext("2d"), config);
    activeCharts.push(instance);
  }

  function drawAllIBCharts(data) {
    const theme = (window.ReportTheme && window.ReportTheme.current) || {
      primary: "#182940",
      secondary: "#2A7B76",
      accent: "#B07D2B",
      muted_gray: "#8D99AE",
      danger: "#B83227",
    };

    // 1. Valuation Football Field (Floating Range Bars: [low_val, high_val])
    const ff =
      (data.target_and_valuation &&
        data.target_and_valuation.football_field_bars) ||
      [];
    if (ff.length) {
      makeChart("ibChartFootball", {
        type: "bar",
        data: {
          labels: ff.map((b) => b.method),
          datasets: [
            {
              label: "Implied EV Range",
              data: ff.map((b) => [b.low_val, b.high_val]),
              backgroundColor: ff.map((b) =>
                b.method.toLowerCase().includes("walk-away")
                  ? theme.accent
                  : b.method.toLowerCase().includes("dcf")
                    ? theme.secondary
                    : theme.primary,
              ),
              borderRadius: 4,
              borderSkipped: false,
            },
          ],
        },
        options: {
          indexAxis: "y",
          plugins: { legend: { display: false } },
        },
      });
    }

    // 2. 7-Year Unlevered FCF & Phased Synergies (Years 1–7)
    const cfs = (
      (data.deal_financials && data.deal_financials.cash_flow_schedule) ||
      []
    ).filter((r) => r.year_label !== "Year 0");
    if (cfs.length) {
      makeChart("ibChartCashFlows", {
        type: "bar",
        data: {
          labels: cfs.map((c) => c.year_label),
          datasets: [
            {
              label: "Standalone EBITDA",
              data: cfs.map((c) => c.ebitda),
              backgroundColor: theme.muted_gray,
              borderRadius: 3,
            },
            {
              label: "Phased Synergies",
              data: cfs.map((c) => c.synergies),
              backgroundColor: theme.accent,
              borderRadius: 3,
            },
            {
              label: "Unlevered FCF",
              data: cfs.map((c) => c.unlevered_fcf),
              backgroundColor: theme.secondary,
              borderRadius: 3,
            },
          ],
        },
      });
    }

    // 3. Weighted Strategic Alternatives Score Bar Chart
    const alts =
      (data.alternatives_and_regulatory &&
        data.alternatives_and_regulatory.alternatives_matrix) ||
      [];
    if (alts.length) {
      makeChart("ibChartAlternatives", {
        type: "bar",
        data: {
          labels: alts.map((a) =>
            a.alternative.length > 34
              ? a.alternative.slice(0, 32) + "…"
              : a.alternative,
          ),
          datasets: [
            {
              label: "Weighted Score",
              data: alts.map((a) => a.weighted_score),
              backgroundColor: alts.map((a) =>
                a.is_selected ? theme.secondary : theme.primary,
              ),
              borderRadius: 4,
            },
          ],
        },
        options: {
          indexAxis: "y",
          scales: { x: { max: 100 } },
          plugins: { legend: { display: false } },
        },
      });
    }
  }

  // =========================================================
  // NATIVE VECTOR PDF EXPORT (HIGH-DPI CHART SNAPSHOTS)
  // =========================================================
  function exportPDF(summaryOnly) {
    if (!activeSummary) return;
    const originalTitle = document.title;
    const cleanCompany = (activeSummary.company_name || "Company").replace(
      /[^a-zA-Z0-9]+/g,
      "_",
    );
    const tierLabel = summaryOnly ? "IB_Deal_Brief" : "IB_Deal_Memo";
    const dateStr = new Date().toISOString().split("T")[0];

    document.title = `${cleanCompany}_${tierLabel}_by_Mihir_Madkaikar_${dateStr}`;
    document.body.classList.toggle("print-summary-only", Boolean(summaryOnly));

    const swaps = [];
    const scope = document.getElementById("printableReport");
    if (scope) {
      scope.querySelectorAll("canvas").forEach((canvas) => {
        if (canvas.width > 0 && canvas.height > 0) {
          try {
            const img = document.createElement("img");
            img.src = canvas.toDataURL("image/png", 1.0);
            img.className = "eq-print-chart-img";
            img.alt = "IB Financial Chart";
            canvas.style.display = "none";
            canvas.parentNode.insertBefore(img, canvas.nextSibling);
            swaps.push({ canvas, img });
          } catch (_) {}
        }
      });
    }

    let cleaned = false;
    const cleanup = () => {
      if (cleaned) return;
      cleaned = true;
      swaps.forEach(({ canvas, img }) => {
        if (img && img.parentNode) img.parentNode.removeChild(img);
        canvas.style.display = "";
      });
      document.body.classList.remove("print-summary-only");
      document.title = originalTitle;
      window.removeEventListener("afterprint", cleanup);
    };

    window.addEventListener("afterprint", cleanup);

    requestAnimationFrame(() => {
      setTimeout(() => {
        window.print();
        setTimeout(cleanup, 1500);
      }, 80);
    });
  }

  return {
    renderSummary,
    exportPDF,
    getActiveContextText() {
      const el = document.getElementById("printableReport");
      return el ? el.innerText : "";
    },
  };
})();
