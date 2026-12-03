// Dashboard charts: daily kWh this month (bars) and monthly cost for the
// last 6 months (line). Data comes from <script id="chart-data"> on the page.
(function () {
  const holder = document.getElementById("chart-data");
  if (!holder || typeof Chart === "undefined") return;
  const data = JSON.parse(holder.textContent);

  const css = getComputedStyle(document.documentElement);
  const color = (name) => css.getPropertyValue(name).trim();
  const green = color("--green"), red = color("--red"), amber = color("--amber");
  const muted = color("--muted"), border = color("--border");

  Chart.defaults.color = muted;
  Chart.defaults.borderColor = border;
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.plugins.legend.display = false;
  Chart.defaults.maintainAspectRatio = false;

  const limit = data.daily.limit;
  new Chart(document.getElementById("chart-daily"), {
    type: "bar",
    data: {
      labels: data.daily.labels,
      datasets: [{
        label: "kWh",
        data: data.daily.kwh,
        // Red when the day went over the daily limit.
        backgroundColor: data.daily.kwh.map((v) => (limit && v > limit ? red : green)),
        borderRadius: 3,
        maxBarThickness: 18,
      }],
    },
    options: {
      scales: {
        x: { grid: { display: false }, title: { display: true, text: "Day of month" } },
        y: { beginAtZero: true, ticks: { precision: 0 } },
      },
      plugins: {
        tooltip: {
          callbacks: {
            title: (items) => "Day " + items[0].label,
            label: (item) => item.parsed.y.toFixed(2) + " kWh" +
              (limit ? " (limit " + limit.toFixed(2) + ")" : ""),
          },
        },
      },
    },
  });

  const rupees = (v) => "₹" + v.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const last = data.monthly.cost.length - 1;
  new Chart(document.getElementById("chart-monthly"), {
    type: "line",
    data: {
      labels: data.monthly.labels.map((l) => l.replace(" (projected)", "*")),
      datasets: [{
        label: "Bill",
        data: data.monthly.cost,
        borderColor: green,
        backgroundColor: green,
        tension: 0.25,
        pointRadius: data.monthly.cost.map((_, i) => (i === last ? 5 : 3)),
        pointBackgroundColor: data.monthly.cost.map((_, i) => (i === last ? amber : green)),
        // Dashed line into this month, because it is a projection.
        segment: { borderDash: (ctx) => (ctx.p1DataIndex === last ? [5, 4] : undefined) },
      }],
    },
    options: {
      scales: {
        x: { grid: { display: false } },
        y: { beginAtZero: true, ticks: { callback: (v) => "₹" + v } },
      },
      plugins: {
        tooltip: {
          callbacks: {
            title: (items) => data.monthly.labels[items[0].dataIndex],
            label: (item) => rupees(item.parsed.y),
          },
        },
      },
    },
  });
})();
