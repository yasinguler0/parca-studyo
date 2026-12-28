/**
 * 4. Ölçüm ve AI CAD Taslak adımı (olcum-adimi.js)
 * - Solda temizlenmiş 3D tarama ağı (Referans), sağda build123d ile üretilmiş CAD taslağı (STL).
 * - Gemini AI analiziyle bağımsız parametreler ve isteğe bağlı varsayım soruları gelir.
 * - Kullanıcı bir parametreyi kumpasla ölçüp kaydettiğinde build123d yerelde anında yeniden
 *   çalışır, sağdaki 3D model güncellenir ve ölçü kırmızı (Tahmin) -> yeşil (Ölçüldü) olur.
 */
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { OBJLoader } from "three/addons/loaders/OBJLoader.js";
import { MTLLoader } from "three/addons/loaders/MTLLoader.js";
import { STLLoader } from "three/addons/loaders/STLLoader.js";
import { istek, kacis, bildirimYaz } from "./api.js";

const $ = (id) => document.getElementById(id);

class MiniSahne {
  constructor(kapsayici) {
    this.kapsayici = kapsayici;
    this.sahne = new THREE.Scene();
    const arka =
      getComputedStyle(document.documentElement).getPropertyValue("--renk-sahne-arkaplan").trim() ||
      "#14171c";
    this.sahne.background = new THREE.Color(arka);
    this.kamera = new THREE.PerspectiveCamera(40, 1, 0.001, 5000);
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.kapsayici.appendChild(this.renderer.domElement);

    this.kontroller = new OrbitControls(this.kamera, this.renderer.domElement);
    this.kontroller.enableDamping = true;
    this.kontroller.dampingFactor = 0.08;

    this.sahne.add(new THREE.AmbientLight(0xffffff, 0.85));
    const l1 = new THREE.DirectionalLight(0xffffff, 1.1);
    l1.position.set(1, 2, 1.5);
    this.sahne.add(l1);
    const l2 = new THREE.DirectionalLight(0xdbeafe, 0.55);
    l2.position.set(-1.5, 1, -1);
    this.sahne.add(l2);

    this.kok = null;
    this.izgara = null;
    new ResizeObserver(() => this.boyutla()).observe(this.kapsayici);
  }

