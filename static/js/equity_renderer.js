window.EquityRenderer = (() => {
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

  function parseNum(str) {
    if (typeof str === "number") return str;
    if (!str) return NaN;
    const cleaned = String(str).replace(/[^0-9.\-]/g, "");
    return cleaned ? parseFloat(cleaned) : NaN;
  }

  function destroyCharts() {
    activeCharts.forEach((c) => {
      try {
        c.destroy();
      } catch (_) {}
    });
    activeCharts = [];
  }

  function badgeClass(tag) {
    const t = String(tag || "").toLowerCase();
    if (
      ["strong", "clean", "stable", "good", "low", "solid", "buy"].includes(t)
    )
      return "good";
    if (["weak", "high", "very high", "flag", "sell"].includes(t)) return "bad";
    return "mid";
  }

  function renderSensitivityGrid(grid) {
    if (!grid || !grid.rows || !grid.rows.length) return "";
    const headers = (grid.col_headers || [])
      .map((h) => `<th class="num">${esc(h)}</th>`)
      .join("");
    const rows = grid.rows
      .map((r) => {
        const cells = (r.values || [])
          .map((v) => `<td class="num">${esc(v)}</td>`)
          .join("");
        return `<tr><td><strong>${esc(r.row_header)}</strong></td>${cells}</tr>`;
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
  // STEP 1: RENDER PAGE 1 EXECUTIVE BRIEF (NORMAL REPORT)
  // =========================================================
  function renderSummary(summary, containerEl) {
    destroyCharts();
    activeSummary = summary;
    activeInDepth = null;

    if (window.ReportTheme && summary.brand_theme) {
      window.ReportTheme.apply(summary.brand_theme);
    }
    const theme = (window.ReportTheme && window.ReportTheme.current) || {};
    const v = summary.verdict || {};
    const thesis = summary.core_thesis || {};
    const snap = summary.stock_snapshot || {};
    const eqScore = summary.earnings_quality_score || {};
    const mgScore = summary.management_execution_score || {};

    const ratingCls =
      v.rating === "BUY"
        ? "rating-buy"
        : v.rating === "SELL"
          ? "rating-sell"
          : v.rating === "HOLD"
            ? "rating-hold"
            : "";
    const upsideCls = String(v.upside_downside_pct || "").includes("-")
      ? "neg"
      : "pos";
    const upsideHeading = v.upside_label === "DOWNSIDE" ? "Downside" : "Upside";

    const highlightsHtml = (summary.key_highlights || [])
      .map((h) => `<li>${esc(h)}</li>`)
      .join("");

    const returnsHtml = (snap.absolute_returns || []).length
      ? `<div class="eq-returns-grid">
                ${snap.absolute_returns
                  .map((r) => {
                    const cls = String(r.value || "").includes("-")
                      ? "neg"
                      : "pos";
                    return `
                            <div class="eq-ret-pill">
                                <div class="eq-ret-period">${esc(r.period)}</div>
                                <div class="eq-ret-val ${cls}">${esc(r.value)}</div>
                            </div>`;
                  })
                  .join("")}
               </div>`
      : `<p class="eq-prose" style="font-size:0.78rem;color:var(--ink-muted);">Historical return series unavailable for this ticker.</p>`;

    const sh = snap.latest_shareholding;
    const shareholdingHtml = sh
      ? `
                <div class="eq-sidebar-card">
                    <div class="eq-sidebar-card-title">
                        <span>Shareholding Pattern</span>
                        <span>${esc(sh.period || "Latest")}</span>
                    </div>
                    <div class="eq-kv-grid">
                        <span class="eq-kv-k">Promoters</span><span class="eq-kv-v">${esc(sh.promoters_pct)}</span>
                        <span class="eq-kv-k">FIIs</span><span class="eq-kv-v">${esc(sh.fii_pct)}</span>
                        <span class="eq-kv-k">DIIs</span><span class="eq-kv-v">${esc(sh.dii_pct)}</span>
                        <span class="eq-kv-k">Public / Others</span><span class="eq-kv-v">${esc(sh.public_pct)}</span>
                    </div>
                </div>`
      : "";

    const finPeriods = summary.compact_financial_periods || [];
    const finRows = summary.compact_financial_rows || [];
    const compactFinHtml =
      finPeriods.length && finRows.length
        ? `
                <div class="eq-sidebar-card">
                    <div class="eq-sidebar-card-title"><span>Financial Summary</span></div>
                    <div class="eq-table-wrap" style="margin-bottom:0;">
                        <table class="eq-table eq-table-compact">
                            <thead>
                                <tr>
                                    <th>Particulars</th>
                                    ${finPeriods.map((p) => `<th class="num">${esc(p)}</th>`).join("")}
                                </tr>
                            </thead>
                            <tbody>
                                ${finRows
                                  .map(
                                    (row) => `
                                    <tr>
                                        <td><strong>${esc(row.particular)}</strong></td>
                                        ${(row.values || []).map((val) => `<td class="num">${esc(val)}</td>`).join("")}
                                    </tr>`,
                                  )
                                  .join("")}
                            </tbody>
                        </table>
                    </div>
                </div>`
        : "";

    containerEl.innerHTML = `
            <!-- TOP TOOLBAR (Hidden in Print) -->
            <div class="eq-toolbar no-print">
                <div class="eq-toolbar-left">
                    <div class="eq-tier-tabs">
                        <button type="button" class="eq-tab-btn active" id="eqTabSummary">Page 1: Executive Brief</button>
                        <button type="button" class="eq-tab-btn" id="eqTabInDepth">In-Depth Institutional Report (12 Sections)</button>
                    </div>
                    <span class="eq-theme-pill" title="Auto-matched company brand palette">
                        <span class="eq-theme-dot" style="background:${esc(theme.primary || "#182940")};"></span>
                        <span class="eq-theme-dot" style="background:${esc(theme.secondary || "#2A7B76")};"></span>
                        ${esc(theme.name || "Brand Theme")}
                    </span>
                </div>
                <div class="eq-toolbar-right">
                    <button type="button" class="eq-btn" id="eqExportSummaryPdfBtn">Export Page 1 PDF</button>
                    <button type="button" class="eq-btn eq-btn-primary hidden" id="eqExportFullPdfBtn">Export Full In-Depth PDF</button>
                </div>
            </div>

            <!-- PAPER SHEET -->
            <div class="eq-paper">
                <!-- PAGE 1: NORMAL EXECUTIVE REPORT -->
                <div id="equityPage1">
                    <header class="eq-masthead">
                        <div>
                            <div class="eq-kicker">Equity Research Report · Executive Brief</div>
                            <h1 class="eq-company-title">${esc(summary.company_name)}</h1>
                            <div class="eq-subtitle-meta">${esc(summary.sector_and_industry)}</div>
                        </div>
                        <div class="eq-masthead-right">
                            <span class="eq-ticker-badge">${esc(summary.ticker_symbol)}</span>
                            <div class="eq-date-stamp">As of ${esc(summary.report_date)} · Architected by Mihir Madkaikar</div>
                        </div>
                    </header>

                    <!-- UPFRONT VERDICT STRIP -->
                    <section class="eq-verdict-strip">
                        <div class="eq-rating-box ${ratingCls}">
                            <div class="eq-rating-label">Rating</div>
                            <div class="eq-rating-val">${esc(v.rating || "N/A")}</div>
                        </div>
                        <div class="eq-kpi-item">
                            <div class="eq-kpi-label">CMP</div>
                            <div class="eq-kpi-val">${esc(v.cmp || "--")}</div>
                        </div>
                        <div class="eq-kpi-item">
                            <div class="eq-kpi-label">12M Base Target</div>
                            <div class="eq-kpi-val brand">${esc(v.base_target_price || "--")}</div>
                        </div>
                        <div class="eq-kpi-item">
                            <div class="eq-kpi-label">${upsideHeading}</div>
                            <div class="eq-kpi-val ${upsideCls}">${esc(v.upside_downside_pct || "--")}</div>
                        </div>
                        <div class="eq-kpi-item">
                            <div class="eq-kpi-label">Buy-Below Entry</div>
                            <div class="eq-kpi-val pos">${esc(v.preferred_entry_price || "--")}</div>
                        </div>
                        <div class="eq-kpi-item">
                            <div class="eq-kpi-label">Prob-Weighted</div>
                            <div class="eq-kpi-val">${esc(v.prob_weighted_value || "--")}</div>
                        </div>
                    </section>

                    <!-- TWO-COLUMN PAGE 1 BODY -->
                    <div class="eq-page1-grid">
                        <!-- LEFT COLUMN -->
                        <div>
                            <div class="eq-block">
                                <h3 class="eq-block-title">About the Company</h3>
                                <p class="eq-prose">${esc(summary.about_company)}</p>
                            </div>

                            <div class="eq-block">
                                <h3 class="eq-block-title">Investment Thesis &amp; Key Debate</h3>
                                <div class="eq-thesis-stack">
                                    <div class="eq-thesis-row bull"><span class="eq-thesis-tag">Bull Case:</span> ${esc(thesis.bull_case)}</div>
                                    <div class="eq-thesis-row bear"><span class="eq-thesis-tag">Bear Case:</span> ${esc(thesis.bear_case)}</div>
                                    <div class="eq-thesis-row debate"><span class="eq-thesis-tag">Key Debate:</span> ${esc(thesis.key_debate)}</div>
                                </div>
                            </div>

                            <div class="eq-block">
                                <h3 class="eq-block-title">Key Highlights</h3>
                                <ul class="eq-bullets">${highlightsHtml}</ul>
                            </div>

                            ${v.valuation_bridge_summary ? `<div class="eq-callout"><strong>Deterministic Valuation Bridge:</strong> ${esc(v.valuation_bridge_summary)}</div>` : ""}
                        </div>

                        <!-- RIGHT SIDEBAR -->
                        <aside>
                            <div class="eq-sidebar-card">
                                <div class="eq-sidebar-card-title">
                                    <span>Stock Data</span>
                                    <span>${esc(snap.as_of_date || summary.report_date)}</span>
                                </div>
                                <div class="eq-kv-grid">
                                    <span class="eq-kv-k">Exchange Code</span><span class="eq-kv-v">${esc(snap.exchange_code || summary.ticker_symbol)}</span>
                                    <span class="eq-kv-k">CMP</span><span class="eq-kv-v">${esc(snap.cmp)}</span>
                                    <span class="eq-kv-k">52W High / Low</span><span class="eq-kv-v">${esc(snap.high_low_52w)}</span>
                                    <span class="eq-kv-k">Market Cap</span><span class="eq-kv-v">${esc(snap.market_cap)}</span>
                                    <span class="eq-kv-k">Enterprise Value</span><span class="eq-kv-v">${esc(snap.enterprise_value)}</span>
                                    <span class="eq-kv-k">Shares O/S</span><span class="eq-kv-v">${esc(snap.shares_outstanding)}</span>
                                    <span class="eq-kv-k">Net Debt / Cash</span><span class="eq-kv-v">${esc(snap.net_debt_or_cash)}</span>
                                    <span class="eq-kv-k">P/E (TTM) · EV/EBITDA</span><span class="eq-kv-v">${esc(snap.pe_ttm)} · ${esc(snap.ev_ebitda_ttm)}</span>
                                    <span class="eq-kv-k">P/B · Div Yield</span><span class="eq-kv-v">${esc(snap.pb_ratio)} · ${esc(snap.dividend_yield)}</span>
                                </div>
                            </div>

                            <div class="eq-sidebar-card">
                                <div class="eq-sidebar-card-title"><span>Absolute Returns</span></div>
                                ${returnsHtml}
                            </div>

                            ${shareholdingHtml}
                            ${compactFinHtml}
                        </aside>
                    </div>

                    <!-- BOTTOM SIGNATURE SCORES -->
                    <section class="eq-scores-strip">
                        <div class="eq-score-card">
                            <div class="eq-score-top">
                                <span class="eq-score-name">Earnings Quality</span>
                                <span class="eq-score-num" id="eqSummaryScoreVal">${esc(eqScore.score ?? "--")}/100</span>
                            </div>
                            <div class="eq-score-sub"><span class="eq-badge ${badgeClass(eqScore.verdict_tag)}">${esc(eqScore.verdict_tag || "Review")}</span> ${esc(eqScore.rationale)}</div>
                        </div>
                        <div class="eq-score-card">
                            <div class="eq-score-top">
                                <span class="eq-score-name">Management Execution</span>
                                <span class="eq-score-num">${esc(mgScore.score ?? "--")}/100</span>
                            </div>
                            <div class="eq-score-sub"><span class="eq-badge ${badgeClass(mgScore.verdict_tag)}">${esc(mgScore.verdict_tag || "Review")}</span> ${esc(mgScore.rationale)}</div>
                        </div>
                        <div class="eq-score-card">
                            <div class="eq-score-top">
                                <span class="eq-score-name">Governance Risk Premium</span>
                                <span class="eq-score-num" style="font-size:1.05rem;">${esc(summary.governance_risk_premium || "0%")}</span>
                            </div>
                            <div class="eq-score-sub">Horizon: ${esc(v.investment_horizon || "12-18 Months")} · Python-verified math</div>
                        </div>
                    </section>

                    <!-- UPGRADE CTA TO STEP 2 IN-DEPTH REPORT -->
                    <div class="eq-indepth-cta no-print" id="eqInDepthCtaBanner">
                        <div>
                            <h4>Want the Full Institutional Equity Research Monograph?</h4>
                            <p>Expand into 12 complete sections: Segment &amp; Unit Economics, Cost Sensitivity, Macro Transmission, SWOT &amp; Porter's 5 Forces, One-Offs Normalization, DuPont ROE, True Debt Stack, Governance Audit, 2D Sensitivity Grids, Reverse DCF, Triggers &amp; Audit Trail — reusing this exact verified ledger.</p>
                        </div>
                        <button type="button" class="eq-cta-btn" id="btnGenerateInDepth">Generate In-Depth Report →</button>
                    </div>
                </div>

                <!-- STEP 2 IN-DEPTH CONTAINER (Populated on click) -->
                <div id="equityInDepthLoading" class="hidden no-print" style="margin-top:24px;padding:28px;text-align:center;border:1px dashed var(--brand-border);border-radius:10px;background:var(--brand-tint);">
                    <div style="font-weight:800;color:var(--brand-primary);font-size:1.05rem;margin-bottom:6px;">
                        Synthesizing 12-Section Institutional Report for ${esc(summary.company_name)}...
                    </div>
                    <div style="font-size:0.84rem;color:var(--ink-muted);">
                        Running two focused Gemini passes on your cached filing + Python DuPont, 2D Sensitivity, and Reverse DCF engines (~35-60 seconds). No PDF re-upload required.
                    </div>
                </div>
                <div id="equityInDepthContainer" class="eq-indepth-wrapper hidden"></div>

                <!-- DISCLAIMER FOOTER -->
                <footer class="eq-footer-disclaimer">
                    <span>${esc(summary.disclaimer_footer)}</span>
                    <span><strong>${esc(summary.company_name)}</strong> · Architected by Mihir Madkaikar</span>
                </footer>
            </div>
        `;

    // Bind Toolbar & CTA Controls
    const tabSummary = document.getElementById("eqTabSummary");
    const tabInDepth = document.getElementById("eqTabInDepth");
    const ctaBtn = document.getElementById("btnGenerateInDepth");
    const exportSumBtn = document.getElementById("eqExportSummaryPdfBtn");
    const exportFullBtn = document.getElementById("eqExportFullPdfBtn");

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
        const c = document.getElementById("equityInDepthContainer");
        if (c) c.classList.add("hidden");
        const banner = document.getElementById("eqInDepthCtaBanner");
        if (banner) banner.classList.remove("hidden");
      });
    }
    if (exportSumBtn)
      exportSumBtn.addEventListener("click", () => exportPDF(true));
    if (exportFullBtn)
      exportFullBtn.addEventListener("click", () => exportPDF(false));
  }

  function showInDepthView() {
    const tabSummary = document.getElementById("eqTabSummary");
    const tabInDepth = document.getElementById("eqTabInDepth");
    const container = document.getElementById("equityInDepthContainer");
    const banner = document.getElementById("eqInDepthCtaBanner");
    const exportFullBtn = document.getElementById("eqExportFullPdfBtn");

    if (tabSummary) tabSummary.classList.remove("active");
    if (tabInDepth) tabInDepth.classList.add("active");
    if (container) container.classList.remove("hidden");
    if (banner) banner.classList.add("hidden");
    if (exportFullBtn) exportFullBtn.classList.remove("hidden");
  }

  async function triggerInDepthGeneration() {
    if (!activeSummary || !activeSummary.report_id) {
      alert(
        "Missing report session ID. Please re-run the Page 1 report first.",
      );
      return;
    }

    const loadingBox = document.getElementById("equityInDepthLoading");
    const ctaBtn = document.getElementById("btnGenerateInDepth");
    const tabInDepth = document.getElementById("eqTabInDepth");

    if (loadingBox) loadingBox.classList.remove("hidden");
    if (ctaBtn) {
      ctaBtn.disabled = true;
      ctaBtn.textContent = "Building 12-Section Report...";
    }
    if (tabInDepth) tabInDepth.disabled = true;

    try {
      const response = await fetch("/api/analyze/in-depth", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          report_id: activeSummary.report_id,
          report_type: "equity_research",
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
            `In-depth generation failed (HTTP ${response.status}).`,
        );
      }

      activeInDepth = data;
      // Sync updated composite EQ score onto Page 1 if Python recalculated it
      const eqScoreEl = document.getElementById("eqSummaryScoreVal");
      if (eqScoreEl && data.summary && data.summary.earnings_quality_score) {
        eqScoreEl.textContent = `${data.summary.earnings_quality_score.score}/100`;
      }

      renderInDepthSections(data);
      showInDepthView();
      const target = document.getElementById("equityInDepthContainer");
      if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err) {
      alert(`In-Depth Report Error: ${err.message}`);
    } finally {
      if (loadingBox) loadingBox.classList.add("hidden");
      if (ctaBtn) {
        ctaBtn.disabled = false;
        ctaBtn.textContent = activeInDepth
          ? "View In-Depth Report →"
          : "Generate In-Depth Report →";
      }
      if (tabInDepth) tabInDepth.disabled = false;
    }
  }

  // =========================================================
  // STEP 2: RENDER SECTIONS 2 TO 12 + CHART.JS VISUALS
  // =========================================================
  function renderInDepthSections(data) {
    destroyCharts();
    const container = document.getElementById("equityInDepthContainer");
    if (!container) return;

    const biz = data.business_overview || {};
    const cost = data.cost_and_capital || {};
    const ind = data.industry_and_macro || {};
    const moat = data.strategic_moat || {};
    const qtr = data.quarterly_and_yoy || {};
    const fin = data.financial_performance || {};
    const ret = data.returns_and_balance_sheet || {};
    const rat = data.ratios_and_quality || {};
    const gov = data.governance_and_ownership || {};
    const val = data.valuation || {};
    const rsk = data.risks_and_audit || {};
    const sym =
      (data.summary &&
        data.summary.stock_snapshot &&
        data.summary.stock_snapshot.currency_symbol) ||
      "₹";

    container.innerHTML = `
            <!-- SECTION 2: BUSINESS MODEL, SEGMENT MIX & UNIT ECONOMICS -->
            <section class="eq-section">
                <div class="eq-section-head">
                    <span class="eq-section-num">SECTION 02</span>
                    <h2 class="eq-section-title">Business Model, Segment Mix &amp; Unit Economics</h2>
                </div>
                <p class="eq-prose">${esc(biz.business_description)}</p>
                ${(biz.company_snapshot_bullets || []).length ? `<ul class="eq-bullets">${biz.company_snapshot_bullets.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>` : ""}

                ${
                  (biz.segment_table || []).length
                    ? `
                    <div class="eq-subsection-title">Audited Segment Economics (Revenue vs. True Profit Contribution)</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead>
                                <tr>
                                    <th>Segment</th>
                                    <th class="num">Revenue</th>
                                    <th class="num">Rev Share</th>
                                    <th class="num">Segment Profit</th>
                                    <th class="num">Margin</th>
                                    <th class="num">True Profit Contrib.</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${biz.segment_table
                                  .map(
                                    (s) => `
                                    <tr>
                                        <td><strong>${esc(s.segment)}</strong></td>
                                        <td class="num">${esc(s.revenue)}</td>
                                        <td class="num">${esc(s.revenue_share_pct)}</td>
                                        <td class="num">${esc(s.segment_profit)}</td>
                                        <td class="num">${esc(s.margin_pct)}</td>
                                        <td class="num"><strong>${esc(s.profit_contribution_pct)}</strong></td>
                                    </tr>`,
                                  )
                                  .join("")}
                            </tbody>
                        </table>
                    </div>
                    <div class="eq-callout"><strong>What the Mix Tells Us:</strong> ${esc(biz.segment_mix_takeaway)}</div>
                    <div class="eq-chart-card" id="chartCardSegments">
                        <div class="eq-chart-title">Segment Revenue Breakdown</div>
                        <div class="eq-chart-canvas-wrap"><canvas id="chartSegments"></canvas></div>
                    </div>
                `
                    : ""
                }

                ${
                  (biz.products_and_brands || []).length
                    ? `
                    <div class="eq-subsection-title">Products, Services &amp; Key Brands</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Business Line</th><th>What It Sells</th><th>Key Brands / Offerings</th></tr></thead>
                            <tbody>
                                ${biz.products_and_brands.map((p) => `<tr><td><strong>${esc(p.business_line)}</strong></td><td>${esc(p.what_it_sells)}</td><td>${esc(p.key_brands_or_offerings)}</td></tr>`).join("")}
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }

                ${
                  (biz.key_revenue_drivers || []).length
                    ? `
                    <div class="eq-subsection-title">Key Drivers of Revenue</div>
                    <ul class="eq-bullets">${biz.key_revenue_drivers.map((d) => `<li>${esc(d)}</li>`).join("")}</ul>`
                    : ""
                }

                ${
                  (biz.unit_economics || []).length
                    ? `
                    <div class="eq-subsection-title">Unit Economics &amp; Operating KPIs</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Operating KPI</th><th class="num">Current</th><th class="num">Prior</th><th>Implication</th><th>Ref</th></tr></thead>
                            <tbody>
                                ${biz.unit_economics.map((u) => `<tr><td><strong>${esc(u.metric)}</strong></td><td class="num">${esc(u.current_value)}</td><td class="num">${esc(u.prior_value)}</td><td>${esc(u.trend_or_implication)}</td><td>${esc(u.page_ref)}</td></tr>`).join("")}
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }
            </section>

            <!-- SECTION 3: COST STRUCTURE, OPERATING MOMENTUM & CAPITAL ALLOCATION -->
            <section class="eq-section">
                <div class="eq-section-head">
                    <span class="eq-section-num">SECTION 03</span>
                    <h2 class="eq-section-title">Cost Structure, Operating Momentum &amp; Capital Allocation</h2>
                </div>
                ${
                  (cost.expense_table || []).length
                    ? `
                    <div class="eq-subsection-title">Key Drivers of Expenses</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Cost Line</th><th class="num">Prior FY</th><th class="num">Current FY</th><th class="num">% of Rev</th><th>What Drives It</th></tr></thead>
                            <tbody>
                                ${cost.expense_table.map((e) => `<tr><td><strong>${esc(e.cost_line)}</strong></td><td class="num">${esc(e.prior_year_val)}</td><td class="num">${esc(e.current_year_val)}</td><td class="num">${esc(e.pct_of_revenue)}</td><td>${esc(e.key_driver)}</td></tr>`).join("")}
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }
                ${cost.cogs_sensitivity_callout ? `<div class="eq-callout">${esc(cost.cogs_sensitivity_callout)}</div>` : ""}

                <div class="eq-chart-grid-2">
                    <div class="eq-chart-card">
                        <div class="eq-chart-title">Strategy &amp; Growth Roadmap</div>
                        <ul class="eq-bullets">${(cost.leadership_and_strategy_bullets || []).map((b) => `<li>${esc(b)}</li>`).join("")}</ul>
                    </div>
                    <div class="eq-chart-card">
                        <div class="eq-chart-title">Capital Allocation (M&amp;A, Capex, Dividends, Debt)</div>
                        <ul class="eq-bullets">${(cost.capital_allocation_bullets || []).map((b) => `<li>${esc(b)}</li>`).join("")}</ul>
                    </div>
                </div>

                ${
                  (cost.recent_operating_momentum || []).length
                    ? `
                    <div class="eq-subsection-title">Recent Operating Performance</div>
                    <ul class="eq-bullets">${cost.recent_operating_momentum.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>`
                    : ""
                }
            </section>

            <!-- SECTION 4: INDUSTRY LANDSCAPE, MACRO TRANSMISSION & COMPETITION -->
            <section class="eq-section">
                <div class="eq-section-head">
                    <span class="eq-section-num">SECTION 04</span>
                    <h2 class="eq-section-title">Industry Landscape, Macro Transmission &amp; Competition</h2>
                </div>
                <p class="eq-prose">${esc(ind.industry_overview)}</p>
                ${
                  (ind.tam_chart_labels || []).length >= 2 &&
                  (ind.tam_chart_values || []).length >= 2
                    ? `
                    <div class="eq-chart-card">
                        <div class="eq-chart-title">Addressable Industry Market Size (${esc(ind.tam_chart_unit || "Market")})</div>
                        <div class="eq-chart-canvas-wrap mini"><canvas id="chartTam"></canvas></div>
                    </div>`
                    : ""
                }

                ${
                  (ind.macro_transmission_table || []).length
                    ? `
                    <div class="eq-subsection-title">Macro-to-Company Transmission</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Macro Indicator</th><th>Latest Data</th><th>Direct Impact on Company</th></tr></thead>
                            <tbody>
                                ${ind.macro_transmission_table.map((m) => `<tr><td><strong>${esc(m.indicator)}</strong></td><td>${esc(m.latest_data)}</td><td>${esc(m.company_read_through)}</td></tr>`).join("")}
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }

                ${
                  (ind.competitive_positioning || []).length
                    ? `
                    <div class="eq-subsection-title">Competitive Positioning</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Player / Group</th><th>Positioning &amp; Competitive Edge</th></tr></thead>
                            <tbody>
                                ${ind.competitive_positioning.map((c) => `<tr><td><strong>${esc(c.player)}</strong></td><td>${esc(c.positioning_and_edge)}</td></tr>`).join("")}
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }
                ${ind.analyst_competition_view ? `<div class="eq-callout"><strong>Analyst Read:</strong> ${esc(ind.analyst_competition_view)}</div>` : ""}
            </section>

            <!-- SECTION 5: SWOT, PORTER'S FIVE FORCES & MOAT SCORECARD -->
            <section class="eq-section">
                <div class="eq-section-head">
                    <span class="eq-section-num">SECTION 05</span>
                    <h2 class="eq-section-title">SWOT Analysis, Porter's Five Forces &amp; Economic Moat</h2>
                </div>
                ${
                  moat.swot
                    ? `
                    <div class="eq-swot-grid">
                        <div class="eq-swot-box s"><h5>Strengths</h5><ul class="eq-bullets">${(moat.swot.strengths || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
                        <div class="eq-swot-box w"><h5>Weaknesses</h5><ul class="eq-bullets">${(moat.swot.weaknesses || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
                        <div class="eq-swot-box o"><h5>Opportunities</h5><ul class="eq-bullets">${(moat.swot.opportunities || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
                        <div class="eq-swot-box t"><h5>Threats</h5><ul class="eq-bullets">${(moat.swot.threats || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
                    </div>`
                    : ""
                }

                ${
                  (moat.porters_five_forces || []).length
                    ? `
                    <div class="eq-subsection-title">Porter's Five Forces</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Force</th><th>Pressure</th><th>Company-Specific Mechanism</th></tr></thead>
                            <tbody>
                                ${moat.porters_five_forces.map((f) => `<tr><td><strong>${esc(f.force)}</strong></td><td><span class="eq-badge ${badgeClass(f.pressure)}">${esc(f.pressure)}</span></td><td>${esc(f.why_for_company)}</td></tr>`).join("")}
                            </tbody>
                        </table>
                    </div>
                    <p class="eq-prose">${esc(moat.porters_overall_read)}</p>`
                    : ""
                }

                ${
                  (moat.moat_scorecard || []).length
                    ? `
                    <div class="eq-subsection-title">Unified Economic Moat Scorecard</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Moat Source</th><th class="num">Score / 5</th><th>Strength</th><th>Audited Evidence</th></tr></thead>
                            <tbody>
                                ${moat.moat_scorecard.map((m) => `<tr><td><strong>${esc(m.moat_source)}</strong></td><td class="num"><strong>${esc(m.score_out_of_5)}</strong></td><td><span class="eq-badge ${badgeClass(m.strength_tag)}">${esc(m.strength_tag)}</span></td><td>${esc(m.evidence)}</td></tr>`).join("")}
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }
                ${moat.moat_limits_takeaway ? `<div class="eq-callout"><strong>Limits of the Moat:</strong> ${esc(moat.moat_limits_takeaway)}</div>` : ""}
            </section>

            <!-- SECTION 6: QUARTERLY RESULTS, ONE-OFFS & ACTUAL VS PRIOR YEAR -->
            <section class="eq-section">
                <div class="eq-section-head">
                    <span class="eq-section-num">SECTION 06</span>
                    <h2 class="eq-section-title">Quarterly Results, One-Offs Bridge &amp; YoY Audit</h2>
                </div>
                ${
                  (qtr.quarterly_results || []).length
                    ? `
                    <div class="eq-subsection-title">Consolidated Quarterly Trajectory</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Period</th><th class="num">Revenue</th><th class="num">EBITDA</th><th class="num">EBITDA %</th><th class="num">PBT</th><th class="num">PAT</th><th class="num">Net Margin</th></tr></thead>
                            <tbody>
                                ${qtr.quarterly_results.map((q) => `<tr><td><strong>${esc(q.period)}</strong></td><td class="num">${esc(q.revenue)}</td><td class="num">${esc(q.ebitda)}</td><td class="num">${esc(q.ebitda_margin_pct)}</td><td class="num">${esc(q.pbt)}</td><td class="num"><strong>${esc(q.pat)}</strong></td><td class="num">${esc(q.net_margin_pct)}</td></tr>`).join("")}
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }

                ${
                  (qtr.one_offs_bridge || []).length
                    ? `
                    <div class="eq-subsection-title">Exceptional &amp; One-Off Items Normalization</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>One-Off Item</th><th>Period</th><th class="num">Pre-Tax Amount</th><th>Effect on Reported Profit</th></tr></thead>
                            <tbody>
                                ${qtr.one_offs_bridge.map((o) => `<tr><td><strong>${esc(o.item)}</strong></td><td>${esc(o.period)}</td><td class="num">${esc(o.pre_tax_amount)}</td><td><span class="eq-badge ${o.impact_direction === "Inflates Profit" ? "mid" : "good"}">${esc(o.impact_direction)}</span></td></tr>`).join("")}
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }
                ${qtr.underlying_profit_read ? `<div class="eq-callout"><strong>Reported vs. Underlying Profit:</strong> ${esc(qtr.underlying_profit_read)}</div>` : ""}

                ${
                  (qtr.actual_vs_prior_year || []).length
                    ? `
                    <div class="eq-subsection-title">Actual vs. Prior Year (Mandatory Audited YoY Audit)</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Metric</th><th class="num">Prior Year</th><th class="num">Actual Current</th><th class="num">YoY Change</th></tr></thead>
                            <tbody>
                                ${qtr.actual_vs_prior_year.map((r) => `<tr><td><strong>${esc(r.metric)}</strong></td><td class="num">${esc(r.prior_year)}</td><td class="num">${esc(r.actual_current)}</td><td class="num"><strong>${esc(r.yoy_change_pct)}</strong></td></tr>`).join("")}
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }
            </section>

            <!-- SECTION 7: MULTI-YEAR FINANCIAL MODEL & CHARTS -->
            <section class="eq-section">
                <div class="eq-section-head">
                    <span class="eq-section-num">SECTION 07</span>
                    <h2 class="eq-section-title">Multi-Year Financial Performance (${esc(fin.currency_unit || "INR Cr")})</h2>
                </div>
                ${
                  (fin.annual_model || []).length
                    ? `
                    <div class="eq-table-wrap">
                        <table class="eq-table eq-table-compact">
                            <thead>
                                <tr>
                                    <th>Metric</th>
                                    ${fin.annual_model.map((y) => `<th class="num">${esc(y.period)}${y.is_estimate ? "*" : ""}</th>`).join("")}
                                </tr>
                            </thead>
                            <tbody>
                                <tr><td><strong>Revenue</strong></td>${fin.annual_model.map((y) => `<td class="num">${fmtNum(y.revenue, 0)}</td>`).join("")}</tr>
                                <tr><td>YoY Growth (%)</td>${fin.annual_model.map((y) => `<td class="num">${y.revenue_growth_pct != null ? `${fmtNum(y.revenue_growth_pct, 1)}%` : "--"}</td>`).join("")}</tr>
                                <tr class="row-highlight"><td><strong>EBITDA</strong></td>${fin.annual_model.map((y) => `<td class="num">${fmtNum(y.ebitda, 0)}</td>`).join("")}</tr>
                                <tr><td>EBITDA Margin (%)</td>${fin.annual_model.map((y) => `<td class="num">${y.ebitda_margin_pct != null ? `${fmtNum(y.ebitda_margin_pct, 1)}%` : "--"}</td>`).join("")}</tr>
                                <tr><td>Depreciation</td>${fin.annual_model.map((y) => `<td class="num">${fmtNum(y.depreciation, 0)}</td>`).join("")}</tr>
                                <tr><td>EBIT</td>${fin.annual_model.map((y) => `<td class="num">${fmtNum(y.ebit, 0)}</td>`).join("")}</tr>
                                <tr><td>Interest</td>${fin.annual_model.map((y) => `<td class="num">${fmtNum(y.interest, 0)}</td>`).join("")}</tr>
                                <tr><td>PBT</td>${fin.annual_model.map((y) => `<td class="num">${fmtNum(y.pbt, 0)}</td>`).join("")}</tr>
                                <tr class="row-highlight"><td><strong>Net Profit (PAT)</strong></td>${fin.annual_model.map((y) => `<td class="num">${fmtNum(y.pat, 0)}</td>`).join("")}</tr>
                                <tr><td>Net Margin (%)</td>${fin.annual_model.map((y) => `<td class="num">${y.net_margin_pct != null ? `${fmtNum(y.net_margin_pct, 1)}%` : "--"}</td>`).join("")}</tr>
                                <tr><td><strong>EPS (${esc(sym)})</strong></td>${fin.annual_model.map((y) => `<td class="num"><strong>${fmtNum(y.eps, 1)}</strong></td>`).join("")}</tr>
                            </tbody>
                        </table>
                    </div>
                    <div class="eq-chart-grid-2">
                        <div class="eq-chart-card"><div class="eq-chart-title">Revenue Trajectory (${esc(fin.currency_unit || "")})</div><div class="eq-chart-canvas-wrap"><canvas id="chartRevenue"></canvas></div></div>
                        <div class="eq-chart-card"><div class="eq-chart-title">EBITDA Margin vs. Net Margin (%)</div><div class="eq-chart-canvas-wrap"><canvas id="chartMargins"></canvas></div></div>
                    </div>`
                    : ""
                }
                ${(fin.key_observations || []).length ? `<ul class="eq-bullets">${fin.key_observations.map((o) => `<li>${esc(o)}</li>`).join("")}</ul>` : ""}
                ${fin.analyst_financial_read ? `<div class="eq-callout"><strong>Financial Read:</strong> ${esc(fin.analyst_financial_read)}</div>` : ""}
            </section>

            <!-- SECTION 8: DUPONT ROE, TRUE DEBT STACK & CASH FLOW QUALITY -->
            <section class="eq-section">
                <div class="eq-section-head">
                    <span class="eq-section-num">SECTION 08</span>
                    <h2 class="eq-section-title">DuPont ROE, True Debt Stack &amp; Cash Flow Quality</h2>
                </div>
                ${
                  (ret.dupont_table || []).length
                    ? `
                    <div class="eq-subsection-title">DuPont Return on Equity Decomposition (Python-Verified)</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Period</th><th class="num">Net Margin (%)</th><th class="num">× Asset Turnover (x)</th><th class="num">× Equity Multiplier (x)</th><th class="num">= ROE (%)</th><th class="num">ROA (%)</th></tr></thead>
                            <tbody>
                                ${ret.dupont_table.map((d) => `<tr><td><strong>${esc(d.period)}</strong></td><td class="num">${d.net_margin_pct != null ? `${fmtNum(d.net_margin_pct, 2)}%` : "--"}</td><td class="num">${fmtNum(d.asset_turnover_x, 2)}x</td><td class="num">${fmtNum(d.equity_multiplier_x, 2)}x</td><td class="num"><strong>${d.roe_pct != null ? `${fmtNum(d.roe_pct, 1)}%` : "--"}</strong></td><td class="num">${d.roa_pct != null ? `${fmtNum(d.roa_pct, 1)}%` : "--"}</td></tr>`).join("")}
                            </tbody>
                        </table>
                    </div>
                    <div class="eq-chart-grid-3">
                        <div class="eq-chart-card"><div class="eq-chart-title">Net Margin (%)</div><div class="eq-chart-canvas-wrap mini"><canvas id="chartDupontMargin"></canvas></div></div>
                        <div class="eq-chart-card"><div class="eq-chart-title">Asset Turnover (x)</div><div class="eq-chart-canvas-wrap mini"><canvas id="chartDupontTurnover"></canvas></div></div>
                        <div class="eq-chart-card"><div class="eq-chart-title">Equity Multiplier (x)</div><div class="eq-chart-canvas-wrap mini"><canvas id="chartDupontLev"></canvas></div></div>
                    </div>
                    <div class="eq-callout"><strong>DuPont Interpretation:</strong> ${esc(ret.dupont_interpretation)}</div>`
                    : ""
                }

                <div class="eq-chart-grid-2">
                    <div class="eq-chart-card">
                        <div class="eq-chart-title">True Debt Decomposition &amp; Balance Sheet</div>
                        ${
                          (ret.debt_stack_table || []).length
                            ? `
                            <table class="eq-table eq-table-compact">
                                <thead><tr><th>Component</th><th class="num">Prior FY</th><th class="num">Current FY</th><th class="num">Change</th></tr></thead>
                                <tbody>
                                    ${ret.debt_stack_table.map((d) => `<tr><td><strong>${esc(d.component)}</strong></td><td class="num">${fmtNum(d.prior_year_val, 0)}</td><td class="num">${fmtNum(d.current_year_val, 0)}</td><td class="num">${esc(d.yoy_change)}</td></tr>`).join("")}
                                </tbody>
                            </table>`
                            : ""
                        }
                        <p class="eq-prose" style="margin-top:8px;font-size:0.8rem;">${esc(ret.debt_and_working_capital_note)}</p>
                    </div>
                    <div class="eq-chart-card">
                        <div class="eq-chart-title">EBITDA vs. Operating Cash Flow (CFO)</div>
                        <div class="eq-chart-canvas-wrap"><canvas id="chartCashConversion"></canvas></div>
                        <p class="eq-prose" style="margin-top:8px;font-size:0.8rem;">${esc(ret.cash_flow_takeaway)}</p>
                    </div>
                </div>
            </section>

            <!-- SECTION 9: RATIO ANALYSIS & 6-FACTOR EARNINGS QUALITY -->
            <section class="eq-section">
                <div class="eq-section-head">
                    <span class="eq-section-num">SECTION 09</span>
                    <h2 class="eq-section-title">Ratio Analysis &amp; 6-Factor Earnings Quality Scorecard</h2>
                </div>
                ${
                  (rat.ratio_table || []).length
                    ? `
                    <div class="eq-table-wrap">
                        <table class="eq-table eq-table-compact">
                            <thead><tr><th>Ratio</th>${(rat.ratio_periods || []).map((p) => `<th class="num">${esc(p)}</th>`).join("")}</tr></thead>
                            <tbody>
                                ${rat.ratio_table.map((r) => `<tr><td><strong>${esc(r.ratio_name)}</strong></td>${(r.values || []).map((v) => `<td class="num">${esc(v)}</td>`).join("")}</tr>`).join("")}
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }
                ${(rat.ratio_takeaways || []).length ? `<ul class="eq-bullets">${rat.ratio_takeaways.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}

                ${
                  (rat.earnings_quality_factors || []).length
                    ? `
                    <div class="eq-subsection-title">6-Factor Earnings Quality Scorecard (Composite Rollup: ${esc(data.summary.earnings_quality_score.score)}/100)</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Quality Check</th><th>Audited Finding</th><th>Verdict</th></tr></thead>
                            <tbody>
                                ${rat.earnings_quality_factors.map((f) => `<tr><td><strong>${esc(f.check_name)}</strong></td><td>${esc(f.finding)}</td><td><span class="eq-badge ${badgeClass(f.verdict)}">${esc(f.verdict)}</span></td></tr>`).join("")}
                            </tbody>
                        </table>
                    </div>`
                    : ""
                }
                ${rat.earnings_quality_bottom_line ? `<div class="eq-callout"><strong>Bottom Line on Financials:</strong> ${esc(rat.earnings_quality_bottom_line)}</div>` : ""}
            </section>

            <!-- SECTION 10: MANAGEMENT, GOVERNANCE & SHAREHOLDING FLOWS -->
            <section class="eq-section">
                <div class="eq-section-head">
                    <span class="eq-section-num">SECTION 10</span>
                    <h2 class="eq-section-title">Management, Governance &amp; Shareholding Flows</h2>
                </div>
                ${
                  (gov.leadership_roster || []).length
                    ? `
                    <div class="eq-subsection-title">Key Management Personnel</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Name</th><th>Role</th><th>Tenure &amp; Background</th></tr></thead>
                            <tbody>${gov.leadership_roster.map((m) => `<tr><td><strong>${esc(m.name)}</strong></td><td>${esc(m.role)}</td><td>${esc(m.tenure_and_background)}</td></tr>`).join("")}</tbody>
                        </table>
                    </div>`
                    : ""
                }

                ${
                  (gov.governance_checks || []).length
                    ? `
                    <div class="eq-subsection-title">Governance Checks</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Governance Check</th><th>Finding</th><th>Read</th></tr></thead>
                            <tbody>${gov.governance_checks.map((g) => `<tr><td><strong>${esc(g.check)}</strong></td><td>${esc(g.finding)}</td><td><span class="eq-badge ${badgeClass(g.read)}">${esc(g.read)}</span></td></tr>`).join("")}</tbody>
                        </table>
                    </div>`
                    : ""
                }
                <p class="eq-prose">${esc(gov.governance_view)} ${esc(gov.governance_risk_premium_note)}</p>

                <div class="eq-chart-grid-2">
                    <div class="eq-chart-card">
                        <div class="eq-chart-title">Share Price Trajectory vs. Target &amp; Buy-Below Entry</div>
                        <div class="eq-chart-canvas-wrap"><canvas id="chartPriceHistory"></canvas></div>
                        <p class="eq-prose" style="margin-top:8px;font-size:0.79rem;">${esc(gov.price_performance_commentary)}</p>
                    </div>
                    <div class="eq-chart-card">
                        <div class="eq-chart-title">FII vs. DII Ownership Flow (% of Shares)</div>
                        <div class="eq-chart-canvas-wrap"><canvas id="chartFiiDii"></canvas></div>
                        ${(gov.shareholding_flow_read || []).length ? `<ul class="eq-bullets" style="margin-top:8px;font-size:0.79rem;">${gov.shareholding_flow_read.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
                    </div>
                </div>

                ${
                  (gov.shareholding_history || []).length
                    ? `
                    <div class="eq-table-wrap">
                        <table class="eq-table eq-table-compact">
                            <thead><tr><th>Period</th><th class="num">Promoters</th><th class="num">FIIs</th><th class="num">DIIs</th><th class="num">Govt</th><th class="num">Public</th></tr></thead>
                            <tbody>${gov.shareholding_history.map((s) => `<tr><td><strong>${esc(s.period)}</strong></td><td class="num">${esc(s.promoters_pct)}</td><td class="num">${esc(s.fii_pct)}</td><td class="num">${esc(s.dii_pct)}</td><td class="num">${esc(s.government_pct)}</td><td class="num">${esc(s.public_pct)}</td></tr>`).join("")}</tbody>
                        </table>
                    </div>`
                    : ""
                }
            </section>

            <!-- SECTION 11: VALUATION TRIANGULATION (PYTHON-COMPUTED) -->
            <section class="eq-section">
                <div class="eq-section-head">
                    <span class="eq-section-num">SECTION 11</span>
                    <h2 class="eq-section-title">Valuation Triangulation, SOTP &amp; Reverse DCF</h2>
                </div>
                <p class="eq-prose">${esc(val.methodology_rationale)}</p>

                ${
                  (val.current_multiples || []).length
                    ? `
                    <div class="eq-subsection-title">What the Market Pays Today</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Valuation Measure</th><th class="num">Value</th><th>What It Means</th></tr></thead>
                            <tbody>${val.current_multiples.map((m) => `<tr><td><strong>${esc(m.measure)}</strong></td><td class="num"><strong>${esc(m.value)}</strong></td><td>${esc(m.what_it_means)}</td></tr>`).join("")}</tbody>
                        </table>
                    </div>`
                    : ""
                }

                ${
                  (val.sotp_table || []).length
                    ? `
                    <div class="eq-subsection-title">Sum-of-the-Parts (SOTP) Valuation (Python-Computed)</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Operating Segment</th><th>Basis</th><th class="num">Multiple</th><th class="num">Implied Value</th><th>Rationale</th></tr></thead>
                            <tbody>${val.sotp_table.map((s) => `<tr><td><strong>${esc(s.segment)}</strong></td><td>${esc(s.basis).toUpperCase()}</td><td class="num">${esc(s.applied_multiple)}x</td><td class="num"><strong>${esc(s.implied_value)}</strong></td><td>${esc(s.rationale)}</td></tr>`).join("")}</tbody>
                        </table>
                    </div>
                    <div class="eq-callout">${esc(val.sotp_bridge_text)}</div>`
                    : ""
                }

                <div class="eq-subsection-title">Probability-Weighted Scenarios (Bear 25% / Base 50% / Bull 25%)</div>
                <div class="eq-chart-grid-2">
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Scenario</th><th class="num">Prob</th><th class="num">2Y EPS</th><th class="num">Mult</th><th class="num">Target</th><th class="num">vs CMP</th></tr></thead>
                            <tbody>
                                ${(val.scenarios || [])
                                  .map(
                                    (s) => `
                                    <tr>
                                        <td><strong>${esc(s.scenario)}</strong><div style="font-size:0.73rem;color:var(--ink-muted);">${esc(s.what_has_to_happen)}</div></td>
                                        <td class="num">${esc(s.probability_pct)}%</td>
                                        <td class="num">${esc(sym)}${fmtNum(s.forward_eps, 1)}</td>
                                        <td class="num">${fmtNum(s.target_multiple, 1)}x</td>
                                        <td class="num"><strong>${esc(sym)}${fmtNum(s.implied_price, 0)}</strong></td>
                                        <td class="num">${esc(s.vs_cmp_pct)}</td>
                                    </tr>`,
                                  )
                                  .join("")}
                                <tr class="row-highlight">
                                    <td><strong>Probability-Weighted</strong></td><td class="num">100%</td><td></td><td></td>
                                    <td class="num"><strong>${esc(sym)}${fmtNum(val.probability_weighted_price, 0)}</strong></td>
                                    <td class="num">Entry: ${esc(data.summary.verdict.preferred_entry_price)}</td>
                                </tr>
                            </tbody>
                        </table>
                    </div>
                    <div class="eq-chart-card">
                        <div class="eq-chart-title">12-Month Scenario Valuation (${esc(sym)})</div>
                        <div class="eq-chart-canvas-wrap"><canvas id="chartScenarios"></canvas></div>
                    </div>
                </div>

                ${renderSensitivityGrid(val.multiple_eps_sensitivity)}
                ${renderSensitivityGrid(val.reverse_dcf_grid)}
                ${val.reverse_dcf_interpretation ? `<div class="eq-callout"><strong>Reverse DCF Implied Growth Check:</strong> ${esc(val.reverse_dcf_interpretation)}</div>` : ""}

                ${
                  (val.football_field_bars || []).length
                    ? `
                    <div class="eq-chart-card">
                        <div class="eq-chart-title">Valuation Football Field — Value per Share by Method (${esc(sym)})</div>
                        <div class="eq-chart-canvas-wrap"><canvas id="chartFootballField"></canvas></div>
                    </div>`
                    : ""
                }

                ${
                  (val.peer_comparison || []).length
                    ? `
                    <div class="eq-subsection-title">Peer Valuation Cross-Check</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table eq-table-compact">
                            <thead><tr><th>Company</th><th class="num">Price</th><th class="num">Mkt Cap</th><th class="num">P/E</th><th class="num">EBITDA %</th><th class="num">ROCE %</th><th class="num">ROE %</th><th class="num">D/E</th></tr></thead>
                            <tbody>${val.peer_comparison.map((p) => `<tr><td><strong>${esc(p.company)}</strong></td><td class="num">${esc(p.price)}</td><td class="num">${esc(p.market_cap)}</td><td class="num">${esc(p.pe)}</td><td class="num">${esc(p.ebitda_margin)}</td><td class="num">${esc(p.roce)}</td><td class="num">${esc(p.roe)}</td><td class="num">${esc(p.debt_equity)}</td></tr>`).join("")}</tbody>
                        </table>
                    </div>
                    ${val.peer_comparison_note ? `<p class="eq-prose">${esc(val.peer_comparison_note)}</p>` : ""}`
                    : ""
                }

                ${
                  (val.broker_targets || []).length
                    ? `
                    <div class="eq-subsection-title">Street / Broker Targets</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table eq-table-compact">
                            <thead><tr><th>Date</th><th>Research House</th><th>Rating</th><th class="num">Target</th></tr></thead>
                            <tbody>${val.broker_targets.map((b) => `<tr><td>${esc(b.date)}</td><td><strong>${esc(b.house)}</strong></td><td>${esc(b.rating)}</td><td class="num">${esc(b.target_price)}</td></tr>`).join("")}</tbody>
                        </table>
                    </div>`
                    : ""
                }
            </section>

            <!-- SECTION 12: RISKS, CATALYSTS, TRIGGERS & AUDIT TRAIL -->
            <section class="eq-section">
                <div class="eq-section-head">
                    <span class="eq-section-num">SECTION 12</span>
                    <h2 class="eq-section-title">Risks, Catalysts, Triggers &amp; Automated Audit Trail</h2>
                </div>
                ${
                  (rsk.downside_risks || []).length
                    ? `
                    <div class="eq-subsection-title">Ranked Downside Risks</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Downside Risk</th><th>Mechanism &amp; Financial Impact</th><th>Impact</th><th>Likelihood</th></tr></thead>
                            <tbody>${rsk.downside_risks.map((r) => `<tr><td><strong>${esc(r.risk)}</strong></td><td>${esc(r.what_could_happen)}</td><td><span class="eq-badge ${badgeClass(r.impact)}">${esc(r.impact)}</span></td><td><span class="eq-badge ${badgeClass(r.likelihood)}">${esc(r.likelihood)}</span></td></tr>`).join("")}</tbody>
                        </table>
                    </div>`
                    : ""
                }

                ${
                  (rsk.upside_risks || []).length
                    ? `
                    <div class="eq-subsection-title">Key Upside Risks</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Upside Risk</th><th>Mechanism</th><th>Impact</th><th>Likelihood</th></tr></thead>
                            <tbody>${rsk.upside_risks.map((r) => `<tr><td><strong>${esc(r.risk)}</strong></td><td>${esc(r.what_could_happen)}</td><td><span class="eq-badge good">${esc(r.impact)}</span></td><td><span class="eq-badge brand">${esc(r.likelihood)}</span></td></tr>`).join("")}</tbody>
                        </table>
                    </div>`
                    : ""
                }

                ${rsk.policy_and_regulatory_deep_dive ? `<div class="eq-callout"><strong>Policy &amp; Regulatory Risk:</strong> ${esc(rsk.policy_and_regulatory_deep_dive)}</div>` : ""}

                ${
                  (rsk.catalyst_calendar || []).length
                    ? `
                    <div class="eq-subsection-title">Catalyst Calendar (0-36 Months)</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Timeframe</th><th>Catalyst Event</th><th>Source Ref</th><th>Expected Impact</th></tr></thead>
                            <tbody>${rsk.catalyst_calendar.map((c) => `<tr><td><span class="eq-badge brand">${esc(c.timeframe)}</span></td><td><strong>${esc(c.catalyst_event)}</strong></td><td>${esc(c.page_reference)}</td><td>${esc(c.expected_impact)}</td></tr>`).join("")}</tbody>
                        </table>
                    </div>`
                    : ""
                }

                ${
                  (rsk.triggers_to_watch || []).length
                    ? `
                    <div class="eq-subsection-title">Actionable Triggers (What Changes the Rating)</div>
                    <div class="eq-table-wrap">
                        <table class="eq-table">
                            <thead><tr><th>Trigger</th><th>What to See</th><th>Rating Action</th></tr></thead>
                            <tbody>${rsk.triggers_to_watch.map((t) => `<tr><td><strong>${esc(t.trigger)}</strong></td><td>${esc(t.what_to_see)}</td><td>${esc(t.action_change)}</td></tr>`).join("")}</tbody>
                        </table>
                    </div>`
                    : ""
                }

                <div class="eq-callout" style="border-left-color:var(--brand-primary);">
                    <strong>Final Conclusion (${esc(data.summary.verdict.rating)} | Target ${esc(data.summary.verdict.base_target_price)} | Entry ${esc(data.summary.verdict.preferred_entry_price)}):</strong><br/>
                    ${esc(rsk.asymmetry_summary)} ${esc(rsk.final_conclusion)}
                </div>

                <div class="eq-subsection-title">Epistemic Transparency &amp; How to Check My Work</div>
                <p class="eq-prose">${esc(rsk.epistemic_transparency_note)}</p>
                ${
                  (rsk.how_to_check_my_work || []).length
                    ? `
                    <div class="eq-table-wrap">
                        <table class="eq-table eq-table-compact">
                            <thead><tr><th>Key Figure / Claim</th><th>Where to Verify</th></tr></thead>
                            <tbody>${rsk.how_to_check_my_work.map((a) => `<tr><td><strong>${esc(a.item)}</strong></td><td>${esc(a.where_to_look)}</td></tr>`).join("")}</tbody>
                        </table>
                    </div>`
                    : ""
                }

                ${
                  (rsk.data_limits || []).length
                    ? `
                    <div class="eq-subsection-title">Data Limits &amp; Audit Notes</div>
                    <ul class="eq-bullets">${rsk.data_limits.map((d) => `<li>${esc(d)}</li>`).join("")}</ul>`
                    : ""
                }
            </section>
        `;

    // Draw all Branded Chart.js Visuals
    drawAllCharts(data);
  }

  // =========================================================
  // CHART.JS RENDERERS (DYNAMIC COMPANY BRAND PALETTE)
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

  function drawAllCharts(data) {
    const theme = (window.ReportTheme && window.ReportTheme.current) || {
      primary: "#182940",
      secondary: "#2A7B76",
      accent: "#B07D2B",
      muted_gray: "#8D99AE",
      danger: "#B83227",
      positive: "#157F5E",
    };

    // 1. Segment Revenue Bar Chart
    const segs =
      (data.business_overview && data.business_overview.segment_table) || [];
    const segVals = segs.map((s) =>
      s.revenue_numeric != null ? s.revenue_numeric : parseNum(s.revenue),
    );
    if (segs.length && segVals.some((v) => !isNaN(v) && v > 0)) {
      makeChart("chartSegments", {
        type: "bar",
        data: {
          labels: segs.map((s) => s.segment),
          datasets: [
            {
              label: "Revenue",
              data: segVals.map((v) => (isNaN(v) ? 0 : v)),
              backgroundColor: segs.map((_, i) =>
                i === 0
                  ? theme.primary
                  : i === 1
                    ? theme.secondary
                    : theme.muted_gray,
              ),
              borderRadius: 4,
            },
          ],
        },
        options: { indexAxis: "y", plugins: { legend: { display: false } } },
      });
    } else {
      const card = document.getElementById("chartCardSegments");
      if (card) card.style.display = "none";
    }

    // 2. Optional TAM Chart
    const ind = data.industry_and_macro || {};
    if (
      (ind.tam_chart_labels || []).length >= 2 &&
      (ind.tam_chart_values || []).length >= 2
    ) {
      makeChart("chartTam", {
        type: "bar",
        data: {
          labels: ind.tam_chart_labels,
          datasets: [
            {
              label: ind.tam_chart_unit || "TAM",
              data: ind.tam_chart_values,
              backgroundColor: ind.tam_chart_values.map((_, i, arr) =>
                i === arr.length - 1 ? theme.secondary : theme.primary,
              ),
              borderRadius: 4,
            },
          ],
        },
        options: { plugins: { legend: { display: false } } },
      });
    }

    // 3 & 4. Revenue & Margin Trends
    const annual =
      (data.financial_performance && data.financial_performance.annual_model) ||
      [];
    if (annual.length) {
      makeChart("chartRevenue", {
        type: "bar",
        data: {
          labels: annual.map((y) => y.period),
          datasets: [
            {
              label: "Revenue",
              data: annual.map((y) => y.revenue || 0),
              backgroundColor: annual.map((y) =>
                y.is_estimate ? theme.secondary : theme.primary,
              ),
              borderRadius: 4,
            },
          ],
        },
        options: { plugins: { legend: { display: false } } },
      });

      makeChart("chartMargins", {
        type: "line",
        data: {
          labels: annual.map((y) => y.period),
          datasets: [
            {
              label: "EBITDA Margin %",
              data: annual.map((y) => y.ebitda_margin_pct),
              borderColor: theme.primary,
              backgroundColor: theme.primary,
              tension: 0.25,
              borderWidth: 2.5,
            },
            {
              label: "Net Margin %",
              data: annual.map((y) => y.net_margin_pct),
              borderColor: theme.accent,
              backgroundColor: theme.accent,
              tension: 0.25,
              borderWidth: 2.5,
            },
          ],
        },
      });
    }

    // 5, 6, 7. DuPont 3-Pack
    const dupont =
      (data.returns_and_balance_sheet &&
        data.returns_and_balance_sheet.dupont_table) ||
      [];
    if (dupont.length) {
      const labels = dupont.map((d) => d.period);
      makeChart("chartDupontMargin", {
        type: "bar",
        data: {
          labels,
          datasets: [
            {
              data: dupont.map((d) => d.net_margin_pct),
              backgroundColor: theme.accent,
              borderRadius: 4,
            },
          ],
        },
        options: { plugins: { legend: { display: false } } },
      });
      makeChart("chartDupontTurnover", {
        type: "bar",
        data: {
          labels,
          datasets: [
            {
              data: dupont.map((d) => d.asset_turnover_x),
              backgroundColor: theme.secondary,
              borderRadius: 4,
            },
          ],
        },
        options: { plugins: { legend: { display: false } } },
      });
      makeChart("chartDupontLev", {
        type: "bar",
        data: {
          labels,
          datasets: [
            {
              data: dupont.map((d) => d.equity_multiplier_x),
              backgroundColor: theme.primary,
              borderRadius: 4,
            },
          ],
        },
        options: { plugins: { legend: { display: false } } },
      });
    }

    // 8. EBITDA vs CFO
    const cfoSeries =
      (data.returns_and_balance_sheet &&
        data.returns_and_balance_sheet.cash_conversion_series) ||
      [];
    if (cfoSeries.length) {
      makeChart("chartCashConversion", {
        type: "bar",
        data: {
          labels: cfoSeries.map((c) => c.period),
          datasets: [
            {
              label: "EBITDA",
              data: cfoSeries.map((c) => c.ebitda),
              backgroundColor: theme.muted_gray,
              borderRadius: 3,
            },
            {
              label: "Operating Cash Flow",
              data: cfoSeries.map((c) => c.cfo),
              backgroundColor: theme.secondary,
              borderRadius: 3,
            },
          ],
        },
      });
    }

    // 9. Share Price Trajectory vs Target & Entry
    const pts =
      (data.governance_and_ownership &&
        data.governance_and_ownership.price_history_points) ||
      [];
    if (pts.length) {
      const targetPx = parseNum(
        data.summary &&
          data.summary.verdict &&
          data.summary.verdict.base_target_price,
      );
      const entryPx = parseNum(
        data.summary &&
          data.summary.verdict &&
          data.summary.verdict.preferred_entry_price,
      );
      const datasets = [
        {
          label: "Share Price",
          data: pts.map((p) => p.price),
          borderColor: theme.primary,
          backgroundColor: theme.primary,
          tension: 0.2,
          borderWidth: 2.5,
        },
      ];
      if (!isNaN(targetPx) && targetPx > 0) {
        datasets.push({
          label: "Base Target",
          data: pts.map(() => targetPx),
          borderColor: theme.secondary,
          borderDash: [6, 4],
          pointRadius: 0,
          borderWidth: 1.8,
        });
      }
      if (!isNaN(entryPx) && entryPx > 0) {
        datasets.push({
          label: "Buy-Below Entry",
          data: pts.map(() => entryPx),
          borderColor: theme.accent,
          borderDash: [4, 4],
          pointRadius: 0,
          borderWidth: 1.8,
        });
      }
      makeChart("chartPriceHistory", {
        type: "line",
        data: { labels: pts.map((p) => p.date_label), datasets },
      });
    }

    // 10. FII vs DII Holding (Line chart for multi-year, clean Bar chart if 1 period)
    const shHist =
      (data.governance_and_ownership &&
        data.governance_and_ownership.shareholding_history) ||
      [];
    if (shHist.length >= 2) {
      makeChart("chartFiiDii", {
        type: "line",
        data: {
          labels: shHist.map((s) => s.period),
          datasets: [
            {
              label: "FIIs (%)",
              data: shHist.map((s) => parseNum(s.fii_pct)),
              borderColor: theme.primary,
              tension: 0.25,
              borderWidth: 2.5,
            },
            {
              label: "DIIs (%)",
              data: shHist.map((s) => parseNum(s.dii_pct)),
              borderColor: theme.secondary,
              tension: 0.25,
              borderWidth: 2.5,
            },
          ],
        },
      });
    } else if (shHist.length === 1) {
      const latest = shHist[0];
      makeChart("chartFiiDii", {
        type: "bar",
        data: {
          labels: ["Promoters", "FIIs", "DIIs", "Public"],
          datasets: [
            {
              label: `${latest.period} Ownership (%)`,
              data: [
                parseNum(latest.promoters_pct) || 0,
                parseNum(latest.fii_pct) || 0,
                parseNum(latest.dii_pct) || 0,
                parseNum(latest.public_pct) || 0,
              ],
              backgroundColor: [
                theme.primary,
                theme.secondary,
                theme.accent,
                theme.muted_gray,
              ],
              borderRadius: 4,
            },
          ],
        },
        options: { plugins: { legend: { display: false } } },
      });
    }

    // 11. Scenarios Bar Chart
    const scens = (data.valuation && data.valuation.scenarios) || [];
    if (scens.length) {
      makeChart("chartScenarios", {
        type: "bar",
        data: {
          labels: scens.map((s) => `${s.scenario} (${s.target_multiple}x)`),
          datasets: [
            {
              label: "Implied Price",
              data: scens.map((s) => s.implied_price),
              backgroundColor: scens.map((s) =>
                s.scenario === "Bear"
                  ? theme.danger
                  : s.scenario === "Bull"
                    ? theme.secondary
                    : theme.primary,
              ),
              borderRadius: 5,
            },
          ],
        },
        options: { plugins: { legend: { display: false } } },
      });
    }

    // 12. Valuation Football Field
    const ff = (data.valuation && data.valuation.football_field_bars) || [];
    if (ff.length) {
      makeChart("chartFootballField", {
        type: "bar",
        data: {
          labels: ff.map((b) => b.method),
          datasets: [
            {
              label: "Value / Share",
              data: ff.map((b) => b.value),
              backgroundColor: ff.map((b) =>
                b.method.includes("Base")
                  ? theme.primary
                  : b.method.includes("Probability")
                    ? theme.secondary
                    : theme.muted_gray,
              ),
              borderRadius: 4,
            },
          ],
        },
        options: { indexAxis: "y", plugins: { legend: { display: false } } },
      });
    }
  }

  // =========================================================
  // NATIVE VECTOR PDF EXPORT (100% COPYABLE TEXT + CRISP CHARTS)
  // =========================================================
  function exportPDF(summaryOnly) {
    if (!activeSummary) return;
    const originalTitle = document.title;
    const cleanCompany = (activeSummary.company_name || "Company").replace(
      /[^a-zA-Z0-9]+/g,
      "_",
    );
    const tierLabel = summaryOnly ? "Equity_Summary" : "Equity_InDepth";
    const dateStr = new Date().toISOString().split("T")[0];

    document.title = `${cleanCompany}_${tierLabel}_by_Mihir_Madkaikar_${dateStr}`;
    document.body.classList.toggle("print-summary-only", Boolean(summaryOnly));

    // Swap live Chart.js canvases for crisp high-DPI PNG images during print so axes never overflow text
    const swaps = [];
    const scope = document.getElementById("printableReport");
    if (scope) {
      scope.querySelectorAll("canvas").forEach((canvas) => {
        if (canvas.width > 0 && canvas.height > 0) {
          try {
            const img = document.createElement("img");
            img.src = canvas.toDataURL("image/png", 1.0);
            img.className = "eq-print-chart-img";
            img.alt = "Financial Chart";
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

    // Allow one frame for snapshot images to paint before opening the print preview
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
