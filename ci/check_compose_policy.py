#!/usr/bin/env python3
"""Policy-as-code: pastikan docker-compose.yml memenuhi invarian keamanan pada desain
(Bab 2.1 Arsitektur: 4 service proxy/api/db/secrets, non-root, read-only FS, cap_drop ALL,
batas CPU/RAM, jaringan backend internal, hanya proxy yang publish 443 dan 8443; REQ-01/02).

Pemakaian:
  python3 ci/check_compose_policy.py --file docker-compose.yml
  python3 ci/check_compose_policy.py --json compose.json     # hasil `docker compose config --format json`
  python3 ci/check_compose_policy.py --selftest              # uji aturan itu sendiri (TDD)
Exit code 1 bila ada FAIL. WARN tidak menggagalkan build.
"""
import argparse, copy, json, os, re, subprocess, sys

ALLOWED_PUBLISHED = {443, 8443}      # 443 staf (HTTPS), 8443 tracker (mTLS)
PUBLIC_SERVICE = "proxy"
# shortcut: image tanpa shell/wget/curl tidak bisa diberi healthcheck CMD-SHELL; upgrade bila memakai sidecar atau image lain
HEALTHCHECK_EXEMPT = {"loki": "image tanpa shell", "alloy": "image tanpa wget dan curl"}
REQUIRED_SERVICES = ("proxy", "api", "db")
CAP_ADD_ALLOW = {"proxy": {"NET_BIND_SERVICE"}}
SECRET_NAME = re.compile(r"(PASSWORD|PASSWD|SECRET|TOKEN|PRIVATE_KEY|API_KEY)$", re.I)


def _env(svc):
    e = svc.get("environment") or {}
    if isinstance(e, list):
        e = dict(x.split("=", 1) if "=" in x else (x, None) for x in e)
    return e


def _ports(svc):
    out = []
    for p in svc.get("ports") or []:
        if isinstance(p, dict):
            pub = p.get("published")
        else:  # "8443:8443" atau "127.0.0.1:443:8443"
            parts = str(p).split(":")
            pub = parts[-2] if len(parts) >= 2 else None
        try:
            out.append(int(str(pub).split("-")[0]))
        except (TypeError, ValueError):
            out.append(None)
    return out


def _hosts(svc):
    # shortcut: IPv6 pendek "[::1]:443:8443" terbaca tanpa host, jadi FAIL (aman); upgrade bila perlu IPv6
    out = []
    for p in svc.get("ports") or []:
        if isinstance(p, dict):
            out.append(p.get("host_ip"))
        else:
            parts = str(p).split(":")
            out.append(parts[0] if len(parts) == 3 else None)
    return out


def _nets(svc):
    n = svc.get("networks") or {}
    return set(n if isinstance(n, (list, dict)) else [])


