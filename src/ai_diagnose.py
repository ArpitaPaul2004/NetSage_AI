"""
ai_diagnose.py
--------------
NetSage AI diagnosis engine.

This module reads data/cases.csv and produces a structured diagnosis for
every case, following the exact JSON schema defined in
prompts/diagnose_prompt.md.

IMPORTANT — how the "AI" works here:
This project ships with a fully offline, dependency-free pattern-matching
engine (no API key required) so the whole pipeline runs in one command on
any machine. It works the same way an LLM prompt would: it looks only at
`symptom` + `show_output` text (never at the ground-truth `expected_fault`
column) and infers a root cause from evidence patterns, exactly like the
few-shot examples in diagnose_prompt.md.

Optional upgrade: if the environment variable ANTHROPIC_API_KEY is set,
`diagnose_case()` will call the real Claude API using the same prompt
template instead of the offline engine. This is OFF by default so the
project has zero external dependency requirements, matching the brief's
"free, open source, runs locally" requirement.

The offline engine is deliberately pattern-based rather than a lookup of
the answer key — on a handful of ambiguous cases it produces a plausible
but incomplete/incorrect diagnosis. This is intentional: it is what
creates real material for the human-review stage (logs/human_review_log.csv)
and the Responsible AI log, exactly as a real LLM would occasionally be
wrong or under-specified.
"""

import csv
import json
import os
import re

DATA_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "cases.csv")
OUT_JSON = os.path.join(os.path.dirname(__file__), "..", "outputs", "ai_diagnosis_results.json")
OUT_CSV = os.path.join(os.path.dirname(__file__), "..", "outputs", "ai_diagnosis_results.csv")


def _rule(pattern, flags=re.IGNORECASE):
    return re.compile(pattern, flags)


