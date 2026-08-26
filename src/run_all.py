"""
run_all.py
----------
Runs the full NetSage AI pipeline end to end, in order:
  1. generate_cases.py  -> data/cases.csv
  2. rule_checker.py    -> outputs/rule_checker_report.csv
  3. ai_diagnose.py     -> outputs/ai_diagnosis_results.(json|csv)
  4. human_review.py    -> logs/human_review_log.csv, logs/responsible_ai_log.md
  5. dashboard.py       -> outputs/dashboard.html + charts + dashboard_data.csv

Run:  python src/run_all.py
"""

import runpy
import sys
import os

STEPS = ["generate_cases", "rule_checker", "ai_diagnose", "human_review", "dashboard"]


def main():
    src_dir = os.path.dirname(__file__)
    sys.path.insert(0, src_dir)
    for step in STEPS:
        print(f"\n=== Running {step}.py ===")
        runpy.run_path(os.path.join(src_dir, f"{step}.py"), run_name="__main__")
    print("\nPipeline complete. Open outputs/dashboard.html in a browser to view results.")


if __name__ == "__main__":
    main()