def evaluate(cfg, cwd):
    res = []  # (level, rule, service, pesan)
    add = lambda lvl, rule, svc, msg: res.append((lvl, rule, svc, msg))
    services = cfg.get("services") or {}

    for name in REQUIRED_SERVICES:
        if name not in services:
            add("FAIL", "service-missing", name, f"service '{name}' wajib ada sesuai desain")

    for name, s in services.items():
        user = str(s.get("user") or "")
        if user == "" or user.split(":")[0] in ("0", "root"):
            add("FAIL", "non-root", name, "container harus berjalan non-root (set `user:` selain root/0)")
        if s.get("read_only") is not True:
            add("FAIL", "read-only-fs", name, "filesystem root harus read_only: true")
        if "ALL" not in {str(c).upper() for c in (s.get("cap_drop") or [])}:
            add("FAIL", "cap-drop-all", name, "cap_drop harus memuat ALL")
        extra = {str(c).upper() for c in (s.get("cap_add") or [])} - CAP_ADD_ALLOW.get(name, set())
        if extra:
            add("FAIL", "cap-add", name, f"cap_add tidak diizinkan: {sorted(extra)}")
        if s.get("privileged") is True:
            add("FAIL", "privileged", name, "privileged: true dilarang")
        if s.get("network_mode") == "host":
            add("FAIL", "host-network", name, "network_mode: host dilarang")
        for v in s.get("volumes") or []:
            src = v.get("source", "") if isinstance(v, dict) else str(v).split(":")[0]
            if "docker.sock" in str(src):
                add("FAIL", "docker-sock", name, "mount docker.sock dilarang (setara akses root host)")
        lim = ((s.get("deploy") or {}).get("resources") or {}).get("limits") or {}
        if not (s.get("cpus") or lim.get("cpus")) or not (s.get("mem_limit") or lim.get("memory")):
            add("FAIL", "resource-limits", name, "batas CPU dan RAM wajib (cpus + mem_limit)")
        if "no-new-privileges:true" not in [str(x).replace(" ", "") for x in (s.get("security_opt") or [])]:
            add("FAIL", "no-new-privileges", name, "wajib security_opt: no-new-privileges:true")
        if name not in HEALTHCHECK_EXEMPT and not (s.get("healthcheck") or {}).get("test"):
            add("WARN", "healthcheck", name, "tanpa healthcheck, `compose up --wait` tidak bermakna")
        img = s.get("image")
        if img and not s.get("build"):
            if ":" not in img.split("/")[-1].split("@")[0] and "@" not in img or img.endswith(":latest"):
                add("FAIL", "image-tag", name, f"image '{img}' harus bertag spesifik (bukan latest)")
            elif "@sha256:" not in img:
                add("WARN", "image-digest", name, f"image '{img}' sebaiknya dipin dengan digest")
        for k, v in _env(s).items():
            if SECRET_NAME.search(k) and not k.upper().endswith("_FILE") and v not in (None, "") \
                    and not str(v).startswith("/run/secrets/"):
                add("FAIL", "env-plaintext-secret", name, f"{k} berisi nilai literal; pakai {k}_FILE=/run/secrets/...")
        pubs = _ports(s)
        if pubs and name != PUBLIC_SERVICE:
            add("FAIL", "ports", name, "hanya service 'proxy' yang boleh publish port (REQ-02)")
        for p in pubs:
            if name == PUBLIC_SERVICE and p not in ALLOWED_PUBLISHED:
                add("FAIL", "ports", name, f"port publish {p} tidak diizinkan; hanya {sorted(ALLOWED_PUBLISHED)}")
        for h in _hosts(s):
            if h != "127.0.0.1":
                add("FAIL", "port-bind-loopback", name, f"port publish harus diikat ke 127.0.0.1 (ada: {h or 'semua antarmuka'})")

    px = services.get(PUBLIC_SERVICE, {})
    missing = ALLOWED_PUBLISHED - {p for p in _ports(px) if p}
    if px and missing:
        add("WARN", "ports", PUBLIC_SERVICE, f"port {sorted(missing)} belum dipublish oleh proxy")

    nets = cfg.get("networks") or {}
    if "backend" not in nets:
        add("FAIL", "net-backend-internal", "-", "network 'backend' tidak ditemukan")
    elif (nets["backend"] or {}).get("internal") is not True:
        add("FAIL", "net-backend-internal", "-", "network 'backend' harus internal: true (tanpa rute keluar)")
    if "db" in services and _nets(services["db"]) - {"backend"}:
        add("FAIL", "net-db-isolated", "db", "db hanya boleh terhubung ke network 'backend' (REQ-02)")
    if "db" in services and "backend" not in _nets(services["db"]):
        add("FAIL", "net-db-isolated", "db", "db harus berada di network 'backend'")
    if "proxy" in services and "backend" in _nets(services["proxy"]):
        add("FAIL", "net-proxy-not-backend", "proxy", "proxy tidak boleh menjangkau network 'backend'")
    if "api" in services and not {"frontend", "backend"} <= _nets(services["api"]):
        add("FAIL", "net-api-both", "api", "api harus berada di network 'frontend' dan 'backend'")

    for sname, s in (cfg.get("secrets") or {}).items():
        f = (s or {}).get("file")
        if f:
            ab = os.path.abspath(f)
            try:
                inside = os.path.commonpath([ab, cwd]) == cwd
            except ValueError:
                inside = False
            if inside:
                add("FAIL", "secret-file-in-repo", sname, f"file secret '{f}' berada di dalam repo; simpan di luar (mis. /opt/baraya/secrets)")
    return res


def render(res):
    for lvl, rule, svc, msg in res:
        print(f"[{lvl}] {rule:<22} {svc:<10} {msg}")
    fails = sum(1 for r in res if r[0] == "FAIL")
    warns = sum(1 for r in res if r[0] == "WARN")
    print(f"\nHasil: {fails} FAIL, {warns} WARN")
    return fails


