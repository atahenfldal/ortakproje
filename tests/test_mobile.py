"""Mobil uygulama: yerel API (gerçek HTTP), aynı plan dosyası, bildirim, giriş doğrulama, internetsizlik."""
import json
import re
import threading
import urllib.error
import urllib.request

import pytest

pytest.importorskip("servisnet.validate.checker")
from servisnet.mobile.server import STATIC, MobileBackend, display_label, make_server  # noqa: E402
from servisnet.pipeline import load_run  # noqa: E402


@pytest.fixture()
def srv(tmp_path):
    backend = MobileBackend("toy3", runs_root=tmp_path)
    server = make_server(backend, "127.0.0.1", 0)
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    yield backend, base
    server.shutdown()
    server.server_close()


def _get(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.status, r.headers, r.read()


def _json(url):
    return json.loads(_get(url)[2])


def _post(url, body, ctype="application/json"):
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method="POST", headers={"Content-Type": ctype})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_static_and_security_headers(srv):
    _, base = srv
    st, h, body = _get(base + "/")
    assert st == 200 and b"ServisNet" in body
    assert "default-src 'self'" in h["Content-Security-Policy"] and h["X-Content-Type-Options"] == "nosniff"
    for path in ("/app.js", "/style.css", "/manifest.json", "/icon.svg", "/ikili", "/ikili.js"):
        assert _get(base + path)[0] == 200
    with pytest.raises(urllib.error.HTTPError) as e:
        _get(base + "/../pyproject.toml")
    assert e.value.code == 404


def test_client_loads_nothing_from_internet():
    # SVG ad alanı (xmlns) bir istek değildir; başka hiçbir http(s) adresi olmamalı
    for f in STATIC.iterdir():
        text = f.read_text(encoding="utf-8")
        urls = [u for u in re.findall(r"https?://[^\s\"'<>)]+", text) if not u.startswith("http://www.w3.org/2000/svg")]
        assert urls == [], (f.name, urls)


def test_me_matches_plan_file(srv):
    backend, base = srv
    me = _json(base + "/api/me?eid=E1-006")
    assert me["assignment"]["pickup"] == "08:10" and me["assignment"]["eta"] == "08:30"
    assert me["assignment"]["label"] == "KESİN" and me["assignment"]["stop_label"] == "Durak B"
    meta = _json(base + "/api/meta")
    assert meta["data_label"] == "TOY" and meta["destination"] == "Maslak"   # veri türü ayrı alanda kalır
    _, plan, val, _ = load_run(backend.rd)
    a = next(x for x in plan.assignments if x.employee_id == "E1-006")
    assert me["assignment"]["vehicle_id"] == a.vehicle_id and val["ok"]
    assert [p["node"] for p in me["route"]["points"]] == ["A", "B", "M"]
    pos = _json(base + "/api/position?eid=E1-006&t=485")
    assert pos["durum"] == "yolda" and pos["etiket"] == "SİMÜLASYON" and pos["minutes_to_pickup"] == 5


def test_reservation_repairs_plan_and_notifies_only_affected(srv):
    backend, base = srv
    for eid in ("E1-006", "E1-007"):
        st, body = _post(base + "/api/reservation", {"employee_id": eid, "status": "HAYIR"})
        assert st == 202 and body["accepted"]
        backend.wait_idle()
    meta = _json(base + "/api/meta")
    assert meta["job"]["state"] == "idle" and meta["plan"]["validation_ok"] and meta["plan"]["method"] == "repair"
    assert _json(base + "/api/me?eid=E1-006")["assignment"] is None
    assert _json(base + "/api/me?eid=E1-001")["assignment"]["pickup"] == "08:00"
    n1 = _json(base + "/api/notifications?eid=E1-001")
    assert len(n1) == 1 and "07:58 → 08:00" in n1[0]["text"] and not n1[0]["own_change"]
    assert _json(base + "/api/notifications?eid=E1-006")[0]["own_change"]
    assert _json(base + "/api/notifications?eid=E2-001") == []
    assert _json(base + "/api/notifications?eid=E1-004") == []   # yanıt vermeyen: tahmini koltuk için bildirim yok


def test_late_existing_record_does_not_hide_demo_change(srv):
    # toy3'te E1-003'ün kesimden önceki son kaydı 19:30 HAYIR; demo saati 19:00. Değişiklik yine geçerli olmalı.
    backend, base = srv
    st, _ = _post(base + "/api/reservation", {"employee_id": "E1-003", "status": "EVET", "stop_id": "A"})
    assert st == 202
    backend.wait_idle()
    me = _json(base + "/api/me?eid=E1-003")
    assert me["status"] == "EVET" and me["assignment"]["label"] == "KESİN"


def test_input_validation(srv):
    _, base = srv
    assert _post(base + "/api/reservation", {"employee_id": "X-1", "status": "HAYIR"})[0] == 404
    assert _post(base + "/api/reservation", {"employee_id": "E1-006", "status": "BELKI"})[0] == 400
    assert _post(base + "/api/reservation", {"employee_id": "E1-006", "status": "EVET", "stop_id": "C"})[0] == 400
    assert _post(base + "/api/reservation", b"not json")[0] == 400
    assert _post(base + "/api/reservation", b"{}", ctype="text/plain")[0] == 415
    with pytest.raises(urllib.error.HTTPError) as e:
        _get(base + "/api/me?eid=E9-999")
    assert e.value.code == 404


def test_demo_pair(srv):
    _, base = srv
    p = _json(base + "/api/demo-pair")
    assert p["a"] != p["b"] and p["vehicle_id"] == "S1-V01" and p["changes"] is False   # toy3: tek iptal kimseyi değiştirmez


def test_display_label_hides_data_tag_in_stop_names():
    assert display_label("Toy durak B (sentetik)") == "Durak B"
    assert display_label("Beşiktaş sentetik durak 1") == "Beşiktaş · Durak 1"
    assert display_label("Maslak (toy varış)") == "Maslak"
    assert display_label("Maslak (YAKLAŞIK konum)") == "Maslak"
    assert display_label("Levent (aktarma)") == "Levent (aktarma)"   # veri etiketi olmayan parantez korunur
