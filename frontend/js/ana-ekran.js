/**
 * Ana ekran: fotoğraflı proje kartları, "Yeni Parça" ve proje silme.
 */
import { istek, kacis, tarihMetni, DURUM_ROZETLERI, bildirimYaz } from "./api.js";

const $ = (id) => document.getElementById(id);

export class AnaEkran {
  constructor() {
    this.el = {
      bolum: $("gorunum-ana"),
      izgara: $("proje-izgarasi"),
      bos: $("bos-durum"),
      bildirim: $("ana-bildirim"),
      btnYeni: $("btn-yeni-parca"),
      modal: $("modal-yeni-parca"),
      form: $("form-yeni-parca"),
      girdiAd: $("girdi-proje-adi"),
      girdiAciklama: $("girdi-proje-aciklama"),
      btnVazgec: $("btn-modal-vazgec"),
    };
    this.gorunur = false;
    this.zamanlayici = null;

    this.el.btnYeni.addEventListener("click", () => this.modalAc());
    this.el.btnVazgec.addEventListener("click", () => this.modalKapat());
    this.el.modal.addEventListener("click", (e) => {
      if (e.target === this.el.modal) this.modalKapat();
    });
    this.el.form.addEventListener("submit", (e) => {
      e.preventDefault();
      this.olustur();
    });
    this.el.izgara.addEventListener("click", (e) => {
      const sil = e.target.closest("[data-sil]");
      if (sil) this.sil(sil.dataset.sil, sil.dataset.ad);
      if (e.target.closest("[data-yeni]")) this.modalAc();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !this.el.modal.hidden) this.modalKapat();
    });
  }

  async goster() {
    this.gorunur = true;
    this.el.bolum.hidden = false;
    await this.yukle();
  }

  gizle() {
    this.gorunur = false;
    this.el.bolum.hidden = true;
    clearTimeout(this.zamanlayici);
    this.modalKapat();
  }

  async yukle() {
    clearTimeout(this.zamanlayici);
    try {
      const veri = await istek("/api/projeler");
      if (!this.gorunur) return;
      this.ciz(veri.projeler);
      // Taranan bir proje varsa kartındaki yüzde güncel kalsın
      if (veri.projeler.some((p) => p.durum === "taraniyor")) {
        this.zamanlayici = setTimeout(() => this.yukle(), 2000);
      }
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  ciz(projeler) {
    this.el.bos.hidden = projeler.length > 0;
    const kartlar = projeler
      .map((p) => {
        const kapak = p.kapak_url
          ? `<img src="${p.kapak_url}" alt="" loading="lazy" />`
          : `<span class="kapak-yok">Fotoğraf yok</span>`;
        const rozet = DURUM_ROZETLERI[p.durum] || "rozet-notr";
        const aciklamaSatiri = p.aciklama
          ? `<p class="kart-aciklama" title="${kacis(p.aciklama)}">${kacis(p.aciklama)}</p>`
          : "";
        return `
        <article class="proje-karti">
          <a class="kart-kapak" href="#/proje/${p.id}">${kapak}</a>
          <div class="kart-govde">
            <h3 class="kart-ad" title="${kacis(p.ad)}">${kacis(p.ad)}</h3>
            ${aciklamaSatiri}
            <div><span class="rozet ${rozet}">${kacis(p.durum_metni)}</span></div>
            <div class="kart-meta">${p.foto_sayisi} fotoğraf • ${tarihMetni(p.guncelleme)}</div>
            <div class="kart-eylemler">
              <a class="dugme dugme-kucuk" href="#/proje/${p.id}">Aç</a>
              <button type="button" class="dugme dugme-kucuk dugme-tehlike" data-sil="${p.id}"
                data-ad="${kacis(p.ad)}" ${p.durum === "taraniyor" ? "disabled" : ""}>Sil</button>
            </div>
          </div>
        </article>`;
      })
      .join("");
    const yeniKart = projeler.length
      ? `<button type="button" class="proje-karti yeni-kart" data-yeni>+ Yeni Parça</button>`
      : "";
    this.el.izgara.innerHTML = kartlar + yeniKart;
  }

  modalAc() {
    this.el.girdiAd.value = "";
    if (this.el.girdiAciklama) this.el.girdiAciklama.value = "";
    this.el.modal.hidden = false;
    this.el.girdiAd.focus();
  }

  modalKapat() {
    this.el.modal.hidden = true;
  }

  async olustur() {
    const ad = this.el.girdiAd.value.trim();
    const aciklama = (this.el.girdiAciklama?.value || "").trim();
    if (!ad) return;
    try {
      const p = await istek("/api/projeler", { json: { ad, aciklama } });
      this.modalKapat();
      location.hash = `#/proje/${p.id}/fotograf`;
    } catch (err) {
      alert(err.message);
    }
  }

  async sil(id, ad) {
    if (!confirm(`"${ad}" projesi; fotoğrafları, taraması ve ölçümleriyle birlikte kalıcı olarak silinsin mi?`)) return;
    try {
      await istek(`/api/projeler/${id}`, { method: "DELETE" });
      bildirimYaz(this.el.bildirim, `"${ad}" silindi.`, "basari");
      await this.yukle();
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }
}
