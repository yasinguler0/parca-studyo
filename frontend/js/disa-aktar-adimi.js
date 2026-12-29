/**
 * 4. Baskıya Hazırlama, Tolerans, Deneme Parçası, Baskı Günlüğü, Sürümler ve Dışa Aktar (disa-aktar-adimi.js)
 * - 3. Adımda kumpasla kalibre edilen yüksek detaylı 3B tarama ağının tüm geometrisini koruyarak
 *   tabanı kapatılmış su geçirmez katı STL (`baski_hazir.stl`) üretir.
 * - Seçili bölge "Deneme Parçası" kesim kutusunu 3D sahnede turuncu yarı saydam kutu olarak canlı gösterir.
 * - Baskı günlüğü, adlandırılmış sürüm geçmişi ve Yüksek Detaylı STL / Dokulu OBJ / ZIP indirme sunar.
 */
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { STLLoader } from "three/addons/loaders/STLLoader.js";
import { OBJLoader } from "three/addons/loaders/OBJLoader.js";
import { MTLLoader } from "three/addons/loaders/MTLLoader.js";
import { istek, kacis, tarihMetni, bildirimYaz } from "./api.js";

const $ = (id) => document.getElementById(id);

export class DisaAktarAdimi {
  constructor(uygulama) {
    this.uyg = uygulama;
    this.el = {
      bolum: $("adim-disa-aktar"),
      bildirim: $("disa-bildirim"),
      olcuUyari: $("disa-olcu-uyari"),
      bosDurum: $("disa-bos-durum"),
      anaIcerik: $("disa-ana-icerik"),
      sagPanel: $("disa-sag-panel"),
      btnOlcumeDon: $("btn-disa-olcume-don"),

      // 3D Sahne
      canvasKapsayici: $("disa-canvas"),
      aktifModelEtiketi: $("disa-aktif-etiket"),
      btnRenkli: $("btn-disa-renkli"),
      btnMatStl: $("btn-disa-mat-stl"),
      btnTel: $("btn-disa-tel"),
      btnKutuGoster: $("btn-disa-kutu-goster"),
      kameraDugmeleri: document.querySelectorAll("[data-disa-kamera]"),

      // İndirme kartı
      boyutBilgi: $("disa-boyut-bilgi"),
      btnIndirBaskiStl: $("btn-indir-baski-stl"),
      denemeIndirSatiri: $("disa-deneme-indir-satiri"),
      btnIndirDenemeStl: $("btn-indir-deneme-stl"),
      btnIndirHamStl: $("btn-indir-ham-stl"),
      btnIndirKalibreObj: $("btn-indir-kalibre-obj"),
      btnIndirZip: $("btn-indir-zip"),

      // Tolerans kartı
      secimProfil: $("secim-tolerans-profil"),
      girdiMalzeme: $("girdi-tolerans-malzeme"),
      girdiCekmeXy: $("girdi-cekme-xy"),
      girdiCekmeZ: $("girdi-cekme-z"),
      girdiDelikPayi: $("girdi-delik-payi"),
      girdiPimPayi: $("girdi-pim-payi"),
      btnToleransUygula: $("btn-tolerans-uygula"),
      farkListesi: $("tolerans-fark-listesi"),

      // Deneme parçası kesimi
      kesimHizliDugmeler: document.querySelectorAll("[data-kesim-bolge]"),
      girdiMinX: $("kesim-min-x"),
      girdiMaxX: $("kesim-max-x"),
      girdiMinY: $("kesim-min-y"),
      girdiMaxY: $("kesim-max-y"),
      girdiMinZ: $("kesim-min-z"),
      girdiMaxZ: $("kesim-max-z"),
      btnDenemeKes: $("btn-deneme-kes"),
      btnTamParcayaDon: $("btn-tam-parcaya-don"),

      // Baskı günlüğü
      formGunluk: $("form-baski-gunlugu"),
      girdiGunlukMalzeme: $("gunluk-malzeme"),
      secimGunlukSonuc: $("gunluk-sonuc"),
      girdiGunlukAyar: $("gunluk-ayarlar"),
      girdiGunlukNot: $("gunluk-notlar"),
      girdiGunlukFoto: $("gunluk-foto"),
      gunlukListesi: $("baski-gunluk-listesi"),

      // Sürüm geçmişi
      girdiSurumEtiket: $("girdi-surum-etiket"),
      girdiSurumNot: $("girdi-surum-not"),
      btnSurumKaydet: $("btn-surum-kaydet"),
      surumListesi: $("surum-gecmisi-listesi"),
    };

    this.acik = false;
    this.projeId = null;
    this.veri = null;
    this.profiller = [];
    this.tamSinirlar = null;
    this.renkliMod = true;
    this.telModu = false;
    this.kutuGorunur = false;
    this.sahneKuruldu = false;
    this.animId = null;
    this.mesh = null;
    this.kesimKutuGrubu = null;
    this.merkez = new THREE.Vector3();
    this.yaricap = 30;

    this._olaylariBagla();
  }

