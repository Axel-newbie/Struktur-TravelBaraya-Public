#!/usr/bin/env python3
"""Suite uji keamanan perangkat IoT (skenario normal + serangan) terhadap ingest telemetri.

Tanpa --target: menyalakan mock_ingest.py (state baru untuk tiap skenario), menjalankan semua skenario,
dan memeriksa (a) kode respons, (b) event keamanan yang ditulis server (alur menuju proses 5.0).
Dengan --target host:port: menguji server SUNGGUHAN (Nginx 8443 + api); skenario yang butuh state bersih
dilewati, dan --lenient menerima kode 4xx apa pun sebagai "ditolak".

  python3 run_scenarios.py                    # semua skenario terhadap mock
  python3 run_scenarios.py --only replay,teleport
  python3 run_scenarios.py --target 192.168.1.10:8443 --lenient
Exit code 1 bila ada skenario yang gagal (dipakai sebagai gerbang di CI).
"""
import argparse, json, os, random, select, socket, subprocess, sys, tempfile, time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tracker_sim as ts  # noqa: E402

TLS_REJECT = "tls_rejected"


class Walker:
    """Pembuat paket valid berurutan (+4,4 m per paket, tidak memicu aturan lompatan).
    State (posisi, seq, waktu) dipakai bersama antar-skenario supaya tetap kontinu bila server
    berumur panjang (mode --target); pada mock, state server selalu baru sehingga tidak berpengaruh."""
    shared = {"boot": "%08x" % random.getrandbits(32), "seq": 0, "lat": -6.9175, "lon": 107.6191, "t": 0.0}

    def __init__(self):
        self.__dict__ = Walker.shared

    def next(self, **over):
        self.seq += 1
        self.lat += 0.00004
        self.t = max(time.time(), self.t + 0.002)
        p = {"v": 1, "boot_id": self.boot, "seq": self.seq,
             "ts": ts.fmt_ts(datetime.fromtimestamp(self.t, timezone.utc)),
             "lat": round(self.lat, 6), "lon": self.lon, "spd_kmh": 30.0, "hdg": 90.0,
             "sats": 9, "hdop": 1.2, "fix": 1, "batt_pct": 90}
        p.update(over)
        return p


def iso(epoch):
    return ts.fmt_ts(datetime.fromtimestamp(epoch, timezone.utc))


class Ctx:
    def __init__(self, host, port, pki):
        self.host, self.port, self.pki = host, port, pki

    def client(self, device="BRY-TRK-0001", rogue=False, no_cert=False, tls12=False):
        d = os.path.join(self.pki, "rogue" if rogue else "devices")
        return ts.MtlsClient(self.host, self.port, os.path.join(self.pki, "ca", "ca.crt"),
                             None if no_cert else os.path.join(d, device + ".crt"),
                             None if no_cert else os.path.join(d, device + ".key"), tls12_only=tls12, timeout=10)

    @staticmethod
    def send(client, payload):
        body = payload if isinstance(payload, (bytes, bytearray)) else json.dumps(payload, separators=(",", ":")).encode()
        try:
            return client.post(body)[0]
        except ts.TransportError as e:
            return TLS_REJECT if e.kind in ("tls", "conn_closed") else f"error:{e.kind}"


# ------------------------------------------------------------------ skenario: kembalikan [(label, got, expected)]
def s_normal(c):
    cl, w = c.client(), Walker()
    return [(f"paket {i + 1}", c.send(cl, w.next()), 202) for i in range(5)]

def s_replay(c):
    cl, w = c.client(), Walker()
    a, b = w.next(), w.next()
    return [("paket 1", c.send(cl, a), 202), ("paket 2", c.send(cl, b), 202), ("kirim ulang paket 2", c.send(cl, b), 409)]

def s_old_seq(c):
    cl, w = c.client(), Walker()
    return [("seq=5", c.send(cl, w.next(seq=5)), 202), ("seq=3 (lebih lama)", c.send(cl, w.next(seq=3)), 409)]

def s_teleport(c):
    cl, w = c.client(), Walker()
    ok = c.send(cl, w.next())
    p = w.next(); p["lat"] = round(p["lat"] + 4.0, 6)  # ~444 km dalam hitungan milidetik
    return [("posisi awal", ok, 202), ("lompat +4 derajat lintang", c.send(cl, p), 422)]

def s_out_of_range(c):
    return [("lat=123.4", c.send(c.client(), Walker().next(lat=123.4)), 400)]

def s_outside_area(c):
    return [("koordinat Paris", c.send(c.client(), Walker().next(lat=48.8566, lon=2.3522)), 422)]

def s_stale_ts(c):
    return [("ts 10 menit lalu tanpa buf", c.send(c.client(), Walker().next(ts=iso(time.time() - 600))), 422)]

