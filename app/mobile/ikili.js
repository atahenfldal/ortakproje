/* İki telefon yan yana: aynı araçtaki iki çalışan. Biri rezervasyonunu değiştirince diğerinin planı ve
   bildirimi (değiştiyse) birkaç saniye içinde görünür. Varsayılan çift sunucudan gelir (/api/demo-pair). */
"use strict";
(async () => {
  const q = new URLSearchParams(location.search);
  let a = q.get("a"), b = q.get("b");
  if (!a || !b) {
    try {
      const r = await fetch("/api/demo-pair", { headers: { Accept: "application/json" } });
      const p = await r.json();
      a = a || p.a; b = b || p.b;
    } catch (e) { /* sunucu yoksa boş kalır */ }
  }
  const ia = document.getElementById("a"), ib = document.getElementById("b");
  ia.value = a || ""; ib.value = b || "";
  const open = (id, cap, eid) => {
    if (!eid) return;
    document.getElementById(id).src = `/?embed=1&eid=${encodeURIComponent(eid)}`;
    document.getElementById(cap).textContent = eid;
  };
  open("fa", "ca", a); open("fb", "cb", b);
  const row = document.querySelector(".duo-row");
  const fit = () => {
    const s = Math.min(1, (innerHeight - 110) / 900, (innerWidth - 50) / 870);
    row.style.zoom = s < 1 ? String(s) : "";
  };
  fit();
  addEventListener("resize", fit);
  document.getElementById("duo-form").onsubmit = (e) => {
    e.preventDefault();
    const na = ia.value.trim().toUpperCase(), nb = ib.value.trim().toUpperCase();
    history.replaceState(null, "", `/ikili?a=${encodeURIComponent(na)}&b=${encodeURIComponent(nb)}`);
    open("fa", "ca", na); open("fb", "cb", nb);
  };
})();
