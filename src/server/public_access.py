"""Optional Public Access engine: OFF by default, CGNAT detection, Direct-first / Relay-fallback."""
import ipaddress
import json
import os
import secrets
import socket
import urllib.request
from typing import Any, Dict, Optional

from .config import PORT
from .db import now, q
from .e2ee import host_ecdsa_fingerprint, host_fingerprint
from .monitor import local_ip, vpn_status


def is_cgnat_ip(ip_str: str) -> bool:
    """Return True if ip_str is in RFC 6598 CGNAT (100.64.0.0/10) or RFC 1918 private space."""
    if not ip_str:
        return False
    try:
        addr = ipaddress.ip_address(ip_str)
        if isinstance(addr, ipaddress.IPv4Address):
            cgnat = ipaddress.ip_network("100.64.0.0/10")
            return addr in cgnat or addr.is_private
        return addr.is_private or addr.is_link_local
    except ValueError:
        return False


def detect_local_ipv6() -> str:
    try:
        s = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        s.connect(("2606:4700:4700::1111", 80))
        ip = s.getsockname()[0]
        s.close()
        if not ipaddress.ip_address(ip).is_link_local:
            return ip
    except Exception:
        pass
    return ""


def probe_public_ip(timeout: float = 2.5) -> Dict[str, Any]:
    """Detect public IPv4/IPv6 if network probe is permitted; safe offline fallback."""
    if os.environ.get("RDX_OFFLINE_TEST") == "1":
        return {"ipv4": "", "ipv6": "", "probe": "offline-test"}
    ipv4 = ""
    ipv6 = detect_local_ipv6()
    for url in ("https://api.ipify.org", "https://ifconfig.me/ip"):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "RemotelyDEX/2.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                cand = resp.read().decode("utf-8", errors="ignore").strip()
                ipaddress.ip_address(cand)
                ipv4 = cand
                break
        except Exception:
            continue
    return {"ipv4": ipv4, "ipv6": ipv6, "probe": "live" if (ipv4 or ipv6) else "unreachable"}


def diagnose_network(
    local_v4: Optional[str] = None,
    public_v4: Optional[str] = None,
    public_v6: Optional[str] = None,
    port_open: Optional[bool] = None,
    relay_configured: bool = False,
) -> Dict[str, Any]:
    """Evaluate NAT, CGNAT, IPv6, and recommend Direct vs. Relay strategy."""
    if local_v4 is None:
        local_v4 = local_ip()
    if public_v4 is None or public_v6 is None:
        probed = probe_public_ip()
        if public_v4 is None:
            public_v4 = probed["ipv4"]
        if public_v6 is None:
            public_v6 = probed["ipv6"]

    cgnat_likely = False
    reasons = []

    if local_v4:
        try:
            if ipaddress.ip_address(local_v4) in ipaddress.ip_network("100.64.0.0/10"):
                cgnat_likely = True
                reasons.append("Local interface is in CGNAT range (100.64.0.0/10).")
        except ValueError:
            pass

    if public_v4 and is_cgnat_ip(public_v4):
        cgnat_likely = True
        reasons.append("Reported WAN IPv4 is private/CGNAT; ISP is sharing IPv4 addresses.")

    if not public_v4 and not public_v6:
        reasons.append("No public IPv4 or IPv6 address was detected from this network.")

    if port_open is False:
        reasons.append(f"Incoming port {PORT} is not reachable from the internet (router NAT or ISP firewall).")

    if port_open is True and (public_v4 and not cgnat_likely):
        recommended = "direct_https"
        summary = (
            "Your network has a public IPv4 address and can accept incoming connections. "
            "Direct HTTPS access (with Dynamic DNS if your IP changes) is recommended for lowest latency."
        )
    elif public_v6 and port_open is True:
        recommended = "direct_ipv6"
        summary = (
            "Your network has a globally routable IPv6 address with incoming access open. "
            "Direct HTTPS over IPv6 works without IPv4 port forwarding."
        )
    elif relay_configured:
        recommended = "relay_e2ee"
        summary = (
            "Your network cannot accept direct incoming connections (CGNAT or closed router port). "
            "RemotelyDEX will use your configured End-to-End Encrypted Relay so no router port forwarding is needed."
        )
    else:
        recommended = "relay_needed"
        summary = (
            "Direct incoming connections are blocked (likely CGNAT or router NAT). "
            "To enable Public Access without opening router ports, configure a self-hosted or compatible E2EE Relay, "
            "or continue using Private VPN (Tailscale) which works through NAT automatically."
        )

    return {
        "local_ipv4": local_v4,
        "public_ipv4": public_v4,
        "public_ipv6": public_v6,
        "cgnat_likely": cgnat_likely,
        "port_open": port_open,
        "recommended_strategy": recommended,
        "summary": summary,
        "reasons": reasons,
        "vpn": vpn_status(),
    }


DDNS_PROVIDERS = [
    {
        "id": "none",
        "name": "None (Static IP or Relay)",
        "free": True,
        "notes": "Use when you have a static IP, custom domain, or Relay mode.",
    },
    {
        "id": "duckdns",
        "name": "DuckDNS",
        "free": True,
        "notes": "Free *.duckdns.org subdomains with simple HTTPS token updates. Subject to third-party uptime.",
    },
    {
        "id": "dynu",
        "name": "Dynu",
        "free": True,
        "notes": "Free dynamic DNS with IPv4/IPv6 support.",
    },
    {
        "id": "freedns",
        "name": "FreeDNS (afraid.org)",
        "free": True,
        "notes": "Community-run free dynamic DNS.",
    },
]