  _olaylariBagla() {
    this.el.btnOlcumeDon.addEventListener("click", () => {
      if (this.projeId) location.hash = `#/proje/${this.projeId}/olcek`;
    });

    this.el.btnRenkli?.addEventListener("click", async () => {
      if (this.renkliMod) return;
      this.renkliMod = true;
      this.el.btnRenkli.classList.add("secili");
      this.el.btnMatStl?.classList.remove("secili");
      if (this.veri) await this._aktifModeliSahneyeYukle(this.veri);
    });

    this.el.btnMatStl?.addEventListener("click", async () => {
      if (!this.renkliMod) return;
      this.renkliMod = false;
      this.el.btnMatStl.classList.add("secili");
      this.el.btnRenkli?.classList.remove("secili");
      if (this.veri) await this._aktifModeliSahneyeYukle(this.veri);
    });

    this.el.btnTel.addEventListener("click", () => {
      this.telModu = !this.telModu;
      this.el.btnTel.classList.toggle("secili", this.telModu);
      if (this.mesh) {
        this.mesh.traverse((c) => {
          if (!c.isMesh) return;
          const mats = Array.isArray(c.material) ? c.material : [c.material];
          mats.forEach((m) => m && (m.wireframe = this.telModu));
        });
      }
    });

    this.el.btnKutuGoster.addEventListener("click", () => {
      this.kutuGorunur = !this.kutuGorunur;
      this.el.btnKutuGoster.classList.toggle("secili", this.kutuGorunur);
      this._kesimKutusunuGuncelle();
    });

    this.el.kameraDugmeleri.forEach((b) => {
      b.addEventListener("click", () => this._kameraAyarla(b.dataset.disaKamera));
    });

    this.el.secimProfil.addEventListener("change", () => {
      const p = this.profiller.find((x) => x.id === this.el.secimProfil.value);
      if (!p) return;
      this.el.girdiMalzeme.value = p.ad.replace(" (Varsayılan)", "");
      this.el.girdiCekmeXy.value = p.cekme_xy_yuzde;
      this.el.girdiCekmeZ.value = p.cekme_z_yuzde;
      this.el.girdiDelikPayi.value = p.delik_payi_mm;
      this.el.girdiPimPayi.value = p.pim_payi_mm;
    });

    this.el.btnToleransUygula.addEventListener("click", () => this.toleransUygula());

    [
      this.el.girdiMinX,
      this.el.girdiMaxX,
      this.el.girdiMinY,
      this.el.girdiMaxY,
      this.el.girdiMinZ,
      this.el.girdiMaxZ,
    ].forEach((inp) => {
      inp.addEventListener("input", () => {
        this.kutuGorunur = true;
        this.el.btnKutuGoster.classList.add("secili");
        this._kesimKutusunuGuncelle();
      });
    });

    this.el.kesimHizliDugmeler.forEach((b) => {
      b.addEventListener("click", () => this._hizliBolgeSec(b.dataset.kesimBolge));
    });

    this.el.btnDenemeKes.addEventListener("click", () => this.denemeParcasiKes());
    this.el.btnTamParcayaDon.addEventListener("click", () => this.tamParcayaDon());

    this.el.formGunluk.addEventListener("submit", (e) => {
      e.preventDefault();
      this.gunlukEkle();
    });

    this.el.gunlukListesi.addEventListener("click", (e) => {
      const sil = e.target.closest("[data-gunluk-sil]");
      if (sil) this.gunlukSil(sil.dataset.gunlukSil);
    });

    this.el.btnSurumKaydet.addEventListener("click", () => this.surumKaydet());
    this.el.surumListesi.addEventListener("click", (e) => {
      const yukle = e.target.closest("[data-surum-yukle]");
      if (yukle) this.surumYukle(yukle.dataset.surumYukle);
      const sil = e.target.closest("[data-surum-sil]");
      if (sil) this.surumSil(sil.dataset.surumSil);
    });
  }

