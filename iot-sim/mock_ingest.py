#!/usr/bin/env python3
"""Implementasi acuan (mock) proses 3.1 + 3.2 untuk pengujian simulator.

  3.1 Autentikasi Perangkat (mTLS)  : TLS 1.3 saja, sertifikat klien WAJIB, identitas perangkat
                                       diambil dari SERTIFIKAT (bukan payload) lalu dicek ke registri D6.
  3.2 Validasi & Simpan Telemetri   : skema ketat, rentang koordinat, jendela timestamp, anti-replay,
                                       kewajaran lompatan posisi, batas ukuran, rate limit per perangkat.

Di produksi (desain Bab 2.1) mTLS diterminasi Nginx pada port 8443 dan sidik jari sertifikat diteruskan
ke api; mock ini menggabungkan keduanya agar simulator bisa diuji end-to-end tanpa Docker.
Event keamanan ditulis JSON-lines (mewakili alur 'Event Autentikasi Perangkat Gagal' dan
'Event Anomali Telemetri' menuju proses 5.0).
"""
import argparse, hashlib, json, math, os, re, ssl, sys, threading, time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 2048                    # byte; paket normal ~250 B
LIVE_WINDOW_S, BUFFERED_WINDOW_S, FUTURE_S = 120, 1800, 30
MAX_PLAUSIBLE_KMH = 220            # di atas ini = lompatan tidak wajar (bus travel)
BBOX = (-11.5, 6.5, 94.5, 141.5)   # lat_min, lat_max, lon_min, lon_max (wilayah layanan: Indonesia)
HANDSHAKE_TIMEOUT_S, IO_TIMEOUT_S = 5, 10
TS_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,3})?Z$")
ID_RE = re.compile(r"^[A-Za-z0-9-]{4,64}$")
SCHEMA = {  # nama: (tipe, wajib)
    "v": (int, True), "boot_id": (str, True), "seq": (int, True), "ts": (str, True),
    "lat": (float, True), "lon": (float, True), "spd_kmh": (float, True), "hdg": (float, True),
    "sats": (int, True), "hdop": (float, True), "fix": (int, True), "batt_pct": (int, True),
    "buf": (bool, False), "device_id": (str, False),
}


def haversine_m(a1, o1, a2, o2):
    r = 6371000.0
    p1, p2 = math.radians(a1), math.radians(a2)
    dp, dl = p2 - p1, math.radians(o2 - o1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


class Events:
    def __init__(self, path):
        self.path, self.lock = path, threading.Lock()

    def emit(self, event, **kw):
        rec = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "event": event, **kw}
        line = json.dumps(rec, ensure_ascii=False)
        with self.lock:
            print(line, file=sys.stderr, flush=True)
            if self.path:
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(line + "\n")


class Registry:  # D6 Registri Perangkat IoT
    def __init__(self, path):
        data = json.load(open(path, encoding="utf-8"))
        self.by_fp = {d["fingerprint_sha256"].lower(): d for d in data}

    def lookup(self, fp):
        return self.by_fp.get(fp)


class RateLimiter:  # token bucket per perangkat
    def __init__(self, rate, burst):
        self.rate, self.burst, self.b, self.lock = rate, burst, {}, threading.Lock()

    def allow(self, key):
        now = time.monotonic()
        with self.lock:
            tokens, last = self.b.get(key, (self.burst, now))
            tokens = min(self.burst, tokens + (now - last) * self.rate)
            if tokens < 1:
                self.b[key] = (tokens, now)
                return False
            self.b[key] = (tokens - 1, now)
            return True


class State:  # status terakhir per perangkat (anti-replay + lompatan)
    def __init__(self):
        self.last, self.lock = {}, threading.Lock()


def parse_ts(s):
    base = s[:-1]
    fmt = "%Y-%m-%dT%H:%M:%S.%f" if "." in base else "%Y-%m-%dT%H:%M:%S"
    return datetime.strptime(base, fmt).replace(tzinfo=timezone.utc).timestamp()


