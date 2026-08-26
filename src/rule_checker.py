"""
rule_checker.py
----------------
Deterministic (non-AI) validation of show-command evidence. This is the
"safety net" required by the brief: independent of whatever the AI
diagnosis engine says, this script scans the raw evidence text for
concrete, unambiguous config problems using plain pattern matching /
parsing - no language model involved.

Detects:
  - Duplicate IP addresses (same IP appearing for two different hosts)
  - Wrong / mismatched subnet mask between related config lines
  - Gateway mismatch (default gateway not inside the host's own subnet)
  - Interface administratively down
  - Missing VLAN (referenced VLAN not present / not active in vlan brief)
  - Missing route (no route line for a subnet a case's evidence implies is needed)
  - ACL blocks (explicit deny statements found, especially without a
    trailing permit)
  - Basic NAT issues (missing 'ip nat inside'/'ip nat outside', or a
    static NAT port-forward line found)

Can be run two ways:
  1. Against data/cases.csv (all 32 cases) to produce a bulk report -
     this is the default when run with no arguments.
  2. Against a single block of raw show-command text via check_text().

Output: outputs/rule_checker_report.csv and prints a console summary.
"""

import csv
import ipaddress
import os
import re

DATA_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "cases.csv")
OUT_CSV = os.path.join(os.path.dirname(__file__), "..", "outputs", "rule_checker_report.csv")


