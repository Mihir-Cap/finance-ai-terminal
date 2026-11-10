document.addEventListener("DOMContentLoaded", () => {
  // --- 1. DOM ELEMENTS ---
  const form = document.getElementById("analyzeForm");
  const pdfFileInput = document.getElementById("pdfFile");
  const fileNameDisplay = document.getElementById("fileNameDisplay");

  // Views
  const viewInput = document.getElementById("viewInput");
  const viewLoading = document.getElementById("viewLoading");
  const viewReport = document.getElementById("viewReport");

  // Controls
  const toggleEquity = document.getElementById("toggleEquity");
  const toggleIB = document.getElementById("toggleIB");
  const reportTypeInput = document.getElementById("reportTypeInput");
  const btnNewAnalysis = document.getElementById("btnNewAnalysis");
  const downloadPdfBtn = document.getElementById("downloadPdfBtn");

  // Loading Elements
  const progressRing = document.getElementById("progressRing");
  const progressText = document.getElementById("progressText");
  const newsHeadlineText = document.getElementById("newsHeadlineText");
  const newsSourceText = document.querySelector(".news-source");
  const liveNewsContainer = document.getElementById("liveNewsContainer");

  let newsInterval = null;
  let progressInterval = null;

  // --- 2. VIEW SWITCHING ---
  function switchView(targetView) {
    document.querySelectorAll(".screen-view").forEach((view) => {
      view.classList.remove("active");
    });
    targetView.classList.add("active");
  }

  btnNewAnalysis.addEventListener("click", () => {
    form.reset();
    fileNameDisplay.textContent = "Attach PDF Filing Here";
    fileNameDisplay.style.color = "var(--text-muted)";
    switchView(viewInput);
  });

  // --- 3. INPUT HANDLERS ---
  function setReportType(type) {
    reportTypeInput.value = type;
    if (type === "equity_research") {
      toggleEquity.classList.add("active");
      toggleIB.classList.remove("active");
    } else {
      toggleIB.classList.add("active");
      toggleEquity.classList.remove("active");
    }
  }

  toggleEquity.addEventListener("click", () =>
    setReportType("equity_research"),
  );
  toggleIB.addEventListener("click", () => setReportType("investment_banking"));

  pdfFileInput.addEventListener("change", (e) => {
    if (e.target.files.length > 0) {
      fileNameDisplay.textContent = e.target.files[0].name;
      fileNameDisplay.style.color = "#ffffff";
    }
  });

  // --- 4. ANIMATIONS & PROGRESS ---
  const radius = progressRing.r.baseVal.value;
  const circumference = radius * 2 * Math.PI;
  progressRing.style.strokeDasharray = `${circumference} ${circumference}`;
  progressRing.style.strokeDashoffset = circumference;

  function setProgress(percent) {
    const offset = circumference - (percent / 100) * circumference;
    progressRing.style.strokeDashoffset = offset;
    progressText.textContent = `${Math.floor(percent)}%`;
  }

  function countUpNumber(elementId, targetNumber, duration = 1500) {
    const el = document.getElementById(elementId);
    if (!el) return;
    const target = parseFloat(targetNumber);
    if (isNaN(target)) {
      el.textContent = targetNumber || "--";
      return;
    }

    let start = 0;
    const startTime = performance.now();
    function updateCount(currentTime) {
      const elapsed = currentTime - startTime;
      const progress = Math.min(elapsed / duration, 1);
      const easeProgress = 1 - Math.pow(1 - progress, 3);
      el.textContent = Math.round(start + (target - start) * easeProgress);
      if (progress < 1) requestAnimationFrame(updateCount);
      else el.textContent = target;
    }
    requestAnimationFrame(updateCount);
  }

  async function startLiveNewsStream(companyName) {
    let newsList = [
      {
        source: "SYSTEM INITIALIZATION",
        headline: `Parsing regulatory disclosures for ${companyName}...`,
      },
      {
        source: "MODELING ENGINE",
        headline: `Running Reverse DCF & Implied Growth benchmarks...`,
      },
      {
        source: "DATA EXTRACTION",
        headline: `Extracting segmental PBIT margins and unit economics from filing...`,
      },
      {
        source: "SYNTHESIS",
        headline: `Building Strategic Advisory & Scenario Models...`,
      },
    ];

    try {
      const res = await fetch(
        `/api/quick-news?company_name=${encodeURIComponent(companyName)}`,
      );
      if (res.ok) {
        const data = await res.json();
        if (data.news && data.news.length > 0) {
          newsList = data.news.map((n) => ({
            source: "LIVE MARKET WIRE",
            headline:
              n.title + (n.snippet ? ` — ${n.snippet.slice(0, 90)}...` : ""),
          }));
        }
      }
    } catch (e) {
      /* Fallback */
    }

    let currentIndex = 0;
    function showNextNews() {
      const newsItem = liveNewsContainer.querySelector(".news-item");
      newsItem.classList.remove("active");

      setTimeout(() => {
        const currentItem = newsList[currentIndex];
        newsSourceText.textContent = currentItem.source;
        newsHeadlineText.textContent = currentItem.headline;
        newsItem.classList.add("active");
        currentIndex = (currentIndex + 1) % newsList.length;
      }, 500);
    }
    newsInterval = setInterval(showNextNews, 4000);
  }

  function startLoadingSimulation() {
    let currentProgress = 2;
    setProgress(currentProgress);
    progressInterval = setInterval(() => {
      if (currentProgress < 96) {
        currentProgress += Math.random() * 1.5;
        setProgress(currentProgress);
      }
    }, 1000);
  }

  function stopLoadingSimulation() {
    if (progressInterval) clearInterval(progressInterval);
    if (newsInterval) clearInterval(newsInterval);
    setProgress(100);
  }

  // --- 5. SUBMISSION & API CALL ---
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const companyName = document.getElementById("companyName").value.trim();
    const selectedType = reportTypeInput.value;
    const formData = new FormData(form);

    switchView(viewLoading);
    startLoadingSimulation();
    startLiveNewsStream(companyName);

    try {
      const response = await fetch("/api/analyze", {
        method: "POST",
        body: formData,
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || "Analysis request failed.");
      }

      const data = await response.json();
      stopLoadingSimulation();

      setTimeout(() => {
        renderReport(data, selectedType);
        switchView(viewReport);
      }, 800);
    } catch (error) {
      stopLoadingSimulation();
      alert(`Error: ${error.message}`);
      switchView(viewInput);
    }
  });

  // --- 6. RENDER REPORT (THE 15 MODULES) ---
  function colorizeText(text) {
    if (!text) return text;
    const lower = text.toLowerCase();
    if (
      lower.includes("buy") ||
      lower.includes("positive") ||
      lower.includes("+")
    ) {
      return `<span style="color: #00f59b;">${text}</span>`;
    } else if (
      lower.includes("sell") ||
      lower.includes("negative") ||
      lower.includes("-")
    ) {
      return `<span style="color: #ff3b57;">${text}</span>`;
    }
    return text;
  }

  function renderReport(report, type) {
    document.getElementById("reportCompanyTitle").textContent =
      report.company_name;
    document.getElementById("reportTicker").textContent =
      report.ticker_symbol || "N/A";
    document.getElementById("reportFrameworkBadge").textContent =
      type === "equity_research"
        ? "Public Markets (Equity)"
        : "M&A / Deals Advisory";

    const eqContainer = document.getElementById("equitySectionContainer");
    const ibContainer = document.getElementById("ibSectionContainer");

    if (type === "equity_research") {
      ibContainer.style.display = "none";
      eqContainer.style.display = "block";

      // 1. Verdict & Reverse DCF
      const verdict = report.investment_verdict || {};
      document.getElementById("eqRating").innerHTML = colorizeText(
        verdict.rating,
      );
      document.getElementById("eqCMP").textContent =
        verdict.current_market_price || "--";
      document.getElementById("eqTarget").textContent =
        verdict.target_price || "--";

      document.getElementById("eqUpside").innerHTML = colorizeText(
        verdict.upside_downside,
      );

      // NEW: Swap the label between Upside/Downside based on the negative sign
      const upsideLabel = document.getElementById("eqUpsideLabel");
      if (upsideLabel && verdict.upside_downside) {
        if (String(verdict.upside_downside).includes("-")) {
          upsideLabel.innerText = "DOWNSIDE";
        } else {
          upsideLabel.innerText = "UPSIDE";
        }
      }

      document.getElementById("eqHorizon").textContent =
        verdict.investment_horizon || "--";
      document.getElementById("eqThesis").textContent =
        verdict.key_thesis || "--";
      document.getElementById("eqPrimaryRisk").textContent =
        verdict.primary_risk || "--";
      document.getElementById("eqImpliedGrowth").textContent =
        verdict.implied_growth_expectation || "--";
      // 2. Scores
      const scores = report.signature_scores || {};
      countUpNumber("eqScore", scores.earnings_quality_score);
      document.getElementById("eqScoreRationale").textContent =
        scores.earnings_quality_rationale || "--";
      countUpNumber("mgScore", scores.management_execution_score);
      document.getElementById("mgScoreRationale").textContent =
        scores.management_execution_rationale || "--";
      document.getElementById("eqGovRisk").textContent =
        scores.governance_risk_premium || "--";

      // 3. Segment & Unit Economics
      const segTable = document.querySelector("#segmentTable tbody");
      segTable.innerHTML = "";
      (report.segment_economics || []).forEach((seg) => {
        segTable.innerHTML += `<tr><td><strong>${seg.segment_name}</strong></td><td>${seg.revenue_contribution}</td><td style="color:#00d4ff;">${seg.pbit_margin}</td><td><strong>${seg.profit_contribution}</strong></td></tr>`;
      });

      const unitTable = document.querySelector("#unitKpiTable tbody");
      unitTable.innerHTML = "";
      (report.unit_economics_kpis || []).forEach((kpi) => {
        unitTable.innerHTML += `<tr><td><strong>${kpi.kpi_name}</strong></td><td>${kpi.current_value}</td><td>${kpi.analysis_insight}</td></tr>`;
      });

      // 4. Moat & SOTP
      const moatTable = document.querySelector("#moatTable tbody");
      moatTable.innerHTML = "";
      (report.economic_moat || []).forEach((m) => {
        moatTable.innerHTML += `<tr><td><strong>${m.category}</strong></td><td style="color:#00f59b; font-weight:bold;">${m.score}</td><td>${m.evidence}</td></tr>`;
      });

      const sotpTable = document.querySelector("#sotpTable tbody");
      sotpTable.innerHTML = "";
      (report.sotp_valuation || []).forEach((s) => {
        sotpTable.innerHTML += `<tr><td><strong>${s.segment}</strong></td><td>${s.applied_multiple}</td><td style="font-weight:bold;">${s.implied_value}</td></tr>`;
      });

      // 5. Actual vs Prior Year
      const actualTable = document.querySelector("#actualVsPriorTable tbody");
      if (actualTable) {
        actualTable.innerHTML = "";
        const actualData = report.actual_vs_prior_year || [];

        if (actualData.length === 0) {
          actualTable.innerHTML = `<tr><td colspan="4" style="text-align:center; color: var(--text-muted);">Data not explicitly found in report</td></tr>`;
        } else {
          actualData.forEach((row) => {
            actualTable.innerHTML += `<tr>
                    <td><strong>${row.metric || "--"}</strong></td>
                    <td>${row.prior_year || "--"}</td>
                    <td>${row.actual_current || "--"}</td>
                    <td>${colorizeText(row.yoy_change_pct || "--")}</td>
                </tr>`;
          });
        }
      }

      // 6. Scenarios & Catalysts
      const scenTable = document.querySelector("#scenarioTable tbody");
      scenTable.innerHTML = "";
      (report.scenario_analysis || []).forEach((scen) => {
        scenTable.innerHTML += `<tr><td><strong>${scen.scenario_name}</strong></td><td>${scen.assumptions}</td><td style="font-weight:bold;">${scen.target_price}</td></tr>`;
      });

      const catTable = document.querySelector("#catalystTable tbody");
      catTable.innerHTML = "";
      (report.catalyst_calendar || []).forEach((cat) => {
        catTable.innerHTML += `<tr><td style="color:#00d4ff; font-weight:600;">${cat.timeframe}</td><td>${cat.catalyst_event} <span style="color:var(--text-muted); font-size: 0.8rem;">(pg. ${cat.page_reference})</span></td><td>${cat.impact}</td></tr>`;
      });

      document.getElementById("eqPolicyRisk").textContent =
        report.policy_and_governance_risk || "--";
    } else {
      // INVESTMENT BANKING RENDERING
      eqContainer.style.display = "none";
      ibContainer.style.display = "block";

      document.getElementById("ibStrategicOverview").textContent =
        report.strategic_situation_overview || "--";
      document.getElementById("ibCapitalStructure").textContent =
        report.capital_structure_metrics || "--";

      const alloc = report.capital_allocation || {};
      document.getElementById("ibCapitalAllocation").textContent =
        alloc.excess_cash_strategy || "--";

      const scores = report.signature_scores || {};
      countUpNumber("ibEqScore", scores.earnings_quality_score);
      document.getElementById("ibEqScoreRationale").textContent =
        scores.earnings_quality_rationale || "--";
      countUpNumber("ibMgScore", scores.management_execution_score);
      document.getElementById("ibMgScoreRationale").textContent =
        scores.management_execution_rationale || "--";

      const txn = report.hypothetical_transaction || {};
      document.getElementById("ibTargetAsset").textContent =
        txn.target_asset || "--";
      document.getElementById("ibBuyerArchetype").textContent =
        txn.buyer_archetype || "--";
      document.getElementById("ibProposedOwnership").textContent =
        txn.proposed_ownership || "--";
      document.getElementById("ibTxnRationale").textContent =
        txn.strategic_rationale || "--";

      const su = report.sources_and_uses || {};
      document.getElementById("ibUses").innerHTML = (
        su.uses_of_funds || []
      ).join("<br>• ");
      document.getElementById("ibSources").innerHTML = (
        su.sources_of_funds || []
      ).join("<br>• ");

      const syn = report.synergy_analysis || {};
      document.getElementById("ibRevSyn").textContent =
        syn.revenue_synergies || "--";
      document.getElementById("ibCostSyn").textContent =
        syn.cost_synergies || "--";
      document.getElementById("ibFriction").textContent =
        syn.integration_costs || "--";

      const ret = report.deal_returns || {};
      document.getElementById("ibAccretion").textContent =
        ret.accretion_dilution || "--";
      document.getElementById("ibIRR").textContent =
        ret.irr_and_payback || "--";

      const altTable = document.querySelector("#alternativesTable tbody");
      altTable.innerHTML = "";
      (report.strategic_alternatives || []).forEach((alt) => {
        altTable.innerHTML += `<tr><td><strong>${alt.alternative_type}</strong></td><td>${alt.feasibility}</td><td>${alt.rationale}</td></tr>`;
      });

      const regTable = document.querySelector("#regulatoryTable tbody");
      regTable.innerHTML = "";
      (report.regulatory_execution_map || []).forEach((reg) => {
        regTable.innerHTML += `<tr><td><strong>${reg.step}</strong></td><td>${reg.description}</td></tr>`;
      });

      document.getElementById("ibFinalVerdict").textContent =
        report.strategic_advisory_verdict || "--";
    }
  }

  // --- 7. EXPORT PDF (WHITE-PAPER MODE) ---
  if (downloadPdfBtn) {
    downloadPdfBtn.addEventListener("click", () => {
      const element = document.getElementById("printableReport");
      const companyName = document
        .getElementById("reportCompanyTitle")
        .textContent.trim();
      const currentType =
        reportTypeInput.value === "equity_research"
          ? "Equity_Research"
          : "Investment_Banking";

      // Get today's date (YYYY-MM-DD format)
      const dateStr = new Date().toISOString().split("T")[0];

      // Exact Nomenclature Rule
      const fileName = `${companyName}_${currentType}_by_Mihir_Madkaikar_${dateStr}.pdf`;

      downloadPdfBtn.textContent = "Generating...";
      downloadPdfBtn.disabled = true;

      // DOM-Swap: Instantly apply the clean white-paper styling
      element.classList.add("pdf-mode");

      const opt = {
        margin: [0.5, 0.5, 0.5, 0.5],
        filename: fileName,
        image: { type: "jpeg", quality: 0.98 },
        html2canvas: { scale: 2, useCORS: true, backgroundColor: "#ffffff" },
        jsPDF: { unit: "in", format: "a4", orientation: "portrait" },
      };

      html2pdf()
        .set(opt)
        .from(element)
        .toPdf()
        .get("pdf")
        .then(function (pdf) {
          const totalPages = pdf.internal.getNumberOfPages();
          for (let i = 1; i <= totalPages; i++) {
            pdf.setPage(i);
            pdf.setFontSize(10);
            pdf.setTextColor(150, 150, 150);
            // Clean, professional footer injected on every page
            pdf.text(
              `Architected by Mihir Madkaikar | ${dateStr} | Page ${i} of ${totalPages}`,
              0.5,
              11.2,
            );
          }
        })
        .save()
        .then(() => {
          // Instantly restore the beautiful cinematic glass UI
          element.classList.remove("pdf-mode");
          downloadPdfBtn.textContent = "Export PDF";
          downloadPdfBtn.disabled = false;
        });
    });
  }

  // --- 8. AI ASSISTANT CHAT ---
  const chatToggleBtn = document.getElementById("chatToggleBtn");
  const chatWindow = document.getElementById("chatWindow");
  const closeChatBtn = document.getElementById("closeChatBtn");
  const chatInput = document.getElementById("chatInput");
  const sendChatBtn = document.getElementById("sendChatBtn");
  const chatMessages = document.getElementById("chatMessages");

  chatToggleBtn.addEventListener("click", () => {
    chatWindow.classList.toggle("hidden");
    if (!chatWindow.classList.contains("hidden")) chatInput.focus();
  });

  closeChatBtn.addEventListener("click", () =>
    chatWindow.classList.add("hidden"),
  );

  const sendChatMessage = async () => {
    const text = chatInput.value.trim();
    if (!text) return;

    addMessage(text, "user-message");
    chatInput.value = "";
    const loadingId = addMessage("Thinking...", "ai-message");

    let currentContext = "";
    const printableReport = document.getElementById("printableReport");
    if (printableReport && viewReport.classList.contains("active")) {
      currentContext = printableReport.innerText;
    }

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, context: currentContext }),
      });
      const data = await response.json();
      document.getElementById(loadingId).innerHTML = marked.parse(
        data.response || "Error",
      );
    } catch (error) {
      document.getElementById(loadingId).innerText = "Error connecting to AI.";
    }
  };

  sendChatBtn.addEventListener("click", sendChatMessage);
  chatInput.addEventListener("keypress", (e) => {
    if (e.key === "Enter") sendChatMessage();
  });

  function addMessage(text, className) {
    const id = "msg-" + Math.random().toString(36).substr(2, 9);
    const msgDiv = document.createElement("div");
    msgDiv.id = id;
    msgDiv.className = `message ${className}`;
    msgDiv.innerText = text;
    chatMessages.appendChild(msgDiv);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return id;
  }
});
