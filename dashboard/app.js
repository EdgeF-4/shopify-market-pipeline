// Static dashboard. Fetches the modeled metrics and renders them. It performs no
// aggregation or business logic; every number comes precomputed from the API.

function moneyFmt(currency) {
  try {
    return new Intl.NumberFormat("en-US", { style: "currency", currency: currency || "USD", maximumFractionDigits: 2 });
  } catch (e) {
    throw new Error(
      "currency " + String(currency) + " cannot be formatted. " +
      "Next: set SMP_BASE_CURRENCY to a supported ISO 4217 code, rerun the transform, and reload the dashboard"
    );
  }
}
const intFmt = new Intl.NumberFormat("en-US");

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function card(label, value, detail) {
  const c = el("div", "card");
  c.appendChild(el("div", "label", label));
  c.appendChild(el("div", "value", value));
  if (detail) c.appendChild(el("div", "detail", detail));
  return c;
}

function renderTotals(data) {
  const base = moneyFmt(data.base_currency);
  const wrap = document.getElementById("totals");
  wrap.replaceChildren(
    card("Revenue", base.format(data.totals.revenue_base), "all markets, base currency"),
    card("Ad spend", base.format(data.totals.ad_spend_base), "all markets, base currency"),
    card("ROAS", data.totals.roas === null ? "n/a" : data.totals.roas + "x", "revenue / ad spend"),
    card("Units", intFmt.format(data.totals.units), intFmt.format(data.totals.orders) + " orders")
  );
}

function renderMarkets(data) {
  const base = moneyFmt(data.base_currency);
  const wrap = document.getElementById("markets");
  wrap.replaceChildren();
  data.markets.forEach((m) => {
    const c = el("div", "card market");
    c.appendChild(el("div", "name", m.market));
    c.appendChild(el("div", "value", base.format(m.revenue_base)));
    const roas = m.roas === null ? "ROAS n/a" : "ROAS " + m.roas + "x";
    const rating = m.avg_rating === null ? "no reviews" : "rating " + m.avg_rating;
    const detail = el("div", "detail");
    detail.appendChild(el("span", "pill good", roas));
    detail.appendChild(document.createTextNode(" "));
    detail.appendChild(el("span", "pill", rating));
    c.appendChild(detail);
    c.appendChild(el("div", "detail", intFmt.format(m.units) + " units, spend " + base.format(m.ad_spend_base)));
    wrap.appendChild(c);
  });
}

function renderRows(data) {
  const base = moneyFmt(data.base_currency);
  const tbody = document.querySelector("#rows tbody");
  tbody.replaceChildren();
  data.rows.forEach((r) => {
    const tr = el("tr");
    const local = moneyFmt(r.local_currency);
    const cells = [
      [r.market, ""],
      [r.title, ""],
      [r.sku, ""],
      [r.event_date, ""],
      [intFmt.format(r.units_sold), "num"],
      [intFmt.format(r.order_count), "num"],
      [r.gross_revenue_local ? local.format(r.gross_revenue_local) : "-", "num"],
      [base.format(r.gross_revenue_base), "num"],
      [base.format(r.ad_spend_base), "num"],
      [intFmt.format(r.review_count), "num"],
      [r.avg_rating === null ? "-" : r.avg_rating, "num"],
    ];
    cells.forEach(([text, cls]) => tr.appendChild(el("td", cls, text)));
    tbody.appendChild(tr);
  });
}

async function load() {
  try {
    const res = await fetch("/api/metrics");
    if (!res.ok) throw new Error("HTTP " + res.status);
    const data = await res.json();
    document.getElementById("base-currency").textContent = data.base_currency;
    document.getElementById("generated").textContent = "Generated " + data.generated_at;
    renderTotals(data);
    renderMarkets(data);
    renderRows(data);
  } catch (e) {
    document.getElementById("generated").textContent =
      "Failed to load metrics: " + e.message + ". Check /api/health, then retry.";
  }
}

load();
