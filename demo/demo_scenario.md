# Demo Scenario — Case C017 (ACL blocking inter-VLAN traffic)

This walkthrough is the script for the 5–10 minute demo video: one broken
lab, diagnosed, reviewed, fixed, and verified. Screen-record yourself
running these exact commands.

## 1. The symptom (Packet Tracer)

- PC1 (VLAN 10, 192.168.10.x) gets its IP from DHCP normally.
- PC1 can ping its own default gateway (R1) without any problem.
- PC1 **cannot** ping or reach the file server in VLAN 30 (192.168.30.10).

Say out loud on camera: *"IP works, gateway works, so this isn't DHCP or
a Layer 1/2 problem on PC1's own segment — it's something between the
router and the VLAN 30 server."*

## 2. Collect evidence (show commands)

Run on R1 in Packet Tracer:
```
R1# show access-lists
R1# show ip interface gi0/0.30
```
This is the exact evidence stored in `data/cases.csv` for case **C017**.

## 3. Run the pipeline

```
python src/run_all.py
```
Open `outputs/ai_diagnosis_results.json` and find `"case_id": "C017"`.
Show the terminal / file — the AI diagnosis engine reports:

- **root_cause:** ACL `VLAN30_IN` explicitly denies all traffic from
  `192.168.10.0/24` before the permit-any statement is reached.
- **confidence:** High
- **evidence:** the exact `deny ip 192.168.10.0 0.0.0.255 any` line
- **next_command:** `show access-lists`
- **fix_steps:** reorder/remove the deny line, re-apply, re-test.

## 4. Independent deterministic check

Open `outputs/rule_checker_report.csv`, find row `C017` — the rule-based
checker (no AI involved) independently flags the same `deny ip
192.168.10.0 0.0.0.255 any` line under the `acl_block` check. Point out
on camera that two independent methods agree, which is why this case was
ultimately marked **Accepted** rather than Edited/Rejected.

## 5. Human review

Open `logs/human_review_log.csv`, find `C017`:
- `reviewer_decision`: Accepted
- `reviewer_note`: AI diagnosis matched the confirmed root cause with
  strong, direct evidence.

Explain: *"Even though the AI was confident and correct, it never
touches the router directly — a human still has to sign off before any
config change happens. That's the safety rule this whole project is
built around."*

## 6. Apply the fix (in Packet Tracer)

```
R1(config)# ip access-list extended VLAN30_IN
R1(config-ext-nacl)# no 10 deny ip 192.168.10.0 0.0.0.255 any
R1(config-ext-nacl)# 5 permit ip 192.168.10.0 0.0.0.255 any
R1(config-ext-nacl)# end
```

## 7. Verify the fix

```
R1# show access-lists VLAN30_IN
PC1> ping 192.168.30.10
```
Show the successful ping replies on camera — this is the "fix
verification" step the deliverable requires.

## 8. Wrap-up on camera

Show `outputs/dashboard.html` briefly: point at the AI-vs-human agreement
chart and mention the overall case coverage (32 cases across 8 fault
categories) and that 8 cases required a human correction, documented in
`logs/responsible_ai_log.md`.
