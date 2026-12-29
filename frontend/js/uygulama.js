/**
 * Uygulama girişi: adres çubuğuna göre (hash yönlendirme) ana ekranı veya 4 adımlı proje akışını gösterir.
 *   #/                          -> Projeler (ana ekran)
 *   #/proje/<id>/fotograf       -> 1. Fotoğraf
 *   #/proje/<id>/tarama         -> 2. Tarama
 *   #/proje/<id>/olcek          -> 3. Ölçek ve 3B Kumpas Kalibrasyonu
 *   #/proje/<id>/disa-aktar     -> 4. Baskıya Hazırlama ve Dışa Aktar
 */
import { istek, kacis, tarihMetni, bildirimYaz } from "./api.js";
import { AnaEkran } from "./ana-ekran.js";
import { FotografAdimi } from "./fotograf-adimi.js";
import { TaramaAdimi } from "./tarama-adimi.js";
import { OlcekAdimi } from "./olcek-adimi.js";
import { DisaAktarAdimi } from "./disa-aktar-adimi.js";

const $ = (id) => document.getElementById(id);
const el = {
  gorunumProje: $("gorunum-proje"),
  ekmekAyrac: $("ekmek-ayrac"),
  ekmekProje: $("ekmek-proje-adi"),
  btnYenidenAdlandir: $("btn-yeniden-adlandir"),
  ustOlcekRozeti: $("ust-olcek-rozeti"),
  ustOlcekMetni: $("ust-olcek-metni"),
  projeBilgi: $("proje-bilgi"),
  adimBaglantilari: document.querySelectorAll("[data-adim]"),
  modalDuzenle: $("modal-proje-duzenle"),
  formDuzenle: $("form-proje-duzenle"),
  girdiDuzenleAd: $("girdi-duzenle-adi"),
  girdiDuzenleAciklama: $("girdi-duzenle-aciklama"),
  btnDuzenleVazgec: $("btn-duzenle-vazgec"),
  btnAyarlar: $("btn-ayarlar"),
  modalAyarlar: $("modal-ayarlar"),
  formAyarlar: $("form-ayarlar"),
  ayarlarDurum: $("ayarlar-durum-kutusu"),
  etiketMevcutAnahtar: $("etiket-mevcut-anahtar"),
  girdiApiAnahtari: $("girdi-api-anahtari"),
  secimAiModel: $("secim-ai-model"),
  ayarlarVeriYolu: $("ayarlar-veri-yolu"),
  btnAyarlarKapat: $("btn-ayarlar-kapat"),
};

const uygulama = {
  proje: null,
  aktifAdimAdi: null,
  ayarlarModalAc,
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
  "disa-aktar": new DisaAktarAdimi(uygulama),
};
let aktifAdim = null;
let rotaSayaci = 0;

function olcekTamamMi(p) {
  return Boolean(p && p.tarama_var && p.olcek_durumu === "olculdu");
}

function varsayilanAdim(p) {
  if (p.tarama_var) return "olcek";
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

  if (!p || !p.tarama_var) {
    el.ustOlcekRozeti.hidden = true;
  } else {
    el.ustOlcekRozeti.hidden = false;
    const kat = Number(p.olcek_katsayisi);
    const katMetin = Number.isFinite(kat) && kat > 0 ? ` • 1 br = ${kat.toFixed(2)} mm` : "";
    if (p.olcek_durumu === "olculdu") {
      el.ustOlcekRozeti.className = "rozet rozet-olculdu";
      el.ustOlcekMetni.textContent = `Ölçüldü${katMetin}`;
    } else if (p.olcek_durumu === "tahmin") {
      el.ustOlcekRozeti.className = "rozet rozet-deneme";
      el.ustOlcekMetni.textContent = `Ön Ölçek (Onay Bekliyor)${katMetin}`;
    } else {
      el.ustOlcekRozeti.className = "rozet rozet-tahmin";
      el.ustOlcekMetni.textContent = "Ölçeklenmedi";
    }
  }
}

