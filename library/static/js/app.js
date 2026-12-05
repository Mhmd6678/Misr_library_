/* مكتبة معهد مصر العالي — سلوك الواجهة */
(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

  // ---- القائمة على الموبايل ----
  $$("[data-toggle-nav]").forEach(b => b.addEventListener("click", () => document.body.classList.toggle("nav-open")));
  document.addEventListener("click", e => {
    if (document.body.classList.contains("nav-open") && !e.target.closest(".spine") && !e.target.closest("[data-toggle-nav]"))
      document.body.classList.remove("nav-open");
  });

  // ---- الرسائل المنبثقة ----
  $$(".toast").forEach((t, i) => {
    const close = () => t.remove();
    t.querySelector("button")?.addEventListener("click", close);
    if (!t.classList.contains("error")) setTimeout(close, 6000 + i * 800);
  });

  // ---- نافذة التأكيد قبل الحذف ----
  const confirmDlg = $("#confirmDlg");
  let pendingForm = null;
  document.addEventListener("submit", e => {
    const f = e.target;
    if (f.dataset.confirm && !f.dataset.confirmed && confirmDlg) {
      e.preventDefault();
      pendingForm = f;
      $("#confirmText").textContent = f.dataset.confirm;
      confirmDlg.showModal();
    }
  });
  $("#confirmYes")?.addEventListener("click", () => {
    if (pendingForm) { pendingForm.dataset.confirmed = "1"; confirmDlg.close(); pendingForm.requestSubmit(); }
  });
  $$("[data-close-dialog]").forEach(b => b.addEventListener("click", () => b.closest("dialog").close()));

  // ---- قارئ الباركود (USB) ----
  // قارئات الباركود تكتب الرمز ثم Enter، فيكفي أن يكون الحقل في وضع التركيز
  const autofocus = $("[data-scan-focus]");
  if (autofocus) {
    autofocus.focus();
    // إعادة التركيز عند النقر في أي مكان فارغ من الصفحة
    document.addEventListener("click", e => {
      if (!e.target.closest("input,select,textarea,button,a,dialog")) autofocus.focus();
    });
  }
  // اختصار: F2 للانتقال لمربع البحث بالباركود
  document.addEventListener("keydown", e => {
    if (e.key === "F2") { e.preventDefault(); ($("[data-scan-focus]") || $("#globalScan"))?.focus(); }
  });

  // ---- المسح بالكاميرا ----
  const camDlg = $("#cameraDlg");
  let scanner = null, targetInput = null;
  async function stopCam() {
    if (scanner) { try { await scanner.stop(); } catch (e) {} try { scanner.clear(); } catch (e) {} scanner = null; }
  }
  $$("[data-camera]").forEach(btn => btn.addEventListener("click", async () => {
    targetInput = $(btn.dataset.camera);
    if (!camDlg || !targetInput) return;
    const msg = $("#cameraMsg");
    msg.textContent = "وجّه الكاميرا نحو الباركود…";
    camDlg.showModal();
    if (typeof Html5Qrcode === "undefined") { msg.textContent = "تعذّر تحميل مكتبة الكاميرا. تحقق من الاتصال بالإنترنت."; return; }
    try {
      const F = Html5QrcodeSupportedFormats;
      scanner = new Html5Qrcode("reader", { formatsToSupport: [F.CODE_128, F.EAN_13, F.CODE_39, F.QR_CODE], verbose: false });
      await scanner.start({ facingMode: "environment" }, { fps: 12, qrbox: { width: 280, height: 120 } }, async text => {
        targetInput.value = text.trim();
        if (navigator.vibrate) navigator.vibrate(60);
        await stopCam();
        camDlg.close();
        const form = targetInput.form;
        if (form) form.requestSubmit(); else targetInput.dispatchEvent(new Event("input", { bubbles: true }));
      });
    } catch (err) {
      msg.textContent = "لا يمكن تشغيل الكاميرا. اسمح للمتصفح باستخدامها، وافتح الموقع عبر HTTPS أو من نفس الجهاز (localhost).";
    }
  }));
  camDlg?.addEventListener("close", stopCam);

  // ---- الرسوم البيانية ----
  if (window.Chart) {
    const css = getComputedStyle(document.documentElement);
    const fg = css.getPropertyValue("--muted").trim(), line = css.getPropertyValue("--line").trim();
    const navy = css.getPropertyValue("--navy-3").trim(), gold = css.getPropertyValue("--gold").trim();
    Chart.defaults.font.family = css.getPropertyValue("--body");
    Chart.defaults.color = fg;
    $$("canvas[data-chart]").forEach(c => {
      const d = JSON.parse(c.dataset.chart);
      const dark = matchMedia("(prefers-color-scheme: dark)").matches && document.documentElement.dataset.theme !== "light";
      new Chart(c, {
        type: d.type || "bar",
        data: { labels: d.labels, datasets: [{ data: d.values, backgroundColor: d.type === "doughnut" ? [navy, gold, "#8a9bc2", "#d9c7a3", "#5c6f9e", "#a07c47"] : (dark ? gold : navy),
          borderRadius: 6, borderWidth: d.type === "doughnut" ? 2 : 0, borderColor: css.getPropertyValue("--surface").trim(), maxBarThickness: 38 }] },
        options: { maintainAspectRatio: false, plugins: { legend: { display: d.type === "doughnut", position: "bottom", rtl: true } },
          scales: d.type === "doughnut" ? {} : { x: { grid: { display: false }, reverse: true }, y: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: line }, position: "right" } } }
      });
    });
  }

  // ---- اختيار كتب لطباعة الملصقات ----
  const selAll = $("#selAll");
  if (selAll) {
    const boxes = $$("input[name=sel]");
    const btn = $("#printSelected");
    const sync = () => { const ids = boxes.filter(b => b.checked).map(b => b.value); btn.hidden = !ids.length;
      btn.href = btn.dataset.base + "?ids=" + ids.join(","); btn.querySelector("span").textContent = ids.length; };
    selAll.addEventListener("change", () => { boxes.forEach(b => b.checked = selAll.checked); sync(); });
    boxes.forEach(b => b.addEventListener("change", sync));
  }

  $$("[data-print]").forEach(b => b.addEventListener("click", () => window.print()));
})();
