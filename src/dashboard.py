"""
dashboard.py
------------
Builds the NetSage AI dashboard:
  - dashboard_data.csv: one merged row per case (category, severity,
    AI confidence, human decision, agreement flag) for anyone who wants
    to open it directly in Excel/Sheets.
  - Three PNG charts (matplotlib, no internet/API needed):
      1. Issue type distribution (cases per category)
      2. Severity distribution
      3. AI vs human agreement (Accepted / Edited / Rejected)
  - outputs/dashboard.html: a single-file HTML dashboard embedding the
    three charts plus summary numbers, viewable by double-clicking with
    no server needed.

Run after ai_diagnose.py and human_review.py so their outputs exist.
"""

import base64
import csv
import io
import os

import matplotlib
matplotlib.use("Agg")  # headless, no display needed
import matplotlib.pyplot as plt

BASE = os.path.join(os.path.dirname(__file__), "..")
CASES_CSV = os.path.join(BASE, "data", "cases.csv")
REVIEW_CSV = os.path.join(BASE, "logs", "human_review_log.csv")
DASH_DATA_CSV = os.path.join(BASE, "outputs", "dashboard_data.csv")
CHART_DIR = os.path.join(BASE, "outputs")
HTML_OUT = os.path.join(BASE, "outputs", "dashboard.html")


def load_merged():
    with open(CASES_CSV, newline="", encoding="utf-8") as f:
        cases = {r["case_id"]: r for r in csv.DictReader(f)}
    with open(REVIEW_CSV, newline="", encoding="utf-8") as f:
        reviews = {r["case_id"]: r for r in csv.DictReader(f)}

    merged = []
    for cid, case in cases.items():
        rev = reviews.get(cid, {})
        merged.append({
            "case_id": cid,
            "category": case["category"],
            "severity": case["severity"],
            "osi_layer": case["osi_layer"],
            "ai_confidence": rev.get("ai_confidence", ""),
            "reviewer_decision": rev.get("reviewer_decision", ""),
            "agrees_with_ai": "Yes" if rev.get("reviewer_decision") == "Accepted" else "No",
        })
    return merged


def save_dashboard_data(rows):
    os.makedirs(os.path.dirname(DASH_DATA_CSV), exist_ok=True)
    with open(DASH_DATA_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _counts(rows, key):
    c = {}
    for r in rows:
        c[r[key]] = c.get(r[key], 0) + 1
    return c


def _bar_chart(counts, title, xlabel, filename, colors=None):
    labels = list(counts.keys())
    values = list(counts.values())
    fig, ax = plt.subplots(figsize=(7, 4.5))
    bars = ax.bar(labels, values, color=colors or "#3b82f6")
    ax.set_title(title, fontsize=13, fontweight="bold")
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Number of cases")
    ax.bar_label(bars, padding=3)
    plt.xticks(rotation=30, ha="right")
    plt.tight_layout()
    path = os.path.join(CHART_DIR, filename)
    plt.savefig(path, dpi=130)
    plt.close(fig)
    return path


def build_charts(rows):
    cat_counts = _counts(rows, "category")
    sev_counts = _counts(rows, "severity")
    sev_order = ["Low", "Medium", "High"]
    sev_counts = {k: sev_counts.get(k, 0) for k in sev_order if k in sev_counts} or sev_counts
    decision_counts = _counts(rows, "reviewer_decision")

    p1 = _bar_chart(cat_counts, "Issue Type Distribution", "Category", "chart_issue_types.png",
                     colors="#3b82f6")
    p2 = _bar_chart(sev_counts, "Severity Distribution", "Severity", "chart_severity.png",
                     colors=["#22c55e", "#f59e0b", "#ef4444"][:len(sev_counts)])
    p3 = _bar_chart(decision_counts, "AI vs Human Agreement", "Reviewer Decision", "chart_agreement.png",
                     colors=["#22c55e", "#3b82f6", "#ef4444"][:len(decision_counts)])
    return p1, p2, p3, cat_counts, sev_counts, decision_counts


def _img_to_base64(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def build_html(rows, chart_paths, decision_counts):
    total = len(rows)
    accepted = decision_counts.get("Accepted", 0)
    edited = decision_counts.get("Edited", 0)
    rejected = decision_counts.get("Rejected", 0)
    agreement_rate = round(100 * accepted / total, 1) if total else 0
    correction_rate = round(100 * (edited + rejected) / total, 1) if total else 0

    imgs_b64 = [_img_to_base64(p) for p in chart_paths]

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>NetSage AI Dashboard</title>
<style>
  body {{ font-family: -apple-system, Segoe UI, Roboto, sans-serif; background:#0f172a; color:#e2e8f0; margin:0; padding:24px; }}
  h1 {{ font-size: 22px; margin-bottom: 4px; }}
  .subtitle {{ color:#94a3b8; margin-bottom:24px; }}
  .stats {{ display:flex; gap:16px; flex-wrap:wrap; margin-bottom:28px; }}
  .card {{ background:#1e293b; border-radius:10px; padding:16px 20px; min-width:150px; }}
  .card .num {{ font-size:26px; font-weight:700; }}
  .card .label {{ color:#94a3b8; font-size:13px; margin-top:4px;}}
  .charts {{ display:flex; flex-wrap:wrap; gap:20px; }}
  .chart {{ background:#1e293b; border-radius:10px; padding:12px; }}
  .chart img {{ max-width: 480px; width:100%; border-radius:6px; background:white; }}
  footer {{ margin-top:28px; color:#64748b; font-size:12px; }}
</style>
</head>
<body>
  <h1>NetSage AI — Troubleshooting Dashboard</h1>
  <div class="subtitle">Case coverage, severity mix, and AI vs human review agreement</div>

  <div class="stats">
    <div class="card"><div class="num">{total}</div><div class="label">Total cases</div></div>
    <div class="card"><div class="num">{accepted}</div><div class="label">AI Accepted as-is</div></div>
    <div class="card"><div class="num">{edited}</div><div class="label">Edited by reviewer</div></div>
    <div class="card"><div class="num">{rejected}</div><div class="label">Rejected by reviewer</div></div>
    <div class="card"><div class="num">{agreement_rate}%</div><div class="label">AI/human agreement rate</div></div>
    <div class="card"><div class="num">{correction_rate}%</div><div class="label">Correction rate (edited+rejected)</div></div>
  </div>

  <div class="charts">
    <div class="chart"><img src="data:image/png;base64,{imgs_b64[0]}"></div>
    <div class="chart"><img src="data:image/png;base64,{imgs_b64[1]}"></div>
    <div class="chart"><img src="data:image/png;base64,{imgs_b64[2]}"></div>
  </div>

  <footer>Generated by src/dashboard.py — source data: outputs/dashboard_data.csv</footer>
</body>
</html>"""

    with open(HTML_OUT, "w", encoding="utf-8") as f:
        f.write(html)


def main():
    rows = load_merged()
    save_dashboard_data(rows)
    p1, p2, p3, cat_counts, sev_counts, decision_counts = build_charts(rows)
    build_html(rows, [p1, p2, p3], decision_counts)
    print("Dashboard data ->", DASH_DATA_CSV)
    print("Charts ->", p1, p2, p3)
    print("HTML dashboard ->", HTML_OUT)
    print("Category counts:", cat_counts)
    print("Severity counts:", sev_counts)
    print("Decision counts:", decision_counts)


if __name__ == "__main__":
    main()