def validate(p, device_id, st, now):
    """Kembalikan (status_http, kode, detail) atau None bila lolos."""
    if not isinstance(p, dict):
        return 400, "schema", "body harus objek JSON"
    unknown = set(p) - set(SCHEMA)
    if unknown:
        return 400, "schema", f"field tak dikenal: {sorted(unknown)}"
    for k, (typ, req) in SCHEMA.items():
        if k not in p:
            if req:
                return 400, "schema", f"field wajib hilang: {k}"
            continue
        v = p[k]
        if typ is float:
            ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
        elif typ is int:
            ok = isinstance(v, int) and not isinstance(v, bool)
        else:
            ok = isinstance(v, typ)
        if not ok:
            return 400, "schema", f"tipe salah: {k}"
    if p["v"] != 1 or not ID_RE.match(p["boot_id"]) or not TS_RE.match(p["ts"]) or not 0 <= p["seq"] < 2**31:
        return 400, "schema", "nilai v/boot_id/ts/seq tidak valid"
    if "device_id" in p and p["device_id"] != device_id:
        return 403, "device_id_mismatch", "device_id payload != identitas pada sertifikat"
    if not (-90 <= p["lat"] <= 90 and -180 <= p["lon"] <= 180 and 0 <= p["spd_kmh"] <= 250
            and 0 <= p["hdg"] < 360 and 0 <= p["sats"] <= 64 and 0 <= p["hdop"] <= 99.9
            and 0 <= p["batt_pct"] <= 100 and p["fix"] in (0, 1, 2)):
        return 400, "out_of_range", "nilai di luar rentang yang diizinkan"
    if p["fix"] == 0:
        return 422, "no_gps_fix", "tidak ada fix GPS"
    if not (BBOX[0] <= p["lat"] <= BBOX[1] and BBOX[2] <= p["lon"] <= BBOX[3]):
        return 422, "outside_service_area", "koordinat di luar wilayah layanan"
    t = parse_ts(p["ts"])
    age = now - t
    if age > (BUFFERED_WINDOW_S if p.get("buf") else LIVE_WINDOW_S) or age < -FUTURE_S:
        return 422, "timestamp_out_of_window", f"umur paket {age:.0f}s di luar jendela"
    last = st.last.get(device_id)
    if last:
        if p["boot_id"] == last["boot_id"] and p["seq"] <= last["seq"]:
            return 409, "replay_or_duplicate", "seq tidak naik (replay/duplikat)"
        if t <= last["t"]:
            return 409, "non_monotonic_ts", "timestamp tidak maju"
        dist = haversine_m(last["lat"], last["lon"], p["lat"], p["lon"])
        kmh = dist / 1000 / ((t - last["t"]) / 3600)
        if dist > 100 and kmh > MAX_PLAUSIBLE_KMH:
            return 422, "implausible_jump", f"lompatan {dist/1000:.1f} km (~{kmh:.0f} km/jam)"
    return None


class TLSServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def get_request(self):  # handshake di thread handler, bukan thread accept (anti-slowloris)
        sock, addr = self.socket.accept()
        sock.settimeout(HANDSHAKE_TIMEOUT_S)
        return self.ctx.wrap_socket(sock, server_side=True, do_handshake_on_connect=False), addr

    def handle_error(self, request, client_address):  # senyap: kegagalan sudah dicatat sebagai event
        pass


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "baraya-mock"

    def log_message(self, *a):
        pass

    def setup(self):
        try:
            self.request.do_handshake()
        except (ssl.SSLError, OSError) as e:
            self.server.events.emit("device_auth_failed", flow="Event Autentikasi Perangkat Gagal",
                                    stage="tls_handshake", reason=type(e).__name__ + ": " + str(e)[:120],
                                    peer=self.client_address[0])
            raise
        self.request.settimeout(IO_TIMEOUT_S)
        super().setup()

    def _send(self, status, body, extra=None, close=False):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        if close:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        srv = self.server
        der = self.request.getpeercert(binary_form=True)
        cert = self.request.getpeercert()
        cn = next((v for rdn in cert.get("subject", ()) for k, v in rdn if k == "commonName"), None)
        fp = hashlib.sha256(der).hexdigest()
        entry = srv.registry.lookup(fp)
        if not entry or entry["status"] != "active" or entry["device_id"] != cn:
            reason = "unregistered" if not entry else ("revoked" if entry["status"] != "active" else "cn_mismatch")
            srv.events.emit("device_auth_failed", flow="Event Autentikasi Perangkat Gagal", stage="registry",
                            reason=reason, cn=cn, fp=fp[:16])
            return self._send(401, {"error": "device_not_authorized"}, close=True)
        dev = entry["device_id"]
        try:
            n = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self._send(411, {"error": "length_required"}, close=True)

        def drain(count):  # buang body (terbatas) supaya koneksi keep-alive tetap sinkron
            left = min(max(count, 0), 1 << 20)
            while left > 0:
                chunk = self.rfile.read(min(65536, left))
                if not chunk:
                    break
                left -= len(chunk)
            return count <= (1 << 20)

        if not srv.limiter.allow(dev):
            srv.events.emit("telemetry_anomaly", flow="Event Anomali Telemetri", device=dev, reason="rate_limited")
            return self._send(429, {"error": "rate_limited"}, {"Retry-After": "1"}, close=not drain(n))
        if self.path != "/api/v1/telemetry":
            return self._send(404, {"error": "not_found"}, close=True)
        if "application/json" not in self.headers.get("Content-Type", ""):
            return self._send(415, {"error": "unsupported_media_type"}, close=True)
        if n > MAX_BODY or n < 0:
            srv.events.emit("telemetry_anomaly", flow="Event Anomali Telemetri", device=dev, reason="payload_too_large", bytes=n)
            drain(n)
            return self._send(413, {"error": "payload_too_large"}, close=True)
        raw = self.rfile.read(n)
        try:
            p = json.loads(raw)
        except ValueError:
            p = None
        with srv.state.lock:
            now = time.time()
            bad = validate(p, dev, srv.state, now) if p is not None else (400, "schema", "JSON tidak valid")
            if bad:
                status, code, detail = bad
                srv.events.emit("telemetry_anomaly", flow="Event Anomali Telemetri", device=dev, reason=code, detail=detail)
                return self._send(status, {"error": code, "detail": detail})
            srv.state.last[dev] = {"boot_id": p["boot_id"], "seq": p["seq"], "t": parse_ts(p["ts"]),
                                   "lat": p["lat"], "lon": p["lon"]}
        rec = {"device_id": dev, "vehicle_id": entry["vehicle_id"],
               "server_ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), **p}
        with srv.data_lock:
            if srv.data_path:
                with open(srv.data_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec) + "\n")
        self._send(202, {"status": "accepted", "seq": p["seq"]})

    def do_GET(self):
        self._send(405, {"error": "method_not_allowed"}, close=True)
    do_PUT = do_DELETE = do_PATCH = do_GET


def build(args):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_verify_locations(os.path.join(args.pki, "ca", "ca.crt"))
    ctx.load_cert_chain(os.path.join(args.pki, "server", "server.crt"), os.path.join(args.pki, "server", "server.key"))
    srv = TLSServer((args.host, args.port), Handler)
    srv.ctx = ctx
    srv.registry = Registry(args.registry or os.path.join(args.pki, "registry.json"))
    srv.events, srv.state, srv.limiter = Events(args.events), State(), RateLimiter(args.rate, args.burst)
    srv.data_path, srv.data_lock = args.data, threading.Lock()
    return srv


def main():
    ap = argparse.ArgumentParser(description="Mock ingest telemetri (3.1 + 3.2)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8443)
    ap.add_argument("--pki", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "pki", "out"))
    ap.add_argument("--registry")
    ap.add_argument("--events", default="out/events.jsonl")
    ap.add_argument("--data", default="out/telemetry.jsonl")
    ap.add_argument("--rate", type=float, default=2.0, help="paket/detik per perangkat")
    ap.add_argument("--burst", type=int, default=10)
    a = ap.parse_args()
    for pth in (a.events, a.data):
        if pth:
            os.makedirs(os.path.dirname(os.path.abspath(pth)), exist_ok=True)
    srv = build(a)
    print(f"READY https://{a.host}:{a.port} (TLS1.3, mTLS wajib)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