def s_future_ts(c):
    return [("ts +1 jam", c.send(c.client(), Walker().next(ts=iso(time.time() + 3600))), 422)]

def s_buffered_ok(c):
    cl, w = c.client(), Walker()
    old = w.next(ts=iso(time.time() - 600), buf=True)
    return [("paket tertahan 10 menit (buf=true)", c.send(cl, old), 202), ("paket live berikutnya", c.send(cl, w.next()), 202)]

def s_id_spoof(c):
    cl, w = c.client("BRY-TRK-0001"), Walker()
    return [("payload mengaku BRY-TRK-0002", c.send(cl, w.next(device_id="BRY-TRK-0002")), 403),
            ("payload device_id sama dgn sertifikat", c.send(cl, w.next(device_id="BRY-TRK-0001")), 202)]

def s_bad_schema(c):
    cl, w = c.client(), Walker()
    miss = w.next(); miss.pop("lat")
    return [("field wajib hilang", c.send(cl, miss), 400),
            ("field tak dikenal", c.send(cl, w.next(admin=True)), 400),
            ("lat bertipe string", c.send(cl, w.next(lat="-6.9")), 400),
            ("bukan JSON", c.send(cl, b"{not json"), 400)]

def s_oversized(c):
    return [("body ~20 KB", c.send(c.client(), Walker().next(pad="x" * 20000)), {413, TLS_REJECT})]

def s_flood(c):
    cl, w = c.client(), Walker()
    got = [c.send(cl, w.next()) for _ in range(80)]
    acc, lim = got.count(202), got.count(429)
    other = [g for g in got if g not in (202, 429, 422)]
    return [("diterima (>=5)", acc >= 5, True), ("ada 429 (rate limit aktif)", lim >= 1, True), ("tanpa respons lain", not other, True)]

def s_revoked(c):
    return [("sertifikat dicabut (0003)", c.send(c.client("BRY-TRK-0003"), Walker().next()), 401)]

def s_unregistered(c):
    return [("sertifikat sah tapi tak terdaftar (0004)", c.send(c.client("BRY-TRK-0004"), Walker().next()), 401)]

def s_no_cert(c):
    return [("tanpa sertifikat klien", c.send(c.client(no_cert=True), Walker().next()), TLS_REJECT)]

def s_wrong_ca(c):
    return [("sertifikat CN sah dari CA penyerang", c.send(c.client("BRY-TRK-0001", rogue=True), Walker().next()), TLS_REJECT)]

def s_tls12(c):
    return [("klien dipaksa TLS 1.2", c.send(c.client(tls12=True), Walker().next()), TLS_REJECT)]

def _trip(c, **kw):
    cfg = ts.default_config(host=c.host, port=c.port, pki=c.pki, quiet=True, latency_ms=(0, 0), seed=7, **kw)
    return ts.run_trip(cfg, out=open(os.devnull, "w"))

def s_fw_smoke(c):
    s = _trip(c, duration=5, interval_moving=0.6, interval_idle=0.6, drain_s=6)
    return [("paket terkirim >= 6", s.get("sent", 0) >= 6, True), ("antrean kosong", s.get("pending", 1) == 0, True),
            ("tidak ada yang ditolak server", s.get("dropped_rejected", 0) == 0, True)]

def s_fw_outage(c):
    s = _trip(c, duration=6, interval_moving=0.5, interval_idle=0.5, forced_outages=[(0.8, 3.8)], buffered_after_s=1.0, drain_s=10)
    return [("ada paket terkirim via store-and-forward", s.get("sent_buffered", 0) >= 1, True),
            ("antrean kosong setelah modem pulih", s.get("pending", 1) == 0, True),
            ("tidak ada yang ditolak server", s.get("dropped_rejected", 0) == 0, True)]

# nama: (fungsi, 'fresh' bila butuh state server bersih (dilewati di mode --target), token event, threat terkait)
SCENARIOS = {
    "normal":            (s_normal, True, [], "baseline"),
    "replay":            (s_replay, True, ["replay_or_duplicate"], "#57, #234, [ID-2]"),
    "old_seq":           (s_old_seq, "fresh", ["replay_or_duplicate"], "#57"),
    "teleport":          (s_teleport, True, ["implausible_jump"], "#234 (Open), #57"),
    "out_of_range":      (s_out_of_range, True, ["out_of_range"], "#116, #238"),
    "outside_area":      (s_outside_area, True, ["outside_service_area"], "#234"),
    "stale_ts":          (s_stale_ts, True, ["timestamp_out_of_window"], "#57, #234"),
    "future_ts":         (s_future_ts, True, ["timestamp_out_of_window"], "#57"),
    "buffered_ok":       (s_buffered_ok, "fresh", [], "store-and-forward (positif)"),
    "id_spoof":          (s_id_spoof, True, ["device_id_mismatch"], "#233, #259"),
    "bad_schema":        (s_bad_schema, True, ["schema"], "#116, #238"),
    "oversized":         (s_oversized, True, ["payload_too_large"], "#237"),
    "flood":             (s_flood, True, ["rate_limited"], "#27, #60, #106, #255, [ID-5]"),
    "revoked_cert":      (s_revoked, True, ["revoked"], "#228, #256, #245"),
    "unregistered_cert": (s_unregistered, True, ["unregistered"], "#228, #56"),
    "no_client_cert":    (s_no_cert, True, ["tls_handshake"], "[ID-10] #10/#37/#217, #56"),
    "wrong_ca":          (s_wrong_ca, True, ["tls_handshake"], "[ID-10], #227"),
    "tls12_downgrade":   (s_tls12, True, ["tls_handshake"], "#228, [ID-2]"),
    "firmware_smoke":    (s_fw_smoke, "fresh", [], "integrasi firmware end-to-end"),
    "firmware_outage":   (s_fw_outage, "fresh", [], "store-and-forward 4G"),
}