  boyutla() {
    const w = this.kapsayici.clientWidth;
    const h = this.kapsayici.clientHeight;
    if (!w || !h) return;
    this.kamera.aspect = w / h;
    this.kamera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  temizle() {
    if (this.kok) {
      this.sahne.remove(this.kok);
      this.kok = null;
    }
    if (this.izgara) {
      this.sahne.remove(this.izgara);
      this.izgara = null;
    }
  }

  yerlestir(nesne) {
    this.temizle();
    this.sahne.add(nesne);
    this.kok = nesne;

    const kutu = new THREE.Box3().setFromObject(nesne);
    const merkez = new THREE.Vector3();
    const boyut = new THREE.Vector3();
    kutu.getCenter(merkez);
    kutu.getSize(boyut);
    const r = Math.max(boyut.x, boyut.y, boyut.z, 0.05) * 0.5;

    this.izgara = new THREE.GridHelper(r * 3.4, 16, 0x3b4252, 0x232832);
    this.izgara.position.set(merkez.x, kutu.min.y - r * 0.01, merkez.z);
    this.sahne.add(this.izgara);

    this.kamera.near = Math.max(r * 0.002, 0.0005);
    this.kamera.far = Math.max(r * 60, 50);
    this.kamera.updateProjectionMatrix();
    this.kontroller.target.copy(merkez);
    this.kamera.position.set(merkez.x + r * 1.65, merkez.y + r * 1.5, merkez.z + r * 1.65);
    this.kontroller.update();
  }

  ciz() {
    this.kontroller.update();
    this.renderer.render(this.sahne, this.kamera);
  }
}

export class OlcumAdimi {
  constructor(uygulama) {
    this.uyg = uygulama;
    this.el = {
      bolum: $("adim-olcum"),
      bildirim: $("olcum-bildirim"),
      aiDurumRozet: $("ai-durum-rozet"),
      aiAnahtarUyari: $("ai-anahtar-uyari"),
      girdiEkNot: $("girdi-ai-not"),
      btnAnaliz: $("btn-ai-analiz"),
      solCanvas: $("olcum-sol-canvas"),
      sagCanvas: $("olcum-sag-canvas"),
      sagBos: $("olcum-sag-bos"),
      btnCadTel: $("btn-cad-tel"),
      ozetKart: $("ai-ozet-karti"),
      ozetMetin: $("ai-ozet-metin"),
      ozetBoyut: $("ai-ozet-boyut"),
      varsayimKarti: $("ai-varsayim-karti"),
      varsayimListesi: $("ai-varsayim-listesi"),
      paramKarti: $("ai-param-karti"),
      paramListesi: $("ai-param-listesi"),
      kodKarti: $("ai-kod-karti"),
      kodIcerik: $("ai-kod-icerik"),
      ozetGorsel: $("ai-ozet-gorsel"),
    };
    this.acik = false;
    this.projeId = null;
    this.taslak = null;
    this.cadTelModu = false;
    this.cadMesh = null;
    this.sahnelerKuruldu = false;
    this.animId = null;

    this.el.btnAnaliz.addEventListener("click", () => this.analizBaslat());
    this.el.btnCadTel.addEventListener("click", () => {
      this.cadTelModu = !this.cadTelModu;
      this.el.btnCadTel.classList.toggle("secili", this.cadTelModu);
      if (this.cadMesh?.material) this.cadMesh.material.wireframe = this.cadTelModu;
    });
    this.el.paramListesi.addEventListener("click", (e) => {
      const kaydet = e.target.closest("[data-param-kaydet]");
      if (kaydet) this.parametreKaydet(kaydet.dataset.paramKaydet, "olculdu");
      const deneme = e.target.closest("[data-param-deneme]");
      if (deneme) this.parametreKaydet(deneme.dataset.paramDeneme, "deneme");
    });
    this.el.varsayimListesi.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-varsayim-id]");
      if (btn) this.varsayimKarar(btn.dataset.varsayimId, btn.dataset.karar);
    });
  }

  _sahneleriKur() {
    if (this.sahnelerKuruldu) return;
    this.sahnelerKuruldu = true;
    this.solSahne = new MiniSahne(this.el.solCanvas);
    this.sagSahne = new MiniSahne(this.el.sagCanvas);
  }

  _dongu() {
    if (this.animId) return;
    const adim = () => {
      if (!this.acik) return;
      this.animId = requestAnimationFrame(adim);
      this.solSahne.ciz();
      this.sagSahne.ciz();
    };
    this.animId = requestAnimationFrame(adim);
  }

  async goster(proje) {
    this._sahneleriKur();
    this.acik = true;
    this.projeId = proje.id;
    this.el.bolum.hidden = false;
    bildirimYaz(this.el.bildirim, "");
    this.solSahne.boyutla();
    this.sagSahne.boyutla();
    this._dongu();

    try {
      const [modelBilgi, cadBilgi] = await Promise.all([
        istek(`/api/projeler/${proje.id}/model`),
        istek(`/api/projeler/${proje.id}/cad`),
      ]);
      if (!this.acik || this.projeId !== proje.id) return;
      await this._taramayiYukle(modelBilgi);
      await this._cadVerisiniCiz(cadBilgi);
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

  async _taramayiYukle(bilgi) {
    const objUrl = bilgi.zemin_temizlendi ? bilgi.temiz_obj_url : bilgi.ham_obj_url;
    const objYukleyici = new OBJLoader();
    if (bilgi.mtl_url) {
      const mtl = new MTLLoader();
      mtl.setResourcePath(bilgi.dosya_taban_url);
      const mats = await mtl.loadAsync(bilgi.mtl_url);
      mats.preload();
      objYukleyici.setMaterials(mats);
    }
    const nesne = await objYukleyici.loadAsync(objUrl);
    nesne.traverse((c) => {
      if (!c.isMesh) return;
      const duzelt = (m) => {
        if (!m) return;
        if (m.color) m.color.setHex(0xffffff);
        if (m.map) m.map.colorSpace = THREE.SRGBColorSpace;
        m.side = THREE.DoubleSide;
      };
      if (Array.isArray(c.material)) c.material.forEach(duzelt);
      else duzelt(c.material);
    });
    this.solSahne.yerlestir(nesne);
  }

  async _stlYukle(stlUrl) {
    if (!stlUrl) {
      this.sagSahne.temizle();
      this.cadMesh = null;
      this.el.sagBos.hidden = false;
      return;
    }
    const stl = new STLLoader();
    const geo = await stl.loadAsync(stlUrl);
    geo.computeVertexNormals();
    // build123d Z-yukarıdır; Three.js Y-yukarı olduğu için -90° X ekseninde çeviriyoruz
    geo.rotateX(-Math.PI / 2);
    const mat = new THREE.MeshStandardMaterial({
      color: 0xcbd5e1,
      roughness: 0.42,
      metalness: 0.18,
      wireframe: this.cadTelModu,
    });
    this.cadMesh = new THREE.Mesh(geo, mat);
    this.sagSahne.yerlestir(this.cadMesh);
    this.el.sagBos.hidden = true;
  }

  async _cadVerisiniCiz(veri) {
    const ai = veri.ai;
    this.taslak = veri.taslak;
    this.el.aiDurumRozet.className = `rozet ${ai.hazir ? "rozet-olculdu" : "rozet-tahmin"}`;
    this.el.aiDurumRozet.textContent = ai.hazir
      ? `Gemini hazır (${ai.model})`
      : "API anahtarı eksik";
    this.el.aiAnahtarUyari.hidden = ai.hazir;
    if (!ai.hazir) {
      this.el.aiAnahtarUyari.innerHTML =
        `Gemini API anahtarı henüz tanımlı değil. Anahtarınızı şu dosyaya ekleyin: ` +
        `<code>${kacis(ai.env_yolu)}</code> (örnek şablon: <code>.env.example</code>)`;
    }
    this.el.btnAnaliz.disabled = !ai.hazir;
    this.el.btnAnaliz.textContent = this.taslak
      ? "AI ile Yeniden Analiz Et"
      : "AI ile Parçayı Analiz Et ve Taslak Üret";

    if (!this.taslak) {
      await this._stlYukle(null);
      this.el.ozetKart.hidden = true;
      this.el.varsayimKarti.hidden = true;
      this.el.paramKarti.hidden = true;
      this.el.kodKarti.hidden = true;
      return;
    }

    await this._stlYukle(this.taslak.stl_url);
    this.el.ozetKart.hidden = false;
    this.el.ozetMetin.textContent = this.taslak.parca_ozeti || "";
    const b = this.taslak.cad_sonuc?.boyut_mm;
    const h = this.taslak.cad_sonuc?.hacim_mm3;
    this.el.ozetBoyut.textContent = b
      ? `CAD kutusu: ${b[0]} × ${b[1]} × ${b[2]} mm • Hacim: ${h} mm³`
      : "";

    const varsayimlar = this.taslak.varsayimlar || [];
    this.el.varsayimKarti.hidden = varsayimlar.length === 0;
    this.el.varsayimListesi.innerHTML = varsayimlar
      .map(
        (v) => `
      <li class="varsayim-oge">
        <div class="varsayim-soru">${kacis(v.soru)}</div>
        <div class="yardimci-yazi">${kacis(v.aciklama)}</div>
        <div class="varsayim-dugmeler">
          <button type="button" class="dugme dugme-kucuk ${v.karar === "evet" ? "dugme-secili" : ""}"
            data-varsayim-id="${kacis(v.id)}" data-karar="evet">Evet</button>
          <button type="button" class="dugme dugme-kucuk ${v.karar === "hayir" ? "dugme-secili" : ""}"
            data-varsayim-id="${kacis(v.id)}" data-karar="hayir">Hayır, ayrı ölçeceğim</button>
        </div>
      </li>`
      )
      .join("");

    const params = this.taslak.parametreler || [];
    this.el.paramKarti.hidden = false;
    this.el.paramListesi.innerHTML = params
      .map((p) => {
        const rozet =
          p.durum === "olculdu"
            ? `<span class="rozet rozet-olculdu">Ölçüldü</span>`
            : p.durum === "deneme"
            ? `<span class="rozet rozet-deneme">Baskıyla denenecek</span>`
            : `<span class="rozet rozet-tahmin">Tahmin</span>`;
        return `
        <li class="param-oge">
          <div class="belirsizlik-ust">
            <span>${kacis(p.ad)}</span>
            ${rozet}
          </div>
          <div class="yardimci-yazi">${kacis(p.aciklama)} • <em>${kacis(p.olcum_yontemi)}</em></div>
          <div class="param-satir">
            <div class="girdi-satiri">
              <input type="number" step="0.05" min="0.05" value="${p.deger_mm}" data-param-girdi="${kacis(p.id)}" />
              <span class="birim-eki">mm</span>
            </div>
            <button type="button" class="dugme dugme-ana dugme-kucuk" data-param-kaydet="${kacis(p.id)}">Ölçtüm</button>
            <button type="button" class="dugme dugme-kucuk" data-param-deneme="${kacis(p.id)}" title="Ölçülemiyor, baskıyla denenecek">?</button>
          </div>
        </li>`;
      })
      .join("");

    this.el.kodKarti.hidden = false;
    this.el.kodIcerik.textContent = this.taslak.build123d_kodu || "";
    if (this.taslak.ozet_gorsel_url) {
      this.el.ozetGorsel.src = this.taslak.ozet_gorsel_url;
      this.el.ozetGorsel.hidden = false;
    }
  }

  async analizBaslat() {
    this.el.btnAnaliz.disabled = true;
    this.el.btnAnaliz.textContent = "Gemini analiz ediyor ve CAD üretiyor...";
    bildirimYaz(this.el.bildirim, "Parça görüntüleri Gemini'ye gönderiliyor, build123d taslağı oluşturuluyor...", "bilgi");
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/cad/analiz`, {
        json: { ek_not: this.el.girdiEkNot.value.trim() },
      });
      await this._cadVerisiniCiz(veri);
      bildirimYaz(
        this.el.bildirim,
        `CAD taslağı üretildi (${veri.taslak.parametreler.length} bağımsız parametre). Tüm değerler kumpasla doğrulanana kadar "Tahmin" durumundadır.`,
        "basari"
      );
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
      this.el.btnAnaliz.disabled = false;
      this.el.btnAnaliz.textContent = "AI ile Parçayı Analiz Et ve Taslak Üret";
    }
  }

  async parametreKaydet(paramId, durum) {
    const girdi = this.el.paramListesi.querySelector(`[data-param-girdi="${CSS.escape(paramId)}"]`);
    const mm = parseFloat(girdi?.value);
    if (!Number.isFinite(mm) || mm <= 0) {
      bildirimYaz(this.el.bildirim, "Sıfırdan büyük bir milimetre değeri girin.", "hata");
      return;
    }
    bildirimYaz(this.el.bildirim, "build123d modeli güncelleniyor...", "bilgi");
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/cad/parametre/${encodeURIComponent(paramId)}`, {
        method: "PATCH",
        json: { deger_mm: mm, durum },
      });
      await this._cadVerisiniCiz(veri);
      bildirimYaz(this.el.bildirim, `Güncellendi ve 3D CAD modeli yeniden üretildi (${mm} mm).`, "basari");
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }

  async varsayimKarar(id, karar) {
    try {
      const veri = await istek(`/api/projeler/${this.projeId}/cad/varsayim/${encodeURIComponent(id)}`, {
        method: "PATCH",
        json: { karar },
      });
      await this._cadVerisiniCiz(veri);
    } catch (err) {
      bildirimYaz(this.el.bildirim, err.message, "hata");
    }
  }
}
