// el-hata.js — modul disi, en once yuklenir: sayfa betiklerindeki (modul
// ayristirma hatalari dahil) yakalanmamis hatalari Go'ya bildirir; yoksa
// sayfa sessizce baslamaz ve Go bunu goremez.
"use strict";
(function () {
  var wv = window.chrome && window.chrome.webview;
  function yolla(asama, ileti) { if (wv) wv.postMessage({ t: "el_hata", veri: { asama: asama, ileti: String(ileti) } }); }
  window.addEventListener("error", function (e) {
    yolla("betik", (e.message || "hata") + " (" + (e.filename || "?").replace(location.origin, "") + ":" + (e.lineno || 0) + ")");
  });
  window.addEventListener("unhandledrejection", function (e) {
    var r = e.reason;
    yolla("söz", r && (r.name ? r.name + ": " : "") + (r && r.message ? r.message : r));
  });
})();