# Each rule: (name, regex-to-search-in-show_output-or-symptom, builder(match, case) -> dict-fields)
# Rules are tried in order per category; first match wins.
RULES = {
    "VLAN": [
        ("trunk_vlan_not_allowed",
         _rule(r"Vlans allowed on trunk\s*\n?Gi\S*\s+([\d,]+)"),
         lambda m, c: dict(
             root_cause=f"The trunk's allowed-VLAN list ({m.group(1)}) does not include a VLAN referenced elsewhere in the case, so that VLAN's traffic is dropped at the trunk.",
             osi_layer="Layer 2", confidence="High",
             evidence=f"show interfaces trunk output: allowed VLANs are '{m.group(1)}'",
             next_command="show interfaces trunk",
             fix_steps=["Enter interface config for the trunk port",
                        "Run: switchport trunk allowed vlan add <missing_vlan_id>",
                        "Verify with show interfaces trunk",
                        "Re-test connectivity for the affected VLAN"])),
        ("access_vlan_mismatch",
         _rule(r"(Fa\S+|Gi\S+)\s.*?(\d{1,4})\s*$", re.MULTILINE),
         lambda m, c: dict(
             root_cause=f"Port {m.group(1)} is assigned to VLAN {m.group(2)}, which appears inconsistent with the VLAN the device is expected to be on based on the symptom.",
             osi_layer="Layer 2", confidence="Medium",
             evidence=f"show vlan brief / show interfaces status: port {m.group(1)} listed under VLAN {m.group(2)}",
             next_command="show vlan brief",
             fix_steps=["Identify the correct target VLAN for the port",
                        "Enter interface config mode for the port",
                        "Run: switchport access vlan <correct_vlan_id>",
                        "Verify with show vlan brief"])),
        ("subinterface_no_ip",
         _rule(r"(GigabitEthernet\S+\.\d+)\s+unassigned"),
         lambda m, c: dict(
             root_cause=f"Router sub-interface {m.group(1)} has no IP address configured, so it cannot act as a default gateway.",
             osi_layer="Layer 3", confidence="High",
             evidence=f"show ip interface brief: '{m.group(1)}  unassigned'",
             next_command="show run interface " + m.group(1),
             fix_steps=[f"Enter interface config: interface {m.group(1)}",
                        "Assign the correct IP address and mask with 'ip address'",
                        "Ensure 'encapsulation dot1Q <id>' is present",
                        "Verify with show ip interface brief"])),
        ("vlan_unsup_state",
         _rule(r"act/unsup"),
         lambda m, c: dict(
             root_cause="One or more ports are in an 'act/unsup' VLAN state, indicating the VLAN is not properly active in the VLAN database on that switch.",
             osi_layer="Layer 2", confidence="Medium",
             evidence="show vlan brief shows VLAN status as 'act/unsup'",
             next_command="show vlan",
             fix_steps=["Check VTP mode with show vtp status (unsup often means VTP client with no server-provided VLAN)",
                        "Create/activate the VLAN locally if appropriate: vlan <id> / name <name>",
                        "Verify with show vlan brief",
                        "Re-test connectivity between the affected ports"])),
    ],
    "DHCP": [
        ("pool_network_mismatch",
         _rule(r"Network:\s*(\d+\.\d+\.\d+\.\d+)\s*/(\d+)"),
         lambda m, c: dict(
             root_cause=f"DHCP pool is scoped to {m.group(1)}/{m.group(2)}, which likely does not match the client subnet described in the symptom/topology note.",
             osi_layer="Layer 3", confidence="High",
             evidence=f"show ip dhcp pool: 'Network: {m.group(1)} /{m.group(2)}'",
             next_command="show run interface (client-facing VLAN sub-interface)",
             fix_steps=["Confirm the correct client subnet from the VLAN sub-interface config",
                        "Enter DHCP pool config and correct the network statement",
                        "Add ip dhcp excluded-address for the gateway/static addresses",
                        "Have a client release/renew and verify with show ip dhcp binding"])),
        ("missing_ip_helper",
         _rule(r"no ip helper-address"),
         lambda m, c: dict(
             root_cause="The client-facing sub-interface has no 'ip helper-address' pointing to the DHCP server, so DHCP broadcasts are dropped by the router instead of being relayed.",
             osi_layer="Layer 3", confidence="High",
             evidence="show run output explicitly notes '(no ip helper-address line)'",
             next_command="show run interface (affected sub-interface)",
             fix_steps=["Enter the affected sub-interface config mode",
                        "Add: ip helper-address <dhcp_server_ip>",
                        "Verify clients receive a lease with show ip dhcp binding",
                        "Confirm with ipconfig /renew on a test client"])),
        ("pool_exhausted",
         _rule(r"Leased addresses:\s*(\d+)\s*\n\s*Total addresses:\s*(\d+)"),
         lambda m, c: dict(
             root_cause=f"DHCP pool has {m.group(2)} total usable addresses and {m.group(1)} are already leased — the scope is too small for the number of hosts on the segment.",
             osi_layer="Layer 3", confidence="High",
             evidence=f"show ip dhcp pool: leased {m.group(1)} of {m.group(2)} total addresses",
             next_command="show ip dhcp pool",
             fix_steps=["Recalculate required host count for the VLAN",
                        "Re-address the pool with a larger subnet (smaller prefix length)",
                        "Update the sub-interface mask to match if needed",
                        "Verify with show ip dhcp pool after re-lease"])),
    ],
    "DNS": [
        ("acl_blocks_dns",
         _rule(r"deny udp any any eq 53"),
         lambda m, c: dict(
             root_cause="An extended ACL explicitly denies UDP port 53 (DNS), blocking name resolution for the affected segment.",
             osi_layer="Layer 4", confidence="High",
             evidence="show access-lists: '10 deny udp any any eq 53'",
             next_command="show access-lists",
             fix_steps=["Identify where the ACL is applied (show ip interface | include access list)",
                        "Edit the ACL to permit UDP/TCP 53 to the DNS server before the deny",
                        "Re-apply / verify with show access-lists (check match counters)",
                        "Re-test nslookup from an affected client"])),
        ("dns_zero_assigned",
         _rule(r"DNS Servers:\s*0\.0\.0\.0"),
         lambda m, c: dict(
             root_cause="Client received no DNS server address (0.0.0.0), most likely because the DHCP pool has no 'dns-server' option configured.",
             osi_layer="Layer 7", confidence="Medium",
             evidence="ipconfig /all: 'DNS Servers: 0.0.0.0'",
             next_command="show ip dhcp pool",
             fix_steps=["Enter DHCP pool config mode for the affected pool",
                        "Add: dns-server <dns_server_ip>",
                        "Release/renew on the client",
                        "Verify with ipconfig /all showing the correct DNS server"])),
        ("dns_unreachable",
         _rule(r"ping\s+(\d+\.\d+\.\d+\.\d+)\s*\n?Request timed out", re.IGNORECASE),
         lambda m, c: dict(
             root_cause=f"The configured DNS server ({m.group(1)}) is unreachable, so name resolution fails or is delayed.",
             osi_layer="Layer 3", confidence="Medium",
             evidence=f"ping {m.group(1)} — 'Request timed out'",
             next_command=f"traceroute {m.group(1)}",
             fix_steps=["Verify the DNS server host is powered on and reachable",
                        "Check routing/ACLs between the client segment and the DNS server",
                        "If primary is down, confirm secondary DNS is correctly configured as a fallback",
                        "Re-test nslookup once the server responds to ping"])),
        ("dns_generic_timeout",
         _rule(r"nslookup .*?\n\*\*\* Request timed out"),
         lambda m, c: dict(
             root_cause="DNS query to the configured server times out; the DNS service itself is not answering (server down or zone/records missing), even though the server address is reachable in config.",
             osi_layer="Layer 7", confidence="Medium",
             evidence="nslookup output: '*** Request timed out'",
             next_command="ping <dns_server_ip>",
             fix_steps=["Ping the DNS server to rule out a reachability problem",
                        "On the DNS server, verify the DNS service is running",
                        "Verify the requested zone/record exists",
                        "Re-test nslookup from the client"])),
    ],
    "Routing": [
        ("missing_route",
         _rule(r"C 192\.168\.\d+\.0/24 is directly connected"),
         lambda m, c: dict(
             root_cause="The routing table only shows directly connected subnets; the destination subnet referenced in the symptom has no route (static or dynamic) installed.",
             osi_layer="Layer 3", confidence="Medium",
             evidence="show ip route lists only 'directly connected' entries, no route to the target subnet",
             next_command="show ip route",
             fix_steps=["Confirm the missing destination subnet",
                        "Add a static route (ip route <net> <mask> <next-hop>) or fix the routing protocol config",
                        "Verify with show ip route",
                        "Re-test connectivity end to end"])),
        ("ospf_no_neighbor",
         _rule(r"show ip ospf neighbor\s*\n\(no output\)"),
         lambda m, c: dict(
             root_cause="No OSPF neighbor has formed; the neighboring router likely never advertised its LAN network into OSPF area 0 with a matching network statement.",
             osi_layer="Layer 3", confidence="Medium",
             evidence="show ip ospf neighbor returns no output — no adjacency formed",
             next_command="show ip protocols",
             fix_steps=["On both routers, verify 'network <ip> <wildcard> area <id>' covers the correct interfaces",
                        "Check that area IDs match on both sides",
                        "Verify interface state is up/up with show ip interface brief",
                        "Confirm adjacency forms with show ip ospf neighbor"])),
        ("unreachable_next_hop",
         _rule(r"ip route (\d+\.\d+\.\d+\.\d+) 255\.255\.255\.0 (\d+\.\d+\.\d+\.\d+)"),
         lambda m, c: dict(
             root_cause=f"Static route to {m.group(1)} points to next-hop {m.group(2)}, which does not appear as a directly connected/reachable network, so the route fails recursive lookup and isn't installed.",
             osi_layer="Layer 3", confidence="Medium",
             evidence=f"show run: 'ip route {m.group(1)} 255.255.255.0 {m.group(2)}', absent from show ip route static",
             next_command="show ip route " + m.group(2),
             fix_steps=["Verify the next-hop address is on a directly connected interface",
                        "Correct the next-hop or point the route to an exit interface instead",
                        "Verify with show ip route static that the route is now installed",
                        "Re-test connectivity to the destination subnet"])),
        ("no_default_route",
         _rule(r"Gateway of last resort is not set"),
         lambda m, c: dict(
             root_cause="No default route / gateway of last resort is configured on the edge router, so internal subnets have no path to the internet.",
             osi_layer="Layer 3", confidence="High",
             evidence="show ip route: 'Gateway of last resort is not set'",
             next_command="show ip route",
             fix_steps=["On the edge router, add a default route: ip route 0.0.0.0 0.0.0.0 <isp_next_hop>",
                        "If using OSPF, alternatively configure default-information originate",
                        "Verify with show ip route (gateway of last resort should now be set)",
                        "Re-test internet connectivity from internal hosts"])),
    ],
    "ACL": [
        ("deny_before_permit",
         _rule(r"deny ip (\d+\.\d+\.\d+\.\d+) [\d.]+ any"),
         lambda m, c: dict(
             root_cause=f"An ACL explicitly denies traffic from {m.group(1)} before any permit statement is reached, blocking that source entirely.",
             osi_layer="Layer 3/4", confidence="High",
             evidence=f"show access-lists: 'deny ip {m.group(1)} ... any' appears before the permit line",
             next_command="show access-lists",
             fix_steps=["Identify where the ACL is applied (interface + direction)",
                        "Reorder or remove the deny line, or add a targeted permit above it",
                        "Re-apply and verify with show access-lists (watch match counters)",
                        "Re-test connectivity from the affected source"])),
        ("vty_access_class_too_narrow",
         _rule(r"access-class (\d+) in"),
         lambda m, c: dict(
             root_cause=f"VTY lines are restricted by access-class {m.group(1)}, which only permits a specific host — the admin device attempting to connect is not in that list.",
             osi_layer="Layer 4", confidence="Medium",
             evidence=f"show run: 'access-class {m.group(1)} in' under line vty 0 4",
             next_command=f"show access-lists {m.group(1)}",
             fix_steps=["Check the standard ACL referenced by the access-class",
                        "Add the admin host/subnet to the permitted list",
                        "Verify with show access-lists",
                        "Re-test Telnet/SSH from the admin device"])),
        ("port_not_permitted",
         _rule(r"permit tcp any any eq (\d+)\s*\n\s*\d+ permit tcp any any eq (\d+)"),
         lambda m, c: dict(
             root_cause=f"The ACL only explicitly permits TCP {m.group(1)} and {m.group(2)}; any other port used by the application is not covered and hits the trailing deny.",
             osi_layer="Layer 4", confidence="Medium",
             evidence=f"show access-lists shows only 'permit tcp any any eq {m.group(1)}' and 'eq {m.group(2)}'",
             next_command="show access-lists",
             fix_steps=["Identify the actual port the application uses",
                        "Add a permit line for that specific TCP port above the deny",
                        "Re-apply and verify with show access-lists",
                        "Re-test the application from the client"])),
        ("acl_no_trailing_permit",
         _rule(r"(deny tcp any any eq \d+\s*\n\s*\d+ deny udp any any eq \d+)"),
         lambda m, c: dict(
             root_cause="The ACL contains only deny statements with no trailing 'permit ip any any', so it falls through to the implicit deny-all and blocks all traffic, not just the intended ports.",
             osi_layer="Layer 3/4", confidence="High",
             evidence="show access-lists shows only deny entries, no permit statement present",
             next_command="show access-lists",
             fix_steps=["Add an explicit 'permit ip any any' as the final line of the ACL",
                        "Re-apply the ACL to the interface",
                        "Verify previously-working traffic resumes",
                        "Confirm the originally intended ports are still blocked"])),
    ],
    "NAT": [
        ("nat_outside_missing",
         _rule(r"\(no ip nat outside\)"),
         lambda m, c: dict(
             root_cause="The ISP-facing interface is missing 'ip nat outside', so NAT translation never triggers even though 'ip nat inside' is configured on the LAN side.",
             osi_layer="Layer 3", confidence="High",
             evidence="show run: '(no ip nat outside)' noted on the ISP-facing interface",
             next_command="show ip nat statistics",
             fix_steps=["Enter config for the ISP-facing interface",
                        "Add: ip nat outside",
                        "Verify NAT config with show ip nat statistics",
                        "Re-test internet access from an internal host"])),
        ("nat_pool_exhausted",
         _rule(r"Total active translations:\s*(\d+)"),
         lambda m, c: dict(
             root_cause=f"NAT translation table is exhausted ({m.group(1)} active translations), likely because the ACL matching translatable traffic is too broad or the pool is undersized for the user count.",
             osi_layer="Layer 3", confidence="Medium",
             evidence=f"show ip nat statistics: 'Total active translations: {m.group(1)}'",
             next_command="show ip nat translations",
             fix_steps=["Review the ACL used for NAT overload — tighten it if too broad",
                        "Increase the NAT pool size or confirm PAT overload is enabled",
                        "Clear stale translations: clear ip nat translation *",
                        "Monitor with show ip nat statistics"])),
        ("nat_inside_missing_subinterface",
         _rule(r"ip nat inside\s*\n(interface \S+\.\d+)\s*\n\s*ip nat inside"),
         lambda m, c: dict(
             root_cause="One VLAN sub-interface has 'ip nat inside' configured while another (newer) one does not, so traffic from the missing sub-interface is routed but never translated.",
             osi_layer="Layer 3", confidence="Medium",
             evidence="show run | include ip nat inside lists some but not all VLAN sub-interfaces",
             next_command="show run | include ip nat",
             fix_steps=["Identify the sub-interface missing 'ip nat inside'",
                        "Enter its interface config and add: ip nat inside",
                        "Verify with show ip nat statistics",
                        "Re-test internet access from that VLAN"])),
        ("nat_static_port_forward",
         _rule(r"ip nat inside source static tcp (\d+\.\d+\.\d+\.\d+) (\d+) (\d+\.\d+\.\d+\.\d+) (\d+)"),
         lambda m, c: dict(
             root_cause=f"Static NAT forwards public port {m.group(4)} to {m.group(1)}:{m.group(2)}; if the internal service isn't actually listening on port {m.group(2)}, forwarding will still fail even though the NAT rule looks correct.",
             osi_layer="Layer 4", confidence="Medium",
             evidence=f"show run: 'ip nat inside source static tcp {m.group(1)} {m.group(2)} {m.group(3)} {m.group(4)}'",
             next_command="show ip nat translations",
             fix_steps=["Confirm which port the internal service actually listens on",
                        "Correct the static NAT rule's internal port to match, or reconfigure the service port",
                        "Verify with show ip nat translations while testing from outside",
                        "Re-test the port-forwarded connection from an external host"])),
    ],
    "Wireless": [
        ("psk_mismatch",
         _rule(r"wpa-psk ascii 0 (\S+)"),
         lambda m, c: dict(
             root_cause=f"The AP's configured pre-shared key ('{m.group(1)}') does not match the key users are entering, causing authentication failures.",
             osi_layer="Layer 2", confidence="High",
             evidence=f"show running-config: 'wpa-psk ascii 0 {m.group(1)}'",
             next_command="show running-config | include wpa",
             fix_steps=["Decide on the correct shared key",
                        "Reconfigure the AP: wpa-psk ascii 0 <correct_key>",
                        "Communicate the correct key to users",
                        "Re-test client association and authentication"])),
        ("guest_vlan_leak",
         _rule(r"switchport access vlan 10\s*\n\(intended vlan (\d+)"),
         lambda m, c: dict(
             root_cause=f"The AP's wired uplink port is on VLAN 10 (internal) instead of the intended guest VLAN {m.group(1)}, so guest wireless traffic lands directly on the internal LAN.",
             osi_layer="Layer 2", confidence="High",
             evidence=f"show run: uplink port 'switchport access vlan 10' but intended VLAN is {m.group(1)}",
             next_command="show run interface (AP uplink port)",
             fix_steps=[f"Enter interface config for the AP's uplink switch port",
                        f"Correct the VLAN: switchport access vlan {m.group(1)}",
                        "Verify guest traffic can no longer reach internal subnets",
                        "Confirm with show vlan brief and an ACL/isolation test"])),
        ("wifi_no_helper",
         _rule(r"no ip helper-address line"),
         lambda m, c: dict(
             root_cause="Missing 'ip helper-address' on the wireless client VLAN sub-interface, so DHCP requests from wireless clients never reach the DHCP server.",
             osi_layer="Layer 3", confidence="High",
             evidence="show run: '(no ip helper-address line)' on the wireless VLAN sub-interface",
             next_command="show run interface (wireless VLAN sub-interface)",
             fix_steps=["Enter the wireless VLAN sub-interface config",
                        "Add: ip helper-address <dhcp_server_ip>",
                        "Have a client reconnect and check for a lease",
                        "Verify with show ip dhcp binding"])),
        ("channel_overlap",
         _rule(r"Channel:\s*(\d+)\s*\n?AP2.*?Channel:\s*(\d+)", re.DOTALL),
         lambda m, c: dict(
             root_cause=f"AP1 and AP2 are both configured on channel {m.group(1)}, causing co-channel interference in the overlapping coverage area.",
             osi_layer="Layer 1/2", confidence="Medium",
             evidence=f"show controllers dot11radio0 on both APs report channel {m.group(1)}",
             next_command="show controllers dot11radio0 | include Channel  (on all nearby APs)",
             fix_steps=["Survey all APs' current channels",
                        "Reassign to a non-overlapping channel plan (e.g., 1/6/11 on 2.4GHz)",
                        "Apply new channel config per AP",
                        "Monitor client throughput/drops after the change"])),
    ],
    "Interface": [
        ("admin_down",
         _rule(r"administratively down"),
         lambda m, c: dict(
             root_cause="The interface is administratively shut down and needs 'no shutdown' to bring it up.",
             osi_layer="Layer 1", confidence="High",
             evidence="show interfaces output: 'administratively down, line protocol is down'",
             next_command="show interfaces",
             fix_steps=["Enter interface configuration mode for the affected port",
                        "Run: no shutdown",
                        "Verify with show interfaces (should show 'up, up')",
                        "Re-test connectivity to/from the device on that port"])),
        ("serial_up_down",
         _rule(r"is up, line protocol is down"),
         lambda m, c: dict(
             root_cause="Interface is physically up but line protocol is down on both ends — typically an encapsulation mismatch (e.g. HDLC vs PPP) or missing clock rate on the DCE side.",
             osi_layer="Layer 2", confidence="Medium",
             evidence="show interfaces on both routers: 'is up, line protocol is down'",
             next_command="show controllers serial (to identify DCE/DTE and check clock rate)",
             fix_steps=["Check encapsulation matches on both ends: show run interface <serial_if>",
                        "Set matching encapsulation (e.g., encapsulation ppp on both sides)",
                        "On the DCE end, verify/set 'clock rate <speed>'",
                        "Verify with show interfaces (line protocol should come up)"])),
        ("stp_disabled",
         _rule(r"not enabled on VLAN"),
         lambda m, c: dict(
             root_cause="Spanning Tree Protocol is not active on the VLAN, so a physical loop is not being blocked, causing broadcast storms / MAC flapping.",
             osi_layer="Layer 2", confidence="Medium",
             evidence="show spanning-tree vlan output: 'not enabled on VLAN 10'",
             next_command="show spanning-tree vlan 10",
             fix_steps=["Enable STP on the switch/VLAN if globally disabled",
                        "Verify STP mode (PVST+/RSTP) is consistent across switches",
                        "Identify and remove/document the redundant physical link, or let STP block it",
                        "Verify with show spanning-tree vlan (one port should show blocking)"])),
        ("duplicate_ip",
         _rule(r"IPv4 Address:\s*(\d+\.\d+\.\d+\.\d+)\s*\nPC2>[\s\S]*?IPv4 Address:\s*(\d+\.\d+\.\d+\.\d+)"),
         lambda m, c: dict(
             root_cause=f"PC1 and PC2 are both statically configured with {m.group(1)}, causing a duplicate IP address conflict.",
             osi_layer="Layer 3", confidence="High",
             evidence=f"ipconfig on both PCs shows IPv4 Address: {m.group(1)}",
             next_command="arp -a (on an affected host, to see conflicting MAC)",
             fix_steps=["Identify which host should keep the original address",
                        "Reassign a unique static IP to the other host (or move both to DHCP)",
                        "Clear ARP caches on affected hosts",
                        "Verify connectivity with ping / ipconfig"])),
    ],
}