function solPaneliCiz() {
  const p = uygulama.proje;
  if (!p) return;
  el.adimBaglantilari.forEach((a) => {
    const adim = a.dataset.adim;
    const taramaEksik = (adim === "olcek" || adim === "disa-aktar") && !p.tarama_var;
    const olcekEksik = adim === "disa-aktar" && !olcekTamamMi(p);
    const kilitli = taramaEksik || olcekEksik;
    const aktif = adim === uygulama.aktifAdimAdi;
    a.classList.toggle("aktif", aktif);
    a.classList.toggle("pasif", kilitli);
    if (aktif) a.setAttribute("aria-current", "step");
    else a.removeAttribute("aria-current");
    if (kilitli) {
      a.removeAttribute("href");
      a.title = taramaEksik
        ? "Önce 2. Tarama adımını tamamlayın"
        : "Önce 3. Ölçek ve Kumpas adımında referans ölçeği kaydedip onaylayın";
    } else {
      a.href = `#/proje/${p.id}/${adim}`;
      a.title = "";
    }
  });
  const aciklamaHtml = p.aciklama
    ? `<div class="sol-aciklama-kutusu" title="${kacis(p.aciklama)}">${kacis(p.aciklama)}</div>`
    : `<div class="sol-aciklama-bos">Açıklama yok — <button type="button" class="baglanti-dugme" data-proje-duzenle>ekle (AI okur)</button></div>`;
  el.projeBilgi.innerHTML = `
    ${aciklamaHtml}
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
  const m = h.match(/^#\/proje\/([a-z0-9-]+)(?:\/(fotograf|tarama|olcek|olcum|disa-aktar))?$/);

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
  // Eski "#/proje/<id>/olcum" bağlantıları birleşik 3. Ölçek ve Kumpas adımına yönlenir
  if (adim === "olcum") adim = "olcek";
  if (adim === "olcek" && !proje.tarama_var) adim = varsayilanAdim(proje);
  if (adim === "disa-aktar" && !olcekTamamMi(proje)) adim = varsayilanAdim(proje);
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

function duzenleModalAc() {
  const p = uygulama.proje;
  if (!p) return;
  el.girdiDuzenleAd.value = p.ad || "";
  el.girdiDuzenleAciklama.value = p.aciklama || "";
  el.modalDuzenle.hidden = false;
  el.girdiDuzenleAciklama.focus();
}

function duzenleModalKapat() {
  el.modalDuzenle.hidden = true;
}

el.btnYenidenAdlandir.addEventListener("click", duzenleModalAc);
el.projeBilgi.addEventListener("click", (e) => {
  if (e.target.closest("[data-proje-duzenle]")) duzenleModalAc();
});
el.btnDuzenleVazgec.addEventListener("click", duzenleModalKapat);
el.modalDuzenle.addEventListener("click", (e) => {
  if (e.target === el.modalDuzenle) duzenleModalKapat();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !el.modalDuzenle.hidden) duzenleModalKapat();
  if (e.key === "Escape" && !el.modalAyarlar.hidden) ayarlarModalKapat();
});

async function ayarlarModalAc() {
  el.girdiApiAnahtari.value = "";
  bildirimYaz(el.ayarlarDurum, "");
  el.modalAyarlar.hidden = false;
  try {
    const a = await istek("/api/ayarlar");
    el.etiketMevcutAnahtar.textContent = a.hazir ? `(Kayıtlı: ${a.maskeli_anahtar})` : "(Henüz girilmedi)";
    el.secimAiModel.value = a.model || "gemini-2.5-flash";
    el.ayarlarVeriYolu.textContent = a.veri_dizini || "";
  } catch (err) {
    bildirimYaz(el.ayarlarDurum, err.message, "hata");
  }
  el.girdiApiAnahtari.focus();
}

function ayarlarModalKapat() {
  el.modalAyarlar.hidden = true;
}

el.btnAyarlar.addEventListener("click", ayarlarModalAc);
el.btnAyarlarKapat.addEventListener("click", ayarlarModalKapat);
el.modalAyarlar.addEventListener("click", (e) => {
  if (e.target === el.modalAyarlar) ayarlarModalKapat();
});

el.formAyarlar.addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const yanit = await istek("/api/ayarlar", {
      method: "PUT",
      json: {
        api_anahtari: el.girdiApiAnahtari.value.trim(),
        model: el.secimAiModel.value,
      },
    });
    el.girdiApiAnahtari.value = "";
    el.etiketMevcutAnahtar.textContent = yanit.hazir ? `(Kayıtlı: ${yanit.maskeli_anahtar})` : "(Henüz girilmedi)";
    bildirimYaz(
      el.ayarlarDurum,
      yanit.hazir ? `Ayarlar kaydedildi (${yanit.model}).` : "Model kaydedildi; AI kullanımı için API anahtarı da girin.",
      yanit.hazir ? "basari" : "uyari"
    );
    if (aktifAdim && typeof aktifAdim.ayarlarGuncellendi === "function") {
      aktifAdim.ayarlarGuncellendi();
    }
  } catch (err) {
    bildirimYaz(el.ayarlarDurum, err.message, "hata");
  }
});

el.formDuzenle.addEventListener("submit", async (e) => {
  e.preventDefault();
  const p = uygulama.proje;
  if (!p) return;
  const yeniAd = el.girdiDuzenleAd.value.trim();
  const yeniAciklama = el.girdiDuzenleAciklama.value.trim();
  if (!yeniAd) return;
  try {
    uygulama.proje = await istek(`/api/projeler/${p.id}`, {
      method: "PATCH",
      json: { ad: yeniAd, aciklama: yeniAciklama },
    });
    duzenleModalKapat();
    basligiCiz();
    solPaneliCiz();
    if (aktifAdim && typeof aktifAdim.projeBilgisiGuncellendi === "function") {
      aktifAdim.projeBilgisiGuncellendi(uygulama.proje);
    }
  } catch (err) {
    alert(err.message);
  }
});

// Dosya bırakma alanı dışına bırakılan fotoğraf tarayıcıda açılmasın
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => e.preventDefault());

window.addEventListener("hashchange", rotayiCoz);
rotayiCoz();