  _sahneyiKur() {
    if (this.sahneKuruldu) return;
    this.sahneKuruldu = true;
    this.sahne = new THREE.Scene();
    const arka =
      getComputedStyle(document.documentElement).getPropertyValue("--renk-sahne-arkaplan").trim() ||
      "#13171d";
    this.sahne.background = new THREE.Color(arka);
    this.kamera = new THREE.PerspectiveCamera(38, 1, 0.01, 5000);
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.18;
    this.el.canvasKapsayici.appendChild(this.renderer.domElement);

    this.kontroller = new OrbitControls(this.kamera, this.renderer.domElement);
    this.kontroller.enableDamping = true;
    this.kontroller.dampingFactor = 0.08;

    this.sahne.add(new THREE.HemisphereLight(0xf8fafc, 0x475569, 1.45));
    const l1 = new THREE.DirectionalLight(0xffffff, 1.35);
    l1.position.set(1.4, 2.2, 1.6);
    this.sahne.add(l1);
    const l2 = new THREE.DirectionalLight(0xe0f2fe, 0.8);
    l2.position.set(-1.6, 1.1, -1.3);
    this.sahne.add(l2);
    const l3 = new THREE.DirectionalLight(0xfef3c7, 0.5);
    l3.position.set(0.5, -1.4, 2.0);
    this.sahne.add(l3);

    this.izgara = null;
    new ResizeObserver(() => this._boyutla()).observe(this.el.canvasKapsayici);
  }

