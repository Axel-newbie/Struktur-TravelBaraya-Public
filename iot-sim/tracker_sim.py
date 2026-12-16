#!/usr/bin/env python3
"""Simulator pelacak GPS armada Baraya Travel (Bab 2.1: ESP32 + modul GPS + modem 4G).

Meniru perilaku firmware, bukan sekadar menembak HTTP:
  * Kendaraan bergerak mengikuti rute (akselerasi/pengereman, batas kecepatan, berhenti di rest area).
  * Modul GPS menghasilkan kalimat NMEA (GGA + RMC, ber-checksum) dengan jitter, HDOP, dan kehilangan fix;
    firmware mem-parsing NMEA itu kembali menjadi paket telemetri.
  * Modem 4G dapat putus (store-and-forward): paket tertahan di antrean terbatas lalu dikirim berurutan
    dengan flag buf=true, memakai backoff eksponensial + jitter dan menghormati Retry-After (429).
  * Pengiriman lewat mTLS (TLS 1.3, sertifikat klien unik per perangkat). Identitas perangkat TIDAK ada di
    payload; server mengambilnya dari sertifikat (3.1 -> 3.2).
Hanya stdlib Python (>= 3.9).
"""
import argparse, bisect, collections, http.client, json, math, os, random, socket, ssl, sys, time
from datetime import datetime, timezone
from types import SimpleNamespace

API_PATH = "/api/v1/telemetry"
ACCEL, DECEL = 1.0, 1.5  # m/s^2


