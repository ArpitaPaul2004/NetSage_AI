# Responsible AI Log — NetSage AI

This log documents every case where the AI diagnosis engine's output was corrected (Edited) or thrown out entirely (Rejected) by a human reviewer, as required by the project's human-review safety rule. No AI diagnosis is ever applied to a device without passing through this review.

**Total cases reviewed:** 32  
**Accepted:** 13  **Edited:** 15  **Rejected:** 4  
**Cases documented below (corrected in some way):** 8

---

## C003 — VLAN (Rejected)

**AI said:** Port Fa0/5, is assigned to VLAN 6, which appears inconsistent with the VLAN the device is expected to be on based on the symptom. (confidence: Medium)

**Confirmed fault:** VLAN 30 exists in the VLAN database but was never created/activated properly (act/unsup state) or was removed from vlan.dat, so ports are effectively inactive.

**Reviewer note:** AI matched the wrong pattern: it read a stray digit inside the port name 'Fa0/6' as a VLAN number and produced a nonsensical 'VLAN 6' claim. The real fault is that VLAN 30 shows 'act/unsup', meaning the VLAN was never actively created on this switch. Rejected and re-diagnosed manually.

---

## C006 — DHCP (Rejected)

**AI said:** Unable to pinpoint a specific root cause from the given evidence for this DHCP issue; symptom pattern is not conclusive from the show output alone. (confidence: Low)

**Confirmed fault:** Missing 'ip helper-address' pointing to the DHCP server on the VLAN 30 sub-interface, so DHCP broadcasts never reach R1.

**Reviewer note:** AI fell back to a low-confidence 'insufficient evidence' response. A human reviewer recognized the show output ('no ip helper-address line' equivalent — the sub-interface config simply doesn't list one) as the classic missing-DHCP-relay signature. Rejected AI output; correct diagnosis supplied by the reviewer.

---

## C007 — DHCP (Rejected)

**AI said:** DHCP pool is scoped to 192.168.10.0/28, which likely does not match the client subnet described in the symptom/topology note. (confidence: High)

**Confirmed fault:** DHCP scope (/28, 14 usable hosts) is too small for 20 hosts on the VLAN - pool exhaustion.

**Reviewer note:** AI matched an evidence pattern but identified the wrong root-cause category compared to the confirmed fault; corrected by reviewer.

---

## C008 — DHCP (Rejected)

**AI said:** Unable to pinpoint a specific root cause from the given evidence for this DHCP issue; symptom pattern is not conclusive from the show output alone. (confidence: Low)

**Confirmed fault:** Port was moved to VLAN 20 (a different subnet/DHCP scope) but the user still expects VLAN 10 connectivity - misassigned access VLAN.

**Reviewer note:** AI could not connect a DHCP-pool-category case to what is actually a VLAN reassignment issue (the port was moved to VLAN 20, not a DHCP fault at all). Rejected; reviewer reclassified the case as a VLAN issue.

---

## C009 — DNS (Edited)

**AI said:** DNS query to the configured server times out; the DNS service itself is not answering (server down or zone/records missing), even though the server address is reachable in config. (confidence: Medium)

**Confirmed fault:** DNS server is reachable in config but not responding/records missing - name resolution failure, not a routing problem.

**Reviewer note:** AI's Medium-confidence generic DNS-timeout diagnosis was accepted in direction but the reviewer edited it to clarify this is a server-side issue (missing DNS records/service down) rather than a network-reachability issue, changing the recommended next command from a ping test to a direct check on the DNS server itself.

---

## C013 — Routing (Edited)

**AI said:** The routing table only shows directly connected subnets; the destination subnet referenced in the symptom has no route (static or dynamic) installed. (confidence: Medium)

**Confirmed fault:** No route exists to the VLAN 30 (192.168.30.0/24) server subnet - missing static route or routing protocol not advertising it.

**Reviewer note:** AI correctly identified 'no route to the destination subnet' at Medium confidence, but described it generically. Reviewer edited the root cause to name the exact missing subnet (192.168.30.0/24) and specified whether a static route or routing-protocol fix is more appropriate given this is a small lab topology (static preferred).

---

## C022 — NAT (Edited)

**AI said:** NAT translation table is exhausted (512 active translations), likely because the ACL matching translatable traffic is too broad or the pool is undersized for the user count. (confidence: Medium)

**Confirmed fault:** NAT overload pool/translation table is exhausted because the access-list matching 'interesting traffic' is too broad or the pool is undersized.

**Reviewer note:** AI's Medium-confidence answer (pool exhaustion) was directionally correct but did not identify *why* the pool was exhausting — reviewer added the likely cause (an overly broad NAT access-list matching more internal hosts than intended) so the fix step is actionable rather than just 'make the pool bigger'.

---

## C030 — Interface (Edited)

**AI said:** Interface is physically up but line protocol is down on both ends — typically an encapsulation mismatch (e.g. HDLC vs PPP) or missing clock rate on the DCE side. (confidence: Medium)

**Confirmed fault:** Encapsulation or clock rate mismatch between the two serial interfaces (e.g., HDLC vs PPP, or missing 'clock rate' on the DCE side).

**Reviewer note:** AI correctly flagged 'up/line protocol down' as an encapsulation or clock-rate issue but could not tell which of the two without seeing the actual encapsulation config on both sides. Reviewer confirmed via show run that encapsulation was mismatched (HDLC vs PPP) and edited the fix steps to be specific to that scenario rather than listing both possibilities.

---