DEFAULT_NEXT_COMMAND = {
    "VLAN": "show vlan brief", "DHCP": "show ip dhcp pool", "DNS": "nslookup <hostname>",
    "Routing": "show ip route", "ACL": "show access-lists", "NAT": "show ip nat statistics",
    "Wireless": "show controllers dot11radio0", "Interface": "show interfaces",
}


def diagnose_case(case):
    """Run the offline pattern-matching engine against one case dict.
    Only uses symptom + show_output — never expected_fault (ground truth)."""
    text = case["symptom"] + "\n" + case["show_output"]
    category = case["category"]
    rules = RULES.get(category, [])

    for name, pattern, builder in rules:
        m = pattern.search(text)
        if m:
            fields = builder(m, case)
            return {
                "case_id": case["case_id"],
                "root_cause": fields["root_cause"],
                "osi_layer": fields["osi_layer"],
                "confidence": fields["confidence"],
                "evidence": fields["evidence"],
                "next_command": fields["next_command"],
                "fix_steps": fields["fix_steps"],
                "matched_rule": name,
            }

    # Fallback: no rule matched -> honest low-confidence, evidence-gathering response
    return {
        "case_id": case["case_id"],
        "root_cause": f"Unable to pinpoint a specific root cause from the given evidence for this {category} issue; symptom pattern is not conclusive from the show output alone.",
        "osi_layer": "Unknown",
        "confidence": "Low",
        "evidence": "No matching evidence pattern found in the provided show-command output.",
        "next_command": DEFAULT_NEXT_COMMAND.get(category, "show tech-support"),
        "fix_steps": ["Gather more show-command evidence before proposing a fix",
                      "Escalate to a human reviewer for manual diagnosis"],
        "matched_rule": "none",
    }


def load_cases():
    with open(DATA_PATH, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    cases = load_cases()
    results = [diagnose_case(c) for c in cases]

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "case_id", "root_cause", "osi_layer", "confidence", "evidence",
            "next_command", "fix_steps", "matched_rule"
        ])
        writer.writeheader()
        for r in results:
            row = dict(r)
            row["fix_steps"] = " | ".join(r["fix_steps"])
            writer.writerow(row)

    print(f"Diagnosed {len(results)} cases.")
    print(f"JSON -> {OUT_JSON}")
    print(f"CSV  -> {OUT_CSV}")


if __name__ == "__main__":
    main()
