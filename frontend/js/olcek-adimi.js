/**
 * 3. Ölçek ve Cetvel adımı (Three.js 3D görüntüleyici, A ↔ B ölçekleme, kareli altlık ön-ölçeği,
 *    çoklu iki-nokta Cetvel aracı ve belirsizlik/tahmin takip listesi).
 */
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { OBJLoader } from "three/addons/loaders/OBJLoader.js";
import { MTLLoader } from "three/addons/loaders/MTLLoader.js";
import { istek, kacis, bildirimYaz } from "./api.js";

const $ = (id) => document.getElementById(id);

export class OlcekAdimi {
  constructor(uygulama) {
    this.uyg = uygulama;
    this.el = {
      bolum: $("adim-olcek"),
      kapsayici: $("canvas-kapsayici"),
      etiketKatmani: $("etiket-katmani"),
      yukleme: $("yukleme-katmani"),
      ustRozet: $("ust-olcek-rozeti"),
      ustMetin: $("ust-olcek-metni"),
      istatistik: $("sahne-istatistik"),
      ipucu: $("sahne-ipucu"),
      bildirim: $("olcek-bildirim"),
      abRozet: $("ab-durum-rozeti"),
      btnOtoAb: $("btn-oto-ab"),
      btnHedefA: $("btn-hedef-a"),
      btnHedefB: $("btn-hedef-b"),
      degerA: $("deger-nokta-a"),
      degerB: $("deger-nokta-b"),
      degerHam: $("deger-ham-mesafe"),
      girdiMm: $("girdi-gercek-mm"),
      girdiAciklama: $("girdi-aciklama"),
      btnKaydet: $("btn-olcek-kaydet"),
      btnOnOlcekOnayla: $("btn-on-olcek-onayla"),
      btnOlcumeIlerle: $("btn-olcume-ilerle"),
      btnSifirla: $("btn-olcek-sifirla"),
      girdiKare: $("girdi-kare-mm"),
      btnKareli: $("btn-kareli-hesapla"),
      belirsizlikListesi: $("belirsizlik-listesi"),
      btnKagit: $("btn-kagit-gizle"),
      btnIzgara: $("btn-izgara"),
      btnKameraSifirla: $("btn-kamera-sifirla"),
      btnCetvel: $("btn-cetvel"),
      btnCetvelPanel: $("btn-cetvel-panel"),
      btnCetvelTemizle: $("btn-cetvel-temizle"),
      cetvelListesi: $("cetvel-listesi"),
    };

    this.durum = {
      projeId: null,
      model: null,
      kagitGizli: true,
      aktifHedef: null, // null | "A" | "B" | "CETVEL_1" | "CETVEL_2"
      noktaA: null,
      noktaB: null,
      cetvelBaslangic: null,
      cetvelKayitlari: [],
      olcekKatsayisi: null,
      olcekDurumu: null,
      gorunumModu: "dokulu",
      modelMerkezi: new THREE.Vector3(),
      modelYaricapi: 0.25,
      yukluMeshler: [],
      acik: false,
    };

    this.sahneKuruldu = false;
    this.animasyonId = null;
    this.cetvelNesneleri = []; // [{k1, k2, cizgi, etiket, p1, p2, kayit}]
    this.basmaAni = null;
    this.raycaster = new THREE.Raycaster();
    this.fareNDC = new THREE.Vector2();
    this.geciciV = new THREE.Vector3();
    this.ortaAB = new THREE.Vector3();
    this.ortaGecici = new THREE.Vector3();

    this._olaylariBagla();
  }

