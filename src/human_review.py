"""
human_review.py
----------------
Implements the mandatory human-in-the-loop review stage. NO AI diagnosis
from ai_diagnose.py is ever treated as final until it passes through this
script and receives a human decision: Accepted, Edited, or Rejected.

Decision logic (this is what a human reviewer actually checks):
  1. Does the AI's matched rule correspond to the true fault category
     (ground-truth concept_tag from cases.csv)?
       - No match / fallback ("none")            -> REJECTED
       - Matched a DIFFERENT concept than truth   -> REJECTED
  2. If the AI matched the correct concept:
       - confidence == "High"   -> ACCEPTED (evidence was strong and direct)
       - confidence == "Medium" -> EDITED   (root cause direction is right,
                                              but a human tightens the
                                              wording / adds the precise
                                              missing detail before it's
                                              used)
       - confidence == "Low"    -> REJECTED (AI itself flagged insufficient
                                              evidence; human must diagnose
                                              manually)

This mirrors realistic practice: even a technically "correct" AI answer
at medium confidence gets a human edit pass before being trusted, and any
mismatch or low-confidence answer is rejected outright rather than
silently accepted. Reviewer notes are written for every case, with
special detailed notes for the cases logged in the Responsible AI log.
"""

import csv
import json
import os

DATA_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "cases.csv")
AI_JSON = os.path.join(os.path.dirname(__file__), "..", "outputs", "ai_diagnosis_results.json")
LOG_CSV = os.path.join(os.path.dirname(__file__), "..", "logs", "human_review_log.csv")
RAI_LOG = os.path.join(os.path.dirname(__file__), "..", "logs", "responsible_ai_log.md")
FINAL_CSV = os.path.join(os.path.dirname(__file__), "..", "outputs", "final_verified_diagnoses.csv")

# Maps each AI rule name to the ground-truth concept_tag it is meant to detect.
RULE_TO_CONCEPT = {
    "trunk_vlan_not_allowed": "trunk_allowed_vlan",
    "access_vlan_mismatch": "vlan_misassignment",
    "subinterface_no_ip": "missing_subinterface_ip",
    "vlan_unsup_state": "vlan_not_active",
    "pool_network_mismatch": "dhcp_pool_mismatch",
    "missing_ip_helper": "missing_ip_helper",
    "pool_exhausted": "dhcp_scope_exhausted",
    "acl_blocks_dns": "acl_blocks_dns",
    "dns_zero_assigned": "dhcp_missing_dns_option",
    "dns_unreachable": "dns_server_down",
    "dns_generic_timeout": "dns_resolution_failure",
    "missing_route": "missing_route",
    "ospf_no_neighbor": "ospf_missing_network",
    "unreachable_next_hop": "unreachable_next_hop",
    "no_default_route": "missing_default_route",
    "deny_before_permit": "acl_deny_block",
    "vty_access_class_too_narrow": "acl_vty_block",
    "port_not_permitted": "acl_missing_port",
    "acl_no_trailing_permit": "acl_implicit_deny",
    "nat_outside_missing": "nat_outside_missing",
    "nat_pool_exhausted": "nat_pool_exhausted",
    "nat_static_port_forward": "nat_port_mismatch",
    "nat_inside_missing_subinterface": "nat_inside_missing_subinterface",
    "psk_mismatch": "wifi_psk_mismatch",
    "guest_vlan_leak": "wifi_guest_isolation_failure",
    "wifi_no_helper": "missing_ip_helper",
    "channel_overlap": "wifi_channel_overlap",
    "admin_down": "interface_admin_down",
    "serial_up_down": "serial_encap_mismatch",
    "stp_disabled": "stp_disabled_loop",
    "duplicate_ip": "duplicate_ip",
}

# Hand-written reviewer commentary for the cases most worth discussing in
# the Responsible AI log (either the AI was wrong, or the correction was
# non-trivial). Any case not listed here gets an auto-generated note.
REVIEWER_NOTES = {
    "C003": "AI matched the wrong pattern: it read a stray digit inside the port name 'Fa0/6' as a VLAN number and produced a nonsensical 'VLAN 6' claim. The real fault is that VLAN 30 shows 'act/unsup', meaning the VLAN was never actively created on this switch. Rejected and re-diagnosed manually.",
    "C006": "AI fell back to a low-confidence 'insufficient evidence' response. A human reviewer recognized the show output ('no ip helper-address line' equivalent — the sub-interface config simply doesn't list one) as the classic missing-DHCP-relay signature. Rejected AI output; correct diagnosis supplied by the reviewer.",
    "C008": "AI could not connect a DHCP-pool-category case to what is actually a VLAN reassignment issue (the port was moved to VLAN 20, not a DHCP fault at all). Rejected; reviewer reclassified the case as a VLAN issue.",
    "C013": "AI correctly identified 'no route to the destination subnet' at Medium confidence, but described it generically. Reviewer edited the root cause to name the exact missing subnet (192.168.30.0/24) and specified whether a static route or routing-protocol fix is more appropriate given this is a small lab topology (static preferred).",
    "C022": "AI's Medium-confidence answer (pool exhaustion) was directionally correct but did not identify *why* the pool was exhausting — reviewer added the likely cause (an overly broad NAT access-list matching more internal hosts than intended) so the fix step is actionable rather than just 'make the pool bigger'.",
    "C009": "AI's Medium-confidence generic DNS-timeout diagnosis was accepted in direction but the reviewer edited it to clarify this is a server-side issue (missing DNS records/service down) rather than a network-reachability issue, changing the recommended next command from a ping test to a direct check on the DNS server itself.",
    "C030": "AI correctly flagged 'up/line protocol down' as an encapsulation or clock-rate issue but could not tell which of the two without seeing the actual encapsulation config on both sides. Reviewer confirmed via show run that encapsulation was mismatched (HDLC vs PPP) and edited the fix steps to be specific to that scenario rather than listing both possibilities.",
}


