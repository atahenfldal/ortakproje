"""Plan değişikliği bildirimleri (ara rapor 5.c: günlük bildirim yerine "yalnızca değişiklik olduğunda bildirim").

Plan yeniden hesaplandığında eski ve yeni plan karşılaştırılır; ekranda gördüğü bilgi (durak, alış saati, araç,
varış saati, koltuğun kesin/tahmini olması, koltuk var/yok) değişen her çalışana bir kayıt yazılır:
runs/<veri>/<servis günü>/notifications.jsonl. Teslimat SİMÜLASYON'dur: gerçek push/SMS yoktur; mobil istemci
bu dosyayı okur. Kayıtta çalışan numarası dışında kişisel bilgi yoktur (rapor 7.4).
"""
from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Optional

from servisnet.contract import Assignment, PlanOutput, fmt_min

FILE = "notifications.jsonl"
BASIS_TEXT = {"REZERVASYON": "kesin rezervasyon", "TAHMINI_KOLTUK": "tahmini koltuk"}


def _snap(a: Assignment, labels: dict[str, str]) -> dict:
    return {"vehicle_id": a.vehicle_id, "stop_id": a.stop_id, "stop_label": labels.get(a.stop_id, a.stop_id),
            "pickup": fmt_min(a.pickup_min), "eta": fmt_min(a.eta_min), "basis": a.basis}


def plan_changes(old: Optional[PlanOutput], new: PlanOutput, stop_labels: dict[str, str],
                 triggers: Iterable[str] = (), created_at: str = "") -> list[dict]:
    """Ataması görünür biçimde değişen çalışanlar için bildirim kayıtları (sıra: çalışan numarası).

    Karşılaştırma ekranda gösterilen değerlerle yapılır (saatler dakikaya yuvarlanmış); görünmeyen kayma bildirilmez.
    Bildirim yalnız eski ya da yeni planda kesin rezervasyonu olan çalışana ve değişikliği kendisi yapana gider:
    yanıt vermeyenin tahmini koltuğu garanti değildir, değişmesi bildirim nedeni sayılmaz. Eski plan yoksa
    (ilk plan) bildirim üretilmez.
    """
    if old is None:
        return []
    trig = set(triggers)
    o = {a.employee_id: _snap(a, stop_labels) for a in old.assignments}
    n = {a.employee_id: _snap(a, stop_labels) for a in new.assignments}
    out: list[dict] = []
    for eid in sorted(set(o) | set(n)):
        a, b = o.get(eid), n.get(eid)
        if a == b:
            continue
        if eid not in trig and "REZERVASYON" not in ((a or {}).get("basis"), (b or {}).get("basis")):
            continue
        if a and b:
            parts = []
            if a["stop_id"] != b["stop_id"]:
                parts.append(f"durak {a['stop_label']} → {b['stop_label']}")
            if a["pickup"] != b["pickup"]:
                parts.append(f"alış {a['pickup']} → {b['pickup']}")
            if a["vehicle_id"] != b["vehicle_id"]:
                parts.append(f"araç {a['vehicle_id']} → {b['vehicle_id']}")
            if a["eta"] != b["eta"]:
                parts.append(f"Maslak'a varış {a['eta']} → {b['eta']}")
            if a["basis"] != b["basis"]:
                parts.append(f"koltuğunuz artık {BASIS_TEXT.get(b['basis'], b['basis'])}")
            kind, text = "DEGISIKLIK", "Planınız değişti: " + ", ".join(parts) + "."
        elif b:
            kind = "YENI"
            text = (f"Size koltuk ayrıldı: {b['stop_label']}, alış {b['pickup']}, Maslak'a varış {b['eta']} "
                    f"(araç {b['vehicle_id']}, {BASIS_TEXT.get(b['basis'], b['basis'])}).")
        else:
            kind, text = "IPTAL", "Yarınki planda sizin için koltuk yok."
        out.append({"employee_id": eid, "kind": kind, "text": text, "own_change": eid in trig,
                    "plan_id": new.plan_id, "created_at": created_at, "old": a, "new": b})
    return out


def append(run_dir: Path, items: list[dict]) -> None:
    if not items:
        return
    p = Path(run_dir) / FILE
    start = len(read_all(run_dir))
    with p.open("a", encoding="utf-8", newline="\n") as fh:
        for k, it in enumerate(items):
            fh.write(json.dumps({"id": start + k + 1, **it}, ensure_ascii=False) + "\n")


def read_all(run_dir: Path) -> list[dict]:
    p = Path(run_dir) / FILE
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def for_employee(run_dir: Path, employee_id: str) -> list[dict]:
    """Bir çalışanın bildirimleri, en yeni önce."""
    return [x for x in reversed(read_all(run_dir)) if x["employee_id"] == employee_id]


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
