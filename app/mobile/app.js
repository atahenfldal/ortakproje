/* ServisNet çalışan uygulaması (demo istemcisi). Dış kütüphane ve ağ kaynağı yok; yalnız yerel API (/api/...).
   Etiketler (KESİN / TAHMİN / HESAPLANAN / SİMÜLASYON / SENTETİK) Streamlit ekranlarıyla aynı anlamdadır. */
"use strict";
(() => {
  const params = new URLSearchParams(location.search);
  const EMBED = params.get("embed") === "1";
  if (EMBED) document.body.classList.add("embed");

  // Geniş ekranda telefon çerçevesi pencereye sığacak kadar küçültülür (projeksiyon / dizüstü).
  function fitDevice() {
    const dev = document.getElementById("device");
    if (EMBED || matchMedia("(max-width: 520px)").matches) { dev.style.zoom = ""; return; }
    const s = Math.min(1, (innerHeight - 24) / 868, (innerWidth - 24) / 414);
    dev.style.zoom = s < 1 ? String(s) : "";
  }
  fitDevice();
  addEventListener("resize", fitDevice);

  const view = document.getElementById("view");
  const tabs = document.getElementById("tabs");
  const toastEl = document.getElementById("toast");
  const badge = document.getElementById("badge");

  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const enc = encodeURIComponent;
  const TAGS = { "KESİN": "ok", "TAHMİN": "warn", "SİMÜLASYON": "sim", "HESAPLANAN": "calc", "SENTETİK": "data", "TOY": "data" };
  const tag = (t) => `<span class="tag ${TAGS[t] || "data"}">${esc(t)}</span>`;
  const METHOD = { exact_small: "tam sayım", "cw+ls": "CW + yerel arama", cw: "Clarke–Wright", "cw+ls+tabu": "tabu arama",
    repair: "kesim öncesi onarım", milp: "MILP" };
  const methodText = (m) => METHOD[m] || m;
  const FLEX = { sabit: "Sabit (mesaiden önceki 30 dk)", esnek30: "Esnek (±30 dk)", tam_esnek: "Tam esnek (±60 dk)" };
  const ICON = {
    bell: '<svg viewBox="0 0 24 24"><path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/></svg>',
    seat: '<svg viewBox="0 0 24 24"><path d="M7 4v9h9l2 7"/><path d="M7 13l-1 7"/><path d="M11 9h5"/></svg>',
    x: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M9 9l6 6M15 9l-6 6"/></svg>',
    ok: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.5 2.5L16 9.5"/></svg>',
    bus: '<svg viewBox="0 0 24 24"><rect x="4" y="4" width="16" height="13" rx="3"/><path d="M4 11h16M7.5 20v-3M16.5 20v-3"/></svg>',
  };

  const S = {
    meta: null, me: null, eid: null, tab: "yarin", notes: [], draft: null, saving: false, error: null,
    seenId: 0, toastedId: 0, offline: false,
    sim: { t: null, playing: false, timer: null, vehicle: null },
  };

  async function api(path, opts) {
    const r = await fetch(path, Object.assign({ headers: { Accept: "application/json" } }, opts || {}));
    let body = null;
    try { body = await r.json(); } catch (e) { body = null; }
    if (!r.ok) throw new Error((body && body.error) || `Sunucu hatası (${r.status})`);
    return body;
  }

  const store = {
    get: (k, d) => { try { return localStorage.getItem(k) ?? d; } catch (e) { return d; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* özel mod */ } },
    del: (k) => { try { localStorage.removeItem(k); } catch (e) { /* özel mod */ } },
  };

  // ------------------------------------------------------------------ yardımcılar
  const clock = (iso) => { const d = new Date(iso); return isNaN(d) ? "" : d.toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" }); };
  const dayTitle = (txt) => txt.split(" ").filter((w, i) => i !== 2).join(" "); // "8 Aralık 2026 Salı" -> "8 Aralık Salı"
  const walkOf = (m, stop) => (m.origins.find((o) => o.stop_id === stop) || {}).walk_min;
  const defaultStop = (m) => (m.origins.find((o) => o.is_default) || m.origins[0] || {}).stop_id || "";
  const maxId = (ns) => ns.reduce((a, n) => Math.max(a, n.id), 0);

  function draft() {
    if (!S.draft) {
      const m = S.me;
      S.draft = { status: m.status === "CEVAP_YOK" ? null : m.status, stop: m.chosen_stop || (m.assignment && m.assignment.stop_id) || defaultStop(m) };
    }
    return S.draft;
  }
  function dirty() {
    const d = draft(), m = S.me;
    if (!d.status) return false;
    if (d.status !== m.status) return true;
    return d.status === "EVET" && d.stop !== m.chosen_stop;
  }
  const busy = () => S.meta && S.meta.job && S.meta.job.state === "running";

  // ------------------------------------------------------------------ ekranlar
  function renderLogin(err) {
    tabs.hidden = true;
    view.classList.add("no-tabs");
    const m = S.meta;
    const chips = (S.sample || []).map((e) => `<button type="button" data-eid="${esc(e)}">${esc(e)}</button>`).join("");
    view.innerHTML = `
      <section class="login">
        <div class="brand"><img src="/icon.svg" alt=""><h1>ServisNet</h1><p>Çalışan uygulaması</p></div>
        <article class="card">
          <label class="field">Çalışan numarası
            <input id="eid" list="eids" autocomplete="off" autocapitalize="characters" spellcheck="false" placeholder="ör. E1-006">
          </label>
          <datalist id="eids">${(S.allIds || []).map((e) => `<option value="${esc(e)}">`).join("")}</datalist>
          <button type="button" class="primary" id="login">Giriş yap</button>
          ${err ? `<p class="err">${esc(err)}</p>` : ""}
          <div class="chips">${chips}</div>
          <p class="fine">Demo: şifre yok. Uygulama isim ve ev adresi tutmaz; çalışanlar yalnız numarayla tanınır.</p>
          <p class="fine">${tag(m.data_label)} veri · servis günü ${esc(m.service_date_text)}</p>
        </article>
      </section>`;
    const inp = view.querySelector("#eid");
    view.querySelector("#login").onclick = () => login(inp.value.trim().toUpperCase());
    inp.onkeydown = (e) => { if (e.key === "Enter") login(inp.value.trim().toUpperCase()); };
    view.querySelectorAll("[data-eid]").forEach((b) => { b.onclick = () => login(b.dataset.eid); });
  }

  function planCard(m) {
    const a = m.assignment;
    if (!a) {
      return `<article class="card"><div class="empty"><div class="ico">${ICON.x}</div>
        <b>Yarın için koltuğunuz yok</b><span class="note">${esc(m.note)}</span></div></article>`;
    }
    const r = m.route;
    return `<article class="card hero">
      <div class="top"><span class="when">Alış saatiniz</span>${tag(a.label)}</div>
      <div class="big">${esc(a.pickup)}</div>
      <div class="big-sub">${esc(a.stop_label)}<small>${esc(walkOf(m, a.stop_id) ?? "?")} dk yürüme · araç ${esc(a.vehicle_id)}</small></div>
      <div class="row3">
        <div><b>${esc(a.eta)}</b><small>Maslak'a tahmini varış</small></div>
        <div><b>${esc(a.ride_min)} dk</b><small>yolculuk (sınır ${esc(a.ride_limit_min ?? "—")} dk)</small></div>
        <div><b>${esc(r.load)}/${esc(r.capacity ?? "—")}</b><small>araçta planlı / izin verilen koltuk</small></div>
      </div>
      <p class="note">${esc(m.note)}</p>
    </article>`;
  }

  function reservationCard(m) {
    const d = draft(), b = busy();
    const opts = [["EVET", "Bineceğim"], ["HAYIR", "Binmeyeceğim"]];
    const seg = opts.map(([k, t]) => `<button type="button" data-status="${k}" aria-pressed="${d.status === k}">${t}</button>`).join("");
    const stops = m.origins.map((o) => `<option value="${esc(o.stop_id)}"${o.stop_id === d.stop ? " selected" : ""}>${esc(o.label)} · ${esc(o.walk_min)} dk yürüme${o.is_default ? " (varsayılan)" : ""}</option>`).join("");
    const label = S.saving ? "Gönderiliyor…" : b ? "Plan güncelleniyor…" : "Kaydet";
    const cur = m.status === "CEVAP_YOK" ? "Henüz yanıt vermediniz." : `Şu anki yanıtınız: <b>${esc(m.status_text)}</b>.`;
    return `<article class="card">
      <h3>Yarın servise binecek misiniz?</h3>
      <div class="seg seg2" role="group" aria-label="Yarınki servis">${seg}</div>
      ${d.status === "EVET" ? `<label class="field">Bineceğiniz durak<select id="stop">${stops}</select></label>` : ""}
      <button type="button" class="primary" id="save"${!dirty() || b || S.saving ? " disabled" : ""}>${label}</button>
      <p class="fine">${cur} Değişiklik ${esc(S.meta.cutoff_text)} kesimine kadar plana girer. Demo saati ${esc(S.meta.demo_clock_text)} (SİMÜLASYON).</p>
    </article>`;
  }

  function compareCard(m) {
    const c = m.comparison;
    if (!c) return "";
    const mx = Math.max(c.servis_min, c.transit_min, 1);
    return `<article class="card">
      <h3>Servis mi, toplu taşıma mı?</h3>
      <div class="cmp">
        <span>Servis</span><div class="bar"><i class="w-0" data-w="${(100 * c.servis_min) / mx}"></i></div><b>${esc(c.servis_min)} dk</b>
        <span>Toplu taşıma</span><div class="bar"><i class="pt w-0" data-w="${(100 * c.transit_min) / mx}"></i></div><b>${esc(c.transit_min)} dk</b>
      </div>
      <p class="fine">${tag("HESAPLANAN")} servis = ${esc(c.walk_min)} dk yürüme + plandaki yolculuk. ${tag("TAHMİN")} toplu taşıma kaba formülle hesaplandı; gerçek toplu taşıma verisi değildir.</p>
    </article>`;
  }

  function renderHome() {
    const m = S.me, meta = S.meta;
    const job = meta.job || {};
    view.innerHTML = `
      <header class="hdr"><div><small>Yarınki servis</small><h2>${esc(dayTitle(meta.service_date_text))}</h2></div>
        <div class="who">${esc(m.employee_id)}<small>${esc(m.company)}</small></div></header>
      <div class="stack">
        ${busy() ? `<div class="busy"><span class="spin"></span><span>Plan güncelleniyor… Değişiklik bütün çalışanlar için yeniden hesaplanıyor.</span></div>` : ""}
        ${job.state === "error" ? `<div class="err">Plan güncellenemedi: ${esc(job.error)}</div>` : ""}
        ${S.error ? `<div class="err">${esc(S.error)}</div>` : ""}
        ${S.offline ? `<div class="err">Sunucuya ulaşılamıyor. Bilgisayarda <b>python -m servisnet mobile</b> çalışıyor mu?</div>` : ""}
        ${planCard(m)}
        ${reservationCard(m)}
        ${compareCard(m)}
        <p class="fine center">Varış pencereniz ${esc(m.window[0])}–${esc(m.window[1])} · plan: ${esc(methodText(meta.plan.method))} (${esc(meta.plan.solver_status)}) · bağımsız doğrulayıcı: ${meta.plan.validation_ok ? "0 ihlal" : "İHLAL VAR"}</p>
      </div>`;
    view.querySelectorAll("[data-w]").forEach((i) => { i.style.width = `${Math.max(2, Number(i.dataset.w))}%`; });
    view.querySelectorAll("[data-status]").forEach((b) => {
      b.onclick = () => { draft().status = b.dataset.status; S.error = null; render(); };
    });
    const sel = view.querySelector("#stop");
    if (sel) sel.onchange = () => { draft().stop = sel.value; render(); };
    const save = view.querySelector("#save");
    if (save) save.onclick = saveReservation;
  }

  // ---- araç ekranı: SVG rota şeması + simüle konum
  function project(points, W, H, pad) {
    const lat0 = points.reduce((a, p) => a + p.lat, 0) / points.length;
    const k = Math.cos((lat0 * Math.PI) / 180);
    const xs = points.map((p) => p.lon * k), ys = points.map((p) => p.lat);
    const minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
    const sx = (W - 2 * pad) / Math.max(maxx - minx, 1e-6), sy = (H - 2 * pad) / Math.max(maxy - miny, 1e-6);
    const s = Math.min(sx, sy);
    const ox = (W - s * (maxx - minx)) / 2, oy = (H - s * (maxy - miny)) / 2;
    return (lat, lon) => [ox + s * (lon * k - minx), H - (oy + s * (lat - miny))];
  }

  function renderVehicle() {
    const m = S.me, r = m.route;
    if (!r) {
      view.innerHTML = `<div class="page-title"><h2>Aracım</h2></div><div class="pad"><article class="card"><div class="empty"><div class="ico">${ICON.bus}</div>
        <b>Yarın için aracınız yok</b><span class="note">${esc(m.note)}</span></div></article></div>`;
      return;
    }
    const lo = Math.floor(r.t_start) - 10, hi = Math.ceil(r.t_end) + 5;
    if (S.sim.vehicle !== r.vehicle_id || S.sim.t === null) { S.sim.t = lo; S.sim.vehicle = r.vehicle_id; }
    S.sim.t = Math.min(Math.max(S.sim.t, lo), hi);
    const W = 320, H = 230;
    let mapSvg = "";
    if (r.has_coords) {
      const P = project(r.points, W, H, 34);
      const xy = r.points.map((p) => P(p.lat, p.lon));
      const line = xy.map((q) => q.map((v) => v.toFixed(1)).join(",")).join(" ");
      const marks = r.points.map((p, i) => {
        const [x, y] = xy[i];
        const lbl = p.destination ? `${p.label.split(" ")[0]} ${p.time}` : (p.mine ? `Siz ${p.time}` : p.time);
        const shape = p.destination
          ? `<rect class="dest" x="${x - 7}" y="${y - 7}" width="14" height="14" rx="3"/>`
          : `${p.mine ? `<circle class="ring" cx="${x}" cy="${y}" r="13"/>` : ""}<circle class="stop${p.mine ? " mine" : ""}" cx="${x}" cy="${y}" r="7"/>`;
        const ty = y < 30 ? y + 22 : y - 13;
        return `${shape}<text x="${x}" y="${ty}" text-anchor="middle">${esc(lbl)}</text>`;
      }).join("");
      mapSvg = `<svg class="map" id="map" viewBox="0 0 ${W} ${H}" role="img" aria-label="Rota şeması: duraklar ve Maslak">
        <polyline class="rt" points="${line}"/>${marks}
        <g class="bus" id="bus"><circle r="10"/><path d="M-4.5 -2.5h9M-4.5 1.5h9"/></g></svg>`;
      S.sim.P = P;
    } else {
      mapSvg = `<p class="fine">Bu veri setinde durak koordinatı yok; yalnız çizelge gösterilir.</p>`;
      S.sim.P = null;
    }
    const tl = r.points.map((p) => `<li class="${p.mine ? "mine" : ""}${p.destination ? " dest" : ""}">
        <span class="tm">${esc(p.time)}</span><span class="dot"></span>
        <span>${esc(p.label)}${p.mine ? " — sizin durağınız" : ""}<small>${p.destination ? "varış" : `${esc(p.seats)} koltuk planlı`}</small></span></li>`).join("");
    view.innerHTML = `
      <div class="page-title"><h2>Aracınız ${esc(r.vehicle_id)}</h2><p>${esc(r.type_id)} · ${esc(r.load)} koltuk planlı (izin verilen ${esc(r.capacity ?? "—")}) · ${esc(r.distance_km)} km</p></div>
      <div class="pad">
        <article class="card">
          ${mapSvg}
          <div class="livebox"><div><b id="live-main">—</b><span id="live-sub" class="note"></span></div>${tag("SİMÜLASYON")}</div>
          <div class="player">
            <button type="button" id="play" aria-label="Oynat">${S.sim.playing ? "❚❚" : "▶"}</button>
            <input type="range" id="slider" min="${lo}" max="${hi}" step="1" value="${S.sim.t}" aria-label="Simülasyon saati">
            <span class="t" id="simt">--:--</span>
          </div>
          <p class="fine">Konum, plan çizelgesinden ara değerlenir; gerçek GPS değildir. Üretimde sürücü uygulaması konumu 30 sn'de bir gönderir (KE1 H7). İnternetsiz demo olduğu için harita altlığı yoktur.</p>
        </article>
        <article class="card"><h3>Güzergâh</h3><ol class="tl">${tl}</ol></article>
      </div>`;
    const slider = view.querySelector("#slider");
    slider.oninput = () => { S.sim.t = Number(slider.value); updatePosition(); };
    view.querySelector("#play").onclick = () => togglePlay(lo, hi);
    updatePosition();
  }

  let posSeq = 0;
  async function updatePosition() {
    const seq = ++posSeq;
    const t = S.sim.t;
    let p;
    try { p = await api(`/api/position?eid=${enc(S.eid)}&t=${t}`); } catch (e) { return; }
    if (seq !== posSeq || S.tab !== "arac") return;
    const main = document.getElementById("live-main"), sub = document.getElementById("live-sub"), st = document.getElementById("simt");
    if (!main) return;
    st.textContent = p.time;
    main.textContent = p.durum === "kalkmadı" ? "Araç henüz yola çıkmadı" : p.durum === "varıldı" ? "Maslak'a varıldı" : "Araç yolda";
    const parts = [];
    if (!p.passed_my_stop) parts.push(p.minutes_to_pickup > 0 ? `alışınıza ${p.minutes_to_pickup} dk` : "araç durağınızda");
    else parts.push("durağınızdan geçti");
    if (p.sonraki && p.durum !== "varıldı") parts.push(`sonraki: ${p.sonraki_label}`);
    sub.textContent = parts.join(" · ");
    const bus = document.getElementById("bus");
    if (bus && S.sim.P && p.lat !== null && p.lat !== undefined) {
      const [x, y] = S.sim.P(p.lat, p.lon);
      bus.setAttribute("transform", `translate(${x.toFixed(1)},${y.toFixed(1)})`);
    }
  }

  function stopPlay() {
    if (S.sim.timer) clearInterval(S.sim.timer);
    S.sim.timer = null;
    S.sim.playing = false;
  }
  function togglePlay(lo, hi) {
    const btn = view.querySelector("#play");
    if (S.sim.playing) { stopPlay(); btn.textContent = "▶"; return; }
    if (S.sim.t >= hi) S.sim.t = lo;
    S.sim.playing = true;
    btn.textContent = "❚❚";
    S.sim.timer = setInterval(() => {
      S.sim.t += 1;
      const s = view.querySelector("#slider");
      if (s) s.value = S.sim.t;
      updatePosition();
      if (S.sim.t >= hi) { stopPlay(); const b = view.querySelector("#play"); if (b) b.textContent = "▶"; }
    }, 500);
  }

  function renderNotifications() {
    const seen = S.seenId;
    const items = S.notes.map((n) => {
      const ic = n.kind === "IPTAL" ? ICON.x : n.kind === "YENI" ? ICON.ok : ICON.bell;
      const title = n.own_change ? "Değişikliğiniz plana işlendi" : "Planınız güncellendi";
      return `<li class="nitem k-${esc(n.kind)}${n.id > seen ? " unread" : ""}"><span class="nic">${ic}</span>
        <div><b>${title}</b><p>${esc(n.text)}</p><small>${esc(clock(n.created_at))}${n.own_change ? "" : " · başka bir çalışanın değişikliği sonrası yeniden planlama"}</small></div></li>`;
    }).join("");
    view.innerHTML = `
      <div class="page-title"><h2>Bildirimler</h2><p>Yalnız planınız değiştiğinde bildirim alırsınız.</p></div>
      <div class="pad">
        ${items ? `<ul class="nlist">${items}</ul>` : `<article class="card"><div class="empty"><div class="ico">${ICON.bell}</div><b>Bildirim yok</b>
          <span class="note">Durağınız, alış saatiniz, aracınız ya da varış saatiniz değişirse burada görürsünüz.</span></div></article>`}
        <p class="fine">Her gün bildirim gönderilmez; yalnız değişiklikte (ara rapor 5.c). Teslim SİMÜLASYON: gerçek push/SMS yok, uygulama sunucuyu birkaç saniyede bir yoklar.</p>
      </div>`;
    S.seenId = maxId(S.notes);
    store.set(`sn-seen-${S.eid}`, String(S.seenId));
    updateBadge();
  }

  function renderProfile() {
    const m = S.me, meta = S.meta;
    const stops = m.origins.map((o) => `<dt>${esc(o.label)}</dt><dd>${esc(o.walk_min)} dk${o.is_default ? " · varsayılan" : ""}</dd>`).join("");
    view.innerHTML = `
      <div class="page-title"><h2>Profil</h2></div>
      <div class="pad">
        <article class="card">
          <div class="avatar">${esc(m.employee_id.split("-")[0])}</div>
          <dl class="kv">
            <dt>Çalışan numarası</dt><dd>${esc(m.employee_id)}</dd>
            <dt>Şirket</dt><dd>${esc(m.company)}</dd>
            <dt>Mesai başlangıcı</dt><dd>${esc(m.shift_start)}</dd>
            <dt>Çalışma düzeni</dt><dd>${esc(FLEX[m.flex_class] || m.flex_class)}</dd>
            <dt>Maslak'a varış pencereniz</dt><dd>${esc(m.window[0])}–${esc(m.window[1])}</dd>
          </dl>
        </article>
        <article class="card"><h3>Kayıtlı duraklar (yürüme)</h3><dl class="kv">${stops}</dl></article>
        <article class="card"><h3>Veri ve gizlilik</h3>
          <p class="fine">${tag(meta.data_label)} Bu demo ${meta.data_label === "TOY" ? "elle kontrol edilebilir küçük örnek" : "sentetik"} veriyle çalışır. İsim ve ev adresi tutulmaz; yalnız çalışan numarası ve en yakın duraklar. Tasarımda konum yalnız yolculuk sırasında ve açık rızayla kullanılır; bu demoda araç konumu SİMÜLASYON'dur.</p>
          <p class="fine">Plan: ${esc(methodText(meta.plan.method))} · ${esc(meta.plan.solver_status)} · ${esc(meta.plan.vehicles)} araç · oluşturulma ${esc(clock(meta.plan.created_at))}</p>
        </article>
        ${EMBED ? "" : '<button type="button" class="ghost" id="logout">Çıkış yap</button>'}
      </div>`;
    const lo = view.querySelector("#logout");
    if (lo) lo.onclick = logout;
  }

  function render() {
    if (!S.eid || !S.me) return renderLogin();
    tabs.hidden = false;
    view.classList.remove("no-tabs");
    tabs.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === S.tab));
    const top = view.scrollTop;
    if (S.tab !== "arac") stopPlay();
    ({ yarin: renderHome, arac: renderVehicle, bildirim: renderNotifications, profil: renderProfile }[S.tab] || renderHome)();
    view.scrollTop = top;
    updateBadge();
  }

  function updateBadge() {
    const n = S.notes.filter((x) => x.id > S.seenId).length;
    badge.hidden = n === 0 || !S.eid;
    badge.textContent = n > 9 ? "9+" : String(n);
  }

  let toastTimer = null;
  function showToast(n) {
    const title = n.own_change ? "Değişikliğiniz plana işlendi" : "Planınız güncellendi";
    toastEl.innerHTML = `<img src="/icon.svg" alt=""><div><b>ServisNet<small>şimdi · ${title}</small></b><p>${esc(n.text)}</p></div>`;
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toastEl.hidden = true; }, 7000);
  }
  toastEl.onclick = () => { toastEl.hidden = true; S.tab = "bildirim"; render(); };
  tabs.querySelectorAll(".tab").forEach((t) => { t.onclick = () => { S.tab = t.dataset.tab; render(); view.scrollTop = 0; }; });

  // ------------------------------------------------------------------ eylemler
  async function login(eid) {
    if (!eid) return renderLogin("Çalışan numaranızı yazın.");
    try {
      const me = await api(`/api/me?eid=${enc(eid)}`);
      S.eid = eid; S.me = me; S.draft = null; S.error = null; S.tab = "yarin";
      S.notes = await api(`/api/notifications?eid=${enc(eid)}`);
      S.toastedId = maxId(S.notes);
      S.seenId = Number(store.get(`sn-seen-${eid}`, "0")) || 0;
      if (!EMBED && !params.get("eid")) store.set("sn-eid", eid);
      render();
    } catch (e) {
      renderLogin(e.message);
    }
  }

  function logout() {
    stopPlay();
    store.del("sn-eid");
    S.eid = null; S.me = null; S.notes = []; S.draft = null;
    renderLogin();
  }

  async function saveReservation() {
    const d = draft();
    S.saving = true; S.error = null; render();
    try {
      const r = await api("/api/reservation", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ employee_id: S.eid, status: d.status, stop_id: d.status === "EVET" ? d.stop : "" }),
      });
      S.meta.job = r.job;
    } catch (e) {
      S.error = e.message;
    } finally {
      S.saving = false;
      render();
    }
  }

  // ------------------------------------------------------------------ yoklama (bildirim teslimi SİMÜLASYON)
  async function poll() {
    try {
      const meta = await api("/api/meta");
      const planChanged = !S.meta || meta.plan.version !== S.meta.plan.version;
      const jobChanged = !S.meta || (meta.job && S.meta.job && meta.job.state !== S.meta.job.state);
      const wasOffline = S.offline;
      S.meta = meta; S.offline = false;
      document.getElementById("sb-clock").textContent = (meta.demo_clock_text.split(" ").pop() || "");
      if (!S.eid) return;
      const notes = await api(`/api/notifications?eid=${enc(S.eid)}`);
      const fresh = notes.filter((n) => n.id > S.toastedId);
      S.notes = notes;
      if (fresh.length) { S.toastedId = maxId(notes); showToast(fresh[0]); }
      if (planChanged) { S.me = await api(`/api/me?eid=${enc(S.eid)}`); S.draft = null; }
      // araç ekranında oynatma sürerken yalnız plan değişirse yeniden çiz
      if (planChanged || wasOffline || (S.tab !== "arac" && (jobChanged || fresh.length))) render();
      else updateBadge();
    } catch (e) {
      if (!S.offline) { S.offline = true; if (S.eid && S.tab === "yarin") render(); }
    }
  }

  async function init() {
    try {
      S.meta = await api("/api/meta");
      document.getElementById("sb-clock").textContent = (S.meta.demo_clock_text.split(" ").pop() || "");
      const emps = await api("/api/employees");
      S.allIds = emps.map((e) => e.employee_id);
      S.sample = S.allIds.slice(0, 8);
    } catch (e) {
      view.innerHTML = `<div class="pad"><p class="err">Sunucuya ulaşılamıyor: ${esc(e.message)}</p></div>`;
      return;
    }
    const eid = params.get("eid") || (EMBED ? null : store.get("sn-eid", null));
    if (eid) await login(eid.toUpperCase()); else renderLogin();
    setInterval(poll, 2000);
  }

  init();
})();