# ----------------------------------------------------------------------------- geodesi
def haversine_m(a1, o1, a2, o2):
    r = 6371000.0
    p1, p2 = math.radians(a1), math.radians(a2)
    dp, dl = p2 - p1, math.radians(o2 - o1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def bearing_deg(a1, o1, a2, o2):
    p1, p2, dl = math.radians(a1), math.radians(a2), math.radians(o2 - o1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


class Route:
    def __init__(self, path):
        d = json.load(open(path, encoding="utf-8"))
        self.name, self.wp = d["name"], d["waypoints"]
        self.cum = [0.0]
        for i in range(1, len(self.wp)):
            a, b = self.wp[i - 1], self.wp[i]
            self.cum.append(self.cum[-1] + haversine_m(a["lat"], a["lon"], b["lat"], b["lon"]))
        self.total = self.cum[-1]

    def seg(self, s):
        return min(max(bisect.bisect_right(self.cum, s) - 1, 0), len(self.wp) - 2)

    def at(self, s):
        s = min(max(s, 0.0), self.total)
        i = self.seg(s)
        a, b = self.wp[i], self.wp[i + 1]
        f = (s - self.cum[i]) / max(self.cum[i + 1] - self.cum[i], 1e-9)
        return (a["lat"] + (b["lat"] - a["lat"]) * f, a["lon"] + (b["lon"] - a["lon"]) * f,
                bearing_deg(a["lat"], a["lon"], b["lat"], b["lon"]))

    def limit_kmh(self, s):
        i = self.seg(s)
        return min(self.wp[i].get("limit_kmh", 80), self.wp[i + 1].get("limit_kmh", 80))

    def stops(self):  # (jarak_kumulatif, dwell_s) untuk titik berhenti + titik akhir
        out = [(self.cum[i], w["dwell_s"]) for i, w in enumerate(self.wp) if w.get("dwell_s")]
        return out + [(self.total, 0)]


class Vehicle:
    def __init__(self, route, cruise_kmh, rng, start_wp=0):
        self.route, self.cruise, self.rng = route, cruise_kmh / 3.6, rng
        self.s, self.v, self.dwell_left, self.done = route.cum[start_wp], 0.0, 0.0, False
        self.stops = [x for x in route.stops() if x[0] > self.s + 1]

    def step(self, dt):
        if self.done:
            self.v = 0.0
            return
        if self.dwell_left > 0:
            self.dwell_left -= dt
            self.v = 0.0
            return
        stop_s, dwell = self.stops[0]
        dist = max(stop_s - self.s, 0.0)
        target = min(min(self.cruise, self.route.limit_kmh(self.s) / 3.6) * (1 + self.rng.uniform(-0.05, 0.05)),
                     math.sqrt(2 * DECEL * dist))
        self.v += max(-DECEL * dt, min(ACCEL * dt, target - self.v))
        self.s += self.v * dt
        if stop_s - self.s <= max(2.0, self.v * dt):
            self.s, self.v = stop_s, 0.0
            self.stops.pop(0)
            if self.stops:
                self.dwell_left = dwell
            else:
                self.done = True


# ----------------------------------------------------------------------------- modul GPS (NMEA)
def nmea_cs(body):
    c = 0
    for ch in body:
        c ^= ord(ch)
    return f"{c:02X}"


def _coord(v, deg_digits):
    a = abs(v)
    d = int(a)
    return f"{d:0{deg_digits}d}{(a - d) * 60:08.5f}"


def _sentence(body):
    return f"${body}*{nmea_cs(body)}"


def make_nmea(now, lat, lon, spd_kmh, hdg, sats, hdop, alt, fix):
    t = now.strftime("%H%M%S") + f".{now.microsecond // 10000:02d}"
    ns, ew = ("N" if lat >= 0 else "S"), ("E" if lon >= 0 else "W")
    if fix:
        pos = f"{_coord(lat, 2)},{ns},{_coord(lon, 3)},{ew}"
        gga = f"GPGGA,{t},{pos},1,{sats:02d},{hdop:.1f},{alt:.1f},M,0.0,M,,"
        rmc = f"GPRMC,{t},A,{pos},{spd_kmh / 1.852:.2f},{hdg:.1f},{now.strftime('%d%m%y')},,,A"
    else:  # tanpa fix: posisi kosong seperti modul GPS sungguhan
        gga = f"GPGGA,{t},,,,,0,{sats:02d},99.9,,M,,M,,"
        rmc = f"GPRMC,{t},V,,,,,,,{now.strftime('%d%m%y')},,,N"
    return [_sentence(gga), _sentence(rmc)]


def _parse_coord(val, hemi):
    if not val:
        return None
    dd = 2 if hemi in "NS" else 3
    v = int(val[:dd]) + float(val[dd:]) / 60
    return -v if hemi in "SW" else v


def parse_nmea(lines):
    """Kembalikan dict fix atau None bila checksum salah / data tidak lengkap."""
    gga = rmc = None
    for ln in lines:
        if not ln.startswith("$") or "*" not in ln:
            continue
        body, cs = ln[1:].rsplit("*", 1)
        if nmea_cs(body) != cs.strip().upper():
            continue
        f = body.split(",")
        if f[0].endswith("GGA"):
            gga = f
        elif f[0].endswith("RMC"):
            rmc = f
    if not gga or not rmc:
        return None
    q = int(gga[6] or 0)
    out = {"fix": q if rmc[2] == "A" else 0, "sats": int(gga[7] or 0), "hdop": float(gga[8] or 99.9)}
    if out["fix"]:
        out["lat"], out["lon"] = _parse_coord(gga[2], gga[3]), _parse_coord(gga[4], gga[5])
        out["spd_kmh"], out["hdg"] = float(rmc[7] or 0) * 1.852, float(rmc[8] or 0)
        hh, mm, ss = int(rmc[1][0:2]), int(rmc[1][2:4]), float(rmc[1][4:])
        d = rmc[9]
        out["utc"] = datetime(2000 + int(d[4:6]), int(d[2:4]), int(d[0:2]), hh, mm, int(ss),
                              int(round((ss % 1) * 1e6)), tzinfo=timezone.utc)
    return out


class GpsModule:
    def __init__(self, vehicle, route, rng, jitter_m=3.0, dropout_prob=0.0):
        self.veh, self.route, self.rng = vehicle, route, rng
        self.jitter, self.dropout_prob, self.drop_left = jitter_m, dropout_prob, 0

    def read(self, now):
        if self.drop_left == 0 and self.rng.random() < self.dropout_prob:
            self.drop_left = self.rng.randint(2, 4)
        fix = self.drop_left == 0
        self.drop_left = max(self.drop_left - 1, 0) if not fix else 0
        lat, lon, hdg = self.route.at(self.veh.s)
        n, e = self.rng.gauss(0, self.jitter), self.rng.gauss(0, self.jitter)
        lat += n / 111320.0
        lon += e / (111320.0 * math.cos(math.radians(lat)))
        sats = self.rng.randint(7, 12) if fix else self.rng.randint(0, 3)
        hdop = round(self.rng.uniform(0.8, 1.8), 1)
        return make_nmea(now, lat, lon, self.veh.v * 3.6, hdg, sats, hdop, 740.0 + self.rng.uniform(-2, 2), fix)


# ----------------------------------------------------------------------------- modem 4G
class Modem4G:
    def __init__(self, rng, outage_prob=0.0, forced=(), latency_ms=(40, 250), loss=0.0):
        self.rng, self.outage_prob, self.forced, self.latency = rng, outage_prob, forced, latency_ms
        self.loss, self.t0, self.out_until, self.up = loss, time.monotonic(), 0.0, True

    def tick(self, now):
        el = now - self.t0
        forced = any(a <= el < b for a, b in self.forced)
        if now >= self.out_until and self.rng.random() < self.outage_prob:
            self.out_until = now + self.rng.uniform(10, 45)
        self.up = not forced and now >= self.out_until

    def delay(self):
        if self.latency[1] > 0:
            time.sleep(self.rng.uniform(*self.latency) / 1000.0)

    def lost(self):
        return self.rng.random() < self.loss


# ----------------------------------------------------------------------------- klien mTLS
class TransportError(Exception):
    def __init__(self, kind, detail=""):
        super().__init__(f"{kind}: {detail}")
        self.kind, self.detail = kind, detail


class MtlsClient:
    def __init__(self, host, port, ca, cert=None, key=None, tls12_only=False, timeout=10.0, server_name=None):
        self.host, self.port, self.timeout = host, port, timeout
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.verify_mode, ctx.check_hostname = ssl.CERT_REQUIRED, True
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2 if tls12_only else ssl.TLSVersion.TLSv1_3
        if tls12_only:
            ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_verify_locations(ca)
        if cert:
            ctx.load_cert_chain(cert, key)
        self.ctx, self.server_name, self.conn = ctx, server_name or host, None

    def close(self):
        if self.conn:
            try:
                self.conn.close()
            finally:
                self.conn = None

    def post(self, body, path=API_PATH, content_type="application/json"):
        if self.conn is None:
            self.conn = http.client.HTTPSConnection(self.host, self.port, context=self.ctx, timeout=self.timeout)
        try:
            self.conn.request("POST", path, body=body, headers={"Content-Type": content_type})
            r = self.conn.getresponse()
            raw = r.read()
            hdrs = {k.lower(): v for k, v in r.getheaders()}
            if hdrs.get("connection", "").lower() == "close":
                self.close()
            try:
                parsed = json.loads(raw)
            except ValueError:
                parsed = None
            return r.status, hdrs, parsed
        except ssl.SSLError as e:
            self.close(); raise TransportError("tls", str(e)[:140])
        except (ConnectionResetError, BrokenPipeError, http.client.RemoteDisconnected) as e:
            self.close(); raise TransportError("conn_closed", type(e).__name__)
        except (socket.timeout, TimeoutError) as e:
            self.close(); raise TransportError("timeout", str(e))
        except OSError as e:
            self.close(); raise TransportError("network", str(e)[:140])


# ----------------------------------------------------------------------------- firmware
def fmt_ts(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def build_packet(fix, seq, boot_id, batt):
    h = round(fix["hdg"] % 360, 1)
    return {"v": 1, "boot_id": boot_id, "seq": seq, "ts": fmt_ts(fix["utc"]),
            "lat": round(fix["lat"], 6), "lon": round(fix["lon"], 6),
            "spd_kmh": round(fix["spd_kmh"], 1), "hdg": 0.0 if h >= 360 else h,
            "sats": fix["sats"], "hdop": round(fix["hdop"], 1), "fix": fix["fix"], "batt_pct": int(batt)}


class Firmware:
    PERMANENT = (400, 403, 409, 413, 415, 422)

    def __init__(self, cfg, client, gps, modem, rng, log):
        self.cfg, self.client, self.gps, self.modem, self.rng, self.log = cfg, client, gps, modem, rng, log
        self.queue = collections.deque()
        self.boot_id = "%08x" % rng.getrandbits(32)
        self.seq, self.next_try, self.backoff = 0, 0.0, 1.0
        self.stats = collections.Counter()
        self.t_start = time.monotonic()

    def sample(self, now_wall, now_mono):
        fix = parse_nmea(self.gps.read(now_wall))
        if not fix or not fix["fix"]:
            self.stats["no_fix"] += 1
            self.log("no_fix")
            return
        batt = max(5.0, 100.0 - (now_mono - self.t_start) * 0.002)
        if len(self.queue) >= self.cfg.queue_max:
            self.queue.popleft()
            self.stats["dropped_queue_full"] += 1
            self.log("queue_full_drop_oldest")
        self.seq += 1
        self.queue.append({"pkt": build_packet(fix, self.seq, self.boot_id, batt), "cap": now_mono})
        self.stats["queued"] += 1

    def flush(self, now_mono):
        self.modem.tick(now_mono)
        while self.queue and self.modem.up and now_mono >= self.next_try:
            item = self.queue[0]
            pkt = item["pkt"]
            pkt.pop("buf", None)
            if now_mono - item["cap"] > self.cfg.buffered_after_s:
                pkt["buf"] = True
            try:
                self.modem.delay()
                if self.modem.lost():
                    raise TransportError("timeout", "paket hilang di jaringan seluler")
                status, hdrs, _ = self.client.post(json.dumps(pkt, separators=(",", ":")).encode())
            except TransportError as e:
                self.stats["net_errors"] += 1
                self._retry(now_mono, self.backoff)
                self.log("tx_error", seq=pkt["seq"], kind=e.kind, retry_in=round(self.next_try - now_mono, 1))
                return
            self.log("tx", seq=pkt["seq"], status=status, buf=bool(pkt.get("buf")), queue=len(self.queue) - 1)
            if status == 202:
                self.queue.popleft(); self.stats["sent"] += 1; self.backoff = 1.0
                if pkt.get("buf"):
                    self.stats["sent_buffered"] += 1
            elif status in self.PERMANENT:
                self.queue.popleft(); self.stats["dropped_rejected"] += 1
            elif status == 429:
                self.stats["rate_limited"] += 1
                self.next_try = now_mono + float(hdrs.get("retry-after", 1))
                return
            else:  # 401 (cert dicabut/tak terdaftar) atau 5xx: tahan data, coba lagi nanti
                self.stats[f"http_{status}"] += 1
                self._retry(now_mono, 60.0 if status == 401 else self.backoff)
                return

    def _retry(self, now_mono, base):
        self.next_try = now_mono + base + self.rng.uniform(0, 0.5)
        self.backoff = min(60.0, self.backoff * 2)


def default_config(**kw):
    d = dict(host="127.0.0.1", port=8443, pki=os.path.join(os.path.dirname(os.path.abspath(__file__)), "pki", "out"),
             device="BRY-TRK-0001", ca=None, cert=None, key=None, server_name=None,
             route=os.path.join(os.path.dirname(os.path.abspath(__file__)), "routes", "bandung_jakarta.json"),
             duration=0.0, interval_moving=5.0, interval_idle=30.0, cruise_kmh=80.0, seed=None,
             outage_prob=0.0, forced_outages=(), gps_dropout_prob=0.0, loss=0.0, latency_ms=(40, 250),
             start_wp=0, queue_max=500, buffered_after_s=3.0, drain_s=10.0, quiet=False)
    d.update(kw)
    return SimpleNamespace(**d)


def run_trip(cfg, out=sys.stdout):
    rng = random.Random(cfg.seed)
    route = Route(cfg.route)
    ca = cfg.ca or os.path.join(cfg.pki, "ca", "ca.crt")
    cert = cfg.cert or os.path.join(cfg.pki, "devices", f"{cfg.device}.crt")
    key = cfg.key or os.path.join(cfg.pki, "devices", f"{cfg.device}.key")
    client = MtlsClient(cfg.host, cfg.port, ca, cert, key, server_name=cfg.server_name)

    def log(event, **kw):
        if cfg.quiet and event in ("tx", "no_fix"):
            return
        print(json.dumps({"t": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "event": event, **kw}),
              file=out, flush=True)

    veh = Vehicle(route, cfg.cruise_kmh, rng, cfg.start_wp)
    gps = GpsModule(veh, route, rng, dropout_prob=cfg.gps_dropout_prob)
    modem = Modem4G(rng, cfg.outage_prob, cfg.forced_outages, cfg.latency_ms, cfg.loss)
    fw = Firmware(cfg, client, gps, modem, rng, log)
    log("boot", device=cfg.device, boot_id=fw.boot_id, route=route.name, km=round(route.total / 1000, 1))
    t0 = last = time.monotonic()
    try:
        while True:
            now_m = time.monotonic()
            veh.step(now_m - last)
            last = now_m
            fw.sample(datetime.now(timezone.utc), now_m)
            fw.flush(now_m)
            if (cfg.duration and now_m - t0 >= cfg.duration) or (veh.done and not fw.queue):
                break
            end = now_m + (cfg.interval_moving if veh.v > 0.3 else cfg.interval_idle)
            while time.monotonic() < end:
                time.sleep(min(0.1, max(end - time.monotonic(), 0)))
                fw.flush(time.monotonic())
        drain_end = time.monotonic() + cfg.drain_s  # kuras antrean sisa sebelum "tidur"
        while fw.queue and time.monotonic() < drain_end:
            time.sleep(0.1)
            fw.flush(time.monotonic())
    except KeyboardInterrupt:
        pass
    finally:
        client.close()
    summary = dict(fw.stats, pending=len(fw.queue), km=round(veh.s / 1000, 2))
    log("summary", **summary)
    return summary


def main():
    ap = argparse.ArgumentParser(description="Simulator pelacak GPS IoT Baraya Travel (mTLS)")
    d = default_config()
    ap.add_argument("--host", default=d.host)
    ap.add_argument("--port", type=int, default=d.port)
    ap.add_argument("--pki", default=d.pki, help="folder keluaran pki/gen_pki.sh")
    ap.add_argument("--device", default=d.device)
    ap.add_argument("--ca"), ap.add_argument("--cert"), ap.add_argument("--key")
    ap.add_argument("--server-name", help="nama pada SAN sertifikat server bila host berupa alamat IP lain")
    ap.add_argument("--route", default=d.route)
    ap.add_argument("--duration", type=float, default=0, help="detik; 0 = sampai rute selesai")
    ap.add_argument("--interval-moving", type=float, default=d.interval_moving)
    ap.add_argument("--interval-idle", type=float, default=d.interval_idle)
    ap.add_argument("--cruise-kmh", type=float, default=d.cruise_kmh)
    ap.add_argument("--seed", type=int)
    ap.add_argument("--outage-prob", type=float, default=0.0, help="peluang modem putus per siklus")
    ap.add_argument("--gps-dropout-prob", type=float, default=0.0, help="peluang kehilangan fix per siklus")
    ap.add_argument("--loss", type=float, default=0.0, help="peluang paket hilang")
    ap.add_argument("--start-wp", type=int, default=0, help="mulai dari waypoint ke-N")
    ap.add_argument("--no-latency", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    cfg = default_config(**{k: v for k, v in vars(a).items() if k not in ("no_latency",)})
    if a.no_latency:
        cfg.latency_ms = (0, 0)
    s = run_trip(cfg)
    sys.exit(0 if s.get("pending", 0) == 0 or cfg.duration else 1)


if __name__ == "__main__":
    main()
