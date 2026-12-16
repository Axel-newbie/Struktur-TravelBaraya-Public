#!/usr/bin/env python3
"""Gerbang hasil Semgrep: gagal bila ada temuan severity ERROR; WARNING hanya dilaporkan.
Pemakaian: python3 ci/semgrep_gate.py reports/semgrep.json"""
import json, sys

data = json.load(open(sys.argv[1], encoding="utf-8"))
res = data.get("results", [])
errors = [r for r in res if r["extra"]["severity"] == "ERROR"]
warns = [r for r in res if r["extra"]["severity"] == "WARNING"]
for tag, items in (("ERROR", errors), ("WARNING", warns)):
    for r in items:
        print(f"[{tag}] {r['path']}:{r['start']['line']}  {r['check_id']}\n        {r['extra']['message'].strip()[:200]}")
print(f"\nSemgrep: {len(errors)} ERROR (memblokir), {len(warns)} WARNING (dilaporkan)")
print("Mengecualikan temuan yang sudah ditinjau: tambah `# nosemgrep: <rule-id>` + alasan pada baris tersebut.")
sys.exit(1 if errors else 0)
