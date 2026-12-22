#!/usr/bin/env python3
"""Validasi ci/zap-rules.tsv: format benar dan rule keamanan inti tetap FAIL (tidak diam-diam diturunkan).
Pemakaian: python3 ci/check_zap_rules.py [ci/zap-rules.tsv]"""
import sys

MUST_FAIL = {"10020": "anti-clickjacking", "10021": "X-Content-Type-Options", "10035": "HSTS",
             "10038": "CSP", "10063": "Permissions-Policy", "10036": "Server version leak",
             "10010": "cookie HttpOnly", "10011": "cookie Secure"}
path = sys.argv[1] if len(sys.argv) > 1 else "ci/zap-rules.tsv"
rules, bad = {}, []
for n, line in enumerate(open(path, encoding="utf-8"), 1):
    if not line.strip() or line.startswith("#"):
        continue
    cols = line.rstrip("\n").split("\t")
    if len(cols) < 3 or not cols[0].isdigit() or cols[1] not in ("FAIL", "WARN", "IGNORE"):
        bad.append(f"baris {n}: format salah -> {line.strip()[:60]}")
    else:
        rules[cols[0]] = cols[1]
for rid, why in MUST_FAIL.items():
    if rules.get(rid) != "FAIL":
        bad.append(f"rule {rid} ({why}) harus FAIL, sekarang: {rules.get(rid, 'tidak ada')}")
fails = sum(v == "FAIL" for v in rules.values())
print(f"zap-rules: {len(rules)} rule, {fails} FAIL")
for b in bad:
    print("GAGAL:", b)
print("CEK ZAP-RULES:", "GAGAL" if bad else "LULUS")
sys.exit(1 if bad else 0)