def get_public_access_state() -> Dict[str, Any]:
    row = q("SELECT * FROM public_access WHERE id=1").fetchone()
    enabled = bool(row["enabled"]) if row else False
    mode = row["mode"] if row else "auto"
    custom_domain = row["custom_domain"] if row else ""
    ddns_provider = row["ddns_provider"] if row else "none"
    ddns_domain = row["ddns_domain"] if row else ""
    relay_url = row["relay_url"] if row else ""
    relay_host_id = row["relay_host_id"] if row else ""

    fp = host_fingerprint()
    ecfp = host_ecdsa_fingerprint()
    public_url = ""
    public_url_pinned = ""
    active_method = "disabled"
    if enabled:
        if mode in ("direct", "auto") and (custom_domain or ddns_domain):
            dom = (custom_domain or ddns_domain).strip()
            if not dom.startswith(("http://", "https://")):
                dom = f"https://{dom}"
            public_url = dom.rstrip("/")
            public_url_pinned = public_url
            active_method = "direct_https"
        elif relay_url and relay_host_id:
            base = relay_url.strip().rstrip("/")
            public_url = f"{base}/r/{relay_host_id}"
            public_url_pinned = f"{public_url}#fp={fp}&ecfp={ecfp}"
            active_method = "relay_e2ee"

    try:
        last_diag = json.loads(row["last_status"] or "{}") if row else {}
    except Exception:
        last_diag = {}

    return {
        "enabled": enabled,
        "mode": mode,
        "active_method": active_method,
        "public_url": public_url,
        "public_url_pinned": public_url_pinned,
        "custom_domain": custom_domain,
        "ddns_provider": ddns_provider,
        "ddns_domain": ddns_domain,
        "ddns_has_token": bool(row["ddns_token"]) if row else False,
        "relay_url": relay_url,
        "relay_host_id": relay_host_id,
        "host_fingerprint": fp,
        "ecdsa_fingerprint": ecfp,
        "ddns_providers": DDNS_PROVIDERS,
        "last_check": row["last_check"] if row else 0,
        "diagnostics": last_diag,
        "honest_notes": [
            "Public Access is OFF by default and never affects Private VPN (Tailscale) access.",
            "A Public URL alone never grants access: full authentication (password + MFA/Passkey) is always required.",
            "Share the pinned #fp= URL so your browser verifies the host identity key against the relay.",
            "Direct HTTPS requires a TLS reverse proxy (such as Caddy or Nginx with Let's Encrypt) in front of RemotelyDEX.",
        ],
    }


def ensure_relay_identity() -> str:
    row = q("SELECT relay_host_id FROM public_access WHERE id=1").fetchone()
    if row and row["relay_host_id"]:
        return row["relay_host_id"]
    hid = "rdx-" + secrets.token_hex(12)
    sec = secrets.token_urlsafe(24)
    q("UPDATE public_access SET relay_host_id=?, relay_secret=? WHERE id=1", hid, sec)
    return hid


def update_public_access_config(data: Dict[str, Any]) -> Dict[str, Any]:
    row = q("SELECT * FROM public_access WHERE id=1").fetchone()
    enabled = 1 if data.get("enabled", bool(row["enabled"])) else 0
    mode = str(data.get("mode", row["mode"]))
    if mode not in ("auto", "direct", "relay"):
        mode = "auto"
    custom_domain = str(data.get("custom_domain", row["custom_domain"])).strip()[:253]
    ddns_provider = str(data.get("ddns_provider", row["ddns_provider"])).strip()[:32]
    ddns_domain = str(data.get("ddns_domain", row["ddns_domain"])).strip()[:253]
    ddns_token = str(data.get("ddns_token", row["ddns_token"])).strip()[:256]
    relay_url = str(data.get("relay_url", row["relay_url"])).strip()[:256]

    if relay_url and not row["relay_host_id"]:
        ensure_relay_identity()

    q(
        """UPDATE public_access
           SET enabled=?, mode=?, custom_domain=?, ddns_provider=?, ddns_domain=?, ddns_token=?, relay_url=?
           WHERE id=1""",
        enabled, mode, custom_domain, ddns_provider, ddns_domain, ddns_token, relay_url,
    )
    return get_public_access_state()


def update_ddns_record(provider: str, domain: str, token: str, ipv4: str) -> Dict[str, Any]:
    """Perform a Dynamic DNS update for supported free providers."""
    if not domain or not token:
        return {"ok": False, "error": "Domain and token are required"}
    if os.environ.get("RDX_OFFLINE_TEST") == "1":
        return {"ok": True, "provider": provider, "domain": domain, "simulated": True}
    if provider == "duckdns":
        sub = domain.replace(".duckdns.org", "").strip()
        url = f"https://www.duckdns.org/update?domains={sub}&token={token}&ip={ipv4}"
        try:
            with urllib.request.urlopen(url, timeout=8) as r:
                txt = r.read().decode("utf-8", errors="ignore").strip()
                return {"ok": txt.startswith("OK"), "response": txt}
        except Exception as e:
            return {"ok": False, "error": str(e)}
    return {"ok": False, "error": f"Automated update not supported for provider '{provider}'; update DNS manually."}
