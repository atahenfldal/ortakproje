"""Çalışan mobil uygulaması için yerel API + statik dosya sunucusu (yalnız Python standart kütüphanesi).

  python -m servisnet mobile [--data toy3|sentetik] [--port 8600] [--host localhost] [--time-limit 60]

SDD §5.11'deki "API sunucusu + mobil istemci" ayrımının prototipidir. İnternet gerekmez: istemci (app/mobile/)
dışarıdan hiçbir dosya yüklemez, sunucu yanıtlarındaki CSP de dış bağlantıyı yasaklar. Plan, Streamlit
ekranlarının okuduğu aynı koşu klasöründen okunur (K-16); telefondaki sayılar şirket paneliyle aynıdır.

Demo sınırları: kimlik doğrulama YOK (çalışan numarası girilir); araç konumu SİMÜLASYON; bildirim teslimi
SİMÜLASYON (istemci yoklar). Varsayılan yalnız localhost'a bağlanır; telefonda açmak için --host 0.0.0.0
bilinçli olarak verilmelidir (aynı yerel ağdaki herkes erişebilir).
"""
from __future__ import annotations

import json
import math
import re
import threading
from dataclasses import dataclass, field
from datetime import date, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse

from servisnet import notify
from servisnet.contract import fmt_min
from servisnet.dataset import load_dataset
from servisnet.demand.build_input import CEVAP_YOK, EVET, HAYIR
from servisnet.demo import demo_clock, employee_view, set_reservation
from servisnet.pipeline import REPO, current_reservations, dataset_dir, load_run, run_day, run_dir_for
from servisnet.sim.position import route_timeline, vehicle_position

