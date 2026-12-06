/* ServisNet çalışan uygulaması (demo istemcisi). Dış kütüphane ve ağ kaynağı yok; yalnız yerel API (/api/...).
   Dürüstlük etiketleri (KESİN / TAHMİN / HESAPLANAN / SİMÜLASYON / SENTETİK / TOY) Streamlit ekranlarıyla aynı
   anlamdadır; telefonda yumuşak rozetlerle ve "Demo modu" panelinde gösterilir. CSP gereği satır içi stil yok:
   stiller style.css'te, ölçüler (çubuk genişliği) JS ile CSSOM üzerinden verilir. */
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
  const sheet = document.getElementById("sheet");
  const sheetTitle = document.getElementById("sheet-title");
  const sheetBody = document.getElementById("sheet-body");

  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const enc = encodeURIComponent;

  // ---- etiketler: anlam aynı, görünüm yumuşak rozet
  const LABEL = {
    "KESİN": ["ok", "Kesin"], "TAHMİN": ["warn", "Tahmin"], "HESAPLANAN": ["calc", "Hesaplanan"],
    "SİMÜLASYON": ["sim", "Simülasyon"], "SENTETİK": ["data", "Sentetik veri"], "SENTETIK": ["data", "Sentetik veri"],
    "TOY": ["data", "Toy veri"],
  };
  const chip = (t, extra) => { const [k, txt] = LABEL[t] || ["data", t]; return `<span class="chip ${k}">${esc(extra || txt)}</span>`; };

  const METHOD = { exact_small: "Tam sayım", "cw+ls": "Clarke–Wright + yerel arama", cw: "Clarke–Wright",
    "cw+ls+tabu": "Tabu arama", repair: "Kesim öncesi onarım", milp: "MILP" };
  const STATUS = { OPTIMAL: "Optimal (kanıtlı)", FEASIBLE: "Uygun çözüm (optimallik iddiası yok)" };
  const FLEX = { sabit: "Sabit (mesaiden önceki 30 dk)", esnek30: "Esnek (±30 dk)", tam_esnek: "Tam esnek (±60 dk)" };

  const svg = (d, cls) => `<svg class="ic${cls ? ` ${cls}` : ""}" viewBox="0 0 24 24" aria-hidden="true">${d}</svg>`;
  const ICON = {
    bell: svg('<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>'),
    x: svg('<circle cx="12" cy="12" r="9"/><path d="M9 9l6 6M15 9l-6 6"/>'),
    ok: svg('<circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.5 2.5L16 9.5"/>'),
    check: svg('<path d="M5 12.5l4.5 4.5L19 7.5"/>'),
    bus: svg('<rect x="4" y="3.5" width="16" height="14" rx="3"/><path d="M4 11h16M7.5 20.5v-3M16.5 20.5v-3"/><path d="M8 14.3h.01M16 14.3h.01"/>'),
    train: svg('<rect x="5.5" y="3" width="13" height="14" rx="3.5"/><path d="M5.5 10h13M8.5 21l2-4M15.5 21l-2-4"/><path d="M9 13.5h.01M15 13.5h.01"/>'),
    walk: svg('<circle cx="13.5" cy="4.5" r="1.7"/><path d="M10 21l2.2-6.2L9.8 12l1.2-5 3 3.2h3.2M8.6 12.6L8 9.2 11 7M12.2 14.8L15 21"/>'),
    clock: svg('<circle cx="12" cy="12" r="9"/><path d="M12 7v5.2l3.2 2"/>'),
    info: svg('<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.6h.01"/>'),
    shield: svg('<path d="M12 3l7 3v5.2c0 4.4-3 7.9-7 9.8-4-1.9-7-5.4-7-9.8V6z"/><path d="M9 12l2 2 4-4"/>'),
    alert: svg('<path d="M12 3.5l9 16H3z"/><path d="M12 10v4.5M12 17.2h.01"/>'),
    chev: svg('<path d="M9.5 6l6 6-6 6"/>'),
    pin: svg('<path d="M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>'),
    flag: svg('<path d="M5.5 21V4M5.5 4.5h11l-2.2 4 2.2 4h-11"/>'),
    bolt: svg('<path d="M13 3L5 13.5h6L10 21l8-10.5h-6z"/>'),
    lock: svg('<rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>'),
    db: svg('<ellipse cx="12" cy="6" rx="7" ry="2.8"/><path d="M5 6v12c0 1.5 3.1 2.8 7 2.8s7-1.3 7-2.8V6M5 12c0 1.5 3.1 2.8 7 2.8s7-1.3 7-2.8"/>'),
    signal: svg('<circle cx="12" cy="12" r="2"/><path d="M8.2 8.2a5.4 5.4 0 0 0 0 7.6M15.8 8.2a5.4 5.4 0 0 1 0 7.6M5.4 5.4a9.4 9.4 0 0 0 0 13.2M18.6 5.4a9.4 9.4 0 0 1 0 13.2"/>'),
    play: svg('<path d="M8 5.5v13l10.5-6.5z"/>', "solid"),
    pause: svg('<rect x="6.5" y="5.5" width="4" height="13" rx="1.2"/><rect x="13.5" y="5.5" width="4" height="13" rx="1.2"/>', "solid"),
  };

  const S = {
    meta: null, me: null, eid: null, tab: "yarin", notes: [], draft: null, saving: false, error: null,
    seenId: 0, toastedId: 0, offline: false, sheet: null,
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
  const stopName = (m, stop) => (m.origins.find((o) => o.stop_id === stop) || {}).label || stop;
  const defaultStop = (m) => (m.origins.find((o) => o.is_default) || m.origins[0] || {}).stop_id || "";
  const maxId = (ns) => ns.reduce((a, n) => Math.max(a, n.id), 0);
  const dest = () => (S.meta && S.meta.destination) || "Maslak";
  const dataName = () => (S.meta.data_label === "TOY" ? "Toy veri" : "Sentetik veri");
  const pct = (a, b) => (b ? Math.max(0, Math.min(100, (100 * a) / b)) : 0);
  const leftText = (min) => (min >= 60 ? `${Math.floor(min / 60)} sa${min % 60 ? ` ${min % 60} dk` : ""} kaldı` : `${min} dk kaldı`);
  // Çubuk genişlikleri: CSP satır içi stile izin vermez; data-w özniteliğinden CSSOM ile verilir.
  const applyWidths = (root) => root.querySelectorAll("[data-w]").forEach((i) => { i.style.width = `${Math.max(3, Number(i.dataset.w))}%`; });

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

  // ------------------------------------------------------------------ bilgi paneli (alt sayfa)
  function infoRow(icon, title, text) {
    return `<li><span class="ir-ic">${icon}</span><div><b>${title}</b><p>${text}</p></div></li>`;
  }
  const SHEETS = {
    demo: () => {
      const meta = S.meta;
      const data = meta.data_label === "TOY"
        ? "Elle denetlenebilir küçük örnek (3 durak). Durak adları ve konumlar gerçek değildir."
        : "Çalışan sayıları ve oranlar ara rapordan; konumlar, süreler ve günlük olaylar sentetiktir. Varış noktası yaklaşık konumdur.";
      return ["Demo modu", `
        <p class="lead">Bu uygulama jüri demosu için bilgisayarda çalışır; internet gerekmez. Ekrandaki plan, şirket panelinin okuduğu plan dosyasının aynısıdır.</p>
        <ul class="ilist">
          ${infoRow(ICON.clock, `Demo saati ${esc(meta.demo_time)}`, `Saat sabittir: rezervasyon kesiminden (${esc(meta.cutoff_text)}) bir saat öncesi. ${chip("SİMÜLASYON")}`)}
          ${infoRow(ICON.db, dataName(), `${data} ${chip(meta.data_label)}`)}
          ${infoRow(ICON.signal, "Araç konumu", `Plan çizelgesinden hesaplanır; gerçek GPS değildir. ${chip("SİMÜLASYON")}`)}
          ${infoRow(ICON.bell, "Bildirimler", `Gerçek push/SMS yoktur; uygulama sunucuyu birkaç saniyede bir yoklar. ${chip("SİMÜLASYON")}`)}
          ${infoRow(ICON.lock, "Giriş ve gizlilik", "Şifre yoktur. Kişi adı ve ev adresi tutulmaz; çalışanlar yalnız numarayla tanınır.")}
        </ul>
        <h4>Etiketlerin anlamı</h4>
        <dl class="legend">
          <dt>${chip("KESİN")}</dt><dd>Rezervasyonla ayrılmış koltuk.</dd>
          <dt>${chip("TAHMİN")}</dt><dd>Yanıt vermeyenler için geçmişten ayrılan koltuk ya da kaba formülle bulunan süre; garanti değildir.</dd>
          <dt>${chip("HESAPLANAN")}</dt><dd>Plandan hesaplanan saat ve süreler.</dd>
          <dt>${chip("SİMÜLASYON")}</dt><dd>Demo için üretilen saat, konum ve bildirim teslimi.</dd>
        </dl>`];
    },
    compare: () => {
      const m = S.me, c = m.comparison, a = m.assignment;
      const ride = c.servis_min - c.walk_min;
      return ["Bu karşılaştırma nasıl yapılır?", `
        <ul class="ilist">
          ${infoRow(ICON.bus, `Servis: ${esc(c.servis_min)} dk ${chip("HESAPLANAN")}`, `${esc(c.walk_min)} dk yürüme + ${esc(ride)} dk ${a ? "plandaki yolculuk" : "doğrudan sürüş (plana girmediniz)"}. Kaynağı şirket panelindeki planın aynısıdır.`)}
          ${infoRow(ICON.train, `Toplu taşıma: ≈${esc(c.transit_min)} dk ${chip("TAHMİN")}`, "Kaba formül: yürüme + 10 dk bekleme/aktarma + yol mesafesi 20 km/sa ortalama hızla (+10 dk Boğaz geçişi). Gerçek sefer verisi değildir.")}
        </ul>
        <p class="fine">Fark yalnız fikir vermek içindir; trafik ve aktarma koşulları hesaba katılmaz.</p>`];
    },
    plan: () => {
      const m = S.me, p = S.meta.plan;
      return ["Plan bilgisi", `
        <dl class="kv">
          <dt>Yöntem</dt><dd>${esc(METHOD[p.method] || p.method)}</dd>
          <dt>Çözücü durumu</dt><dd>${esc(STATUS[p.solver_status] || p.solver_status)}</dd>
          <dt>Araç sayısı</dt><dd>${esc(p.vehicles)}</dd>
          <dt>Bağımsız doğrulama</dt><dd class="${p.validation_ok ? "okc" : "bad"}">${p.validation_ok ? "0 ihlal" : "İhlal var"}</dd>
          <dt>Son hesaplama</dt><dd>${esc(clock(p.created_at))}</dd>
          <dt>${esc(dest())}'a varış pencereniz</dt><dd>${esc(m.window[0])}–${esc(m.window[1])}</dd>
        </dl>
        <p class="fine">Kesimden önceki değişiklikler planı onarır: yalnız etkilenen aracın saatleri değişebilir. Tam çözüm kesimde (${esc(S.meta.cutoff_text)}) bir kez çalışır.</p>`];
    },
    live: () => ["Canlı konum nasıl gösteriliyor?", `
      <ul class="ilist">
        ${infoRow(ICON.signal, `Simülasyon ${chip("SİMÜLASYON")}`, "Araç konumu plan çizelgesinden ara değerlenir; gerçek GPS değildir. Kaydırıcı ve ▶ ile günü oynatabilirsiniz.")}
        ${infoRow(ICON.bus, "Üretimde", "Sürücü uygulaması konumu 30 saniyede bir gönderir (KE1 H7).")}
        ${infoRow(ICON.pin, "Harita", "İnternetsiz demo olduğu için harita altlığı yoktur; şema durakların göreli konumunu gösterir.")}
      </ul>`],
  };

  function openSheet(key) {
    const f = SHEETS[key];
    if (!f || !S.meta) return;
    const [title, html] = f();
    S.sheet = key;
    sheetTitle.textContent = title;
    sheetBody.innerHTML = html;
    sheet.hidden = false;
    requestAnimationFrame(() => sheet.classList.add("open"));
    sheet.querySelector(".sheet-close").focus();
  }
  function closeSheet() {
    S.sheet = null;
    sheet.classList.remove("open");
    setTimeout(() => { if (!S.sheet) sheet.hidden = true; }, 220);
  }
  sheet.querySelectorAll("[data-close]").forEach((b) => { b.onclick = closeSheet; });
  addEventListener("keydown", (e) => { if (e.key === "Escape" && S.sheet) closeSheet(); });
  document.getElementById("demo-pill").onclick = () => openSheet("demo");
  const bindSheets = (root) => root.querySelectorAll("[data-sheet]").forEach((b) => { b.onclick = () => openSheet(b.dataset.sheet); });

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
          <small class="eyebrow mt">Hızlı giriş</small>
          <div class="chips">${chips}</div>
        </article>
        <button type="button" class="login-foot" data-sheet="demo">${ICON.info}<span>Demo: şifre yok · ${esc(dataName())} · servis günü ${esc(dayTitle(m.service_date_text))}</span></button>
      </section>`;
    const inp = view.querySelector("#eid");
    view.querySelector("#login").onclick = () => login(inp.value.trim().toUpperCase());
    inp.onkeydown = (e) => { if (e.key === "Enter") login(inp.value.trim().toUpperCase()); };
    view.querySelectorAll("[data-eid]").forEach((b) => { b.onclick = () => login(b.dataset.eid); });
    bindSheets(view);
  }

  // Bilet görünümlü plan kartı: alış → varış, ardından doluluk ve yolculuk sınırı.
  function planCard(m) {
    const a = m.assignment;
    if (!a) {
      const hint = m.status === "HAYIR" ? "Fikriniz değişirse aşağıdan bildirebilirsiniz." : "Binecekseniz aşağıdan bildirin; plan güncellenir.";
      return `<article class="card ticket empty-ticket"><div class="empty"><div class="ico">${ICON.bus}</div>
        <b>Yarın için koltuğunuz yok</b><span class="note">${esc(m.note)}</span><span class="note">${hint}</span></div></article>`;
    }
    const r = m.route;
    const kesin = a.label === "KESİN";
    const pill = kesin ? `<span class="pill ok"><i></i>Kesin rezervasyon</span>` : `<span class="pill warn"><i></i>Tahmini koltuk</span>`;
    const walk = a.walk_min ?? walkOf(m, a.stop_id);
    const limit = a.ride_limit_min;
    return `<article class="card ticket">
      <div class="t-head">${pill}<span class="plate">${ICON.bus}${esc(a.vehicle_id)}</span></div>
      <div class="journey">
        <div class="j-end">
          <small class="eyebrow">Alış</small>
          <b class="j-time">${esc(a.pickup)}</b>
          <span class="j-place">${esc(a.stop_label)}</span>
          <span class="j-sub">${ICON.walk}${esc(walk ?? "?")} dk yürüme</span>
        </div>
        <div class="j-mid" aria-label="${esc(a.ride_min)} dakika yolculuk">
          <span class="j-dur">${esc(a.ride_min)} dk</span>
          <span class="j-line"><i></i></span>
        </div>
        <div class="j-end right">
          <small class="eyebrow">Varış</small>
          <b class="j-time muted">${esc(a.eta)}</b>
          <span class="j-place">${esc(dest())}</span>
          <span class="j-sub">plana göre</span>
        </div>
      </div>
      <div class="perf" aria-hidden="true"></div>
      <div class="t-stats">
        <div class="stat">
          <div class="s-top"><span>Araç doluluğu</span><b>${esc(r.load)}<small>/${esc(r.capacity ?? "—")}</small></b></div>
          <div class="meter"><i data-w="${pct(r.load, r.capacity)}"></i></div>
          <small class="s-foot">planlı / kullanılabilir koltuk</small>
        </div>
        <div class="stat">
          <div class="s-top"><span>Yolculuk</span><b>${esc(a.ride_min)}<small> dk</small></b></div>
          <div class="meter alt"><i data-w="${pct(a.ride_min, limit)}"></i></div>
          <small class="s-foot">${limit ? `en fazla ${esc(limit)} dk` : "sınır yok"}</small>
        </div>
      </div>
      ${kesin ? "" : `<p class="t-note">${ICON.info}<span>${esc(m.note)}</span></p>`}
    </article>`;
  }

  function reservationCard(m) {
    const d = draft(), b = busy();
    const meta = S.meta;
    const opts = [["EVET", "Bineceğim", ICON.check], ["HAYIR", "Binmeyeceğim", ICON.x]];
    const seg = opts.map(([k, t, ic]) => `<button type="button" class="opt opt-${k === "EVET" ? "yes" : "no"}" data-status="${k}" aria-pressed="${d.status === k}">${ic}<span>${t}</span></button>`).join("");
    const stops = m.origins.map((o) => `<button type="button" class="stopopt" data-stop="${esc(o.stop_id)}" aria-pressed="${o.stop_id === d.stop}">
        <span class="radio"></span><span class="so-main"><b>${esc(o.label)}</b><small>${ICON.walk}${esc(o.walk_min)} dk yürüme</small></span>
        ${o.is_default ? '<span class="mini">Varsayılan</span>' : ""}</button>`).join("");
    let action;
    if (S.saving || b) {
      action = `<div class="saved busy-row"><span class="spin"></span><span>${S.saving ? "Gönderiliyor…" : "Plan güncelleniyor…"}</span></div>`;
    } else if (dirty()) {
      action = `<button type="button" class="primary" id="save">Değişikliği kaydet</button>`;
    } else if (m.status === "CEVAP_YOK") {
      action = `<div class="saved idle">${ICON.info}<span>Henüz yanıt vermediniz. Seçiminizi işaretleyin.</span></div>`;
    } else {
      const where = m.status === "EVET" && m.chosen_stop ? ` · ${esc(stopName(m, m.chosen_stop))}` : "";
      action = `<div class="saved">${ICON.ok}<span>Yanıtınız kayıtlı: <b>${esc(m.status_text)}</b>${where}</span></div>`;
    }
    return `<article class="card resv">
      <div class="card-head"><h3>Yarın servise binecek misiniz?</h3></div>
      <div class="deadline">${ICON.clock}<span>Son değişiklik <b>${esc(meta.cutoff_time)}</b></span><em>${esc(leftText(meta.minutes_to_cutoff))}</em></div>
      <div class="choice" role="group" aria-label="Yarınki servis">${seg}</div>
      ${d.status === "EVET" ? `<small class="eyebrow mt">Biniş durağı</small><div class="stops" role="group" aria-label="Biniş durağı">${stops}</div>` : ""}
      ${action}
    </article>`;
  }

  function compareCard(m) {
    const c = m.comparison;
    if (!c) return "";
    const mx = Math.max(c.servis_min, c.transit_min, 1);
    const ride = c.servis_min - c.walk_min;
    const diff = Math.round(c.transit_min - c.servis_min);
    const verdict = diff >= 3
      ? `<div class="verdict good">${ICON.bolt}<span>Servisle yaklaşık <b>${diff} dk</b> daha kısa</span></div>`
      : diff <= -3
        ? `<div class="verdict">${ICON.train}<span>Toplu taşıma yaklaşık <b>${-diff} dk</b> daha kısa görünüyor</span></div>`
        : `<div class="verdict">${ICON.clock}<span>İki seçenek yaklaşık aynı sürede</span></div>`;
    return `<article class="card">
      <div class="card-head"><h3>Servis mi, toplu taşıma mı?</h3>
        <button type="button" class="icon-btn" data-sheet="compare" aria-label="Nasıl hesaplanır?">${ICON.info}</button></div>
      <div class="vs">
        <div class="vs-tile svc">
          <div class="vs-top"><span class="vs-ic">${ICON.bus}</span><span>Servis</span></div>
          <b class="vs-num">${esc(c.servis_min)}<small> dk</small></b>
          <div class="meter"><i data-w="${(100 * c.servis_min) / mx}"></i></div>
          <small class="vs-sub">${esc(c.walk_min)} dk yürüme + ${esc(ride)} dk ${m.assignment ? "yolculuk" : "sürüş"}</small>
        </div>
        <div class="vs-tile pt">
          <div class="vs-top"><span class="vs-ic">${ICON.train}</span><span>Toplu taşıma</span></div>
          <b class="vs-num">≈${esc(c.transit_min)}<small> dk</small></b>
          <div class="meter grey"><i data-w="${(100 * c.transit_min) / mx}"></i></div>
          <small class="vs-sub">kaba tahmin</small>
        </div>
      </div>
      ${verdict}
    </article>`;
  }

  function planRow() {
    const p = S.meta.plan;
    const ok = p.validation_ok;
    return `<button type="button" class="planrow${ok ? "" : " bad"}" data-sheet="plan">
      <span class="pr-ic">${ok ? ICON.shield : ICON.alert}</span>
      <span class="pr-main"><b>${ok ? "Plan doğrulandı" : "Planda ihlal var"}</b><small>${esc(METHOD[p.method] || p.method)} · bağımsız doğrulayıcı: ${ok ? "0 ihlal" : "ihlal var"}</small></span>
      ${ICON.chev}</button>`;
  }

  function renderHome() {
    const m = S.me, meta = S.meta;
    const job = meta.job || {};
    view.innerHTML = `
      <header class="hdr"><div><small>Yarınki servis</small><h2>${esc(dayTitle(meta.service_date_text))}</h2></div>
        <div class="who"><span class="av">${esc(m.employee_id.split("-")[0])}</span><div>${esc(m.employee_id)}<small>${esc(m.company)}</small></div></div></header>
      <div class="stack">
        ${busy() ? `<div class="busy"><span class="spin"></span><span>Plan güncelleniyor… Yalnız etkilenen aracın saatleri değişebilir.</span></div>` : ""}
        ${job.state === "error" ? `<div class="err">Plan güncellenemedi: ${esc(job.error)}</div>` : ""}
        ${S.error ? `<div class="err">${esc(S.error)}</div>` : ""}
        ${S.offline ? `<div class="err">Sunucuya ulaşılamıyor. Bilgisayarda <b>python -m servisnet mobile</b> çalışıyor mu?</div>` : ""}
        ${planCard(m)}
        ${reservationCard(m)}
        ${compareCard(m)}
        ${planRow()}
      </div>`;
    applyWidths(view);
    bindSheets(view);
    view.querySelectorAll("[data-status]").forEach((b) => {
      b.onclick = () => { draft().status = b.dataset.status; S.error = null; render(); };
    });
    view.querySelectorAll("[data-stop]").forEach((b) => {
      b.onclick = () => { draft().stop = b.dataset.stop; render(); };
    });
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
    const W = 320, H = 220;
    let mapSvg = "";
    if (r.has_coords) {
      const P = project(r.points, W, H, 38);
      const xy = r.points.map((p) => P(p.lat, p.lon));
      const line = xy.map((q) => q.map((v) => v.toFixed(1)).join(",")).join(" ");
      // Rota dikeyse etiketler noktanın yanına, yataysa üstüne yazılır (çizgi ve araç simgesiyle çakışmasın).
      const spanX = Math.max(...xy.map((q) => q[0])) - Math.min(...xy.map((q) => q[0]));
      const spanY = Math.max(...xy.map((q) => q[1])) - Math.min(...xy.map((q) => q[1]));
      const side = spanY > spanX;
      const few = r.points.length <= 4;  // uzun rotada yalnız ilk durak, sizin durağınız ve varış yazılır
      const marks = r.points.map((p, i) => {
        const [x, y] = xy[i];
        const name = p.destination ? p.label : (p.mine ? "Siz" : p.label);
        const shape = p.destination
          ? `<rect class="dest" x="${x - 8}" y="${y - 8}" width="16" height="16" rx="4"/><path class="dest-f" d="M${x - 2.5} ${y + 4}V${y - 4}h5l-1 2 1 2h-5"/>`
          : `${p.mine ? `<circle class="ring" cx="${x}" cy="${y}" r="14"/>` : ""}<circle class="stop${p.mine ? " mine" : ""}${few || p.mine ? "" : " sm"}" cx="${x}" cy="${y}" r="${few || p.mine ? 7 : 5}"/>`;
        if (!(few || p.mine || p.destination || i === 0)) return shape;
        let tx = x, ty = y < 34 ? y + 24 : y - 15, anchor = "middle";
        if (side) { const right = x < W - 110; tx = right ? x + 20 : x - 20; ty = y + 4; anchor = right ? "start" : "end"; }
        return `${shape}<text x="${tx.toFixed(1)}" y="${ty.toFixed(1)}" text-anchor="${anchor}"><tspan class="tn">${esc(name)}</tspan><tspan class="tt" dx="5">${esc(p.time)}</tspan></text>`;
      }).join("");
      mapSvg = `<svg class="map" id="map" viewBox="0 0 ${W} ${H}" role="img" aria-label="Rota şeması: duraklar ve ${esc(dest())}">
        <polyline class="rt-shadow" points="${line}"/><polyline class="rt" points="${line}"/>${marks}
        <g class="bus" id="bus"><circle class="halo" r="15"/><circle r="10"/><path d="M-4.5 -2.5h9M-4.5 1.5h9"/></g></svg>`;
      S.sim.P = P;
    } else {
      mapSvg = `<p class="fine">Bu veri setinde durak koordinatı yok; yalnız çizelge gösterilir.</p>`;
      S.sim.P = null;
    }
    const tl = r.points.map((p) => `<li class="${p.mine ? "mine" : ""}${p.destination ? " dest" : ""}">
        <span class="tm">${esc(p.time)}</span><span class="dot"></span>
        <span class="tl-main"><b>${esc(p.label)}</b>${p.mine ? '<span class="mini accent">Sizin durağınız</span>' : ""}
        <small>${p.destination ? "varış" : `${esc(p.seats)} koltuk biniş`}</small></span></li>`).join("");
    view.innerHTML = `
      <div class="page-title"><h2>Aracınız</h2></div>
      <div class="pad">
        <article class="card vcard">
          <span class="plate lg">${ICON.bus}${esc(r.vehicle_id)}</span>
          <div class="vfacts">
            <div><b>${esc(r.seats ?? "—")}</b><small>koltuklu araç</small></div>
            <div><b>${esc(r.load)}/${esc(r.capacity ?? "—")}</b><small>planlı koltuk</small></div>
            <div><b>${esc(String(r.distance_km).replace(".", ","))}</b><small>km rota</small></div>
          </div>
        </article>
        <article class="card">
          <div class="card-head"><h3 class="live-h"><span class="pulse"></span>Canlı konum</h3>
            <button type="button" class="chip sim as-btn" data-sheet="live">Simülasyon ${ICON.info}</button></div>
          ${mapSvg}
          <div class="livebox">
            <div class="lb-main"><b id="live-main">—</b><span id="live-sub"></span></div>
            <div class="lb-eta" id="live-eta" hidden><b id="live-eta-n"></b><small>dk</small></div>
          </div>
          <div class="player">
            <button type="button" id="play" aria-label="Oynat">${S.sim.playing ? ICON.pause : ICON.play}</button>
            <input type="range" id="slider" min="${lo}" max="${hi}" step="1" value="${S.sim.t}" aria-label="Simülasyon saati">
            <span class="t" id="simt">--:--</span>
          </div>
        </article>
        <article class="card"><h3>Güzergâh</h3><ol class="tl">${tl}</ol></article>
      </div>`;
    bindSheets(view);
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
    main.textContent = p.durum === "kalkmadı" ? "Araç henüz yola çıkmadı" : p.durum === "varıldı" ? `${dest()}'a varıldı` : "Araç yolda";
    const parts = [];
    if (!p.passed_my_stop) parts.push(p.minutes_to_pickup > 0 ? "alışınıza kalan süre" : "araç durağınızda");
    else parts.push("durağınızdan geçti");
    if (p.sonraki && p.durum !== "varıldı") parts.push(`sonraki: ${p.sonraki_label}`);
    sub.textContent = parts.join(" · ");
    const eta = document.getElementById("live-eta");
    eta.hidden = p.passed_my_stop || p.minutes_to_pickup <= 0;
    document.getElementById("live-eta-n").textContent = String(p.minutes_to_pickup);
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
  function setPlayIcon(playing) {
    const b = view.querySelector("#play");
    if (!b) return;
    b.innerHTML = playing ? ICON.pause : ICON.play;
    b.setAttribute("aria-label", playing ? "Duraklat" : "Oynat");
  }
  function togglePlay(lo, hi) {
    if (S.sim.playing) { stopPlay(); setPlayIcon(false); return; }
    if (S.sim.t >= hi) S.sim.t = lo;
    S.sim.playing = true;
    setPlayIcon(true);
    S.sim.timer = setInterval(() => {
      S.sim.t += 1;
      const s = view.querySelector("#slider");
      if (s) s.value = S.sim.t;
      updatePosition();
      if (S.sim.t >= hi) { stopPlay(); setPlayIcon(false); }
    }, 500);
  }

  function renderNotifications() {
    const seen = S.seenId;
    const items = S.notes.map((n) => {
      const ic = n.kind === "IPTAL" ? ICON.x : n.kind === "YENI" ? ICON.ok : ICON.bell;
      const title = n.own_change ? "Değişikliğiniz plana işlendi" : "Planınız güncellendi";
      return `<li class="nitem k-${esc(n.kind)}${n.id > seen ? " unread" : ""}"><span class="nic">${ic}</span>
        <div><b>${title}</b><p>${esc(n.text)}</p><small>${esc(clock(n.created_at))}${n.own_change ? "" : " · başka bir değişiklik sonrası"}</small></div></li>`;
    }).join("");
    view.innerHTML = `
      <div class="page-title"><h2>Bildirimler</h2><p>Yalnız planınız değiştiğinde bildirim alırsınız.</p></div>
      <div class="pad">
        ${items ? `<ul class="nlist">${items}</ul>` : `<article class="card"><div class="empty"><div class="ico">${ICON.bell}</div><b>Bildirim yok</b>
          <span class="note">Durağınız, alış saatiniz, aracınız ya da varış saatiniz değişirse burada görürsünüz.</span></div></article>`}
        <button type="button" class="linkrow" data-sheet="demo">${ICON.info}<span>Bildirimler bu demoda nasıl iletiliyor?</span></button>
      </div>`;
    bindSheets(view);
    S.seenId = maxId(S.notes);
    store.set(`sn-seen-${S.eid}`, String(S.seenId));
    updateBadge();
  }

  function renderProfile() {
    const m = S.me, meta = S.meta;
    const stops = m.origins.map((o) => `<li><span class="li-ic">${ICON.pin}</span><span class="li-main"><b>${esc(o.label)}</b><small>${esc(o.walk_min)} dk yürüme</small></span>${o.is_default ? '<span class="mini">Varsayılan</span>' : ""}</li>`).join("");
    view.innerHTML = `
      <div class="page-title"><h2>Profil</h2></div>
      <div class="pad">
        <article class="card prof">
          <div class="avatar">${esc(m.employee_id.split("-")[0])}</div>
          <div><b>${esc(m.employee_id)}</b><small>${esc(m.company)} · mesai ${esc(m.shift_start)}</small></div>
        </article>
        <article class="card">
          <dl class="kv">
            <dt>Çalışma düzeni</dt><dd>${esc(FLEX[m.flex_class] || m.flex_class)}</dd>
            <dt>${esc(dest())}'a varış pencereniz</dt><dd>${esc(m.window[0])}–${esc(m.window[1])}</dd>
          </dl>
        </article>
        <article class="card"><h3>Kayıtlı duraklar</h3><ul class="plist">${stops}</ul></article>
        <article class="card menu">
          <button type="button" data-sheet="plan">${ICON.shield}<span>Plan bilgisi</span>${ICON.chev}</button>
          <button type="button" data-sheet="demo">${ICON.info}<span>Demo modu ve etiketler</span>${ICON.chev}</button>
        </article>
        <article class="card"><h3>Veri ve gizlilik</h3>
          <p class="fine">${chip(meta.data_label)} İsim ve ev adresi tutulmaz; yalnız çalışan numarası ve size en yakın duraklar. Tasarımda konum yalnız yolculuk sırasında ve açık rızayla kullanılır.</p>
        </article>
        ${EMBED ? "" : '<button type="button" class="ghost" id="logout">Çıkış yap</button>'}
      </div>`;
    bindSheets(view);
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
    toastEl.innerHTML = `<img src="/icon.svg" alt=""><div><b>ServisNet<small>şimdi</small></b><p><strong>${title}</strong> ${esc(n.text)}</p></div>`;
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
  function setClock() { document.getElementById("sb-clock").textContent = S.meta.demo_time || ""; }

  async function poll() {
    try {
      const meta = await api("/api/meta");
      const planChanged = !S.meta || meta.plan.version !== S.meta.plan.version;
      const jobChanged = !S.meta || (meta.job && S.meta.job && meta.job.state !== S.meta.job.state);
      const wasOffline = S.offline;
      S.meta = meta; S.offline = false;
      setClock();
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
      setClock();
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
