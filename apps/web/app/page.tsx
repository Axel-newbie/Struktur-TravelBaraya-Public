"use client";

import { useEffect, useState } from "react";

type Item = { id: string; label: string };
type Me = { role?: string; pool_id?: number | null; name?: string; email?: string };
type Pool = { id: number; name: string; city: string };
type Kendaraan = { code: string; label: string; rute: string | null; pool_id: number; status: string; kecepatan_kmh: number | null; update_terakhir: string | null; umur_detik: number | null; lat: number | null; lon: number | null };
type Armada = { ringkasan: { total: number; aktif: number; berjalan: number; berhenti: number; offline: number }; data: Kendaraan[] };

type AuditRow = { id: number; waktu: string; event: string; actor_id: number | null; actor_role: string | null; object: string | null; ip: string | null; detail: string | null };

type Berangkat = { id: number; pool_id: number; kendaraan: string; label: string; tujuan: string; berangkat_at: string; terisi: number; kapasitas: number };
type Penumpang = { kursi: number; nama: string; telepon: string; status_bayar: string };
type ManifestData = { keberangkatan: { id: number; pool_id: number; kendaraan: string; label: string; tujuan: string; berangkat_at: string }; kapasitas: number; data: Penumpang[] };
type Keu = { ringkasan: { pendapatan: number; transaksi: number; lunas: number; menunggu: number; pool: number }; data: { pool_id: number; pool: string; transaksi: number; lunas: number; menunggu: number; pendapatan: number }[] };

const DASH = { id: "dash", label: "Dashboard" };
const POOL = { id: "pool", label: "Pemantauan Pool" };
const MANI = { id: "manifest", label: "Manifest" };
const BAYAR = { id: "bayar", label: "Pembayaran" };
const KEU = { id: "keu", label: "Keuangan" };
const AUDIT = { id: "audit", label: "Audit Log" };

const MENU: Record<string, Item[]> = {
  admin: [DASH, POOL, MANI, BAYAR, KEU, AUDIT],
  operator: [DASH, POOL, MANI],
  agen: [MANI, BAYAR],
};
const NAMA_PERAN: Record<string, string> = {
  admin: "Admin Pusat",
  operator: "Operator Pool",
  agen: "Agen Outlet",
};

function api(path: string, t: string) {
  return fetch(path, { headers: { Authorization: "Bearer " + t } });
}

