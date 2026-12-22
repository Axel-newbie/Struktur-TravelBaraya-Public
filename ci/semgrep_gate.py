#!/usr/bin/env python3
"""Gerbang hasil Semgrep: gagal bila ada temuan severity ERROR; WARNING hanya dilaporkan.
Pemakaian:
  python3 ci/semgrep_gate.py reports/semgrep.json   # gerbang sungguhan
  python3 ci/semgrep_gate.py --selftest             # uji gerbang: harus merah untuk ERROR, hijau untuk WARNING/kosong"""
import json, sys


def evaluate(data):
    res = data.get("results", [])
    errors = [r for r in res if r["extra"]["severity"] == "ERROR"]
    warns = [r for r in res if r["extra"]["severity"] == "WARNING"]
    for tag, items in (("ERROR", errors), ("WARNING", warns)):
        for r in items:
            print(f"[{tag}] {r['path']}:{r['start']['line']}  {r['check_id']}\n        {r['extra']['message'].strip()[:200]}")
    print(f"\nSemgrep: {len(errors)} ERROR (memblokir), {len(warns)} WARNING (dilaporkan)")
    return 1 if errors else 0


def finding(sev):
    return {"check_id": "selftest.rule", "path": "demo.php", "start": {"line": 1},
            "extra": {"severity": sev, "message": "temuan buatan untuk selftest"}}


def selftest():
    cases = [("temuan ERROR  -> harus MERAH (exit 1)", [finding("ERROR")], 1),
             ("hanya WARNING -> harus HIJAU (exit 0)", [finding("WARNING")], 0),
             ("tanpa temuan  -> harus HIJAU (exit 0)", [], 0),
             ("ERROR+WARNING -> harus MERAH (exit 1)", [finding("WARNING"), finding("ERROR")], 1)]
    ok = True
    for name, results, want in cases:
        print(f"--- {name}")
        got = evaluate({"results": results})
        if got != want:
            print(f"GAGAL: exit {got}, seharusnya {want}")
            ok = False
    print("SELFTEST SEMGREP-GATE:", "LULUS" if ok else "GAGAL")
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        sys.exit(selftest())
    code = evaluate(json.load(open(sys.argv[1], encoding="utf-8")))
    print("Mengecualikan temuan yang sudah ditinjau: tambah `# nosemgrep: <rule-id>` + alasan pada baris tersebut.")
    sys.exit(code)
