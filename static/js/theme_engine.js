window.ReportTheme = {
  current: {
    primary: "#182940",
    secondary: "#2A7B76",
    accent: "#B07D2B",
    surface_tint: "#F2F5F8",
    secondary_tint: "#EFF7F6",
    border: "#CBD5E1",
    muted_gray: "#8D99AE",
    positive: "#157F5E",
    danger: "#B83227",
    chart_palette: ["#182940", "#2A7B76", "#B07D2B", "#64748B", "#94A3B8"],
  },

  apply(theme) {
    if (!theme) return;
    this.current = { ...this.current, ...theme };
    const target =
      document.getElementById("printableReport") || document.documentElement;

    target.style.setProperty("--brand-primary", this.current.primary);
    target.style.setProperty("--brand-secondary", this.current.secondary);
    target.style.setProperty("--brand-accent", this.current.accent);
    target.style.setProperty("--brand-tint", this.current.surface_tint);
    target.style.setProperty(
      "--brand-secondary-tint",
      this.current.secondary_tint,
    );
    target.style.setProperty("--brand-border", this.current.border);
    target.style.setProperty("--brand-positive", this.current.positive);
    target.style.setProperty("--brand-danger", this.current.danger);

    if (window.Chart) {
      Chart.defaults.color = "#334155";
      Chart.defaults.font.family = "'Inter', sans-serif";
      Chart.defaults.borderColor = "#E2E8F0";
    }
  },
};