export default function Page() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [token, setToken] = useState<string | null>(null);
  const [exp, setExp] = useState(0);
  const [sisa, setSisa] = useState(0);
  const [me, setMe] = useState<Me | null>(null);
  const [pools, setPools] = useState<Pool[]>([]);
  const [armada, setArmada] = useState<Armada | null>(null);
  const [audit, setAudit] = useState<AuditRow[]>([]);
  const [view, setView] = useState("dash");
  const [buka, setBuka] = useState(false);
  const [error, setError] = useState("");
  const [deps, setDeps] = useState<Berangkat[]>([]);
  const [pilih, setPilih] = useState<number | null>(null);
  const [mani, setMani] = useState<ManifestData | null>(null);
  const [keu, setKeu] = useState<Keu | null>(null);
  const [loading, setLoading] = useState(false);

  function keluar() {
    sessionStorage.removeItem("baraya_token");
    sessionStorage.removeItem("baraya_exp");
    setToken(null);
    setMe(null);
    setPools([]);
    setArmada(null);
    setAudit([]);
    setDeps([]);
    setPilih(null);
    setMani(null);
    setKeu(null);
    setPassword("");
  }

  async function muatData(t: string) {
    const r = await api("/api/me", t);
    if (!r.ok) throw new Error("me " + r.status);
    const j = await r.json();
    const m: Me = j.user ?? j.data ?? j;
    setMe(m);
    setView((MENU[m.role ?? ""] ?? [])[0]?.id ?? "dash");
    const ids = m.role === "admin" ? [1, 2] : m.role === "operator" && m.pool_id ? [m.pool_id] : [];
    const daftar: Pool[] = [];
    for (const id of ids) {
      const pr = await api("/api/pools/" + id, t);
      if (pr.ok) daftar.push(await pr.json());
    }
    setPools(daftar);
    if (m.role === "admin" || m.role === "operator") {
      const fr = await api("/api/v1/fleet", t);
      if (fr.ok) setArmada(await fr.json());
    }
  }

  useEffect(() => {
    const t = sessionStorage.getItem("baraya_token");
    const e = Number(sessionStorage.getItem("baraya_exp") || 0);
    if (t && e > Date.now()) {
      setToken(t);
      setExp(e);
      muatData(t).catch(() => keluar());
    }
  }, []);

  useEffect(() => {
    if (!token) return;
    const id = setInterval(() => {
      const s = Math.round((exp - Date.now()) / 1000);
      if (s <= 0) keluar();
      else setSisa(s);
    }, 1000);
    return () => clearInterval(id);
  }, [token, exp]);

  useEffect(() => {
    if (!token || (me?.role !== "admin" && me?.role !== "operator")) return;
    const id = setInterval(() => {
      api("/api/v1/fleet", token).then((r) => (r.ok ? r.json() : null)).then((j) => { if (j) setArmada(j); }).catch(() => {});
    }, 10000);
    return () => clearInterval(id);
  }, [token, me?.role]);

  useEffect(() => {
    if (!token || me?.role !== "admin" || view !== "audit") return;
    const ambil = () => api("/api/v1/audit", token).then((r) => (r.ok ? r.json() : null)).then((j) => { if (j) setAudit(j.data); }).catch(() => {});
    ambil();
    const id = setInterval(ambil, 10000);
    return () => clearInterval(id);
  }, [token, me?.role, view]);

  useEffect(() => {
    if (!token || (view !== "manifest" && view !== "bayar")) return;
    api("/api/v1/departures", token).then((r) => (r.ok ? r.json() : null)).then((j) => {
      if (!j) return;
      setDeps(j.data);
      setPilih((p) => (p !== null && j.data.some((d: Berangkat) => d.id === p) ? p : j.data[0]?.id ?? null));
    }).catch(() => {});
  }, [token, view]);

  useEffect(() => {
    if (!token || pilih === null || (view !== "manifest" && view !== "bayar")) return;
    api("/api/v1/departures/" + pilih + "/manifest", token).then((r) => (r.ok ? r.json() : null)).then((j) => { if (j) setMani(j); }).catch(() => {});
  }, [token, pilih, view]);

  useEffect(() => {
    if (!token || me?.role !== "admin" || view !== "keu") return;
    api("/api/v1/keuangan", token).then((r) => (r.ok ? r.json() : null)).then((j) => { if (j) setKeu(j); }).catch(() => {});
  }, [token, me?.role, view]);

  async function masuk(e: React.SyntheticEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const r = await fetch("/api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ email, password }),
      });
      if (r.status === 429) throw new Error("Terlalu banyak percobaan, tunggu sebentar.");
      if (!r.ok) throw new Error("Email atau kata sandi salah.");
      const j = await r.json();
      const t: string = j.token ?? j.access_token;
      if (!t) throw new Error("Respons login tidak berisi token.");
      const detik: number = j.expires_in ?? 900;
      const e2 = Date.now() + detik * 1000;
      sessionStorage.setItem("baraya_token", t);
      sessionStorage.setItem("baraya_exp", String(e2));
      setToken(t);
      setExp(e2);
      setSisa(detik);
      await muatData(t);
      setPassword("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gagal masuk.");
    } finally {
      setLoading(false);
    }
  }

  if (!token) {
    return (
      <main className="login-wrap">
        <div className="login-card">
          <div className="login-left">
            <h1>BARAYA Admin</h1>
            <p>Dashboard operasional pool, manifest, dan pelacakan armada. Hanya untuk staf terdaftar: Admin Pusat, Operator Pool, dan Agen Outlet.</p>
          </div>
          <form className="login-right" onSubmit={masuk}>
            <h1>Masuk Staf</h1>
            <label className="field">
              <span>Email staf</span>
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="nama@baraya.local" required autoComplete="username" />
            </label>
            <label className="field">
              <span>Kata sandi</span>
              <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" />
            </label>
            {error && <p className="err">{error}</p>}
            <button className="btn blok" type="submit" disabled={loading}>{loading ? "MEMPROSES..." : "MASUK"}</button>
            <div className="sub">Percobaan login dibatasi. Tidak ada pendaftaran mandiri: akun dibuat oleh Admin Pusat.</div>
          </form>
        </div>
      </main>
    );
  }

  const role = me?.role ?? "";
  const menu = MENU[role] ?? [];
  const aktif = menu.find((m) => m.id === view) ?? menu[0];
  const mm = String(Math.floor(sisa / 60)).padStart(2, "0");
  const ss = String(sisa % 60).padStart(2, "0");
  const lokasi = role === "admin" ? "Semua pool" : pools[0]?.name ? "Pool " + pools[0].name : me?.pool_id ? "Pool #" + me.pool_id : "-";

  return (
    <div className="shell">
      <header className="topbar">
        <button className="burger" aria-label="Buka menu" aria-expanded={buka} onClick={() => setBuka(!buka)}>☰</button>
        <b>BARAYA</b>
      </header>
      {buka && <div className="scrim" onClick={() => setBuka(false)} />}
      <nav className={buka ? "side buka" : "side"} aria-label="Menu">
        <div className="brand">BARAYA</div>
        {menu.map((m) => (
          <button key={m.id} className="nv" aria-current={aktif?.id === m.id ? "page" : undefined} onClick={() => { setView(m.id); setBuka(false); }}>
            {m.label}
          </button>
        ))}
        <button className="nv" onClick={keluar}>Keluar</button>
        <div className="me">
          <b>{NAMA_PERAN[role] ?? "Pengguna"}</b>
          <br />
          {lokasi}
        </div>
      </nav>
      <main className="main">
        {aktif?.id === "dash" ? (
          <>
            <div>
              <h1>Dashboard Pool</h1>
              <div className="sub">{lokasi} - data dari API</div>
            </div>
            <div className="cards">
              <div className="stat"><div className="sub">Pool dapat diakses</div><div className="n">{pools.length}</div></div>
              <div className="stat"><div className="sub">Peran</div><div className="n" style={{ fontSize: 18 }}>{NAMA_PERAN[role] ?? "-"}</div></div>
              <div className="stat"><div className="sub">Sesi habis dalam</div><div className="n">{mm}:{ss}</div></div>
              <div className="stat"><div className="sub">Armada aktif</div><div className="n">{armada ? armada.ringkasan.aktif : "-"}</div><div className="sub">{armada ? armada.ringkasan.berjalan + " berjalan, " + armada.ringkasan.berhenti + " berhenti, " + armada.ringkasan.offline + " offline" : "menunggu data tracker"}</div></div>
            </div>
            <div className="panel">
              <h2>Pool</h2>
              <div className="sc">
                <table>
                  <thead><tr><th>ID</th><th>Nama</th><th>Kota</th></tr></thead>
                  <tbody>
                    {pools.map((p) => (<tr key={p.id}><td>{p.id}</td><td><b>{p.name}</b></td><td>{p.city}</td></tr>))}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        ) : aktif?.id === "pool" ? (
          <>
            <div>
              <h1>Pemantauan Pool</h1>
              <div className="sub">{lokasi} - status dihitung server, dimuat ulang tiap 10 detik</div>
            </div>
            <div className="cards">
              <div className="stat"><div className="sub">Armada aktif</div><div className="n">{armada ? armada.ringkasan.aktif : "-"}</div></div>
              <div className="stat"><div className="sub">Berjalan</div><div className="n">{armada ? armada.ringkasan.berjalan : "-"}</div></div>
              <div className="stat"><div className="sub">Berhenti</div><div className="n">{armada ? armada.ringkasan.berhenti : "-"}</div></div>
              <div className="stat"><div className="sub">Tracker offline</div><div className="n">{armada ? armada.ringkasan.offline : "-"}</div></div>
            </div>
            <div className="panel">
              <h2>Peta posisi (tanpa tile, offline)</h2>
              {(() => {
                const T = [{ n: "Bandung", lat: -6.9175, lon: 107.6191 }, { n: "Jakarta", lat: -6.2088, lon: 106.8456 }];
                const V = (armada?.data ?? []).filter((v) => v.lat !== null && v.lon !== null) as (Kendaraan & { lat: number; lon: number })[];
                const lats = [...T.map((t) => t.lat), ...V.map((v) => v.lat)];
                const lons = [...T.map((t) => t.lon), ...V.map((v) => v.lon)];
                const W = 640, H = 300, P = 40;
                const lat0 = Math.min(...lats), lat1 = Math.max(...lats), lon0 = Math.min(...lons), lon1 = Math.max(...lons);
                const X = (lon: number) => P + ((lon - lon0) / (lon1 - lon0 || 1)) * (W - 2 * P);
                const Y = (lat: number) => H - P - ((lat - lat0) / (lat1 - lat0 || 1)) * (H - 2 * P);
                const warna: Record<string, string> = { berjalan: "#16a34a", berhenti: "#d97706", offline: "#6b7280" };
                return (
                  <div className="sc">
                    <svg viewBox={"0 0 " + W + " " + H} role="img" aria-label="Peta posisi armada" style={{ width: "100%", maxWidth: 640, height: "auto" }}>
                      <rect x="0" y="0" width={W} height={H} rx="10" fill="none" stroke="currentColor" opacity="0.25" />
                      <line x1={X(T[0].lon)} y1={Y(T[0].lat)} x2={X(T[1].lon)} y2={Y(T[1].lat)} stroke="currentColor" opacity="0.3" strokeDasharray="6 6" />
                      {T.map((t) => (<g key={t.n}><rect x={X(t.lon) - 5} y={Y(t.lat) - 5} width="10" height="10" fill="currentColor" opacity="0.5" /><text x={X(t.lon) + 10} y={Y(t.lat) + 4} fontSize="12" fill="currentColor">{t.n}</text></g>))}
                      {V.map((v) => (<g key={v.code}><circle cx={X(v.lon)} cy={Y(v.lat)} r="7" fill={warna[v.status] ?? "#6b7280"} /><text x={X(v.lon) + 11} y={Y(v.lat) - 8} fontSize="12" fontWeight="700" fill="currentColor">{v.label + " " + v.status}</text></g>))}
                    </svg>
                    <div className="sub">{V.length === 0 ? "Belum ada posisi tracker." : "Posisi terakhir tiap kendaraan dari data server. Bandung dan Jakarta hanya acuan."}</div>
                  </div>
                );
              })()}
            </div>
            <div className="panel">
              <h2>Kendaraan</h2>
              <div className="sc">
                <table>
                  <thead><tr><th>Pool</th><th>VHC</th><th>BRY</th><th>Rute</th><th>Status</th><th>Kecepatan</th><th>Update terakhir</th></tr></thead>
                  <tbody>
                    {(armada?.data ?? []).map((v) => (
                      <tr key={v.code}>
                        <td>{v.pool_id}</td><td>{v.code}</td><td>{v.label}</td><td>{v.rute ?? "-"}</td>
                        <td><b>{v.status}</b></td>
                        <td>{v.status === "offline" || v.kecepatan_kmh === null ? "-" : v.kecepatan_kmh + " km/jam"}</td>
                        <td>{v.update_terakhir ? new Date(v.update_terakhir).toLocaleTimeString("id-ID") : "-"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        ) : aktif?.id === "audit" ? (
          <>
            <div>
              <h1>Audit Log</h1>
              <div className="sub">100 kejadian terbaru, hanya-tambah (aplikasi tidak bisa mengubah atau menghapus), waktu WIB, dimuat ulang tiap 10 detik</div>
            </div>
            <div className="panel">
              <div className="sc">
                <table>
                  <thead><tr><th>Waktu</th><th>Kejadian</th><th>Peran</th><th>Objek</th><th>IP</th><th>Detail</th></tr></thead>
                  <tbody>
                    {audit.map((a) => (
                      <tr key={a.id}><td>{a.waktu}</td><td><b>{a.event}</b></td><td>{a.actor_role ?? "-"}</td><td>{a.object ?? "-"}</td><td>{a.ip ?? "-"}</td><td>{a.detail ?? "-"}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        ) : aktif?.id === "manifest" ? (
          <>
            <style>{"@media print { .side, .topbar, .noprint { display: none !important; } }"}</style>
            <div>
              <h1>Manifest Keberangkatan</h1>
              <div className="sub">{lokasi} - nomor telepon disamarkan oleh server</div>
            </div>
            <div className="panel noprint">
              <h2>Keberangkatan</h2>
              <div className="sc">
                <table>
                  <thead><tr><th>Jam</th><th>Kendaraan</th><th>Tujuan</th><th>Terisi</th><th></th></tr></thead>
                  <tbody>
                    {deps.map((d) => (
                      <tr key={d.id}>
                        <td>{new Date(d.berangkat_at).toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit" })}</td>
                        <td>{d.kendaraan} ({d.label})</td><td>{d.tujuan}</td><td>{d.terisi} / {d.kapasitas}</td>
                        <td><button className="btn o" onClick={() => setPilih(d.id)} aria-pressed={pilih === d.id}>{pilih === d.id ? "Dipilih" : "Lihat"}</button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
            {mani && mani.keberangkatan.id === pilih && (
              <div className="panel">
                <h2>{mani.keberangkatan.tujuan} - {mani.keberangkatan.kendaraan} - {new Date(mani.keberangkatan.berangkat_at).toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" })}</h2>
                <div className="sc">
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(90px, 1fr))", gap: 8, maxWidth: 420, marginBottom: 12 }}>
                    {Array.from({ length: mani.kapasitas }, (_, i) => i + 1).map((k) => {
                      const p = mani.data.find((x) => x.kursi === k);
                      return (<div key={k} style={{ border: "1px solid currentColor", borderRadius: 8, padding: 8, opacity: p ? 1 : 0.5 }}><b>Kursi {k}</b><div className="sub">{p ? p.nama : "Kosong"}</div></div>);
                    })}
                  </div>
                  <table>
                    <thead><tr><th>Kursi</th><th>Nama</th><th>Telepon</th><th>Pembayaran</th></tr></thead>
                    <tbody>{mani.data.map((p) => (<tr key={p.kursi}><td>{p.kursi}</td><td>{p.nama}</td><td>{p.telepon}</td><td>{p.status_bayar}</td></tr>))}</tbody>
                  </table>
                </div>
                <button className="btn o noprint" onClick={() => window.print()}>Cetak manifest</button>
              </div>
            )}
          </>
        ) : aktif?.id === "bayar" ? (
          <>
            <div>
              <h1>Status Pembayaran</h1>
              <div className="sub">{lokasi} - hanya status, tanpa nominal. Pencatatan dan validasi pembayaran masih tahap desain.</div>
            </div>
            <div className="panel">
              <label className="field">
                <span>Keberangkatan</span>
                <select value={pilih ?? ""} onChange={(e) => setPilih(Number(e.target.value))}>
                  {deps.map((d) => (<option key={d.id} value={d.id}>{new Date(d.berangkat_at).toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit" }) + " - " + d.tujuan + " - " + d.kendaraan}</option>))}
                </select>
              </label>
            </div>
            {mani && mani.keberangkatan.id === pilih && (
              <>
                <div className="cards">
                  <div className="stat"><div className="sub">Lunas</div><div className="n">{mani.data.filter((p) => p.status_bayar === "lunas").length}</div></div>
                  <div className="stat"><div className="sub">Menunggu</div><div className="n">{mani.data.filter((p) => p.status_bayar === "menunggu").length}</div></div>
                  <div className="stat"><div className="sub">Penumpang</div><div className="n">{mani.data.length} / {mani.kapasitas}</div></div>
                </div>
                <div className="panel">
                  <div className="sc">
                    <table>
                      <thead><tr><th>Kursi</th><th>Nama</th><th>Status</th></tr></thead>
                      <tbody>{mani.data.map((p) => (<tr key={p.kursi}><td>{p.kursi}</td><td>{p.nama}</td><td><b>{p.status_bayar}</b></td></tr>))}</tbody>
                    </table>
                  </div>
                </div>
              </>
            )}
          </>
        ) : aktif?.id === "keu" ? (
          <>
            <div>
              <h1>Laporan Keuangan</h1>
              <div className="sub">Hanya Admin Pusat - data uji dari database</div>
            </div>
            <div className="cards">
              <div className="stat"><div className="sub">Total pendapatan</div><div className="n" style={{ fontSize: 20 }}>{keu ? "Rp " + keu.ringkasan.pendapatan.toLocaleString("id-ID") : "-"}</div></div>
              <div className="stat"><div className="sub">Transaksi lunas</div><div className="n">{keu ? keu.ringkasan.lunas : "-"}</div></div>
              <div className="stat"><div className="sub">Belum lunas</div><div className="n">{keu ? keu.ringkasan.menunggu : "-"}</div></div>
              <div className="stat"><div className="sub">Pool</div><div className="n">{keu ? keu.ringkasan.pool : "-"}</div></div>
            </div>
            <div className="panel">
              <h2>Rekap per pool</h2>
              <div className="sc">
                <table>
                  <thead><tr><th>Pool</th><th>Transaksi</th><th>Lunas</th><th>Menunggu</th><th>Pendapatan</th></tr></thead>
                  <tbody>{(keu?.data ?? []).map((r) => (<tr key={r.pool_id}><td><b>{r.pool}</b></td><td>{r.transaksi}</td><td>{r.lunas}</td><td>{r.menunggu}</td><td>{"Rp " + r.pendapatan.toLocaleString("id-ID")}</td></tr>))}</tbody>
                </table>
              </div>
            </div>
          </>
        ) : (
          <>
            <h1>{aktif?.label}</h1>
            <div className="panel">Papan ini belum tersedia. Menunggu data dari tahap berikutnya.</div>
          </>
        )}
      </main>
    </div>
  );
}