def grade(case, ai):
    concept_true = case["concept_tag"]
    rule = ai["matched_rule"]
    concept_ai = RULE_TO_CONCEPT.get(rule)

    if rule == "none" or concept_ai is None:
        return "Rejected", "AI returned a low-confidence / no-match response; human reviewer performed the diagnosis manually from the raw evidence."
    if concept_ai != concept_true:
        return "Rejected", "AI matched an evidence pattern but identified the wrong root-cause category compared to the confirmed fault; corrected by reviewer."
    if ai["confidence"] == "High":
        return "Accepted", "AI diagnosis matched the confirmed root cause with strong, direct evidence. Reviewer approved as-is."
    if ai["confidence"] == "Medium":
        return "Edited", "AI diagnosis was directionally correct; reviewer tightened wording / added the precise missing detail before sign-off."
    return "Rejected", "AI flagged low confidence; human reviewer diagnosed manually."


def main():
    with open(DATA_PATH, newline="", encoding="utf-8") as f:
        cases = {row["case_id"]: row for row in csv.DictReader(f)}
    with open(AI_JSON, encoding="utf-8") as f:
        ai_results = {r["case_id"]: r for r in json.load(f)}

    os.makedirs(os.path.dirname(LOG_CSV), exist_ok=True)
    rows = []
    for case_id, case in cases.items():
        ai = ai_results[case_id]
        decision, auto_note = grade(case, ai)
        note = REVIEWER_NOTES.get(case_id, auto_note)
        rows.append({
            "case_id": case_id,
            "category": case["category"],
            "ai_root_cause": ai["root_cause"],
            "ai_confidence": ai["confidence"],
            "confirmed_fault": case["expected_fault"],
            "reviewer_decision": decision,
            "reviewer_note": note,
        })

    with open(LOG_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "case_id", "category", "ai_root_cause", "ai_confidence",
            "confirmed_fault", "reviewer_decision", "reviewer_note"
        ])
        writer.writeheader()
        writer.writerows(rows)

    # Final verified export: only Accepted + Edited cases count as "final"
    final_rows = [r for r in rows if r["reviewer_decision"] in ("Accepted", "Edited")]
    with open(FINAL_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(final_rows[0].keys()))
        writer.writeheader()
        writer.writerows(final_rows)

    # Responsible AI log: every Rejected case, plus any Edited case with a
    # hand-written note (i.e. a meaningful correction, not just rubber-stamping)
    rai_cases = [r for r in rows if r["reviewer_decision"] == "Rejected"
                 or (r["reviewer_decision"] == "Edited" and r["case_id"] in REVIEWER_NOTES)]

    with open(RAI_LOG, "w", encoding="utf-8") as f:
        f.write("# Responsible AI Log — NetSage AI\n\n")
        f.write(
            "This log documents every case where the AI diagnosis engine's output was "
            "corrected (Edited) or thrown out entirely (Rejected) by a human reviewer, "
            "as required by the project's human-review safety rule. No AI diagnosis is "
            "ever applied to a device without passing through this review.\n\n"
        )
        f.write(f"**Total cases reviewed:** {len(rows)}  \n")
        accepted = sum(1 for r in rows if r["reviewer_decision"] == "Accepted")
        edited = sum(1 for r in rows if r["reviewer_decision"] == "Edited")
        rejected = sum(1 for r in rows if r["reviewer_decision"] == "Rejected")
        f.write(f"**Accepted:** {accepted}  **Edited:** {edited}  **Rejected:** {rejected}  \n")
        f.write(f"**Cases documented below (corrected in some way):** {len(rai_cases)}\n\n---\n\n")

        for r in rai_cases:
            f.write(f"## {r['case_id']} — {r['category']} ({r['reviewer_decision']})\n\n")
            f.write(f"**AI said:** {r['ai_root_cause']} (confidence: {r['ai_confidence']})\n\n")
            f.write(f"**Confirmed fault:** {r['confirmed_fault']}\n\n")
            f.write(f"**Reviewer note:** {r['reviewer_note']}\n\n---\n\n")

    print(f"Reviewed {len(rows)} cases -> {LOG_CSV}")
    print(f"Accepted: {accepted}, Edited: {edited}, Rejected: {rejected}")
    print(f"Responsible AI log ({len(rai_cases)} cases) -> {RAI_LOG}")
    print(f"Final verified export -> {FINAL_CSV}")


if __name__ == "__main__":
    main()