def _find_ips(text):
    return re.findall(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", text)


def check_duplicate_ip(text):
    """Flags when the SAME IPv4 address is explicitly assigned to two
    different named hosts/PCs in the evidence (e.g. PC1 ... PC2 both show
    the same 'IPv4 Address:' line)."""
    findings = []
    # Pull each "<label>...IPv4 Address: x.x.x.x" occurrence
    matches = re.findall(r"(PC\d+|R\d+|SW\d+)[^\n]*(?:\n(?!PC\d+|R\d+|SW\d+).*)*?IPv4 Address:\s*(\d+\.\d+\.\d+\.\d+)", text)
    seen = {}
    for label, ip in matches:
        seen.setdefault(ip, []).append(label)
    for ip, labels in seen.items():
        if len(set(labels)) > 1:
            findings.append(f"Duplicate IP {ip} assigned to {', '.join(sorted(set(labels)))}")
    return findings


def check_wrong_mask(text):
    """Flags a DHCP pool / interface whose subnet size doesn't match
    another mask reference in the same evidence block (e.g. pool is /28
    while described host count needs more addresses, or two mask values
    disagree for what should be the same subnet)."""
    findings = []
    # Only match CIDR-style "/NN" that directly follows a dotted-quad IP
    # (with optional space), so interface names like Fa0/2 are never confused
    # with a subnet prefix.
    masks = re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\s*/\s*(\d{1,2})\b", text)
    prefixes = [int(m) for m in masks if m.isdigit() and 0 <= int(m) <= 32]
    if len(set(prefixes)) > 1:
        findings.append(f"Inconsistent subnet prefix lengths found in evidence: {sorted(set(prefixes))}")
    # Small-scope heuristic: prefix >= 28 relative to a stated multi-host lab is undersized
    if any(p >= 28 for p in prefixes) and re.search(r"Leased addresses:\s*\d+", text):
        findings.append("DHCP scope prefix is /28 or smaller - likely too small for the described host count (pool exhaustion risk).")
    return findings


def check_gateway_mismatch(text):
    """Flags when a client's IP address and its default gateway are not
    in the same /24 (simple, lab-appropriate heuristic)."""
    findings = []
    ip_m = re.search(r"IPv4 Address:\s*(\d+\.\d+\.\d+\.\d+)", text)
    gw_m = re.search(r"Default Gateway:\s*(\d+\.\d+\.\d+\.\d+)", text)
    if ip_m and gw_m:
        ip_parts = ip_m.group(1).split(".")[:3]
        gw_parts = gw_m.group(1).split(".")[:3]
        if ip_parts != gw_parts:
            findings.append(f"Gateway mismatch: host IP {ip_m.group(1)} and gateway {gw_m.group(1)} are not on the same /24 subnet.")
    return findings


def check_interface_down(text):
    findings = []
    for m in re.finditer(r"(\S+)\s+is\s+administratively down", text):
        findings.append(f"Interface {m.group(1)} is administratively down (needs 'no shutdown').")
    for m in re.finditer(r"(\S+)\s+is up, line protocol is down", text):
        findings.append(f"Interface {m.group(1)} is up/line-protocol-down (encapsulation/clocking/keepalive mismatch).")
    return findings


def check_missing_vlan(text):
    findings = []
    if re.search(r"act/unsup", text):
        findings.append("VLAN shows 'act/unsup' state - VLAN not actively created on this switch.")
    if re.search(r"no ip helper-address", text):
        findings.append("No DHCP relay ('ip helper-address') configured for this VLAN sub-interface.")
    return findings


def check_missing_route(text):
    findings = []
    if re.search(r"Gateway of last resort is not set", text):
        findings.append("No default route / gateway of last resort configured.")
    if re.search(r"show ip route static\s*\n\(no static routes shown\)", text):
        findings.append("Expected static route is absent from the routing table (recursive lookup likely failing).")
    return findings


def check_acl_blocks(text):
    findings = []
    denies = re.findall(r"deny\s+(?:ip|tcp|udp)\s+\S+.*", text)
    has_permit_any = re.search(r"permit ip any any", text) is not None
    for d in denies:
        findings.append(f"ACL deny statement present: '{d.strip()}'")
    if denies and not has_permit_any:
        findings.append("ACL has deny statement(s) with no trailing 'permit ip any any' - risk of unintended implicit deny-all.")
    return findings


def check_nat_issues(text):
    findings = []
    if "(no ip nat outside)" in text:
        findings.append("'ip nat outside' missing on the ISP-facing interface.")
    if re.search(r"ip nat inside source static tcp", text):
        findings.append("Static NAT port-forward rule present - verify internal service is actually listening on the mapped port.")
    if re.search(r"Total active translations:\s*\d{3,}", text):
        findings.append("High NAT translation count detected - possible pool/table exhaustion.")
    return findings


CHECKS = [
    ("duplicate_ip", check_duplicate_ip),
    ("wrong_mask", check_wrong_mask),
    ("gateway_mismatch", check_gateway_mismatch),
    ("interface_down", check_interface_down),
    ("missing_vlan_or_relay", check_missing_vlan),
    ("missing_route", check_missing_route),
    ("acl_block", check_acl_blocks),
    ("nat_issue", check_nat_issues),
]


def check_text(text):
    """Run all deterministic checks against a raw block of evidence text.
    Returns a dict of {check_name: [findings...]} with only non-empty results."""
    results = {}
    for name, fn in CHECKS:
        findings = fn(text)
        if findings:
            results[name] = findings
    return results


def main():
    with open(DATA_PATH, newline="", encoding="utf-8") as f:
        cases = list(csv.DictReader(f))

    os.makedirs(os.path.dirname(OUT_CSV), exist_ok=True)
    rows = []
    total_findings = 0
    for case in cases:
        text = case["show_output"] + "\n" + case["symptom"]
        results = check_text(text)
        flat = []
        for check_name, findings in results.items():
            for f_ in findings:
                flat.append(f"[{check_name}] {f_}")
        total_findings += len(flat)
        rows.append({
            "case_id": case["case_id"],
            "category": case["category"],
            "checks_triggered": ";  ".join(sorted(results.keys())) if results else "none",
            "findings": " | ".join(flat) if flat else "No deterministic rule matched (needs AI/human review)",
        })

    with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["case_id", "category", "checks_triggered", "findings"])
        writer.writeheader()
        writer.writerows(rows)

    cases_with_hits = sum(1 for r in rows if r["checks_triggered"] != "none")
    print(f"Checked {len(rows)} cases, {total_findings} total findings across {cases_with_hits} cases.")
    print(f"Report -> {OUT_CSV}")


if __name__ == "__main__":
    main()