STATIC = REPO / "app" / "mobile"
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/ikili": ("ikili.html", "text/html; charset=utf-8"),
    "/ikili.html": ("ikili.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/ikili.js": ("ikili.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/manifest.json": ("manifest.json", "application/manifest+json; charset=utf-8"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "frame-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'")
STATUS_TEXT = {EVET: "Bineceğim", HAYIR: "Binmeyeceğim", CEVAP_YOK: "Yanıt vermedim"}
BASIS_LABEL = {"REZERVASYON": "KESİN", "TAHMINI_KOLTUK": "TAHMİN"}
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
MAX_BODY = 4096


class ApiError(Exception):
    def __init__(self, status: HTTPStatus, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


_DATA_PAREN = re.compile(r"\s*\((?=[^)]*(?:sentetik|toy|yaklaşık))[^)]*\)", re.IGNORECASE)
_SYN_STOP = re.compile(r"^(.*?)\s+sentetik durak\s+(\d+)$", re.IGNORECASE)
_TOY_STOP = re.compile(r"^toy durak\s+", re.IGNORECASE)


def display_label(label: str) -> str:
    """Telefonda gösterilen durak adı. Veri etiketi (TOY / SENTETİK) her durak adında tekrarlanmaz; uygulamada
    giriş ekranında, profilde ve "Demo modu" panelinde ayrıca gösterilir. Kaynak veri değişmez.

    "Toy durak B (sentetik)" -> "Durak B", "Beşiktaş sentetik durak 1" -> "Beşiktaş · Durak 1",
    "Maslak (toy varış)" ve "Maslak (YAKLAŞIK konum)" -> "Maslak"."""
    s = _DATA_PAREN.sub("", str(label)).strip()
    m = _SYN_STOP.match(s)
    if m:
        return f"{m.group(1)} · Durak {m.group(2)}"
    s = _TOY_STOP.sub("Durak ", s)
    return s or str(label)


def tr_date(d: date) -> str:
    return f"{d.day} {AYLAR[d.month - 1]} {d.year} {GUNLER[d.weekday()]}"


def tr_datetime(t: datetime) -> str:
    return f"{t.day} {AYLAR[t.month - 1]} {t.hour:02d}:{t.minute:02d}"


@dataclass
class _Job:
    state: str = "idle"                     # idle | running | error
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    error: Optional[str] = None
    runs: int = 0
    queue: list[tuple[str, str, str]] = field(default_factory=list)   # (çalışan, durum, durak)


class MobileBackend:
    """İstek işleyicilerinden bağımsız iş mantığı (testler doğrudan çağırabilir).

    Rezervasyonlar kuyruğa alınır; tek bir arka plan iş parçacığı kuyruğu CSV'ye yazar ve planı yeniden
    hesaplar. Böylece yeniden planlama sürerken gelen değişiklik kaybolmaz ve koşu klasörüne aynı anda tek
    yazıcı vardır (aynı klasöre Streamlit'ten de aynı anda yazılmamalıdır).
    """

    def __init__(self, data: str = "toy3", runs_root: Optional[Path] = None, time_limit_s: float = 60.0,
                 method: str = "auto", replan_method: str = "repair", fresh: bool = False):
        """method: plan yoksa ilk plan; replan_method: rezervasyon değişince ("repair" = önceki planı onar, K-24)."""
        self.data, self.runs_root, self.time_limit_s, self.method = data, runs_root, time_limit_s, method
        self.replan_method = replan_method
        self.ds = load_dataset(dataset_dir(data))
        self.rd = run_dir_for(self.ds, runs_root)
        if fresh:  # demo provası: veri klasöründeki rezervasyonlarla temiz plan, eski bildirimler silinir
            (self.rd / notify.FILE).unlink(missing_ok=True)
            run_day(data, method=method, time_limit_s=time_limit_s, runs_root=runs_root,
                    reservations=self.ds.reservations.copy())
        elif not (self.rd / "plan.json").exists():
            run_day(data, method=method, time_limit_s=time_limit_s, runs_root=runs_root)
        emp = self.ds.employees
        self.employees = {r.employee_id: r for r in emp.itertuples()}
        self.company_names = {c.company_id: c.name for c in self.ds.config.companies}
        self._lock = threading.Lock()
        self._job = _Job()
        self._thread: Optional[threading.Thread] = None
        self._cache: tuple = (None, None)
        self._pair: Optional[tuple] = None

    # ---- okuma -------------------------------------------------------------------------------------------
    def _run(self):
        p = self.rd / "plan.json"
        key = (p.stat().st_mtime_ns, (self.rd / "meta.json").stat().st_mtime_ns)
        if self._cache[0] != key:
            try:
                self._cache = (key, load_run(self.rd))
            except (ValueError, OSError):  # dosya tam o anda yazılıyorsa önceki tam okunmuş plan kullanılır
                if self._cache[1] is None:
                    raise
        return self._cache[1]

    def _check(self, eid: str) -> None:
        if eid not in self.employees:
            raise ApiError(HTTPStatus.NOT_FOUND, "Bu çalışan numarası bu veri setinde yok.")

    def meta(self) -> dict:
        inp, plan, val, meta = self._run()
        clk = demo_clock(self.ds)
        return {
            "dataset": self.data, "data_label": inp.data_label, "service_date": self.ds.service_date.isoformat(),
            "service_date_text": tr_date(self.ds.service_date), "cutoff_text": tr_datetime(self.ds.cutoff),
            "cutoff_time": f"{self.ds.cutoff.hour:02d}:{self.ds.cutoff.minute:02d}",
            "demo_clock_text": tr_datetime(clk), "demo_time": f"{clk.hour:02d}:{clk.minute:02d}",
            "minutes_to_cutoff": max(0, int((self.ds.cutoff - clk).total_seconds() // 60)),
            "destination": display_label(inp.destination.label),
            "plan": {"version": str(self._cache[0][0]), "created_at": meta["created_at"], "method": plan.method, "solver_status": plan.solver_status,
                     "vehicles": plan.totals.vehicles, "validation_ok": bool(val and val.get("ok"))},
            "job": self.job(),
        }

    def employee_ids(self) -> list[dict]:
        return [{"employee_id": e, "company": self.company_names.get(r.company_id, r.company_id)}
                for e, r in sorted(self.employees.items())]

    def me(self, eid: str) -> dict:
        self._check(eid)
        inp, plan, val, meta = self._run()
        res = current_reservations(self.ds, self.rd)
        v = employee_view(self.ds, inp, plan, res, eid)
        emp = self.employees[eid]
        a = v.assignment
        stop_for_walk = a["stop_id"] if a else v.chosen_stop
        walk = next((o[2] for o in v.origins if o[0] == stop_for_walk), v.origins[0][2] if v.origins else 0.0)
        servis_min = walk + (a["ride_min"] if a else (v.direct_min or 0.0))
        out = {
            "employee_id": eid, "company": v.company, "flex_class": emp.flex_class,
            "shift_start": fmt_min(float(emp.shift_start_min)),
            "window": [fmt_min(v.window[0]), fmt_min(v.window[1])],
            "status": v.status, "status_text": STATUS_TEXT[v.status], "chosen_stop": v.chosen_stop,
            "origins": [{"stop_id": s, "label": display_label(lab), "walk_min": round(w), "is_default": d}
                        for s, lab, w, d in v.origins],
            "note": v.note, "assignment": None, "route": None,
            "comparison": None if v.transit_min is None else {
                "servis_min": round(servis_min), "transit_min": round(v.transit_min), "walk_min": round(walk)},
            "unread_hint": len(notify.for_employee(self.rd, eid)),
        }
        if a:
            route = next(r for r in plan.routes if r.vehicle_id == a["vehicle_id"])
            vt = next((t for t in inp.vehicle_types if t.type_id == route.type_id), None)
            cap = math.floor(inp.params.capacity_factor * vt.seats) if vt else None
            out["assignment"] = {
                **a, "stop_label": display_label(a["stop_label"]), "ride_min": round(a["ride_min"]),
                "walk_min": round(walk), "label": BASIS_LABEL.get(a["basis"], a["basis"]),
                "ride_limit_min": None if v.direct_min is None else round(inp.params.max_ride_ratio * v.direct_min),
                "direct_min": None if v.direct_min is None else round(v.direct_min)}
            out["route"] = self._route_payload(inp, route, a["stop_id"], vt, cap)
        return out

    def _route_payload(self, inp, route, my_stop: str, vt, cap) -> dict:
        labels = {s.stop_id: display_label(s.label) for s in inp.stops}
        labels[inp.destination.node_id] = display_label(inp.destination.label)
        coords = {s.stop_id: (s.lat, s.lon) for s in inp.stops}
        coords[inp.destination.node_id] = (inp.destination.lat, inp.destination.lon)
        seats_at: dict[str, int] = {}
        for x in route.visits:
            seats_at[x.stop_id] = seats_at.get(x.stop_id, 0) + x.seats
        tl = route_timeline(inp, route)
        pts = [{"node": n, "label": labels.get(n, n), "time": fmt_min(t), "t": t,
                "lat": coords.get(n, (None, None))[0], "lon": coords.get(n, (None, None))[1],
                "seats": seats_at.get(n, 0), "mine": n == my_stop, "destination": n == inp.destination.node_id}
               for t, n in tl]
        return {"vehicle_id": route.vehicle_id, "type_id": route.type_id, "seats": vt.seats if vt else None,
                "capacity": cap, "load": sum(x.seats for x in route.visits), "distance_km": round(route.distance_km, 1),
                "points": pts, "t_start": tl[0][0], "t_end": tl[-1][0],
                "has_coords": all(p["lat"] is not None for p in pts)}

    def position(self, eid: str, t: float) -> dict:
        self._check(eid)
        inp, plan, _, _ = self._run()
        a = next((x for x in plan.assignments if x.employee_id == eid), None)
        if a is None:
            raise ApiError(HTTPStatus.NOT_FOUND, "Bu plan sizin için araç içermiyor.")
        route = next(r for r in plan.routes if r.vehicle_id == a.vehicle_id)
        pos = vehicle_position(inp, route, t)
        labels = {s.stop_id: display_label(s.label) for s in inp.stops}
        labels[inp.destination.node_id] = display_label(inp.destination.label)
        mins_to_me = round(a.pickup_min - t)
        return {**pos, "time": fmt_min(t), "sonraki_label": labels.get(pos["sonraki"], pos["sonraki"]),
                "minutes_to_pickup": mins_to_me, "passed_my_stop": t > a.pickup_min}

    def demo_pair(self) -> dict:
        """İki telefon gösterimi için çift: a iptal edince planı görünür biçimde değişen bir b.

        Adaylar (ilk durak dışındaki, az koltuklu duraklardaki kesin yolcular) için iptal, kesim öncesi onarımla
        (K-24) bellekte denenir; diskteki plan değişmez. Böyle bir çift yoksa (ör. toy3'te tek iptal kimsenin planını
        değiştirmez) aynı aracın ilk durağından bir yolcu seçilir ve "changes": false döner."""
        import time as _time

        import pandas as pd

        from servisnet.dataset import planning_input_from_dataset
        from servisnet.pipeline import compute_p_hat
        from servisnet.routing.repair import repair_plan

        inp, plan, _, meta = self._run()
        if self._pair is not None and self._pair[0] == meta["created_at"]:
            return self._pair[1]
        labels = {s.stop_id: s.label for s in inp.stops}
        cands = []
        for r in plan.routes:
            stops: list[str] = []
            seats: dict[str, int] = {}
            for x in r.visits:
                if x.stop_id not in seats:
                    stops.append(x.stop_id)
                seats[x.stop_id] = seats.get(x.stop_id, 0) + x.seats
            kesin = [a for a in plan.assignments if a.vehicle_id == r.vehicle_id and a.basis == "REZERVASYON"]
            first = sorted(a.employee_id for a in kesin if a.stop_id == stops[0])
            for s in stops[1:]:
                for e in sorted(a.employee_id for a in kesin if a.stop_id == s):
                    cands.append((seats[s], -len(stops), r.vehicle_id, e, first[0] if first else None))
        cands.sort()
        out = None
        if cands:
            p_hat, _ = compute_p_hat(self.ds)
            res = current_reservations(self.ds, self.rd)
            t0 = _time.perf_counter()
            for _, _, vid, a, _b in cands[:25]:
                row = pd.DataFrame([{"employee_id": a, "service_date": self.ds.service_date.isoformat(), "status": HAYIR,
                                     "stop_id": "", "updated_at": self.ds.cutoff.isoformat()}])
                inp2 = planning_input_from_dataset(self.ds, reservations=pd.concat([res.astype(str), row], ignore_index=True),
                                                   p_hat=p_hat)
                ch = notify.plan_changes(plan, repair_plan(inp2, plan), labels, [a])
                others = [c["employee_id"] for c in ch if not c["own_change"] and c["new"]]
                if others:
                    out = {"a": a, "b": others[0], "vehicle_id": vid, "changes": True}
                    break
                if _time.perf_counter() - t0 > 5.0:
                    break
            if out is None:
                _, _, vid, a, b = cands[0]
                out = {"a": a, "b": b or a, "vehicle_id": vid, "changes": False}
        else:
            ids = sorted(self.employees)
            out = {"a": ids[0], "b": ids[1] if len(ids) > 1 else ids[0], "vehicle_id": None, "changes": False}
        self._pair = (meta["created_at"], out)
        return out

    def notifications(self, eid: str) -> list[dict]:
        """Bildirim metnindeki durak adları ekrandaki adlarla aynı biçimde gösterilir (dosyadaki kayıt değişmez)."""
        self._check(eid)
        pretty = sorted(((s.label, display_label(s.label)) for s in self.ds.stops if s.label != display_label(s.label)),
                        key=lambda x: -len(x[0]))
        out = []
        for n in notify.for_employee(self.rd, eid):
            text = n.get("text", "")
            for raw, nice in pretty:
                text = text.replace(raw, nice)
            out.append({**n, "text": text})
        return out

    def job(self) -> dict:
        with self._lock:
            j = self._job
            return {"state": j.state, "queued": len(j.queue), "started_at": j.started_at,
                    "finished_at": j.finished_at, "error": j.error, "runs": j.runs}

    # ---- yazma -------------------------------------------------------------------------------------------
    def reserve(self, eid: str, status: str, stop_id: str = "") -> dict:
        self._check(eid)
        if status not in STATUS_TEXT:
            raise ApiError(HTTPStatus.BAD_REQUEST, "Geçersiz seçim.")
        org = self.ds.origins[self.ds.origins.employee_id == eid]
        allowed = set(org.stop_id)
        if status == EVET:
            if not stop_id:
                stop_id = next((r.stop_id for r in org.itertuples() if bool(r.is_default)), "")
            if stop_id not in allowed:
                raise ApiError(HTTPStatus.BAD_REQUEST, "Bu durak sizin için kayıtlı değil.")
        else:
            stop_id = ""
        with self._lock:
            self._job.queue.append((eid, status, stop_id))
            if self._thread is None:
                self._job.state, self._job.error = "running", None
                self._job.started_at = notify.now_iso()
                self._thread = threading.Thread(target=self._worker, name="replan", daemon=True)
                self._thread.start()
        return self.job()

    def _worker(self) -> None:
        while True:
            with self._lock:
                batch, self._job.queue = self._job.queue, []
                if not batch:
                    self._job.state, self._job.finished_at, self._thread = "idle", notify.now_iso(), None
                    return
            try:
                res = current_reservations(self.ds, self.rd)
                for eid, status, stop in batch:
                    res = set_reservation(self.rd, res, self.ds, eid, status, stop)
                run_day(self.data, method=self.replan_method, time_limit_s=self.time_limit_s, runs_root=self.runs_root,
                        reservations=res, notify_triggers=[b[0] for b in batch])
                with self._lock:
                    self._job.runs += 1
            except Exception as e:  # noqa: BLE001 — hata istemciye iletilir, sunucu ayakta kalır
                with self._lock:
                    self._job.state, self._job.error = "error", f"{type(e).__name__}: {e}"
                    self._job.finished_at, self._thread = notify.now_iso(), None
                return

    def wait_idle(self, timeout_s: float = 120.0) -> dict:
        """Testler için: arka plan yeniden planlaması bitene kadar bekle."""
        t = self._thread
        if t is not None:
            t.join(timeout_s)
        return self.job()


class Handler(BaseHTTPRequestHandler):
    server_version = "ServisNet-mobil/0.1"
    backend: MobileBackend  # make_server içinde atanır

    def log_message(self, fmt: str, *args) -> None:  # sessiz; yalnız hatalar
        if len(args) >= 2 and str(args[1])[:1] in ("4", "5"):
            super().log_message(fmt, *args)

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, status: int = 200) -> None:
        self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, e: ApiError) -> None:
        self._json({"error": e.message}, int(e.status))

    def do_GET(self) -> None:  # noqa: N802
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        b = self.backend
        try:
            if u.path in FILES:
                name, ctype = FILES[u.path]
                self._send(200, (STATIC / name).read_bytes(), ctype)
            elif u.path == "/api/meta":
                self._json(b.meta())
            elif u.path == "/api/employees":
                self._json(b.employee_ids())
            elif u.path == "/api/me":
                self._json(b.me(q.get("eid", "")))
            elif u.path == "/api/notifications":
                self._json(b.notifications(q.get("eid", "")))
            elif u.path == "/api/position":
                try:
                    t = float(q.get("t", ""))
                except ValueError:
                    raise ApiError(HTTPStatus.BAD_REQUEST, "t (dakika) sayı olmalı.") from None
                self._json(b.position(q.get("eid", ""), t))
            elif u.path == "/api/demo-pair":
                self._json(b.demo_pair())
            elif u.path == "/api/job":
                self._json(b.job())
            else:
                raise ApiError(HTTPStatus.NOT_FOUND, "Bulunamadı.")
        except ApiError as e:
            self._error(e)
        except Exception as e:  # noqa: BLE001
            self.log_error("istek hatası: %r", e)
            self._json({"error": "Sunucu hatası; birkaç saniye sonra tekrar deneyin."}, 500)

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_POST(self) -> None:  # noqa: N802
        try:
            if urlparse(self.path).path != "/api/reservation":
                raise ApiError(HTTPStatus.NOT_FOUND, "Bulunamadı.")
            if not self.headers.get("Content-Type", "").startswith("application/json"):
                raise ApiError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "JSON bekleniyor.")
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > MAX_BODY:
                raise ApiError(HTTPStatus.BAD_REQUEST, "Geçersiz istek gövdesi.")
            try:
                body = json.loads(self.rfile.read(n).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ApiError(HTTPStatus.BAD_REQUEST, "Geçersiz JSON.") from None
            if not isinstance(body, dict):
                raise ApiError(HTTPStatus.BAD_REQUEST, "Geçersiz JSON.")
            job = self.backend.reserve(str(body.get("employee_id", "")), str(body.get("status", "")),
                                       str(body.get("stop_id", "") or ""))
            self._json({"accepted": True, "job": job}, 202)
        except ApiError as e:
            self._error(e)
        except Exception as e:  # noqa: BLE001
            self.log_error("istek hatası: %r", e)
            self._json({"error": "Sunucu hatası; birkaç saniye sonra tekrar deneyin."}, 500)


def make_server(backend: MobileBackend, host: str = "localhost", port: int = 8600) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"backend": backend})
    srv = ThreadingHTTPServer((host, port), handler)
    srv.daemon_threads = True
    return srv


def serve(data: str = "toy3", host: str = "localhost", port: int = 8600, time_limit_s: float = 60.0,
          fresh: bool = False, runs_root: Optional[Path] = None) -> int:
    if fresh:
        print("temiz başlangıç: veri klasöründeki rezervasyonlarla plan yeniden kuruluyor…")
    backend = MobileBackend(data, runs_root=runs_root, time_limit_s=time_limit_s, fresh=fresh)
    srv = make_server(backend, host, port)
    shown = "localhost" if host in ("localhost", "127.0.0.1", "::1") else host
    print(f"ServisNet mobil: http://{shown}:{port}/   (iki telefon yan yana: http://{shown}:{port}/ikili)")
    print(f"veri: {data} [{backend.meta()['data_label']}] · koşu klasörü: {backend.rd} · durdurmak için Ctrl+C")
    if host not in ("localhost", "127.0.0.1", "::1"):
        print("UYARI: yalnız localhost değil; aynı ağdaki herkes erişebilir. Kimlik doğrulama yok (demo).")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0