def good_config():
    hard = {"user": "10001:10001", "read_only": True, "cap_drop": ["ALL"], "cpus": 0.5,
            "mem_limit": "268435456", "security_opt": ["no-new-privileges:true"],
            "healthcheck": {"test": ["CMD", "true"]}}
    return {
        "services": {
            "proxy": {**hard, "image": "nginx:1.27@sha256:" + "a" * 64, "cap_add": ["NET_BIND_SERVICE"],
                      "ports": [{"host_ip": "127.0.0.1", "published": "443", "target": 443},
                         {"host_ip": "127.0.0.1", "published": "8443", "target": 8443}],
                      "networks": {"frontend": None}},
            "api": {**hard, "build": {"context": "./api"}, "networks": {"frontend": None, "backend": None},
                    "environment": {"JWT_KEY_FILE": "/run/secrets/jwt_key", "LOG_LEVEL": "info"}},
            "db": {**hard, "image": "postgres:16.4@sha256:" + "b" * 64, "networks": {"backend": None},
                   "environment": {"POSTGRES_PASSWORD_FILE": "/run/secrets/db_password"}},
        },
        "networks": {"frontend": {}, "backend": {"internal": True}},
        "secrets": {"jwt_key": {"file": "/opt/baraya/secrets/jwt_key"}},
    }


def selftest():
    cwd = os.getcwd()
    base = evaluate(good_config(), cwd)
    ok = True
    if any(r[0] == "FAIL" for r in base):
        print("SELFTEST GAGAL: konfigurasi baik malah ditolak:", [r for r in base if r[0] == "FAIL"]); ok = False

    def mutate(fn):
        c = copy.deepcopy(good_config()); fn(c); return c
    cases = {
        "non-root":             lambda c: c["services"]["api"].pop("user"),
        "read-only-fs":         lambda c: c["services"]["api"].update(read_only=False),
        "cap-drop-all":         lambda c: c["services"]["api"].update(cap_drop=[]),
        "cap-add":              lambda c: c["services"]["api"].update(cap_add=["SYS_ADMIN"]),
        "privileged":           lambda c: c["services"]["api"].update(privileged=True),
        "docker-sock":          lambda c: c["services"]["api"].update(volumes=[{"source": "/var/run/docker.sock"}]),
        "resource-limits":      lambda c: c["services"]["db"].pop("mem_limit"),
        "ports":                lambda c: c["services"]["db"].update(ports=[{"published": "5432"}]),
        "port-bind-loopback":   lambda c: c["services"]["proxy"]["ports"][0].pop("host_ip"),
        "no-new-privileges":    lambda c: c["services"]["api"].pop("security_opt"),
        "net-backend-internal": lambda c: c["networks"]["backend"].update(internal=False),
        "net-db-isolated":      lambda c: c["services"]["db"].update(networks={"backend": None, "frontend": None}),
        "net-proxy-not-backend": lambda c: c["services"]["proxy"].update(networks={"frontend": None, "backend": None}),
        "env-plaintext-secret": lambda c: c["services"]["db"]["environment"].update(POSTGRES_PASSWORD="hunter2hunter2"),
        "secret-file-in-repo":  lambda c: c["secrets"].update(jwt_key={"file": os.path.join(cwd, "secrets", "jwt_key")}),
        "image-tag":            lambda c: c["services"]["db"].update(image="postgres:latest"),
        "service-missing":      lambda c: c["services"].pop("proxy"),
    }
    for rule, fn in cases.items():
        got = {r[1] for r in evaluate(mutate(fn), cwd) if r[0] == "FAIL"}
        if rule not in got:
            print(f"SELFTEST GAGAL: pelanggaran '{rule}' tidak terdeteksi (terdeteksi: {sorted(got)})"); ok = False
    print("SELFTEST POLICY: LULUS" if ok else "SELFTEST POLICY: GAGAL")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", default="docker-compose.yml")
    ap.add_argument("--json", help="pakai JSON hasil `docker compose config --format json`")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(selftest())
    if a.json:
        cfg = json.load(open(a.json))
    else:
        out = subprocess.run(["docker", "compose", "-f", a.file, "config", "--format", "json"],
                             capture_output=True, text=True)
        if out.returncode != 0:
            print(out.stderr, file=sys.stderr); sys.exit(2)
        cfg = json.loads(out.stdout)
    sys.exit(1 if render(evaluate(cfg, os.getcwd())) else 0)


if __name__ == "__main__":
    main()