  _sahneyiKur() {
    if (this.sahneKuruldu) return;
    this.sahneKuruldu = true;

    this.sahne = new THREE.Scene();
    const arka =
      getComputedStyle(document.documentElement).getPropertyValue("--renk-sahne-arkaplan").trim() ||
      "#14171c";
    this.sahne.background = new THREE.Color(arka);

    this.kamera = new THREE.PerspectiveCamera(40, 1, 0.001, 200);
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.el.kapsayici.appendChild(this.renderer.domElement);

    this.kontroller = new OrbitControls(this.kamera, this.renderer.domElement);
    this.kontroller.enableDamping = true;
    this.kontroller.dampingFactor = 0.08;
    this.kontroller.screenSpacePanning = true;

    this.sahne.add(new THREE.AmbientLight(0xffffff, 0.9));
    const anaIsik = new THREE.DirectionalLight(0xffffff, 1.15);
    anaIsik.position.set(2, 4, 3);
    this.sahne.add(anaIsik);
    const dolgu = new THREE.DirectionalLight(0xdbeafe, 0.55);
    dolgu.position.set(-3, 2, -2);
    this.sahne.add(dolgu);

    this.matGri = new THREE.MeshStandardMaterial({
      color: 0xb8c0cc,
      roughness: 0.55,
      metalness: 0.08,
      side: THREE.DoubleSide,
    });

    this.isaretGrubu = new THREE.Group();
    this.cetvelGrubu = new THREE.Group();
    this.sahne.add(this.isaretGrubu);
    this.sahne.add(this.cetvelGrubu);

    this.kureA = this._kureOlustur(0xf97316, this.isaretGrubu);
    this.kureB = this._kureOlustur(0xf97316, this.isaretGrubu);
    this.cizgiAB = this._cizgiOlustur(0xf97316, this.isaretGrubu);

    this.kureCetvel1 = this._kureOlustur(0x38bdf8, this.isaretGrubu);

    this.etiketA = this._etiketOlustur("etiket-ab");
    this.etiketB = this._etiketOlustur("etiket-ab");
    this.etiketAB = this._etiketOlustur("etiket-ab etiket-orta");
    this.etiketCetvel1 = this._etiketOlustur("etiket-cd");

    this.zeminIzgarasi = null;
    this.yukluKok = null;

    new ResizeObserver(() => this._boyutGuncelle()).observe(this.el.kapsayici);

    this.renderer.domElement.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      this.basmaAni = { x: e.clientX, y: e.clientY, t: performance.now() };
    });
    this.renderer.domElement.addEventListener("pointerup", (e) => this._tiklamaIsle(e));
  }

  _kureOlustur(renk, grup) {
    const m = new THREE.Mesh(
      new THREE.SphereGeometry(1, 20, 20),
      new THREE.MeshBasicMaterial({ color: renk, depthTest: false, transparent: true, opacity: 0.95 })
    );
    m.renderOrder = 12;
    m.visible = false;
    grup.add(m);
    return m;
  }

  _cizgiOlustur(renk, grup) {
    const geo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]);
    const mat = new THREE.LineDashedMaterial({
      color: renk,
      dashSize: 0.015,
      gapSize: 0.01,
      depthTest: false,
      transparent: true,
      opacity: 0.95,
    });
    const c = new THREE.Line(geo, mat);
    c.renderOrder = 11;
    c.visible = false;
    grup.add(c);
    return c;
  }

  _etiketOlustur(sinif) {
    const div = document.createElement("div");
    div.className = `sahne-etiketi ${sinif}`;
    div.hidden = true;
    this.el.etiketKatmani.appendChild(div);
    return div;
  }

  _olaylariBagla() {
    this.el.btnOtoAb.addEventListener("click", () => {
      this._otomatikAbUygula();
      if (!this.durum.model?.olcek) {
        this.durum.olcekKatsayisi = null;
        this.durum.olcekDurumu = null;
      }
      this._arayuzuGuncelle();
    });
    this.el.btnHedefA.addEventListener("click", () =>
      this._hedefSec(this.durum.aktifHedef === "A" ? null : "A")
    );
    this.el.btnHedefB.addEventListener("click", () =>
      this._hedefSec(this.durum.aktifHedef === "B" ? null : "B")
    );

    const cetvelAcKapat = () => {
      const cetveldeMi =
        this.durum.aktifHedef === "CETVEL_1" || this.durum.aktifHedef === "CETVEL_2";
      this.durum.cetvelBaslangic = null;
      this._hedefSec(cetveldeMi ? null : "CETVEL_1");
      this._arayuzuGuncelle();
    };
    this.el.btnCetvel.addEventListener("click", cetvelAcKapat);
    this.el.btnCetvelPanel.addEventListener("click", cetvelAcKapat);
    this.el.btnCetvelTemizle.addEventListener("click", () => this._cetvelTumunuSil());
    this.el.cetvelListesi.addEventListener("click", (e) => {
      const sil = e.target.closest("[data-cetvel-sil]");
      if (sil) this._cetvelSil(sil.dataset.cetvelSil);
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.durum.acik && this.durum.aktifHedef) {
        this.durum.cetvelBaslangic = null;
        this._hedefSec(null);
        this._arayuzuGuncelle();
      }
    });

    this.el.girdiMm.addEventListener("input", () => this._arayuzuGuncelle());
    this.el.btnKaydet.addEventListener("click", () => this._olcekKaydet());
    this.el.btnOnOlcekOnayla.addEventListener("click", () => this._onOlcegiOnayla());
    this.el.btnOlcumeIlerle.addEventListener("click", () => {
      if (this.durum.projeId) location.hash = `#/proje/${this.durum.projeId}/olcum`;
    });
    this.el.btnSifirla.addEventListener("click", () => this._olcekSifirla());
    this.el.btnKareli.addEventListener("click", () => this._kareliHesapla());

    this.el.btnKagit.addEventListener("click", async () => {
      if (!this.durum.model) return;
      this.durum.kagitGizli = !this.durum.kagitGizli;
      await this._modeliSahneyeYukle(this.durum.model, true);
      this._arayuzuGuncelle();
    });

    document.querySelectorAll("[data-kamera]").forEach((btn) =>
      btn.addEventListener("click", () => this._kamerayiKonumlandir(btn.dataset.kamera))
    );
    this.el.btnKameraSifirla.addEventListener("click", () => this._kamerayiKonumlandir("izometrik"));
    document.querySelectorAll("[data-gorunum]").forEach((btn) =>
      btn.addEventListener("click", () => this._gorunumModuUygula(btn.dataset.gorunum))
    );
    this.el.btnIzgara.addEventListener("click", () => {
      const yeni = !this.el.btnIzgara.classList.contains("secili");
      this.el.btnIzgara.classList.toggle("secili", yeni);
      if (this.zeminIzgarasi) this.zeminIzgarasi.visible = yeni;
    });
  }

  async goster(proje) {
    this._sahneyiKur();
    this.durum.acik = true;
    this.durum.projeId = proje.id;
    this.el.bolum.hidden = false;
    this.el.ustRozet.hidden = false;
    bildirimYaz(this.el.bildirim, "");
    this._boyutGuncelle();
    this._donguyuBaslat();

    try {
      const veri = await istek(`/api/projeler/${proje.id}/model`);
      if (!this.durum.acik || this.durum.projeId !== proje.id) return;
      this.durum.model = veri;
      await this._modeliSahneyeYukle(veri, true);
      this._sunucuVerisiniUygula(veri);
    } catch (err) {
      this.el.yukleme.textContent = `Hata: ${err.message}`;
      this.el.yukleme.hidden = false;
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  gizle() {
    this.durum.acik = false;
    this.durum.aktifHedef = null;
    this.durum.cetvelBaslangic = null;
    this.el.bolum.hidden = true;
    if (this.animasyonId) {
      cancelAnimationFrame(this.animasyonId);
      this.animasyonId = null;
    }
  }

  _donguyuBaslat() {
    if (this.animasyonId) return;
    const adim = () => {
      if (!this.durum.acik) return;
      this.animasyonId = requestAnimationFrame(adim);
      this.kontroller.update();
      this.renderer.render(this.sahne, this.kamera);
      this._etiketleriCiz();
    };
    this.animasyonId = requestAnimationFrame(adim);
  }

  _boyutGuncelle() {
    if (!this.sahneKuruldu) return;
    const w = this.el.kapsayici.clientWidth;
    const h = this.el.kapsayici.clientHeight;
    if (!w || !h) return;
    this.kamera.aspect = w / h;
    this.kamera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  _kamerayiKonumlandir(mod = "izometrik") {
    const m = this.durum.modelMerkezi;
    const r = Math.max(this.durum.modelYaricapi, 0.04);
    const uzak = r * 1.85;
    this.kamera.near = Math.max(r * 0.002, 0.0005);
    this.kamera.far = Math.max(r * 50, 20);
    this.kamera.updateProjectionMatrix();
    this.kontroller.target.copy(m);
    if (mod === "ust") this.kamera.position.set(m.x, m.y + uzak * 1.35, m.z + 0.0001);
    else if (mod === "on") this.kamera.position.set(m.x, m.y + r * 0.2, m.z + uzak * 1.35);
    else if (mod === "yan") this.kamera.position.set(m.x + uzak * 1.35, m.y + r * 0.2, m.z);
    else this.kamera.position.set(m.x + uzak * 0.9, m.y + uzak * 0.85, m.z + uzak * 0.9);
    this.kontroller.update();
  }

  _gorunumModuUygula(mod) {
    this.durum.gorunumModu = mod;
    for (const mesh of this.durum.yukluMeshler) {
      if (mod === "mat") {
        mesh.material = this.matGri;
        this.matGri.wireframe = false;
      } else if (mod === "tel") {
        mesh.material = this.matGri;
        this.matGri.wireframe = true;
      } else {
        mesh.material = mesh.userData.orijinalMateryal;
        const list = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
        list.forEach((m) => m && (m.wireframe = false));
      }
    }
    document.querySelectorAll("[data-gorunum]").forEach((b) =>
      b.classList.toggle("secili", b.dataset.gorunum === mod)
    );
  }

  async _modeliSahneyeYukle(bilgi, kameraSifirla = true) {
    this.el.yukleme.textContent = "3D parça modeli yükleniyor...";
    this.el.yukleme.hidden = false;

    if (this.yukluKok) {
      this.sahne.remove(this.yukluKok);
      this.yukluKok = null;
    }
    if (this.zeminIzgarasi) {
      this.sahne.remove(this.zeminIzgarasi);
      this.zeminIzgarasi = null;
    }
    this.durum.yukluMeshler = [];

    const objUrl =
      this.durum.kagitGizli && bilgi.zemin_temizlendi ? bilgi.temiz_obj_url : bilgi.ham_obj_url;
    const objYukleyici = new OBJLoader();
    if (bilgi.mtl_url) {
      const mtl = new MTLLoader();
      mtl.setResourcePath(bilgi.dosya_taban_url);
      const materyaller = await mtl.loadAsync(bilgi.mtl_url);
      materyaller.preload();
      objYukleyici.setMaterials(materyaller);
    }

    const nesne = await objYukleyici.loadAsync(objUrl);
    nesne.traverse((c) => {
      if (!c.isMesh) return;
      const duzelt = (mat) => {
        if (!mat) return;
        if (mat.color) mat.color.setHex(0xffffff);
        if (mat.map) mat.map.colorSpace = THREE.SRGBColorSpace;
        mat.side = THREE.DoubleSide;
      };
      if (Array.isArray(c.material)) c.material.forEach(duzelt);
      else duzelt(c.material);
      c.userData.orijinalMateryal = c.material;
      this.durum.yukluMeshler.push(c);
    });

    this.sahne.add(nesne);
    this.yukluKok = nesne;

    const kutu = new THREE.Box3().setFromObject(nesne);
    const boyut = new THREE.Vector3();
    kutu.getCenter(this.durum.modelMerkezi);
    kutu.getSize(boyut);
    this.durum.modelYaricapi = Math.max(boyut.x, boyut.y, boyut.z) * 0.5;

    const izgaraBoyu = Math.max(this.durum.modelYaricapi * 3.6, 0.15);
    this.zeminIzgarasi = new THREE.GridHelper(izgaraBoyu, 20, 0x3b4252, 0x232832);
    this.zeminIzgarasi.position.set(
      this.durum.modelMerkezi.x,
      kutu.min.y - this.durum.modelYaricapi * 0.01,
      this.durum.modelMerkezi.z
    );
    this.zeminIzgarasi.visible = this.el.btnIzgara.classList.contains("secili");
    this.sahne.add(this.zeminIzgarasi);

    this._gorunumModuUygula(this.durum.gorunumModu);
    if (kameraSifirla) this._kamerayiKonumlandir("izometrik");
    this.el.yukleme.hidden = true;
  }

  _hedefSec(hedef) {
    this.durum.aktifHedef = hedef;
    const cetvelAcik = hedef === "CETVEL_1" || hedef === "CETVEL_2";
    this.el.btnHedefA.classList.toggle("dugme-secili", hedef === "A");
    this.el.btnHedefB.classList.toggle("dugme-secili", hedef === "B");
    this.el.btnCetvel.classList.toggle("secili", cetvelAcik);
    this.el.btnCetvelPanel.classList.toggle("dugme-kontrol-secili", cetvelAcik);
    this.el.btnCetvelPanel.textContent = cetvelAcik ? "Cetveli Kapat" : "Cetveli Aç";
    this.el.kapsayici.classList.toggle("secim-modu", !!hedef);

    if (hedef === "CETVEL_1") {
      this.el.ipucu.textContent = "Cetvel açık: 1. noktaya tıklayın (Esc ile kapat)";
    } else if (hedef === "CETVEL_2") {
      this.el.ipucu.textContent = "Cetvel: 2. noktaya tıklayın (Esc ile iptal)";
    } else if (hedef === "A" || hedef === "B") {
      this.el.ipucu.textContent = `Nokta ${hedef} için model üzerinde bir yere tıklayın`;
    } else {
      this.el.ipucu.textContent = "Sol sürükle: Döndür • Sağ sürükle: Kaydır • Tekerlek: Yakınlaştır";
    }
  }

  _cizgiGuncelle(cizgi, p1, p2) {
    if (!p1 || !p2) {
      cizgi.visible = false;
      return;
    }
    const o = Math.max(this.durum.modelYaricapi, 0.04);
    cizgi.geometry.setFromPoints([p1, p2]);
    cizgi.material.dashSize = o * 0.03;
    cizgi.material.gapSize = o * 0.02;
    cizgi.computeLineDistances();
    cizgi.visible = true;
  }

  _cetvelSahnedeYenile() {
    for (const oge of this.cetvelNesneleri) {
      this.cetvelGrubu.remove(oge.k1, oge.k2, oge.cizgi);
      oge.etiket.remove();
    }
    this.cetvelNesneleri = [];

    const r = Math.max(this.durum.modelYaricapi * 0.017, 0.0014);
    for (const kayit of this.durum.cetvelKayitlari) {
      const p1 = new THREE.Vector3(...kayit.nokta_1);
      const p2 = new THREE.Vector3(...kayit.nokta_2);
      const k1 = this._kureOlustur(0x38bdf8, this.cetvelGrubu);
      const k2 = this._kureOlustur(0x38bdf8, this.cetvelGrubu);
      const cizgi = this._cizgiOlustur(0x38bdf8, this.cetvelGrubu);
      k1.position.copy(p1);
      k1.scale.setScalar(r);
      k1.visible = true;
      k2.position.copy(p2);
      k2.scale.setScalar(r);
      k2.visible = true;
      this._cizgiGuncelle(cizgi, p1, p2);
      const etiket = this._etiketOlustur("etiket-cd etiket-orta");
      this.cetvelNesneleri.push({ k1, k2, cizgi, etiket, p1, p2, kayit });
    }
  }

  _cetvelListesiCiz() {
    const k = this.durum.olcekKatsayisi;
    this.el.btnCetvelTemizle.disabled = this.durum.cetvelKayitlari.length === 0;
    if (!this.durum.cetvelKayitlari.length) {
      this.el.cetvelListesi.innerHTML = `<li class="cetvel-bos">Henüz ölçüm yok.</li>`;
      return;
    }
    this.el.cetvelListesi.innerHTML = this.durum.cetvelKayitlari
      .map((o) => {
        const deger = k
          ? `~${(o.ham_mesafe * k).toFixed(2)} mm`
          : `${o.ham_mesafe.toFixed(4)} br (ölçeksiz)`;
        return `
          <li class="cetvel-oge">
            <span class="cetvel-no">#${o.no}</span>
            <span class="cetvel-deger">${deger}</span>
            <button type="button" class="cetvel-sil" data-cetvel-sil="${kacis(o.id)}" title="Sil">×</button>
          </li>`;
      })
      .join("");
  }

  _belirsizlikleriCiz(liste) {
    this.el.belirsizlikListesi.innerHTML = (liste || [])
      .map(
        (o) => `
      <li class="belirsizlik-oge">
        <div class="belirsizlik-ust">
          <span>${kacis(o.ad)}</span>
          <span class="rozet ${o.durum === "olculdu" ? "rozet-olculdu" : "rozet-tahmin"}">${kacis(o.etiket)}</span>
        </div>
        <div class="belirsizlik-alt">
          <span>Mevcut değer:</span>
          <span class="belirsizlik-deger">${kacis(o.deger)}</span>
        </div>
      </li>`
      )
      .join("");
  }

  _arayuzuGuncelle() {
    const r = Math.max(this.durum.modelYaricapi * 0.02, 0.0015);
    [
      [this.kureA, this.durum.noktaA],
      [this.kureB, this.durum.noktaB],
      [this.kureCetvel1, this.durum.cetvelBaslangic],
    ].forEach(([kure, p]) => {
      if (p) {
        kure.position.copy(p);
        kure.scale.setScalar(r);
        kure.visible = true;
      } else {
        kure.visible = false;
      }
    });
    this._cizgiGuncelle(this.cizgiAB, this.durum.noktaA, this.durum.noktaB);

    const kMetin = (v) => (v ? `(${v.x.toFixed(3)}, ${v.y.toFixed(3)}, ${v.z.toFixed(3)})` : "Seçilmedi");
    this.el.degerA.textContent = kMetin(this.durum.noktaA);
    this.el.degerB.textContent = kMetin(this.durum.noktaB);

    const hamAB =
      this.durum.noktaA && this.durum.noktaB ? this.durum.noktaA.distanceTo(this.durum.noktaB) : null;
    this.el.degerHam.textContent = hamAB !== null ? `${hamAB.toFixed(5)} birim` : "-";

    const girilenMm = parseFloat(this.el.girdiMm.value);
    this.el.btnKaydet.disabled = !(hamAB && hamAB > 1e-6 && Number.isFinite(girilenMm) && girilenMm > 0);

    if (this.durum.olcekKatsayisi && this.durum.olcekDurumu === "olculdu") {
      this.el.ustRozet.className = "rozet rozet-olculdu";
      this.el.ustMetin.textContent = `Ölçüldü • 1 br = ${this.durum.olcekKatsayisi.toFixed(2)} mm`;
      this.el.abRozet.className = "rozet rozet-olculdu";
      this.el.abRozet.textContent = "Ölçüldü";
      this.el.btnOnOlcekOnayla.hidden = true;
      this.el.btnOlcumeIlerle.hidden = false;
      this.el.btnSifirla.hidden = false;
    } else if (this.durum.olcekKatsayisi && this.durum.olcekDurumu === "tahmin") {
      this.el.ustRozet.className = "rozet rozet-deneme";
      this.el.ustMetin.textContent = `Ön Ölçek (Onay Bekliyor) • 1 br ≈ ${this.durum.olcekKatsayisi.toFixed(2)} mm`;
      this.el.abRozet.className = "rozet rozet-deneme";
      this.el.abRozet.textContent = "Onay Bekliyor";
      this.el.btnOnOlcekOnayla.hidden = false;
      this.el.btnOlcumeIlerle.hidden = true;
      this.el.btnSifirla.hidden = false;
    } else {
      this.el.ustRozet.className = "rozet rozet-tahmin";
      this.el.ustMetin.textContent = "Ölçeklenmedi";
      this.el.abRozet.className = "rozet rozet-tahmin";
      this.el.abRozet.textContent = "Ölçü bekleniyor";
      this.el.btnOnOlcekOnayla.hidden = true;
      this.el.btnOlcumeIlerle.hidden = true;
      this.el.btnSifirla.hidden = true;
    }

    if (this.durum.model) {
      const m = this.durum.model;
      const temiz = this.durum.kagitGizli && m.zemin_temizlendi;
      const kose = (temiz ? m.temiz_kose_sayisi : m.ham_kose_sayisi).toLocaleString("tr-TR");
      const ucgen = (temiz ? m.temiz_ucgen_sayisi : m.ham_ucgen_sayisi).toLocaleString("tr-TR");
      this.el.istatistik.textContent = `${m.obj_dosyasi} • ${kose} köşe • ${ucgen} üçgen`;
      this.el.btnKagit.hidden = !m.zemin_temizlendi;
      this.el.btnKagit.classList.toggle("secili", this.durum.kagitGizli);
      this.el.btnKagit.textContent = this.durum.kagitGizli ? "Kâğıt Temizlendi" : "Kâğıt Görünür";
    }

    this._cetvelSahnedeYenile();
    this._cetvelListesiCiz();
  }

  _etiketKonumla(div, p, metin) {
    if (!p) {
      div.hidden = true;
      return;
    }
    this.geciciV.copy(p).project(this.kamera);
    if (this.geciciV.z > 1) {
      div.hidden = true;
      return;
    }
    const w = this.el.kapsayici.clientWidth;
    const h = this.el.kapsayici.clientHeight;
    div.style.left = `${(this.geciciV.x * 0.5 + 0.5) * w}px`;
    div.style.top = `${(-this.geciciV.y * 0.5 + 0.5) * h}px`;
    div.textContent = metin;
    div.hidden = false;
  }

  _etiketleriCiz() {
    this._etiketKonumla(this.etiketA, this.durum.noktaA, "A");
    this._etiketKonumla(this.etiketB, this.durum.noktaB, "B");
    if (this.durum.noktaA && this.durum.noktaB) {
      this.ortaAB.addVectors(this.durum.noktaA, this.durum.noktaB).multiplyScalar(0.5);
      const ham = this.durum.noktaA.distanceTo(this.durum.noktaB);
      let metin = "A ↔ B (Bu uzunluğu ölçün)";
      if (this.durum.olcekKatsayisi && this.durum.olcekDurumu === "olculdu") {
        metin = `A ↔ B: ${(ham * this.durum.olcekKatsayisi).toFixed(2)} mm`;
      } else if (this.durum.olcekKatsayisi && this.durum.olcekDurumu === "tahmin") {
        metin = `A ↔ B: ~${(ham * this.durum.olcekKatsayisi).toFixed(1)} mm (tahmin)`;
      }
      this._etiketKonumla(this.etiketAB, this.ortaAB, metin);
    } else {
      this.etiketAB.hidden = true;
    }

    this._etiketKonumla(this.etiketCetvel1, this.durum.cetvelBaslangic, "1. nokta");

    const k = this.durum.olcekKatsayisi;
    for (const oge of this.cetvelNesneleri) {
      this.ortaGecici.addVectors(oge.p1, oge.p2).multiplyScalar(0.5);
      const metin = k
        ? `#${oge.kayit.no}: ~${(oge.kayit.ham_mesafe * k).toFixed(2)} mm`
        : `#${oge.kayit.no}: ${oge.kayit.ham_mesafe.toFixed(3)} br`;
      this._etiketKonumla(oge.etiket, this.ortaGecici, metin);
    }
  }

  async _tiklamaIsle(e) {
    if (e.button !== 0 || !this.basmaAni) return;
    const mesafePx = Math.hypot(e.clientX - this.basmaAni.x, e.clientY - this.basmaAni.y);
    const gecenMs = performance.now() - this.basmaAni.t;
    this.basmaAni = null;
    if (mesafePx > 4 || gecenMs > 450) return;
    if (!this.durum.aktifHedef || !this.durum.yukluMeshler.length) return;

    const rect = this.renderer.domElement.getBoundingClientRect();
    this.fareNDC.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    this.fareNDC.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
    this.raycaster.setFromCamera(this.fareNDC, this.kamera);
    const kesisimler = this.raycaster.intersectObjects(this.durum.yukluMeshler, false);
    if (!kesisimler.length) return;

    const p = kesisimler[0].point.clone();
    bildirimYaz(this.el.bildirim, "");

    if (this.durum.aktifHedef === "A") {
      this.durum.noktaA = p;
      this.durum.olcekKatsayisi = null;
      this.durum.olcekDurumu = null;
      this._hedefSec("B");
      this._arayuzuGuncelle();
    } else if (this.durum.aktifHedef === "B") {
      this.durum.noktaB = p;
      this.durum.olcekKatsayisi = null;
      this.durum.olcekDurumu = null;
      this._hedefSec(null);
      this._arayuzuGuncelle();
    } else if (this.durum.aktifHedef === "CETVEL_1") {
      this.durum.cetvelBaslangic = p;
      this._hedefSec("CETVEL_2");
      this._arayuzuGuncelle();
    } else if (this.durum.aktifHedef === "CETVEL_2") {
      const p1 = this.durum.cetvelBaslangic;
      this.durum.cetvelBaslangic = null;
      this._hedefSec("CETVEL_1");
      await this._cetvelEkle(p1, p);
    }
  }

  _otomatikAbUygula() {
    const o = this.durum.model?.onerilen_ab;
    if (!o) return;
    this.durum.noktaA = new THREE.Vector3(...o.nokta_a);
    this.durum.noktaB = new THREE.Vector3(...o.nokta_b);
    this.el.girdiAciklama.value = o.aciklama;
    this._hedefSec(null);
  }

  _sunucuVerisiniUygula(bilgi) {
    this.durum.model = bilgi;
    this.durum.cetvelKayitlari = bilgi.cetvel || [];
    if (bilgi.olcek) {
      this.durum.noktaA = new THREE.Vector3(...bilgi.olcek.nokta_a);
      this.durum.noktaB = new THREE.Vector3(...bilgi.olcek.nokta_b);
      this.durum.olcekKatsayisi = bilgi.olcek.olcek_katsayisi;
      this.durum.olcekDurumu = bilgi.olcek.durum || "olculdu";
      this.el.girdiMm.value = bilgi.olcek.gercek_mesafe_mm;
      this.el.girdiAciklama.value = bilgi.olcek.aciklama || "";
      this._hedefSec(null);
    } else {
      this.durum.olcekKatsayisi = null;
      this.durum.olcekDurumu = null;
      this.el.girdiMm.value = "";
      this._otomatikAbUygula();
    }
    this._belirsizlikleriCiz(bilgi.belirsizlikler);
    this._arayuzuGuncelle();
  }

  async _olcekKaydet() {
    if (!this.durum.noktaA || !this.durum.noktaB) return;
    const mm = parseFloat(this.el.girdiMm.value);
    if (!Number.isFinite(mm) || mm <= 0) return;
    this.el.btnKaydet.disabled = true;
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/olcek`, {
        json: {
          nokta_a: [this.durum.noktaA.x, this.durum.noktaA.y, this.durum.noktaA.z],
          nokta_b: [this.durum.noktaB.x, this.durum.noktaB.y, this.durum.noktaB.z],
          gercek_mesafe_mm: mm,
          aciklama: this.el.girdiAciklama.value,
        },
      });
      this._sunucuVerisiniUygula(veri);
      await this.uyg.projeyiYenile();
      bildirimYaz(this.el.bildirim, `Kesin ölçek kaydedildi (A ↔ B = ${mm.toFixed(2)} mm). Şimdi “4. AI Analiz ve Ölçüme Geç →” düğmesiyle devam edebilirsiniz.`, "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
      this._arayuzuGuncelle();
    }
  }

  async _onOlcegiOnayla() {
    this.el.btnOnOlcekOnayla.disabled = true;
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/olcek/onayla`, { method: "POST" });
      this._sunucuVerisiniUygula(veri);
      await this.uyg.projeyiYenile();
      bildirimYaz(this.el.bildirim, "Ön ölçek onaylandı! Şimdi “4. AI Analiz ve Ölçüme Geç →” düğmesiyle devam edebilirsiniz.", "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    } finally {
      this.el.btnOnOlcekOnayla.disabled = false;
    }
  }

  async _olcekSifirla() {
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/olcek`, { method: "DELETE" });
      this._sunucuVerisiniUygula(veri);
      await this.uyg.projeyiYenile();
      bildirimYaz(this.el.bildirim, "Ölçek sıfırlandı; otomatik A ↔ B önerisine dönüldü.", "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async _kareliHesapla() {
    const kareMm = parseFloat(this.el.girdiKare.value);
    if (!Number.isFinite(kareMm) || kareMm <= 0) return;
    this.el.btnKareli.disabled = true;
    this.el.btnKareli.textContent = "Analiz...";
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/olcek/kareli-kagit`, {
        json: { kare_mm: kareMm },
      });
      this._sunucuVerisiniUygula(veri);
      await this.uyg.projeyiYenile();
      bildirimYaz(
        this.el.bildirim,
        `Kareli altlıktan (${kareMm} mm) ön ölçek tahmin edildi: A ↔ B ≈ ${veri.olcek.gercek_mesafe_mm} mm.`,
        "basari"
      );
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    } finally {
      this.el.btnKareli.disabled = false;
      this.el.btnKareli.textContent = "Altlıktan Bul";
    }
  }

  async _cetvelEkle(p1, p2) {
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/cetvel`, {
        json: { nokta_1: [p1.x, p1.y, p1.z], nokta_2: [p2.x, p2.y, p2.z] },
      });
      this.durum.cetvelKayitlari = veri.cetvel || [];
      this._arayuzuGuncelle();
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
      this._arayuzuGuncelle();
    }
  }

  async _cetvelSil(id) {
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/cetvel/${encodeURIComponent(id)}`, {
        method: "DELETE",
      });
      this.durum.cetvelKayitlari = veri.cetvel || [];
      this._arayuzuGuncelle();
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async _cetvelTumunuSil() {
    if (!this.durum.cetvelKayitlari.length) return;
    try {
      const veri = await istek(`/api/projeler/${this.durum.projeId}/cetvel`, { method: "DELETE" });
      this.durum.cetvelKayitlari = veri.cetvel || [];
      this._arayuzuGuncelle();
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }
}
