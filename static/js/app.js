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
  let isLoadingActive = false;

  // --- 2. VIEW SWITCHING ---
  function switchView(targetView) {
    document.querySelectorAll(".screen-view").forEach((view) => {
      view.classList.remove("active");
    });
    if (targetView) targetView.classList.add("active");
  }

  if (btnNewAnalysis) {
    btnNewAnalysis.addEventListener("click", () => {
      form.reset();
      setReportType("equity_research");
      fileNameDisplay.textContent = "Attach PDF Filing Here";
      fileNameDisplay.style.color = "var(--text-muted)";
      switchView(viewInput);
    });
  }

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

  if (toggleEquity) {
    toggleEquity.addEventListener("click", () =>
      setReportType("equity_research"),
    );
  }
  if (toggleIB) {
    toggleIB.addEventListener("click", () =>
      setReportType("investment_banking"),
    );
  }

  if (pdfFileInput) {
    pdfFileInput.addEventListener("change", (e) => {
      if (e.target.files.length > 0) {
        fileNameDisplay.textContent = e.target.files[0].name;
        fileNameDisplay.style.color = "#ffffff";
      }
    });
  }

  // --- 4. ANIMATIONS, PROGRESS & CONCISE TERMINAL NEWS WIRE ---
  const radius = progressRing ? progressRing.r.baseVal.value : 60;
  const circumference = radius * 2 * Math.PI;
  if (progressRing) {
    progressRing.style.strokeDasharray = `${circumference} ${circumference}`;
    progressRing.style.strokeDashoffset = circumference;
  }

  function setProgress(percent) {
    if (!progressRing || !progressText) return;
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

    const start = 0;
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
    if (newsInterval) clearInterval(newsInterval);

    let newsList = [
      {
        source: "SYSTEM · FILING ENGINE",
        headline: `Parsing audited financial statements and segment disclosures for ${companyName}.`,
      },
      {
        source: "SYSTEM · VALUATION MODEL",
        headline: `Computing deterministic valuation multiples, cash flow bridges, and risk benchmarks.`,
      },
      {
        source: "SYSTEM · TERMINAL WIRE",
        headline: `Fetching and distilling recent market developments for ${companyName}.`,
      },
    ];

    let currentIndex = 0;

    function showNextNews() {
      if (!isLoadingActive || !newsList.length) return;
      const newsItem = liveNewsContainer
        ? liveNewsContainer.querySelector(".news-item")
        : null;
      if (!newsItem) return;
      newsItem.classList.remove("active");

      setTimeout(() => {
        if (!isLoadingActive) return;
        const currentItem = newsList[currentIndex % newsList.length];
        if (newsSourceText) newsSourceText.textContent = currentItem.source;
        if (newsHeadlineText)
          newsHeadlineText.textContent = currentItem.headline;
        newsItem.classList.add("active");
        currentIndex = (currentIndex + 1) % newsList.length;
      }, 350);
    }

    // Show clean system status immediately while fast wire synthesizes (~1-2s)
    showNextNews();
    newsInterval = setInterval(showNextNews, 4500);

    try {
      const res = await fetch(
        `/api/quick-news?company_name=${encodeURIComponent(companyName)}`,
      );
      if (res.ok && isLoadingActive) {
        const data = await res.json();
        if (data.news && data.news.length > 0) {
          newsList = data.news.map((n) => {
            const metaParts = [n.tag || "MARKET WIRE", n.source, n.date].filter(
              Boolean,
            );
            return {
              source: metaParts.join(" · ").toUpperCase(),
              headline: n.fact || n.title || "",
            };
          });
          currentIndex = 0;
          clearInterval(newsInterval);
          showNextNews();
          newsInterval = setInterval(showNextNews, 4500);
        }
      }
    } catch (_) {
      /* Keep clean default stream */
    }
  }

  function startLoadingSimulation() {
    isLoadingActive = true;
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
    isLoadingActive = false;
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
          data.detail || `Analysis request failed (HTTP ${response.status}).`,
        );
      }
      stopLoadingSimulation();

      setTimeout(() => {
        try {
          renderReport(data, selectedType);
          switchView(viewReport);
        } catch (renderErr) {
          console.error("Report render error:", renderErr);
          alert(`Render Error: ${renderErr.message}`);
          switchView(viewInput);
        }
      }, 800);
    } catch (error) {
      stopLoadingSimulation();
      alert(`Error: ${error.message}`);
      switchView(viewInput);
    }
  });

  // --- 6. RENDER REPORT ---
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
    const eqContainer = document.getElementById("equitySectionContainer");
    const ibContainer = document.getElementById("ibSectionContainer");
    const legacyHeader = document.querySelector(
      "#printableReport .report-header-card, #printableReport .report-title-block",
    );
    const legacyPdfBtn = document.getElementById("downloadPdfBtn");

    // Modern Two-Step Branded Equity Research Renderer
    if (type === "equity_research" && window.EquityRenderer) {
      if (legacyHeader) legacyHeader.style.display = "none";
      if (legacyPdfBtn) legacyPdfBtn.style.display = "none";
      if (ibContainer) {
        ibContainer.classList.add("hidden");
        ibContainer.style.display = "none";
      }
      if (eqContainer) {
        eqContainer.classList.remove("hidden");
        eqContainer.style.display = "block";
        window.EquityRenderer.renderSummary(report, eqContainer);
      }
      return;
    }

    // Modern Two-Step Branded Investment Banking (M&A) Renderer
    if (type === "investment_banking" && window.IBRenderer) {
      if (legacyHeader) legacyHeader.style.display = "none";
      if (legacyPdfBtn) legacyPdfBtn.style.display = "none";
      if (eqContainer) {
        eqContainer.classList.add("hidden");
        eqContainer.style.display = "none";
      }
      if (ibContainer) {
        ibContainer.classList.remove("hidden");
        ibContainer.style.display = "block";
        window.IBRenderer.renderSummary(report, ibContainer);
      }
      return;
    }

    // Legacy Fallback (only reached if renderer scripts fail to load)
    if (legacyHeader) legacyHeader.style.display = "";
    if (legacyPdfBtn) legacyPdfBtn.style.display = "";
    document.getElementById("reportCompanyTitle").textContent =
      report.company_name;
    document.getElementById("reportTicker").textContent =
      report.ticker_symbol || "N/A";
    document.getElementById("reportFrameworkBadge").textContent =
      type === "equity_research"
        ? "Public Markets (Equity)"
        : "M&A / Deals Advisory";

    if (type === "equity_research") {
      if (ibContainer) ibContainer.style.display = "none";
      if (eqContainer) eqContainer.style.display = "block";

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

      const upsideLabel = document.getElementById("eqUpsideLabel");
      if (upsideLabel && verdict.upside_downside) {
        upsideLabel.innerText = String(verdict.upside_downside).includes("-")
          ? "DOWNSIDE"
          : "UPSIDE";
      }

      document.getElementById("eqHorizon").textContent =
        verdict.investment_horizon || "--";
      document.getElementById("eqThesis").textContent =
        verdict.key_thesis || "--";
      document.getElementById("eqPrimaryRisk").textContent =
        verdict.primary_risk || "--";
      document.getElementById("eqImpliedGrowth").textContent =
        verdict.implied_growth_expectation || "--";

      const scores = report.signature_scores || {};
      countUpNumber("eqScore", scores.earnings_quality_score);
      document.getElementById("eqScoreRationale").textContent =
        scores.earnings_quality_rationale || "--";
      countUpNumber("mgScore", scores.management_execution_score);
      document.getElementById("mgScoreRationale").textContent =
        scores.management_execution_rationale || "--";
      document.getElementById("eqGovRisk").textContent =
        scores.governance_risk_premium || "--";

      const segTable = document.querySelector("#segmentTable tbody");
      if (segTable) {
        segTable.innerHTML = "";
        (report.segment_economics || []).forEach((seg) => {
          segTable.innerHTML += `<tr><td><strong>${seg.segment_name}</strong></td><td>${seg.revenue_contribution}</td><td style="color:#00d4ff;">${seg.pbit_margin}</td><td><strong>${seg.profit_contribution}</strong></td></tr>`;
        });
      }

      const unitTable = document.querySelector("#unitKpiTable tbody");
      if (unitTable) {
        unitTable.innerHTML = "";
        (report.unit_economics_kpis || []).forEach((kpi) => {
          unitTable.innerHTML += `<tr><td><strong>${kpi.kpi_name}</strong></td><td>${kpi.current_value}</td><td>${kpi.analysis_insight}</td></tr>`;
        });
      }

      const moatTable = document.querySelector("#moatTable tbody");
      if (moatTable) {
        moatTable.innerHTML = "";
        (report.economic_moat || []).forEach((m) => {
          moatTable.innerHTML += `<tr><td><strong>${m.category}</strong></td><td style="color:#00f59b; font-weight:bold;">${m.score}</td><td>${m.evidence}</td></tr>`;
        });
      }

      const sotpTable = document.querySelector("#sotpTable tbody");
      if (sotpTable) {
        sotpTable.innerHTML = "";
        (report.sotp_valuation || []).forEach((s) => {
          sotpTable.innerHTML += `<tr><td><strong>${s.segment}</strong></td><td>${s.applied_multiple}</td><td style="font-weight:bold;">${s.implied_value}</td></tr>`;
        });
      }

      const actualTable = document.querySelector("#actualVsPriorTable tbody");
      if (actualTable) {
        actualTable.innerHTML = "";
        const actualData = report.actual_vs_prior_year || [];
        if (actualData.length === 0) {
          actualTable.innerHTML = `<tr><td colspan="4" style="text-align:center; color: var(--text-muted);">Data not explicitly found in report</td></tr>`;
        } else {
          actualData.forEach((row) => {
            actualTable.innerHTML += `<tr><td><strong>${row.metric || "--"}</strong></td><td>${row.prior_year || "--"}</td><td>${row.actual_current || "--"}</td><td>${colorizeText(row.yoy_change_pct || "--")}</td></tr>`;
          });
        }
      }

      const scenTable = document.querySelector("#scenarioTable tbody");
      if (scenTable) {
        scenTable.innerHTML = "";
        (report.scenario_analysis || []).forEach((scen) => {
          scenTable.innerHTML += `<tr><td><strong>${scen.scenario_name}</strong></td><td>${scen.assumptions}</td><td style="font-weight:bold;">${scen.target_price}</td></tr>`;
        });
      }

      const catTable = document.querySelector("#catalystTable tbody");
      if (catTable) {
        catTable.innerHTML = "";
        (report.catalyst_calendar || []).forEach((cat) => {
          catTable.innerHTML += `<tr><td style="color:#00d4ff; font-weight:600;">${cat.timeframe}</td><td>${cat.catalyst_event} <span style="color:var(--text-muted); font-size: 0.8rem;">(pg. ${cat.page_reference})</span></td><td>${cat.impact}</td></tr>`;
        });
      }

      document.getElementById("eqPolicyRisk").textContent =
        report.policy_and_governance_risk || "--";
    } else {
      if (eqContainer) eqContainer.style.display = "none";
      if (ibContainer) ibContainer.style.display = "block";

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
      if (altTable) {
        altTable.innerHTML = "";
        (report.strategic_alternatives || []).forEach((alt) => {
          altTable.innerHTML += `<tr><td><strong>${alt.alternative_type}</strong></td><td>${alt.feasibility}</td><td>${alt.rationale}</td></tr>`;
        });
      }

      const regTable = document.querySelector("#regulatoryTable tbody");
      if (regTable) {
        regTable.innerHTML = "";
        (report.regulatory_execution_map || []).forEach((reg) => {
          regTable.innerHTML += `<tr><td><strong>${reg.step}</strong></td><td>${reg.description}</td></tr>`;
        });
      }

      document.getElementById("ibFinalVerdict").textContent =
        report.strategic_advisory_verdict || "--";
    }
  }

  // --- 7. LEGACY EXPORT PDF FALLBACK ---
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
      const dateStr = new Date().toISOString().split("T")[0];
      const fileName = `${companyName}_${currentType}_by_Mihir_Madkaikar_${dateStr}.pdf`;

      downloadPdfBtn.textContent = "Generating...";
      downloadPdfBtn.disabled = true;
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
            pdf.text(
              `Architected by Mihir Madkaikar | ${dateStr} | Page ${i} of ${totalPages}`,
              0.5,
              11.2,
            );
          }
        })
        .save()
        .then(() => {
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

  if (chatToggleBtn && chatWindow) {
    chatToggleBtn.addEventListener("click", () => {
      chatWindow.classList.toggle("hidden");
      if (!chatWindow.classList.contains("hidden") && chatInput) {
        chatInput.focus();
      }
    });
  }

  if (closeChatBtn && chatWindow) {
    closeChatBtn.addEventListener("click", () =>
      chatWindow.classList.add("hidden"),
    );
  }

  const sendChatMessage = async () => {
    if (!chatInput) return;
    const text = chatInput.value.trim();
    if (!text) return;

    addMessage(text, "user-message");
    chatInput.value = "";
    const loadingId = addMessage("Thinking...", "ai-message");

    let currentContext = "";
    const printableReport = document.getElementById("printableReport");
    if (
      printableReport &&
      viewReport &&
      viewReport.classList.contains("active")
    ) {
      currentContext = printableReport.innerText;
    }

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, context: currentContext }),
      });
      const rawChat = await response.text();
      let data;
      try {
        data = JSON.parse(rawChat);
      } catch (_) {
        data = { response: rawChat };
      }
      if (!response.ok) {
        throw new Error(data.detail || `Chat error (HTTP ${response.status})`);
      }
      const replyText = data.response || "Sorry, I encountered an error.";
      const targetEl = document.getElementById(loadingId);
      if (targetEl) {
        targetEl.innerHTML = window.marked
          ? window.marked.parse(replyText)
          : replyText;
      }
    } catch (_) {
      const targetEl = document.getElementById(loadingId);
      if (targetEl) targetEl.innerText = "Error connecting to AI.";
    }
  };

  if (sendChatBtn) sendChatBtn.addEventListener("click", sendChatMessage);
  if (chatInput) {
    chatInput.addEventListener("keypress", (e) => {
      if (e.key === "Enter") sendChatMessage();
    });
  }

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