  _boyutla() {
    if (!this.sahneKuruldu) return;
    const w = this.el.canvasKapsayici.clientWidth;
    const h = this.el.canvasKapsayici.clientHeight;
    if (!w || !h) return;
    this.kamera.aspect = w / h;
    this.kamera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  _dongu() {
    if (this.animId) return;
    const kare = () => {
      if (!this.acik) return;
      this.animId = requestAnimationFrame(kare);
      this.kontroller.update();
      this.renderer.render(this.sahne, this.kamera);
    };
    this.animId = requestAnimationFrame(kare);
  }

  _kameraAyarla(kip) {
    const m = this.merkez;
    const r = this.yaricap;
    this.kontroller.target.copy(m);
    if (kip === "ust") this.kamera.position.set(m.x, m.y + r * 2.6, m.z + 0.001);
    else if (kip === "on") this.kamera.position.set(m.x, m.y + r * 0.2, m.z + r * 2.6);
    else if (kip === "yan") this.kamera.position.set(m.x + r * 2.6, m.y + r * 0.2, m.z);
    else this.kamera.position.set(m.x + r * 1.7, m.y + r * 1.5, m.z + r * 1.7);
    this.kontroller.update();
  }

  async goster(proje) {
    this._sahneyiKur();
    this.acik = true;
    this.projeId = proje.id;
    this.el.bolum.hidden = false;
    bildirimYaz(this.el.bildirim, "");
    this._boyutla();
    this._dongu();

    try {
      const veri = await istek(`/api/projeler/${proje.id}/disa-aktar`);
      if (!this.acik || this.projeId !== proje.id) return;
      await this._ciz(veri, true);
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  gizle() {
    this.acik = false;
    this.el.bolum.hidden = true;
    if (this.animId) {
      cancelAnimationFrame(this.animId);
      this.animId = null;
    }
  }

  async _aktifModeliSahneyeYukle(veri) {
    const deneme = veri.deneme_sonuc;
    const baski = veri.baski_sonuc;
    const renkli = veri.renkli_model;

    // Bölgesel deneme kesimi aktifse kesilen katı STL'i, tam parçada ise seçime göre Gerçek Renkli Dokulu OBJ veya Katı STL'i göster!
    if (deneme) {
      this.el.aktifModelEtiketi.textContent = `Önizleme: Seçili Bölge Deneme Parçası (${deneme.boyut_mm.join(" × ")} mm)`;
      await this._stlSahneyeYukle(deneme.stl_url, true);
      return;
    }
    if (this.renkliMod && renkli?.obj_url) {
      this.el.aktifModelEtiketi.textContent = `Önizleme: Onarılmış Gerçek Renkli Model (${baski.boyut_mm.join(" × ")} mm)`;
      await this._renkliObjSahneyeYukle(renkli, baski);
    } else {
      this.el.aktifModelEtiketi.textContent = `Önizleme: Baskıya Hazır Katı STL (${baski.boyut_mm.join(" × ")} mm)`;
      await this._stlSahneyeYukle(baski.stl_url, false);
    }
  }

  async _renkliObjSahneyeYukle(renkli, baski) {
    if (this.mesh) {
      this.sahne.remove(this.mesh);
      this.mesh = null;
    }
    if (this.izgara) {
      this.sahne.remove(this.izgara);
      this.izgara = null;
    }
    const objYukleyici = new OBJLoader();
    if (renkli.mtl_url) {
      const mtl = new MTLLoader();
      mtl.setResourcePath(renkli.dosya_taban_url);
      const mats = await mtl.loadAsync(renkli.mtl_url);
      mats.preload();
      objYukleyici.setMaterials(mats);
    }
    const nesne = await objYukleyici.loadAsync(renkli.obj_url);
    nesne.traverse((c) => {
      if (!c.isMesh) return;
      if (c.geometry && !c.geometry.attributes.normal) c.geometry.computeVertexNormals();
      const duzelt = (m) => {
        if (!m) return;
        if (m.color) m.color.setHex(0xffffff);
        if (m.specular) m.specular.setHex(0x1e293b);
        if (typeof m.shininess === "number") m.shininess = 18;
        if (m.map) m.map.colorSpace = THREE.SRGBColorSpace;
        m.side = THREE.DoubleSide;
        m.wireframe = this.telModu;
      };
      if (Array.isArray(c.material)) c.material.forEach(duzelt);
      else duzelt(c.material);
    });

    // Masa normaline göre düz çevir ve STL ile birebir aynı milimetre ölçeğine/konumuna hizala (kesim kutusu tam otursun!)
    const kapsayiciGrup = new THREE.Group();
    const yv = Array.isArray(renkli.yukari_vektor) && renkli.yukari_vektor.length === 3
      ? new THREE.Vector3(...renkli.yukari_vektor).normalize()
      : new THREE.Vector3(0, 1, 0);
    nesne.quaternion.setFromUnitVectors(yv, new THREE.Vector3(0, 1, 0));
    kapsayiciGrup.add(nesne);
    kapsayiciGrup.updateMatrixWorld(true);

    const hamKutu = new THREE.Box3().setFromObject(kapsayiciGrup);
    const hamBoy = new THREE.Vector3();
    hamKutu.getSize(hamBoy);
    const hedefYuk = Number(baski?.boyut_mm?.[2]) || 30;
    const mmOlcek = hamBoy.y > 1e-6 ? hedefYuk / hamBoy.y : 1.0;
    kapsayiciGrup.scale.setScalar(mmOlcek);
    kapsayiciGrup.updateMatrixWorld(true);

    const olcekliKutu = new THREE.Box3().setFromObject(kapsayiciGrup);
    const oMerkez = new THREE.Vector3();
    olcekliKutu.getCenter(oMerkez);
    kapsayiciGrup.position.set(-oMerkez.x, -olcekliKutu.min.y, -oMerkez.z);
    kapsayiciGrup.updateMatrixWorld(true);

    this.mesh = kapsayiciGrup;
    this.sahne.add(this.mesh);

    const sonKutu = new THREE.Box3().setFromObject(this.mesh);
    const sonBoy = new THREE.Vector3();
    sonKutu.getCenter(this.merkez);
    sonKutu.getSize(sonBoy);
    this.yaricap = Math.max(sonBoy.x, sonBoy.y, sonBoy.z, 5) * 0.55;

    this.izgara = new THREE.GridHelper(this.yaricap * 3.6, 18, 0x3b4252, 0x232832);
    this.izgara.position.set(this.merkez.x, sonKutu.min.y - 0.15, this.merkez.z);
    this.sahne.add(this.izgara);

    this._kameraAyarla("izometrik");
  }
  async _stlSahneyeYukle(stlUrl, denemeMi) {
    if (this.mesh) {
      this.sahne.remove(this.mesh);
      this.mesh = null;
    }
    if (this.izgara) {
      this.sahne.remove(this.izgara);
      this.izgara = null;
    }
    if (!stlUrl) return;
    const yukleyici = new STLLoader();
    const geo = await yukleyici.loadAsync(stlUrl);
    geo.computeVertexNormals();
    geo.rotateX(-Math.PI / 2);
    const mat = new THREE.MeshStandardMaterial({
      color: denemeMi ? 0xfdba74 : 0xdbe4ef,
      roughness: 0.4,
      metalness: 0.14,
      side: THREE.DoubleSide,
      wireframe: this.telModu,
    });
    this.mesh = new THREE.Mesh(geo, mat);
    this.sahne.add(this.mesh);

    const kutu = new THREE.Box3().setFromObject(this.mesh);
    const boyut = new THREE.Vector3();
    kutu.getCenter(this.merkez);
    kutu.getSize(boyut);
    this.yaricap = Math.max(boyut.x, boyut.y, boyut.z, 5) * 0.55;

    this.izgara = new THREE.GridHelper(this.yaricap * 3.6, 18, 0x3b4252, 0x232832);
    this.izgara.position.set(this.merkez.x, kutu.min.y - 0.15, this.merkez.z);
    this.sahne.add(this.izgara);

    this._kameraAyarla("izometrik");
  }

  _kesimKutusunuGuncelle() {
    if (!this.sahneKuruldu) return;
    if (this.kesimKutuGrubu) {
      this.sahne.remove(this.kesimKutuGrubu);
      this.kesimKutuGrubu = null;
    }
    if (!this.kutuGorunur || !this.tamSinirlar) return;

    const x1 = parseFloat(this.el.girdiMinX.value);
    const x2 = parseFloat(this.el.girdiMaxX.value);
    const y1 = parseFloat(this.el.girdiMinY.value);
    const y2 = parseFloat(this.el.girdiMaxY.value);
    const z1 = parseFloat(this.el.girdiMinZ.value);
    const z2 = parseFloat(this.el.girdiMaxZ.value);
    if (![x1, x2, y1, y2, z1, z2].every(Number.isFinite)) return;

    const dx = Math.max(0.5, Math.abs(x2 - x1));
    const dy = Math.max(0.5, Math.abs(y2 - y1));
    const dz = Math.max(0.5, Math.abs(z2 - z1));

    // STL Z-yukarı (x, y, z) -> rotateX(-PI/2) sonrası Three.js (x, z, -y)
    const geo = new THREE.BoxGeometry(dx, dz, dy);
    const dolgu = new THREE.Mesh(
      geo,
      new THREE.MeshBasicMaterial({
        color: 0xf97316,
        transparent: true,
        opacity: 0.16,
        depthWrite: false,
      })
    );
    const kenar = new THREE.LineSegments(
      new THREE.EdgesGeometry(geo),
      new THREE.LineBasicMaterial({ color: 0xf97316 })
    );
    const grup = new THREE.Group();
    grup.add(dolgu);
    grup.add(kenar);
    grup.position.set(0.5 * (x1 + x2), 0.5 * (z1 + z2), -0.5 * (y1 + y2));
    this.sahne.add(grup);
    this.kesimKutuGrubu = grup;
  }

  _hizliBolgeSec(kip) {
    const s = this.tamSinirlar;
    if (!s) return;
    const boyX = s.max_x - s.min_x;
    let x1 = s.min_x;
    let x2 = s.max_x;
    if (kip === "sol") {
      x1 = s.min_x;
      x2 = +(s.min_x + boyX * 0.36).toFixed(2);
    } else if (kip === "orta") {
      x1 = +(s.min_x + boyX * 0.32).toFixed(2);
      x2 = +(s.min_x + boyX * 0.68).toFixed(2);
    } else if (kip === "sag") {
      x1 = +(s.min_x + boyX * 0.64).toFixed(2);
      x2 = s.max_x;
    }
    this.el.girdiMinX.value = x1;
    this.el.girdiMaxX.value = x2;
    this.el.girdiMinY.value = s.min_y;
    this.el.girdiMaxY.value = s.max_y;
    this.el.girdiMinZ.value = s.min_z;
    this.el.girdiMaxZ.value = s.max_z;
    this.kutuGorunur = true;
    this.el.btnKutuGoster.classList.add("secili");
    this._kesimKutusunuGuncelle();
  }

  async _ciz(veri, kutuSinirlariniSifirla = false) {
    this.veri = veri;
    this.profiller = veri.profiller || [];

    if (!veri.hazir) {
      this.el.bosDurum.hidden = false;
      this.el.anaIcerik.hidden = true;
      this.el.sagPanel.hidden = true;
      return;
    }
    this.el.bosDurum.hidden = true;
    this.el.anaIcerik.hidden = false;
    this.el.sagPanel.hidden = false;

    const oz = veri.olcu_ozeti;
    if (oz) {
      if (oz.tahmin > 0) {
        bildirimYaz(
          this.el.olcuUyari,
          `Ölçü durumu: ${oz.olculdu}/${oz.toplam} kumpas ölçüsü doğrulandı, ${oz.tahmin} ölçü hâlâ tahmin durumunda. Tam baskıdan önce aşağıdaki “Seçili Bölge Deneme Parçası” ile hızlı uyum testi basabilir veya 3. adımda kalan ölçüleri girebilirsiniz.`,
          "uyari"
        );
      } else {
        bildirimYaz(
          this.el.olcuUyari,
          `Tüm kumpas ölçüleri doğrulandı (${oz.olculdu} kesin ölçü${oz.deneme ? `, ${oz.deneme} baskıyla denenecek` : ""}). Yüksek detaylı baskı STL dosyasını indirebilirsiniz.`,
          "basari"
        );
      }
    }

    const deneme = veri.deneme_sonuc;
    const baski = veri.baski_sonuc;
    this.tamSinirlar = baski?.tam_sinirlar || null;
    this.el.btnRenkli?.classList.toggle("secili", this.renkliMod && !deneme);
    this.el.btnMatStl?.classList.toggle("secili", !this.renkliMod || Boolean(deneme));
    await this._aktifModeliSahneyeYukle(veri);

    const taban = `/api/projeler/${this.projeId}/disa-aktar`;
    this.el.btnIndirBaskiStl.href = `${taban}/indir/baski-stl`;
    this.el.btnIndirHamStl.href = `${taban}/indir/ham-stl`;
    this.el.btnIndirKalibreObj.href = `${taban}/indir/kalibre-obj`;
    this.el.btnIndirZip.href = `${taban}/zip`;

    this.el.denemeIndirSatiri.hidden = !deneme;
    if (deneme) {
      this.el.btnIndirDenemeStl.href = `${taban}/indir/deneme-stl`;
    }

    const aktifSonuc = deneme || baski;
    if (aktifSonuc) {
      const ucgenMetin = aktifSonuc.ucgen_sayisi
        ? ` • ${ Number(aktifSonuc.ucgen_sayisi).toLocaleString("tr-TR") } üçgen`
        : "";
      const suMetin = aktifSonuc.su_gecirmez ? " • Su geçirmez katı STL" : "";
      this.el.boyutBilgi.textContent = `${deneme ? "Deneme kutusu" : "Baskı kutusu"}: ${aktifSonuc.boyut_mm[0]} × ${aktifSonuc.boyut_mm[1]} × ${aktifSonuc.boyut_mm[2]} mm • Hacim: ${Number(aktifSonuc.hacim_mm3).toLocaleString("tr-TR")} mm³${ucgenMetin}${suMetin}`;
    } else {
      this.el.boyutBilgi.textContent = "";
    }

    const tol = veri.tolerans;
    this.el.secimProfil.innerHTML = this.profiller
      .map((p) => `<option value="${kacis(p.id)}" ${p.id === tol.profil ? "selected" : ""}>${kacis(p.ad)}</option>`)
      .join("");
    this.el.girdiMalzeme.value = tol.yazici_malzeme || "ASA / ABS";
    this.el.girdiCekmeXy.value = tol.cekme_xy_yuzde;
    this.el.girdiCekmeZ.value = tol.cekme_z_yuzde;
    this.el.girdiDelikPayi.value = tol.delik_payi_mm;
    this.el.girdiPimPayi.value = tol.pim_payi_mm;
    if (!this.el.girdiGunlukMalzeme.value) {
      this.el.girdiGunlukMalzeme.value = tol.yazici_malzeme || "ASA / ABS";
    }

    const farklar = baski?.uygulanan_farklar || [];
    this.el.farkListesi.innerHTML = farklar.length
      ? farklar
          .map(
            (f) => `
          <li class="belirsizlik-oge">
            <div class="belirsizlik-ust">
              <span>${kacis(f.ad)}</span>
              <span class="deger-kod">${f.nominal_mm} → ${f.baski_mm} mm</span>
            </div>
            <div class="yardimci-yazi">${kacis(f.neden)} (3. adımdaki gerçek kumpas ölçüsü korunur)</div>
          </li>`
          )
          .join("")
      : `<li class="cetvel-bos">Bu ayarlarda ek yerel geçme payı uygulanan iç yarık/pim yok (yalnızca genel çekme telafisi aktif).</li>`;

    if (this.tamSinirlar && (kutuSinirlariniSifirla || deneme?.kesim)) {
      const k = deneme?.kesim || this.tamSinirlar;
      this.el.girdiMinX.value = k.min_x;
      this.el.girdiMaxX.value = k.max_x;
      this.el.girdiMinY.value = k.min_y;
      this.el.girdiMaxY.value = k.max_y;
      this.el.girdiMinZ.value = k.min_z;
      this.el.girdiMaxZ.value = k.max_z;
    }
    this.el.btnTamParcayaDon.hidden = !deneme;
    this._kesimKutusunuGuncelle();

    const gunluk = veri.baski_gunlugu || [];
    const rozetSinif = {
      tam_oturdu: "rozet-olculdu",
      siki: "rozet-deneme",
      gevsek: "rozet-deneme",
      olmadi: "rozet-tahmin",
    };
    this.el.gunlukListesi.innerHTML = gunluk.length
      ? gunluk
          .map(
            (g) => `
          <li class="param-oge">
            <div class="belirsizlik-ust">
              <span>${kacis(g.malzeme)}</span>
              <span class="rozet ${rozetSinif[g.sonuc] || "rozet-notr"}">${kacis(g.sonuc_metni)}</span>
            </div>
            <div class="yardimci-yazi">${tarihMetni(g.tarih)} • ${kacis(g.tolerans_ozeti || "")}</div>
            ${g.ayarlar ? `<div class="yardimci-yazi">Ayar: ${kacis(g.ayarlar)}</div>` : ""}
            ${g.notlar ? `<div style="font-size:12.5px">${kacis(g.notlar)}</div>` : ""}
            ${g.foto_url ? `<img src="${g.foto_url}" class="gunluk-foto-onizleme" alt="Baskı fotoğrafı" loading="lazy" />` : ""}
            <div class="varsayim-dugmeler">
              <button type="button" class="dugme dugme-kucuk dugme-tehlike" data-gunluk-sil="${kacis(g.id)}">Kaydı Sil</button>
            </div>
          </li>`
          )
          .join("")
      : `<li class="cetvel-bos">Henüz deneme baskısı kaydı yok. İlk baskıdan sonra uyum sonucunu buraya not edin.</li>`;

    const surumler = veri.surumler || [];
    this.el.surumListesi.innerHTML = surumler.length
      ? surumler
          .map(
            (s) => `
          <li class="param-oge">
            <div class="belirsizlik-ust">
              <span>${kacis(s.etiket)}</span>
              <span class="deger-kod">${s.olculen_sayisi}/${s.toplam_parametre} ölçü</span>
            </div>
            <div class="yardimci-yazi">${tarihMetni(s.tarih)}</div>
            ${s.notlar ? `<div class="yardimci-yazi">${kacis(s.notlar)}</div>` : ""}
            <div class="varsayim-dugmeler">
              <button type="button" class="dugme dugme-kucuk" data-surum-yukle="${kacis(s.id)}">Bu Sürüme Dön</button>
              <button type="button" class="dugme dugme-kucuk dugme-tehlike" data-surum-sil="${kacis(s.id)}">Sil</button>
            </div>
          </li>`
          )
          .join("")
      : `<li class="cetvel-bos">Kaydedilmiş adlandırılmış sürüm yok.</li>`;
  }

  async toleransUygula() {
    this.el.btnToleransUygula.disabled = true;
    bildirimYaz(this.el.bildirim, "Tolerans ve çekme payı yüksek detaylı 3B ağa uygulanıyor...", "bilgi");
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/disa-aktar/tolerans`, {
        json: {
          profil: this.el.secimProfil.value,
          yazici_malzeme: this.el.girdiMalzeme.value.trim() || "ASA / ABS",
          cekme_xy_yuzde: parseFloat(this.el.girdiCekmeXy.value) || 0,
          cekme_z_yuzde: parseFloat(this.el.girdiCekmeZ.value) || 0,
          delik_payi_mm: parseFloat(this.el.girdiDelikPayi.value) || 0,
          pim_payi_mm: parseFloat(this.el.girdiPimPayi.value) || 0,
        },
      });
      await this._ciz(veri, !veri.deneme_sonuc);
      bildirimYaz(this.el.bildirim, "Baskıya hazır yüksek detaylı STL dosyası yeni toleranslarla güncellendi.", "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    } finally {
      this.el.btnToleransUygula.disabled = false;
    }
  }

  async denemeParcasiKes() {
    this.el.btnDenemeKes.disabled = true;
    bildirimYaz(this.el.bildirim, "Seçili bölge 3B ağdan kesilerek su geçirmez deneme parçası üretiliyor...", "bilgi");
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/disa-aktar/deneme-kes`, {
        json: {
          min_x: parseFloat(this.el.girdiMinX.value),
          max_x: parseFloat(this.el.girdiMaxX.value),
          min_y: parseFloat(this.el.girdiMinY.value),
          max_y: parseFloat(this.el.girdiMaxY.value),
          min_z: parseFloat(this.el.girdiMinZ.value),
          max_z: parseFloat(this.el.girdiMaxZ.value),
        },
      });
      this.kutuGorunur = false;
      this.el.btnKutuGoster.classList.remove("secili");
      await this._ciz(veri, false);
      bildirimYaz(this.el.bildirim, "Deneme parçası kesildi! Üstteki indirme kartından hemen STL olarak indirebilirsiniz.", "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    } finally {
      this.el.btnDenemeKes.disabled = false;
    }
  }

  async tamParcayaDon() {
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/disa-aktar/deneme-kes`, { method: "DELETE" });
      this.kutuGorunur = false;
      this.el.btnKutuGoster.classList.remove("secili");
      await this._ciz(veri, true);
      bildirimYaz(this.el.bildirim, "Tam parça görünümüne dönüldü.", "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async gunlukEkle() {
    const fd = new FormData();
    fd.append("malzeme", this.el.girdiGunlukMalzeme.value.trim() || "ASA / ABS");
    fd.append("sonuc", this.el.secimGunlukSonuc.value);
    fd.append("ayarlar", this.el.girdiGunlukAyar.value.trim());
    fd.append("notlar", this.el.girdiGunlukNot.value.trim());
    const dosya = this.el.girdiGunlukFoto.files?.[0];
    if (dosya) fd.append("foto", dosya);

    try {
      const veri = await istek(`/api/projeler/${this.projeId}/baski-gunlugu`, {
        method: "POST",
        body: fd,
      });
      this.el.girdiGunlukAyar.value = "";
      this.el.girdiGunlukNot.value = "";
      this.el.girdiGunlukFoto.value = "";
      await this._ciz(veri, false);
      bildirimYaz(this.el.bildirim, "Deneme baskısı kaydı günlüğe eklendi.", "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async gunlukSil(id) {
    if (!confirm("Bu baskı günlüğü kaydı silinsin mi?")) return;
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/baski-gunlugu/${encodeURIComponent(id)}`, {
        method: "DELETE",
      });
      await this._ciz(veri, false);
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async surumKaydet() {
    const etiket = this.el.girdiSurumEtiket.value.trim();
    if (!etiket) {
      bildirimYaz(this.el.bildirim, "Lütfen sürüm için kısa bir ad yazın (örn: v1 — İlk kumpas ölçüleri).", "hata");
      return;
    }
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/surumler`, {
        json: { etiket, notlar: this.el.girdiSurumNot.value.trim() },
      });
      this.el.girdiSurumEtiket.value = "";
      this.el.girdiSurumNot.value = "";
      await this._ciz(veri, false);
      bildirimYaz(this.el.bildirim, `"${etiket}" sürümü kaydedildi.`, "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async surumYukle(id) {
    if (!confirm("Seçilen sürüme dönülsün mü?")) return;
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/surumler/${encodeURIComponent(id)}/yukle`, {
        method: "POST",
      });
      await this._ciz(veri, true);
      bildirimYaz(this.el.bildirim, "Seçilen sürüm geri yüklendi ve baskı STL dosyası güncellendi.", "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async surumSil(id) {
    if (!confirm("Bu kayıtlı sürüm silinsin mi?")) return;
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/surumler/${encodeURIComponent(id)}`, {
        method: "DELETE",
      });
      await this._ciz(veri, false);
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }
}
