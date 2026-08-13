"""Render docs/dashboard.png from the modeled seed dataset.

No browser is needed: this builds a throwaway database from the seeds, runs the
full pipeline, reads the same /api/metrics payload the live dashboard consumes,
and draws it in the dashboard's dark theme. The numbers come from an executed
pipeline run rather than hand-authored display values.
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import font_manager
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch, Rectangle

    from pipeline.db import connect
    from pipeline.ingest import scheduler, worker
    from pipeline.schema import migrate
    from pipeline.transform.run import run_transform
    from pipeline.api.server import query_metrics
except Exception as exc:
    print(
        f"preview setup failed ({type(exc).__name__}). "
        "Next: install Matplotlib in the active Python 3 environment, then rerun "
        "python3 scripts/render_preview.py",
        file=sys.stderr,
    )
    raise SystemExit(1) from None

# Register a Japanese capable font so localized titles render with per glyph
# fallback (Latin stays DejaVu, CJK falls back to IPAGothic).
for _fp in ("/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf",):
    if os.path.exists(_fp):
        try:
            font_manager.fontManager.addfont(_fp)
        except Exception as exc:
            print(
                "warning: the optional dashboard font could not be loaded "
                f"({type(exc).__name__}). Next: install a readable CJK font or "
                "update the preview font path, then rerun this script",
                file=sys.stderr,
            )
matplotlib.rcParams["font.family"] = ["DejaVu Sans", "IPAGothic"]
matplotlib.rcParams["axes.unicode_minus"] = False

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEEDS = os.path.join(REPO, "seeds")
OUT = os.path.join(REPO, "docs", "dashboard.png")

BG, PANEL, BORDER = "#0e1116", "#161b22", "#2a323d"
TEXT, MUTED, ACCENT, ACCENT2 = "#e6edf3", "#8b949e", "#3fb950", "#58a6ff"


def build_metrics():
    directory = tempfile.mkdtemp(prefix="smp_preview_")
    url = "sqlite:///" + os.path.join(directory, "preview.db")
    conn = connect(url)
    migrate(conn)
    for name in scheduler.all_sources():
        worker.ingest_source(conn, scheduler.adapter_for(name, SEEDS))
    run_transform(conn, base_currency="USD")
    data = query_metrics(conn, "USD")
    conn.close()
    return data


def money(value):
    return f"${value:,.2f}"


def rounded(ax, x, y, w, h, facecolor=PANEL, edgecolor=BORDER):
    ax.add_patch(
        FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.002,rounding_size=0.012",
            linewidth=1.0, edgecolor=edgecolor, facecolor=facecolor,
        )
    )


def kpi(ax, x, y, w, h, label, value, detail, value_color=TEXT):
    rounded(ax, x, y, w, h)
    ax.text(x + 0.012, y + h - 0.028, label.upper(), color=MUTED, fontsize=8, fontweight="bold")
    ax.text(x + 0.012, y + h - 0.072, value, color=value_color, fontsize=15, fontweight="bold")
    ax.text(x + 0.012, y + 0.016, detail, color=MUTED, fontsize=8)


def render(data):
    fig = plt.figure(figsize=(12, 7.8), dpi=100)
    fig.patch.set_facecolor(BG)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.set_facecolor(BG)

    ax.text(0.03, 0.955, "Multi-Market Performance", color=TEXT, fontsize=20, fontweight="bold")
    ax.text(0.03, 0.922,
            f"Reconciled orders, ad spend, and reviews per market. Base currency {data['base_currency']}.",
            color=MUTED, fontsize=10)

    totals = data["totals"]
    x0, w, gap, h, y = 0.03, 0.222, 0.014, 0.10, 0.80
    kpi(ax, x0 + 0 * (w + gap), y, w, h, "Revenue", money(totals["revenue_base"]), "all markets")
    kpi(ax, x0 + 1 * (w + gap), y, w, h, "Ad spend", money(totals["ad_spend_base"]), "all markets")
    kpi(ax, x0 + 2 * (w + gap), y, w, h, "ROAS", f"{totals['roas']}x", "revenue / ad spend", ACCENT)
    kpi(ax, x0 + 3 * (w + gap), y, w, h, "Units", f"{totals['units']:,}", f"{totals['orders']} orders")

    ax.text(0.03, 0.74, "By market", color=TEXT, fontsize=13, fontweight="bold")
    y2, h2 = 0.585, 0.125
    for i, m in enumerate(data["markets"][:4]):
        x = x0 + i * (w + gap)
        rounded(ax, x, y2, w, h2)
        ax.text(x + 0.012, y2 + h2 - 0.03, m["market"], color=ACCENT2, fontsize=13, fontweight="bold")
        ax.text(x + 0.012, y2 + h2 - 0.072, money(m["revenue_base"]), color=TEXT, fontsize=14, fontweight="bold")
        roas = "ROAS n/a" if m["roas"] is None else f"ROAS {m['roas']}x"
        rating = "no reviews" if m["avg_rating"] is None else f"rating {m['avg_rating']}"
        ax.text(x + 0.012, y2 + 0.04, roas, color=ACCENT, fontsize=8.5)
        ax.text(x + 0.012, y2 + 0.016, f"{m['units']} units   {rating}", color=MUTED, fontsize=8.5)

    ax.text(0.03, 0.535, "Product rows", color=TEXT, fontsize=13, fontweight="bold")
    ax.text(0.175, 0.536, "(names localized per market by the translation cache)", color=MUTED, fontsize=9)

    cols = [
        ("Market", 0.035, "left"), ("Product", 0.105, "left"), ("SKU", 0.33, "left"),
        ("Date", 0.45, "left"), ("Units", 0.605, "right"), ("Revenue (base)", 0.74, "right"),
        ("Ad spend", 0.86, "right"), ("Rating", 0.965, "right"),
    ]
    top = 0.50
    rh = 0.039
    rounded(ax, 0.03, top - rh * 11 + 0.004, 0.94, rh * 11, facecolor="#11161c")
    for name, cx, align in cols:
        ax.text(cx, top - 0.004, name, color=MUTED, fontsize=8.5, fontweight="bold", ha=align, va="center")
    rows = data["rows"][:10]
    for r, row in enumerate(rows):
        ry = top - rh * (r + 1)
        if r % 2 == 0:
            ax.add_patch(Rectangle((0.03, ry - rh / 2), 0.94, rh, facecolor=PANEL, edgecolor="none"))
        title = (row["title"] or "")[:24]
        rating = "-" if row["avg_rating"] is None else str(row["avg_rating"])
        values = {
            0.035: row["market"], 0.105: title, 0.33: row["sku"], 0.45: row["event_date"],
            0.605: str(row["units_sold"]), 0.74: money(row["gross_revenue_base"]),
            0.86: money(row["ad_spend_base"]), 0.965: rating,
        }
        for name, cx, align in cols:
            ax.text(cx, ry, str(values[cx]), color=TEXT, fontsize=8.5, ha=align, va="center")

    fig.savefig(OUT, facecolor=BG)
    print("wrote", OUT)


def main():
    try:
        render(build_metrics())
    except Exception as exc:
        print(
            f"preview rendering failed ({type(exc).__name__}). "
            "Next: run python3 -m pipeline.cli verify, fix the first reported "
            "data or filesystem error, then rerun python3 scripts/render_preview.py",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