def matches(got, exp, lenient):
    if isinstance(exp, (set, frozenset)):
        return any(matches(got, e, lenient) for e in exp)
    if lenient and isinstance(exp, int) and 400 <= exp < 500:
        return (isinstance(got, int) and 400 <= got < 500) or got == TLS_REJECT
    return got == exp


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Mock:
    def __init__(self, pki, tmp):
        self.port, self.events, self.data = free_port(), os.path.join(tmp, "events.jsonl"), os.path.join(tmp, "telemetry.jsonl")
        self.p = subprocess.Popen([sys.executable, os.path.join(HERE, "mock_ingest.py"), "--port", str(self.port), "--pki", pki,
                                   "--events", self.events, "--data", self.data],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        r, _, _ = select.select([self.p.stdout], [], [], 8)
        if not r or "READY" not in self.p.stdout.readline():
            self.p.kill(); raise SystemExit("mock_ingest gagal start")

    def stop(self):
        self.p.terminate()
        try:
            self.p.wait(3)
        except subprocess.TimeoutExpired:
            self.p.kill()

    def events_text(self):
        time.sleep(0.4)
        return open(self.events, encoding="utf-8").read() if os.path.exists(self.events) else ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pki", default=os.path.join(HERE, "pki", "out"))
    ap.add_argument("--only", help="daftar skenario dipisah koma")
    ap.add_argument("--target", help="host:port server sungguhan (lewati mock)")
    ap.add_argument("--lenient", action="store_true")
    ap.add_argument("--pace", type=float, default=3.0, help="jeda antar-skenario (detik) pada --target agar token rate-limit pulih")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.list:
        for k, v in SCENARIOS.items():
            print(f"{k:<18} threat: {v[3]}")
        return 0
    if not os.path.exists(os.path.join(a.pki, "ca", "ca.crt")):
        sys.exit("PKI belum ada: jalankan `bash pki/gen_pki.sh` dulu")
    names = a.only.split(",") if a.only else list(SCENARIOS)
    if a.target and "flood" in names:  # flood menguras token rate-limit; jalankan paling akhir
        names = [n for n in names if n != "flood"] + ["flood"]
    unknown = [n for n in names if n not in SCENARIOS]
    if unknown:
        sys.exit(f"skenario tidak dikenal: {unknown}")
    failed = skipped = 0
    for n in names:
        fn, fresh, tokens, threat = SCENARIOS[n]
        if a.target and fresh == "fresh":
            print(f"SKIP  {n:<18} (butuh state server bersih; jalankan tanpa --target)")
            skipped += 1
            continue
        mock = None
        tmp = tempfile.mkdtemp(prefix="baraya-sim-")
        try:
            if a.target:
                host, port = a.target.rsplit(":", 1)
                ctx = Ctx(host, int(port), a.pki)
            else:
                mock = Mock(a.pki, tmp)
                ctx = Ctx("127.0.0.1", mock.port, a.pki)
            obs = fn(ctx)
            results = [(lbl, got, exp, matches(got, exp, a.lenient)) for lbl, got, exp in obs]
            if mock:
                text = mock.events_text()
                for t in tokens:
                    results.append((f"event keamanan '{t}' tercatat", t in text, True, t in text))
            bad = [r for r in results if not r[3]]
            failed += bool(bad)
            print(f"{'PASS' if not bad else 'FAIL'}  {n:<18} [{threat}]")
            for lbl, got, exp, ok in results:
                print(f"        {'ok ' if ok else 'XX '} {lbl}: dapat={got!r} harapan={exp!r}")
        finally:
            if mock:
                mock.stop()
            elif n != names[-1]:
                time.sleep(a.pace)
    ran = len(names) - skipped
    print(f"\n{ran - failed}/{ran} skenario lulus" + (f" ({skipped} dilewati)" if skipped else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
