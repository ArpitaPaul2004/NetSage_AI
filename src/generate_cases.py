"""
generate_cases.py
------------------
Builds data/cases.csv containing >=30 realistic Cisco Packet Tracer
troubleshooting cases. Each case simulates a symptom report plus the kind
of "show" command evidence a junior engineer would collect, along with the
ground-truth fault used later to score the AI diagnosis engine and the
deterministic rule checker.

Run:  python src/generate_cases.py
"""

import csv
import os

OUT_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "cases.csv")

FIELDS = [
    "case_id", "category", "symptom", "topology_note", "show_output",
    "expected_fault", "osi_layer", "concept_tag", "severity"
]

CASES = [
    # ---------------- VLAN (4) ----------------
    dict(case_id="C001", category="VLAN",
         symptom="PC1 in VLAN 10 cannot ping PC2 in VLAN 10 on the same switch.",
         topology_note="PC1-Fa0/2, PC2-Fa0/4 on SW1, both meant to be VLAN 10.",
         show_output="SW1# show vlan brief\nVLAN Name    Status   Ports\n1  default    active   Fa0/1, Fa0/3\n10 STAFF      active   Fa0/2\n20 GUEST      active   Fa0/4",
         expected_fault="PC2's port (Fa0/4) is assigned to VLAN 20 instead of VLAN 10.",
         osi_layer="Layer 2", concept_tag="vlan_misassignment", severity="Medium"),
    dict(case_id="C002", category="VLAN",
         symptom="Trunk between SW1 and SW2 passes VLAN 10 traffic but not VLAN 20.",
         topology_note="SW1 Gi0/1 <-> SW2 Gi0/1 trunk link.",
         show_output="SW1# show interfaces trunk\nPort   Mode  Encapsulation Status   Native vlan\nGi0/1  on    802.1q        trunking 1\nPort   Vlans allowed on trunk\nGi0/1  1,10",
         expected_fault="VLAN 20 is not included in the allowed VLAN list on the trunk (switchport trunk allowed vlan).",
         osi_layer="Layer 2", concept_tag="trunk_allowed_vlan", severity="High"),
    dict(case_id="C003", category="VLAN",
         symptom="New VLAN 30 devices cannot reach each other even though they are on the same switch and same VLAN.",
         topology_note="SW1 access ports Fa0/5 and Fa0/6, both intended for VLAN 30.",
         show_output="SW1# show vlan brief\nVLAN Name  Status    Ports\n30 SALES    act/unsup Fa0/5, Fa0/6",
         expected_fault="VLAN 30 exists in the VLAN database but was never created/activated properly (act/unsup state) or was removed from vlan.dat, so ports are effectively inactive.",
         osi_layer="Layer 2", concept_tag="vlan_not_active", severity="Medium"),
    dict(case_id="C004", category="VLAN",
         symptom="PC in VLAN 10 gets an IP but cannot reach the VLAN 10 default gateway on the router-on-a-stick.",
         topology_note="R1 sub-interface Gi0/0.10 should handle VLAN 10.",
         show_output="R1# show ip interface brief\nInterface        IP-Address     Status   Protocol\nGigabitEthernet0/0.10  unassigned   up   up\nGigabitEthernet0/0.20  192.168.20.1 up   up",
         expected_fault="Sub-interface Gi0/0.10 has no IP address configured, so VLAN 10 has no functioning default gateway.",
         osi_layer="Layer 3", concept_tag="missing_subinterface_ip", severity="High"),

    # ---------------- DHCP (4) ----------------
    dict(case_id="C005", category="DHCP",
         symptom="PCs on VLAN 20 are not receiving IP addresses automatically (APIPA 169.254.x.x shown).",
         topology_note="DHCP server pool configured on R1 for VLAN 20 network 192.168.20.0/24.",
         show_output="R1# show ip dhcp pool\nPool VLAN20_POOL\n Network: 192.168.10.0 /24\n Lease time: 1 day",
         expected_fault="DHCP pool network (192.168.10.0/24) does not match the actual VLAN 20 subnet (192.168.20.0/24).",
         osi_layer="Layer 3", concept_tag="dhcp_pool_mismatch", severity="High"),
    dict(case_id="C006", category="DHCP",
         symptom="Clients on a remote VLAN across a router cannot get a DHCP address from the central DHCP server.",
         topology_note="DHCP server is on R1; clients are on VLAN 30 behind R2, no local DHCP server on that segment.",
         show_output="R2# show run interface gi0/0.30\ninterface GigabitEthernet0/0.30\n encapsulation dot1Q 30\n ip address 192.168.30.1 255.255.255.0",
         expected_fault="Missing 'ip helper-address' pointing to the DHCP server on the VLAN 30 sub-interface, so DHCP broadcasts never reach R1.",
         osi_layer="Layer 3", concept_tag="missing_ip_helper", severity="High"),
    dict(case_id="C007", category="DHCP",
         symptom="Only some PCs on VLAN 10 get IP addresses; others fail after working fine yesterday.",
         topology_note="DHCP pool for VLAN 10, /28 subnet, 14 usable hosts, 20 PCs on the VLAN.",
         show_output="R1# show ip dhcp pool VLAN10_POOL\n Network: 192.168.10.0 /28\n Leased addresses: 14\n Total addresses: 14",
         expected_fault="DHCP scope (/28, 14 usable hosts) is too small for 20 hosts on the VLAN - pool exhaustion.",
         osi_layer="Layer 3", concept_tag="dhcp_scope_exhausted", severity="Medium"),
    dict(case_id="C008", category="DHCP",
         symptom="PC gets an IP address from DHCP but the address is on the wrong subnet, cannot reach anything.",
         topology_note="Switchport for the PC was recently moved.",
         show_output="SW1# show interfaces status\nPort   Status  Vlan\nFa0/7  connected 20\nSW1# show run interface fa0/7\ninterface FastEthernet0/7\n switchport access vlan 20",
         expected_fault="Port was moved to VLAN 20 (a different subnet/DHCP scope) but the user still expects VLAN 10 connectivity - misassigned access VLAN.",
         osi_layer="Layer 2", concept_tag="vlan_misassignment", severity="Low"),

    # ---------------- DNS (4) ----------------
    dict(case_id="C009", category="DNS",
         symptom="Users can ping the web server by IP address but cannot browse to it by name.",
         topology_note="Internal DNS server 192.168.1.53 hosts intranet.local zone.",
         show_output="PC1> ipconfig /all\nDNS Servers: 192.168.1.53\nPC1> nslookup intranet.local\n*** Request timed out",
         expected_fault="DNS server is reachable in config but not responding/records missing - name resolution failure, not a routing problem.",
         osi_layer="Layer 7", concept_tag="dns_resolution_failure", severity="Medium"),
    dict(case_id="C010", category="DNS",
         symptom="PC cannot resolve any external names, but pings to 8.8.8.8 work fine.",
         topology_note="DHCP is supposed to hand out DNS server 192.168.1.53.",
         show_output="PC1> ipconfig /all\nIPv4 Address: 192.168.10.25\nDefault Gateway: 192.168.10.1\nDNS Servers: 0.0.0.0",
         expected_fault="DHCP pool is missing the 'dns-server' option, so clients receive no DNS server address.",
         osi_layer="Layer 7", concept_tag="dhcp_missing_dns_option", severity="Medium"),
    dict(case_id="C011", category="DNS",
         symptom="One department can resolve intranet.local but another department across a router cannot.",
         topology_note="ACL recently applied on R2 outbound interface toward the DNS server subnet.",
         show_output="R2# show access-lists\nExtended IP access list BLOCK_DEPT\n 10 deny udp any any eq 53\n 20 permit ip any any",
         expected_fault="Extended ACL is blocking UDP port 53 (DNS) traffic from that department toward the DNS server.",
         osi_layer="Layer 4", concept_tag="acl_blocks_dns", severity="High"),
    dict(case_id="C012", category="DNS",
         symptom="Web browsing is extremely slow to start but eventually loads; ping by IP is instant.",
         topology_note="Primary DNS server is down; secondary DNS server configured but far away.",
         show_output="PC1> ipconfig /all\nDNS Servers: 192.168.1.53, 8.8.8.8\nPC1> ping 192.168.1.53\nRequest timed out.",
         expected_fault="Primary DNS server (192.168.1.53) is unreachable, causing client to wait for timeout before falling back to secondary DNS.",
         osi_layer="Layer 7", concept_tag="dns_server_down", severity="Low"),

    # ---------------- Routing (4) ----------------
    dict(case_id="C013", category="Routing",
         symptom="PC gets an IP address, gateway ping works, but cannot reach a server in a different VLAN/subnet.",
         topology_note="R1 has interfaces for VLAN 10 and VLAN 30; static routing in use.",
         show_output="R1# show ip route\nC 192.168.10.0/24 is directly connected, Gi0/0.10\nC 192.168.20.0/24 is directly connected, Gi0/0.20",
         expected_fault="No route exists to the VLAN 30 (192.168.30.0/24) server subnet - missing static route or routing protocol not advertising it.",
         osi_layer="Layer 3", concept_tag="missing_route", severity="High"),
    dict(case_id="C014", category="Routing",
         symptom="Branch router cannot reach HQ LAN even though the WAN link between routers is up.",
         topology_note="OSPF configured between R1 (HQ) and R2 (Branch) over a serial link.",
         show_output="R2# show ip ospf neighbor\n(no output)\nR2# show ip protocols\nRouting Protocol is 'ospf 1'\n Networks: 10.0.0.0/30 area 0",
         expected_fault="HQ LAN network (192.168.1.0/24) was never added to the OSPF network statement on R1, so it is not advertised to R2.",
         osi_layer="Layer 3", concept_tag="ospf_missing_network", severity="High"),
    dict(case_id="C015", category="Routing",
         symptom="Static route configured but traffic to the remote subnet still fails; route not in the routing table.",
         topology_note="Static route configured on R1 pointing to next-hop 192.168.100.2.",
         show_output="R1# show ip route static\n(no static routes shown)\nR1# show run | include ip route\nip route 192.168.30.0 255.255.255.0 192.168.100.2",
         expected_fault="Next-hop 192.168.100.2 is not reachable/directly connected (no matching connected interface), so the static route fails the recursive lookup and is not installed.",
         osi_layer="Layer 3", concept_tag="unreachable_next_hop", severity="High"),
    dict(case_id="C016", category="Routing",
         symptom="Two subnets can reach each other, but neither can reach the internet through the edge router.",
         topology_note="R1 (edge) connects to ISP via Gi0/1; internal routing via OSPF.",
         show_output="R1# show ip route\nGateway of last resort is not set\nO 192.168.10.0/24 [110/2] via 10.0.0.2\nO 192.168.20.0/24 [110/2] via 10.0.0.2",
         expected_fault="No default route (ip route 0.0.0.0 0.0.0.0) or default-originate is configured on the edge router, so there is no gateway of last resort to the internet.",
         osi_layer="Layer 3", concept_tag="missing_default_route", severity="Medium"),

    # ---------------- ACL (4) ----------------
    dict(case_id="C017", category="ACL",
         symptom="PC gets an IP address, gateway ping works, but cannot reach the server in VLAN 30. Suspected ACL.",
         topology_note="R1 Gi0/0.30 has an inbound ACL applied.",
         show_output="R1# show access-lists\nExtended IP access list VLAN30_IN\n 10 deny ip 192.168.10.0 0.0.0.255 any\n 20 permit ip any any\nR1# show ip interface gi0/0.30\n Inbound access list is VLAN30_IN",
         expected_fault="ACL VLAN30_IN explicitly denies all traffic from the 192.168.10.0/24 subnet before the permit-any statement is reached.",
         osi_layer="Layer 3/4", concept_tag="acl_deny_block", severity="High"),
    dict(case_id="C018", category="ACL",
         symptom="Telnet to R2 from the admin PC fails with 'connection refused', but ping to R2 works.",
         topology_note="VTY lines on R2 protected by an access-class ACL.",
         show_output="R2# show run | section line vty\nline vty 0 4\n access-class 10 in\n login local\nR2# show access-lists 10\nStandard IP access list 10\n 10 permit 192.168.99.5",
         expected_fault="access-class 10 only permits host 192.168.99.5; the admin PC's actual address is not in the ACL, so Telnet (TCP 23) is refused.",
         osi_layer="Layer 4", concept_tag="acl_vty_block", severity="Medium"),
    dict(case_id="C019", category="ACL",
         symptom="Server can be pinged but a web application on TCP 8080 is unreachable from client VLAN.",
         topology_note="ACL applied outbound on R1 toward the server VLAN.",
         show_output="R1# show access-lists SERVER_OUT\nExtended IP access list SERVER_OUT\n 10 permit tcp any any eq 80\n 20 permit tcp any any eq 443\n 30 deny ip any any",
         expected_fault="ACL only permits TCP 80/443; TCP 8080 is not explicitly permitted and hits the implicit/explicit deny-any at the end.",
         osi_layer="Layer 4", concept_tag="acl_missing_port", severity="Medium"),
    dict(case_id="C020", category="ACL",
         symptom="After applying a new security ACL, ALL traffic through R1 stopped, including previously working flows.",
         topology_note="ACL applied to Gi0/0 inbound as part of a hardening exercise.",
         show_output="R1# show access-lists\nExtended IP access list HARDEN\n 10 deny tcp any any eq 23\n 20 deny udp any any eq 161",
         expected_fault="ACL HARDEN has no trailing 'permit ip any any', so it falls through to the implicit deny-all and blocks everything, not just Telnet/SNMP.",
         osi_layer="Layer 3/4", concept_tag="acl_implicit_deny", severity="High"),

    # ---------------- NAT (4) ----------------
    dict(case_id="C021", category="NAT",
         symptom="Internal PCs cannot browse the internet even though the router has a valid default route to the ISP.",
         topology_note="R1 configured with NAT overload (PAT) toward the ISP interface.",
         show_output="R1# show run | include ip nat\ninterface GigabitEthernet0/0\n ip nat inside\ninterface GigabitEthernet0/1\n(no ip nat outside)",
         expected_fault="'ip nat outside' is missing on the ISP-facing interface (Gi0/1), so NAT translation never triggers.",
         osi_layer="Layer 3", concept_tag="nat_outside_missing", severity="High"),
    dict(case_id="C022", category="NAT",
         symptom="Internet works for a while then stops for all internal users; router log shows NAT table full.",
         topology_note="PAT overload configured with a small NAT pool.",
         show_output="R1# show ip nat translations | include tcp\n(200+ entries shown, pool exhausted)\nR1# show ip nat statistics\nTotal active translations: 512 (512 dynamic)",
         expected_fault="NAT overload pool/translation table is exhausted because the access-list matching 'interesting traffic' is too broad or the pool is undersized.",
         osi_layer="Layer 3", concept_tag="nat_pool_exhausted", severity="Medium"),
    dict(case_id="C023", category="NAT",
         symptom="Outside users cannot reach the internal web server via the public IP (port forwarding).",
         topology_note="Static NAT/PAT rule intended to forward public:8080 to server:80.",
         show_output="R1# show run | include ip nat inside source\nip nat inside source static tcp 192.168.1.10 80 203.0.113.5 8080",
         expected_fault="Static NAT rule maps internal port 80 correctly, but the internal web server is actually listening on port 8000, not 80 - port mismatch between NAT rule and service.",
         osi_layer="Layer 4", concept_tag="nat_port_mismatch", severity="Medium"),
    dict(case_id="C024", category="NAT",
         symptom="Some internal hosts can reach the internet, others (in a newer VLAN) cannot, though routing looks fine.",
         topology_note="NAT inside interfaces configured per-VLAN sub-interface.",
         show_output="R1# show run | include ip nat inside\ninterface GigabitEthernet0/0.10\n ip nat inside\ninterface GigabitEthernet0/0.20\n ip nat inside",
         expected_fault="Newer VLAN 30 sub-interface (Gi0/0.30) is missing the 'ip nat inside' command, so its traffic is routed but never translated.",
         osi_layer="Layer 3", concept_tag="nat_inside_missing_subinterface", severity="High"),

    # ---------------- Wireless (4) ----------------
    dict(case_id="C025", category="Wireless",
         symptom="Laptop can see the SSID 'CORP-WIFI' but authentication fails every time.",
         topology_note="WLC/AP configured with WPA2-PSK.",
         show_output="AP1# show running-config | include wpa\n wpa-psk ascii 0 wrongkey123\nUser entered: CorpWifi2024!",
         expected_fault="Pre-shared key configured on the AP does not match the key being distributed to/entered by users.",
         osi_layer="Layer 2", concept_tag="wifi_psk_mismatch", severity="Low"),
    dict(case_id="C026", category="Wireless",
         symptom="Guest Wi-Fi users can reach the internal file server, which should be blocked for guests.",
         topology_note="Guest SSID mapped to VLAN 40; internal server on VLAN 10.",
         show_output="AP1# show run interface wlan-gig0\n switchport access vlan 10\n(intended vlan 40 for guest ssid)",
         expected_fault="AP's wired uplink port is mapped to VLAN 10 instead of the guest VLAN 40, so guest traffic lands on the internal LAN - guest isolation failure/security issue.",
         osi_layer="Layer 2", concept_tag="wifi_guest_isolation_failure", severity="High"),
    dict(case_id="C027", category="Wireless",
         symptom="Wireless clients connect and authenticate but never receive an IP address.",
         topology_note="Guest VLAN 40 DHCP relay expected on the AP's upstream router.",
         show_output="R1# show run interface gi0/0.40\ninterface GigabitEthernet0/0.40\n encapsulation dot1Q 40\n ip address 192.168.40.1 255.255.255.0\n(no ip helper-address line)",
         expected_fault="Missing 'ip helper-address' on the VLAN 40 sub-interface, so DHCP discover broadcasts from wireless clients never reach the DHCP server.",
         osi_layer="Layer 3", concept_tag="missing_ip_helper", severity="High"),
    dict(case_id="C028", category="Wireless",
         symptom="Wi-Fi signal shows full bars but throughput is extremely poor and connections drop constantly.",
         topology_note="Two APs configured on overlapping coverage using the same channel.",
         show_output="AP1# show controllers dot11radio0 | include Channel\n Channel: 6\nAP2# show controllers dot11radio0 | include Channel\n Channel: 6",
         expected_fault="Co-channel interference - AP1 and AP2 are configured on the same RF channel (6) in overlapping coverage areas.",
         osi_layer="Layer 1/2", concept_tag="wifi_channel_overlap", severity="Medium"),

    # ---------------- Interface (4) ----------------
    dict(case_id="C029", category="Interface",
         symptom="PC connected to switch port shows 'no cable / link down' even though the cable is confirmed good.",
         topology_note="SW1 Fa0/8 patched to PC1.",
         show_output="SW1# show interfaces fa0/8\nFastEthernet0/8 is administratively down, line protocol is down",
         expected_fault="Port Fa0/8 is administratively shut down (needs 'no shutdown').",
         osi_layer="Layer 1", concept_tag="interface_admin_down", severity="Low"),
    dict(case_id="C030", category="Interface",
         symptom="Router-to-router serial link is up/up on one side but down on the other, no traffic passes.",
         topology_note="R1 and R2 connected via serial DCE/DTE cable.",
         show_output="R1# show interfaces s0/0/0\nSerial0/0/0 is up, line protocol is down\nR2# show interfaces s0/0/0\nSerial0/0/0 is up, line protocol is down",
         expected_fault="Encapsulation or clock rate mismatch between the two serial interfaces (e.g., HDLC vs PPP, or missing 'clock rate' on the DCE side).",
         osi_layer="Layer 2", concept_tag="serial_encap_mismatch", severity="High"),
    dict(case_id="C031", category="Interface",
         symptom="Two hosts on the same switch occasionally lose connectivity and event log shows MAC flapping.",
         topology_note="PC accidentally connected to two switch ports creating a loop; STP should block one.",
         show_output="SW1# show spanning-tree vlan 10\n%SPANTREE-2-BLOCK: not enabled on VLAN 10\nSW1# show interfaces status\nFa0/9  connected  10\nFa0/10 connected  10 (looped back to Fa0/9)",
         expected_fault="Spanning Tree Protocol is not enabled/running on VLAN 10, so a physical loop is not being blocked, causing broadcast storms and MAC flapping.",
         osi_layer="Layer 2", concept_tag="stp_disabled_loop", severity="High"),
    dict(case_id="C032", category="Interface",
         symptom="Duplicate IP address warning pops up on PC2; both PC1 and PC2 report intermittent connectivity.",
         topology_note="Static IP addressing used in the lab instead of DHCP.",
         show_output="PC1> ipconfig\nIPv4 Address: 192.168.10.50\nPC2> ipconfig\nIPv4 Address: 192.168.10.50",
         expected_fault="PC1 and PC2 are statically configured with the same IP address (192.168.10.50) - duplicate IP conflict.",
         osi_layer="Layer 3", concept_tag="duplicate_ip", severity="Medium"),
]

def main():
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for row in CASES:
            writer.writerow(row)
    print(f"Wrote {len(CASES)} cases to {OUT_PATH}")

if __name__ == "__main__":
    main()
