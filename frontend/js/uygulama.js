/**
 * Uygulama girişi: adres çubuğuna göre (hash yönlendirme) ana ekranı veya proje adımlarını gösterir.
 *   #/                       -> Projeler (ana ekran)
 *   #/proje/<id>/fotograf    -> 1. Fotoğraf
 *   #/proje/<id>/tarama      -> 2. Tarama
 *   #/proje/<id>/olcek       -> 3. Ölçek ve Cetvel
 */
import { istek, kacis, tarihMetni } from "./api.js";
import { AnaEkran } from "./ana-ekran.js";
import { FotografAdimi } from "./fotograf-adimi.js";
import { TaramaAdimi } from "./tarama-adimi.js";
import { OlcekAdimi } from "./olcek-adimi.js";
import { OlcumAdimi } from "./olcum-adimi.js";

const $ = (id) => document.getElementById(id);
const el = {
  gorunumProje: $("gorunum-proje"),
  ekmekAyrac: $("ekmek-ayrac"),
  ekmekProje: $("ekmek-proje-adi"),
  btnYenidenAdlandir: $("btn-yeniden-adlandir"),
  projeBilgi: $("proje-bilgi"),
  adimBaglantilari: document.querySelectorAll("[data-adim]"),
};

const uygulama = {
  proje: null,
  aktifAdimAdi: null,
  async projeyiYenile() {
    if (!this.proje) return null;
    const id = this.proje.id;
    const p = await istek(`/api/projeler/${id}`);
    if (this.proje && this.proje.id === id) {
      this.proje = p;
      basligiCiz();
      solPaneliCiz();
    }
    return p;
  },
};

const anaEkran = new AnaEkran();
const adimlar = {
  fotograf: new FotografAdimi(uygulama),
  tarama: new TaramaAdimi(uygulama),
  olcek: new OlcekAdimi(uygulama),
  olcum: new OlcumAdimi(uygulama),
};
let aktifAdim = null;
let rotaSayaci = 0;

function varsayilanAdim(p) {
  if (p.tarama_var) return "olcum";
  if (p.foto_sayisi > 0) return "tarama";
  return "fotograf";
}

function basligiCiz() {
  const p = uygulama.proje;
  el.ekmekAyrac.hidden = !p;
  el.ekmekProje.hidden = !p;
  el.btnYenidenAdlandir.hidden = !p;
  el.ekmekProje.textContent = p ? p.ad : "";
  document.title = p ? `${p.ad} — Parça Stüdyosu` : "Parça Stüdyosu — Projeler";
}

function solPaneliCiz() {
  const p = uygulama.proje;
  if (!p) return;
  el.adimBaglantilari.forEach((a) => {
    const adim = a.dataset.adim;
    const kilitli = (adim === "olcek" || adim === "olcum") && !p.tarama_var;
    const aktif = adim === uygulama.aktifAdimAdi;
    a.classList.toggle("aktif", aktif);
    a.classList.toggle("pasif", kilitli);
    if (aktif) a.setAttribute("aria-current", "step");
    else a.removeAttribute("aria-current");
    if (kilitli) {
      a.removeAttribute("href");
      a.title = "Önce tarama yapılmalı";
    } else {
      a.href = `#/proje/${p.id}/${adim}`;
      a.title = "";
    }
  });
  el.projeBilgi.innerHTML = `
    <div>Fotoğraf: <strong>${p.foto_sayisi}</strong></div>
    <div>3D tarama: <strong>${p.tarama_var ? "Var" : "Yok"}</strong></div>
    <div>Durum: <strong>${kacis(p.durum_metni)}</strong></div>
    <div>Son değişiklik: <strong>${tarihMetni(p.guncelleme)}</strong></div>`;
}

function adimiKapat() {
  if (aktifAdim) aktifAdim.gizle();
  aktifAdim = null;
  uygulama.aktifAdimAdi = null;
}

async function rotayiCoz() {
  const sayac = ++rotaSayaci;
  const h = location.hash || "#/";
  const m = h.match(/^#\/proje\/([a-z0-9-]+)(?:\/(fotograf|tarama|olcek|olcum))?$/);

  if (!m) {
    adimiKapat();
    uygulama.proje = null;
    el.gorunumProje.hidden = true;
    basligiCiz();
    await anaEkran.goster();
    return;
  }

  let proje;
  try {
    proje = await istek(`/api/projeler/${m[1]}`);
  } catch (err) {
    if (sayac === rotaSayaci) {
      alert(err.message);
      location.hash = "#/";
    }
    return;
  }
  if (sayac !== rotaSayaci) return;

  anaEkran.gizle();
  uygulama.proje = proje;
  let adim = m[2] || varsayilanAdim(proje);
  if ((adim === "olcek" || adim === "olcum") && !proje.tarama_var) adim = varsayilanAdim(proje);
  const hedef = `#/proje/${proje.id}/${adim}`;
  if (location.hash !== hedef) history.replaceState(null, "", hedef);

  if (aktifAdim && aktifAdim !== adimlar[adim]) aktifAdim.gizle();
  aktifAdim = adimlar[adim];
  uygulama.aktifAdimAdi = adim;
  el.gorunumProje.hidden = false;
  basligiCiz();
  solPaneliCiz();
  await aktifAdim.goster(proje);
}

el.btnYenidenAdlandir.addEventListener("click", async () => {
  const p = uygulama.proje;
  if (!p) return;
  const yeni = prompt("Yeni parça adı:", p.ad);
  if (yeni === null || !yeni.trim() || yeni.trim() === p.ad) return;
  try {
    uygulama.proje = await istek(`/api/projeler/${p.id}`, { method: "PATCH", json: { ad: yeni.trim() } });
    basligiCiz();
    solPaneliCiz();
  } catch (err) {
    alert(err.message);
  }
});

// Dosya bırakma alanı dışına bırakılan fotoğraf tarayıcıda açılmasın
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => e.preventDefault());

window.addEventListener("hashchange", rotayiCoz);
rotayiCoz();
