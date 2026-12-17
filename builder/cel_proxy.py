# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""Proxy shim for the builder: HTTP(S)_PROXY / NO_PROXY (either case) -> the settings each tool understands.

  Gradle (incl. Chaquopy's Maven downloads)  systemProp.http(s).proxyHost/Port/User/Password/nonProxyHosts lines,
                                             appended to the *container's* rendered gradle.properties
  sdkmanager                                 --proxy=http --proxy_host=H --proxy_port=P
  pip (Chaquopy), urllib                     HTTP_PROXY/http_proxy, HTTPS_PROXY/https_proxy, NO_PROXY/no_proxy

Credentials (http://user:pass@host:port) go to Gradle only (sdkmanager has no proxy-auth option; pip and urllib read
them from the URL). Nothing that contains them is ever logged: use describe() / mask() for output.
"""
import re
from urllib.parse import unquote, urlsplit

NAMES = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY")


def _get(env, name):
    return env.get(name) or env.get(name.lower()) or ""


def mask(url):
    """http://user:pass@h:3128 -> http://***@h:3128"""
    return re.sub(r"//[^/@]*@", "//***@", url or "")


def parse(url):
    """Proxy URL -> dict(scheme, host, port, user, password) or None. No scheme = http."""
    url = (url or "").strip()
    if not url:
        return None
    if "://" not in url:
        url = "http://" + url
    u = urlsplit(url)
    if not u.hostname:
        return None
    scheme = (u.scheme or "http").lower()
    try:
        port = u.port
    except ValueError:
        return None
    if port is None:
        port = 443 if scheme == "https" else 80 if scheme == "http" else 1080
    return {"scheme": scheme, "host": u.hostname, "port": port,
            "user": unquote(u.username) if u.username else "", "password": unquote(u.password) if u.password else ""}


def no_proxy_list(env):
    return [x.strip() for x in _get(env, "NO_PROXY").split(",") if x.strip()]


def bypass(host, no_proxy):
    """curl/Python semantics: '*' = everything; 'example.com' and '.example.com' match it and its subdomains."""
    host = host.lower().rstrip(".")
    for e in no_proxy:
        e = e.lower().strip()
        if e == "*":
            return True
        if "/" in e:            # CIDR: only literal IPs could match; we only test names here
            continue
        e = e.lstrip("*").lstrip(".").split(":")[0]
        if e and (host == e or host.endswith("." + e)):
            return True
    return False


def load(env):
    """-> {"http": parsed|None, "https": parsed|None, "no_proxy": [...], "raw": {NAME: value}} (None if no proxy)."""
    raw = {n: _get(env, n) for n in NAMES}
    http, https = parse(raw["HTTP_PROXY"]), parse(raw["HTTPS_PROXY"])
    npl = no_proxy_list(env)
    if not (http or https) or "*" in npl:
        return None
    return {"http": http, "https": https, "no_proxy": npl, "raw": raw}


def java_non_proxy_hosts(no_proxy):
    """NO_PROXY list -> Java http.nonProxyHosts ('|'-separated, '*' wildcard at either end). CIDR entries are skipped
    (Java cannot express them). Returns (value, skipped)."""
    out, skipped = [], []
    for e in no_proxy:
        e = e.strip()
        if not e:
            continue
        if "/" in e:
            skipped.append(e)
            continue
        e = e.split(":")[0] if e.count(":") == 1 else e       # host:port -> host (not IPv6)
        if e.startswith("*."):
            e = e[1:]
        if e.startswith("."):
            base = e[1:]
            for x in (base, "*" + e):
                if x not in out:
                    out.append(x)
        elif e not in out:
            out.append(e)
    for x in ("localhost", "127.*", "[::1]"):          # Java's own defaults, which setting the property replaces
        if x not in out:
            out.append(x)
    return "|".join(out), skipped


def _prop_escape(v):
    out = []
    for ch in v.replace("\\", "\\\\"):
        out.append(ch if 0x20 <= ord(ch) < 0x7f else "\\u%04x" % ord(ch))
    s = "".join(out)
    return "\\" + s if s[:1] in (" ", "\t") else s


def gradle_properties(cfg):
    """Lines for gradle.properties (systemProp.* reach Gradle's build JVM, also when --no-daemon forks one)."""
    if not cfg:
        return []
    lines = ["# --- added by kahlali-build inside the container from your proxy variables (not in your project)"]
    auth = False
    for scheme in ("http", "https"):
        p = cfg[scheme] or cfg["http" if scheme == "https" else "https"]
        if not p:
            continue
        lines += ["systemProp.%s.proxyHost=%s" % (scheme, _prop_escape(p["host"])),
                  "systemProp.%s.proxyPort=%d" % (scheme, p["port"])]
        if p["user"]:
            auth = True
            lines += ["systemProp.%s.proxyUser=%s" % (scheme, _prop_escape(p["user"])),
                      "systemProp.%s.proxyPassword=%s" % (scheme, _prop_escape(p["password"]))]
    nph, _ = java_non_proxy_hosts(cfg["no_proxy"])
    lines.append("systemProp.http.nonProxyHosts=%s" % _prop_escape(nph))
    # https.nonProxyHosts does not exist in the JDK; http.nonProxyHosts covers both schemes.
    if auth:
        # The JDK disables Basic auth for HTTPS tunnelling (CONNECT) by default; a user/password proxy needs it.
        lines += ["systemProp.jdk.http.auth.tunneling.disabledSchemes=",
                  "systemProp.jdk.http.auth.proxying.disabledSchemes="]
    return lines


def sdkmanager_args(cfg, target="dl.google.com"):
    if not cfg or bypass(target, cfg["no_proxy"]):
        return []
    p = cfg["https"] or cfg["http"]
    return ["--proxy=http", "--proxy_host=%s" % p["host"], "--proxy_port=%d" % p["port"]]


def env_vars(env):
    """Both spellings of each variable, from whichever one is set (pip and urllib read either; some tools only one)."""
    out = {}
    for n in NAMES:
        v = _get(env, n)
        if v:
            out[n] = out[n.lower()] = v
    return out


def describe(cfg):
    """Masked one-line summary for the log."""
    if not cfg:
        return ""
    parts = []
    for n in ("HTTPS_PROXY", "HTTP_PROXY"):
        if cfg["raw"][n]:
            parts.append("%s=%s" % (n, mask(cfg["raw"][n])))
    if cfg["no_proxy"]:
        parts.append("NO_PROXY=" + ",".join(cfg["no_proxy"]))
    p = cfg["https"] or cfg["http"]
    notes = []
    if p["user"]:
        notes.append("credentials: Gradle/pip use them; sdkmanager cannot (needs a proxy that lets dl.google.com "
                     "through without a password)")
    _, skipped = java_non_proxy_hosts(cfg["no_proxy"])
    if skipped:
        notes.append("NO_PROXY CIDR entries not usable by Gradle: " + ",".join(skipped))
    return " ".join(parts) + ("" if not notes else " (" + "; ".join(notes) + ")")
