/**
 * 1. Fotoğraf adımı: sürükle-bırak / dosya seçerek yükleme, önizleme ızgarası, tek tek silme.
 */
import { istek, kacis, bildirimYaz } from "./api.js";

const $ = (id) => document.getElementById(id);

export class FotografAdimi {
  constructor(uygulama) {
    this.uyg = uygulama;
    this.el = {
      bolum: $("adim-fotograf"),
      girdi: $("girdi-foto"),
      btnSec: $("btn-foto-sec"),
      btnSec2: $("btn-foto-sec-2"),
      btnTaramaya: $("btn-taramaya-gec"),
      alan: $("birakma-alani"),
      bildirim: $("foto-bildirim"),
      sayac: $("foto-sayac"),
      izgara: $("foto-izgarasi"),
    };
    this.yukleniyor = false;

    [this.el.btnSec, this.el.btnSec2].forEach((b) =>
      b.addEventListener("click", () => this.el.girdi.click())
    );
    this.el.girdi.addEventListener("change", () => this.yukle(this.el.girdi.files));
    this.el.btnTaramaya.addEventListener("click", () => {
      if (this.uyg.proje) location.hash = `#/proje/${this.uyg.proje.id}/tarama`;
    });

    ["dragenter", "dragover"].forEach((t) =>
      this.el.alan.addEventListener(t, (e) => {
        e.preventDefault();
        if (!this.kilitli) this.el.alan.classList.add("uzerinde");
      })
    );
    ["dragleave", "drop"].forEach((t) =>
      this.el.alan.addEventListener(t, (e) => {
        e.preventDefault();
        this.el.alan.classList.remove("uzerinde");
      })
    );
    this.el.alan.addEventListener("drop", (e) => this.yukle(e.dataTransfer.files));

    this.el.izgara.addEventListener("click", (e) => {
      const btn = e.target.closest(".foto-sil");
      if (btn) this.sil(btn.dataset.ad);
    });
  }

  get kilitli() {
    return this.uyg.proje?.durum === "taraniyor" || this.yukleniyor;
  }

  async goster() {
    this.el.bolum.hidden = false;
    bildirimYaz(this.el.bildirim, "");
    await this.listeyiYukle();
  }

  gizle() {
    this.el.bolum.hidden = true;
  }

  async listeyiYukle() {
    const id = this.uyg.proje.id;
    try {
      const veri = await istek(`/api/projeler/${id}/fotograflar`);
      if (this.uyg.proje?.id === id) this.ciz(veri.fotograflar);
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  ciz(fotolar) {
    const taraniyor = this.uyg.proje?.durum === "taraniyor";
    const kilit = this.kilitli;
    this.el.sayac.textContent = fotolar.length ? `${fotolar.length} fotoğraf` : "Henüz fotoğraf eklenmedi.";
    this.el.izgara.innerHTML = fotolar
      .map(
        (f) => `
        <figure class="foto-kutusu">
          ${f.kucuk_url ? `<img src="${f.kucuk_url}" alt="" loading="lazy" />` : `<div class="foto-yok">Önizleme yok</div>`}
          <figcaption class="foto-adi" title="${kacis(f.ad)}">${kacis(f.ad)}</figcaption>
          <button type="button" class="foto-sil" data-ad="${kacis(f.ad)}" title="Fotoğrafı sil" ${kilit ? "disabled" : ""}>×</button>
        </figure>`
      )
      .join("");
    this.el.btnTaramaya.disabled = fotolar.length === 0;
    this.el.btnSec.disabled = kilit;
    this.el.btnSec2.disabled = kilit;
    this.el.alan.classList.toggle("kilitli", kilit);
    if (taraniyor) {
      bildirimYaz(this.el.bildirim, "Bu projede tarama sürüyor; fotoğraflar tarama bitene kadar değiştirilemez.", "uyari");
    }
  }

  yukle(dosyaListesi) {
    const dosyalar = Array.from(dosyaListesi || []).filter((f) => f.size > 0);
    if (!dosyalar.length || this.kilitli || !this.uyg.proje) return;
    const id = this.uyg.proje.id;
    const form = new FormData();
    dosyalar.forEach((f) => form.append("dosyalar", f, f.name));

    this.yukleniyor = true;
    this.el.btnSec.disabled = this.el.btnSec2.disabled = true;
    bildirimYaz(this.el.bildirim, `${dosyalar.length} dosya yükleniyor... %0`, "bilgi");

    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/projeler/${id}/fotograflar`);
    xhr.upload.onprogress = (e) => {
      if (!e.lengthComputable) return;
      const y = Math.round((e.loaded / e.total) * 100);
      bildirimYaz(
        this.el.bildirim,
        y < 100 ? `${dosyalar.length} dosya yükleniyor... %${y}` : "Yüklendi, önizlemeler hazırlanıyor...",
        "bilgi"
      );
    };
    const bitir = () => {
      this.yukleniyor = false;
      this.el.girdi.value = "";
    };
    xhr.onload = async () => {
      bitir();
      let veri = null;
      try {
        veri = JSON.parse(xhr.responseText);
      } catch {
        veri = null;
      }
      if (xhr.status >= 200 && xhr.status < 300 && veri) {
        const parcalar = [`${veri.kaydedilen.length} fotoğraf eklendi.`];
        if (veri.reddedilen.length) {
          parcalar.push(
            `${veri.reddedilen.length} dosya eklenmedi: ` +
              veri.reddedilen.map((r) => `${r.ad} (${r.neden})`).join(", ")
          );
        }
        if (veri.onizlemesiz.length) parcalar.push(`${veri.onizlemesiz.length} dosyanın önizlemesi oluşturulamadı.`);
        await this.uyg.projeyiYenile();
        if (this.uyg.proje?.id === id) this.ciz(veri.fotograflar);
        bildirimYaz(this.el.bildirim, parcalar.join(" "), veri.reddedilen.length ? "uyari" : "basari");
      } else {
        const detay = veri && typeof veri.detail === "string" ? veri.detail : `Yükleme başarısız (${xhr.status}).`;
        bildirimYaz(this.el.bildirim, detay, "hata");
        await this.listeyiYukle();
      }
    };
    xhr.onerror = () => {
      bitir();
      bildirimYaz(this.el.bildirim, "Sunucuya bağlanılamadı.", "hata");
      this.listeyiYukle();
    };
    xhr.send(form);
  }

  async sil(ad) {
    if (!this.uyg.proje || this.kilitli) return;
    const id = this.uyg.proje.id;
    try {
      const veri = await istek(`/api/projeler/${id}/fotograflar/${encodeURIComponent(ad)}`, { method: "DELETE" });
      await this.uyg.projeyiYenile();
      if (this.uyg.proje?.id === id) this.ciz(veri.fotograflar);
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }
}
