/**
 * Parça Stüdyosu — Aşama 2 İstemci Kodu (Three.js 3D Görüntüleyici, Nokta Seçme, Ölçekleme)
 *
 * Temel ilkeler:
 * - Yüklenen OBJ modeli sahne merkezinde (0,0,0) ve (1,1,1) ölçekte sabit tutulur.
 *   Böylece tıklanan her 3D yüzey noktası doğrudan OBJ dosyasındaki gerçek ham koordinattır.
 * - Döndürme/kaydırma sürüklemeleri yanlışlıkla nokta koymasın diye yalnızca
 *   4 pikselden az hareket eden kısa tıklamalar nokta seçimi sayılır.
 * - Ölçülmeyen hiçbir değer kesin gösterilmez: yalnızca kullanıcının girdiği A-B mesafesi
 *   "Ölçüldü" (yeşil), taramadan türetilen tüm diğer değerler "Tahmin" (kırmızı) işaretlidir.
 */

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { OBJLoader } from "three/addons/loaders/OBJLoader.js";
import { MTLLoader } from "three/addons/loaders/MTLLoader.js";

// --- Uygulama Durumu ---
const durum = {
  tarama: null,
  aktifHedef: "A", // "A" | "B" | "C" | "D"
  noktaA: null, // THREE.Vector3
  noktaB: null, // THREE.Vector3
  noktaC: null, // THREE.Vector3
  noktaD: null, // THREE.Vector3
  olcekKatsayisi: null, // 1 ham birim = kaç mm (kayıtlıysa)
  kayitliGercekMm: null,
  gorunumModu: "dokulu", // "dokulu" | "mat" | "tel"
  modelMerkezi: new THREE.Vector3(),
  modelYaricapi: 0.5,
  yukluMeshler: [],
};

// --- DOM Elemanları ---
const el = {
  kapsayici: document.getElementById("canvas-kapsayici"),
  etiketKatmani: document.getElementById("etiket-katmani"),
  yuklemeKatmani: document.getElementById("yukleme-katmani"),
  aktifDosyaBilgisi: document.getElementById("aktif-dosya-bilgisi"),
  ustOlcekRozeti: document.getElementById("ust-olcek-rozeti"),
  ustOlcekMetni: document.getElementById("ust-olcek-metni"),
  bilgiKose: document.getElementById("bilgi-kose"),
  bilgiUcgen: document.getElementById("bilgi-ucgen"),
  bilgiDurum: document.getElementById("bilgi-durum"),
  bildirim: document.getElementById("bildirim-kutusu"),
  abDurumRozeti: document.getElementById("ab-durum-rozeti"),
  btnHedefA: document.getElementById("btn-hedef-a"),
  btnHedefB: document.getElementById("btn-hedef-b"),
  btnAbTemizle: document.getElementById("btn-ab-temizle"),
  degerNoktaA: document.getElementById("deger-nokta-a"),
  degerNoktaB: document.getElementById("deger-nokta-b"),
  degerHamMesafe: document.getElementById("deger-ham-mesafe"),
  girdiGercekMm: document.getElementById("girdi-gercek-mm"),
  girdiAciklama: document.getElementById("girdi-aciklama"),
  btnOlcekKaydet: document.getElementById("btn-olcek-kaydet"),
  btnOlcekSifirla: document.getElementById("btn-olcek-sifirla"),
  btnHedefCd: document.getElementById("btn-hedef-cd"),
  btnCdTemizle: document.getElementById("btn-cd-temizle"),
  degerCdMesafe: document.getElementById("deger-cd-mesafe"),
  degerZarf: document.getElementById("deger-zarf"),
  btnIzgara: document.getElementById("btn-izgara"),
  btnKameraSifirla: document.getElementById("btn-kamera-sifirla"),
  btnKlasorAc: document.getElementById("btn-klasor-ac"),
  klasorCubugu: document.getElementById("klasor-cubugu"),
  girdiKlasorYolu: document.getElementById("girdi-klasor-yolu"),
  btnKlasorYukle: document.getElementById("btn-klasor-yukle"),
  btnKlasorKapat: document.getElementById("btn-klasor-kapat"),
  calismaAlani: document.getElementById("calisma-alani"),
};

// --- Three.js Sahne Kurulumu ---
const sahne = new THREE.Scene();
const sahneArkaplan =
  getComputedStyle(document.documentElement).getPropertyValue("--renk-sahne-arkaplan").trim() ||
  "#14171c";
sahne.background = new THREE.Color(sahneArkaplan);

const kamera = new THREE.PerspectiveCamera(42, 1, 0.001, 200);
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
el.kapsayici.appendChild(renderer.domElement);

const kontroller = new OrbitControls(kamera, renderer.domElement);
kontroller.enableDamping = true;
kontroller.dampingFactor = 0.08;
kontroller.screenSpacePanning = true;

// Dengeli 3 noktalı aydınlatma (hem dokulu hem mat görünümde girintileri net gösterir)
sahne.add(new THREE.AmbientLight(0xffffff, 0.85));
const anaIsik = new THREE.DirectionalLight(0xffffff, 1.15);
anaIsik.position.set(2, 4, 3);
sahne.add(anaIsik);
const dolguIsigi = new THREE.DirectionalLight(0xdbeafe, 0.55);
dolguIsigi.position.set(-3, 2, -2);
sahne.add(dolguIsigi);

let zeminIzgarasi = null;
let yukluKokNesne = null;
const isaretGrubu = new THREE.Group();
sahne.add(isaretGrubu);

const matGriMateryal = new THREE.MeshStandardMaterial({
  color: 0xb8c0cc,
  roughness: 0.58,
  metalness: 0.08,
  side: THREE.DoubleSide,
});

// --- 3D İşaretçiler ve Kesikli Çizgiler ---
function kureOlustur(renkHex) {
  const geo = new THREE.SphereGeometry(1, 24, 24);
  const mat = new THREE.MeshBasicMaterial({
    color: renkHex,
    depthTest: false,
    transparent: true,
    opacity: 0.95,
  });
  const m = new THREE.Mesh(geo, mat);
  m.renderOrder = 12;
  m.visible = false;
  isaretGrubu.add(m);
  return m;
}

function cizgiOlustur(renkHex) {
  const geo = new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(),
    new THREE.Vector3(),
  ]);
  const mat = new THREE.LineDashedMaterial({
    color: renkHex,
    dashSize: 0.015,
    gapSize: 0.01,
    depthTest: false,
    transparent: true,
    opacity: 0.95,
  });
  const cizgi = new THREE.Line(geo, mat);
  cizgi.renderOrder = 11;
  cizgi.visible = false;
  isaretGrubu.add(cizgi);
  return cizgi;
}

const kureA = kureOlustur(0xf97316);
const kureB = kureOlustur(0xf97316);
const cizgiAB = cizgiOlustur(0xf97316);

const kureC = kureOlustur(0x38bdf8);
const kureD = kureOlustur(0x38bdf8);
const cizgiCD = cizgiOlustur(0x38bdf8);

function etiketOlustur(sinif) {
  const div = document.createElement("div");
  div.className = `sahne-etiketi ${sinif}`;
  div.hidden = true;
  el.etiketKatmani.appendChild(div);
  return div;
}

const etiketA = etiketOlustur("etiket-ab");
const etiketB = etiketOlustur("etiket-ab");
const etiketAB = etiketOlustur("etiket-ab etiket-orta");
const etiketC = etiketOlustur("etiket-cd");
const etiketD = etiketOlustur("etiket-cd");
const etiketCD = etiketOlustur("etiket-cd etiket-orta");

// --- Yardımcılar ---
function bildirimGoster(metin, tur = "basari") {
  el.bildirim.textContent = metin;
  el.bildirim.className = `bildirim-kutusu ${
    tur === "hata" ? "bildirim-hata" : "bildirim-basari"
  }`;
  el.bildirim.hidden = false;
}

function bildirimGizle() {
  el.bildirim.hidden = true;
}

function sayiBicimle(n) {
  return Number(n).toLocaleString("tr-TR");
}

function koordinatMetni(v) {
  if (!v) return "Seçilmedi";
  return `(${v.x.toFixed(3)}, ${v.y.toFixed(3)}, ${v.z.toFixed(3)})`;
}

// --- Boyutlandırma ---
function boyutGuncelle() {
  const w = el.kapsayici.clientWidth;
  const h = el.kapsayici.clientHeight;
  if (w === 0 || h === 0) return;
  kamera.aspect = w / h;
  kamera.updateProjectionMatrix();
  renderer.setSize(w, h);
}
new ResizeObserver(boyutGuncelle).observe(el.kapsayici);

// --- Kamera Konumlandırma ---
function kamerayiKonumlandir(mod = "izometrik") {
  const m = durum.modelMerkezi;
  const r = Math.max(durum.modelYaricapi, 0.05);
  const uzaklik = r * 1.65;

  kamera.near = Math.max(r * 0.002, 0.0005);
  kamera.far = Math.max(r * 40, 20);
  kamera.updateProjectionMatrix();

  kontroller.target.copy(m);
  if (mod === "ust") {
    kamera.position.set(m.x, m.y + uzaklik * 1.25, m.z + 0.0001);
  } else if (mod === "on") {
    kamera.position.set(m.x, m.y + r * 0.15, m.z + uzaklik * 1.25);
  } else if (mod === "yan") {
    kamera.position.set(m.x + uzaklik * 1.25, m.y + r * 0.15, m.z);
  } else {
    // İzometrik: kâğıt üzerindeki parçayı çapraz yukarıdan net gösterir
    kamera.position.set(m.x + uzaklik * 0.85, m.y + uzaklik * 0.75, m.z + uzaklik * 0.85);
  }
  kontroller.update();
}

// --- Görünüm Modu (Dokulu / Mat Gölgeli / Tel Kafes) ---
function gorunumModuUygula(mod) {
  durum.gorunumModu = mod;
  for (const mesh of durum.yukluMeshler) {
    if (mod === "mat") {
      mesh.material = matGriMateryal;
      matGriMateryal.wireframe = false;
    } else if (mod === "tel") {
      mesh.material = matGriMateryal;
      matGriMateryal.wireframe = true;
    } else {
      mesh.material = mesh.userData.orijinalMateryal;
      if (Array.isArray(mesh.material)) {
        mesh.material.forEach((m) => (m.wireframe = false));
      } else if (mesh.material) {
        mesh.material.wireframe = false;
      }
    }
  }
  document.querySelectorAll("[data-gorunum]").forEach((btn) => {
    btn.classList.toggle("secili", btn.dataset.gorunum === mod);
  });
}

// --- 3D Model Yükleme ---
async function modeliSahneyeYukle(bilgi) {
  el.yuklemeKatmani.hidden = false;
  el.yuklemeKatmani.textContent = "3D tarama modeli yükleniyor...";

  if (yukluKokNesne) {
    sahne.remove(yukluKokNesne);
    yukluKokNesne = null;
  }
  if (zeminIzgarasi) {
    sahne.remove(zeminIzgarasi);
    zeminIzgarasi = null;
  }
  durum.yukluMeshler = [];

  const objYukleyici = new OBJLoader();
  if (bilgi.mtl_url) {
    const mtlYukleyici = new MTLLoader();
    mtlYukleyici.setResourcePath("/api/tarama/dosya/");
    const materyaller = await mtlYukleyici.loadAsync(bilgi.mtl_url);
    materyaller.preload();
    objYukleyici.setMaterials(materyaller);
  }

  const nesne = await objYukleyici.loadAsync(bilgi.obj_url);
  nesne.traverse((cocuk) => {
    if (cocuk.isMesh) {
      const duzelt = (mat) => {
        if (!mat) return;
        // Apple Object Capture .mtl dosyasında Kd satırı olmadığı için doku kararmasın diye beyaz yapıyoruz
        if (mat.color) mat.color.setHex(0xffffff);
        if (mat.map) mat.map.colorSpace = THREE.SRGBColorSpace;
        mat.side = THREE.DoubleSide;
      };
      if (Array.isArray(cocuk.material)) cocuk.material.forEach(duzelt);
      else duzelt(cocuk.material);

      cocuk.userData.orijinalMateryal = cocuk.material;
      durum.yukluMeshler.push(cocuk);
    }
  });

  sahne.add(nesne);
  yukluKokNesne = nesne;

  // Zarf ve merkez hesabı
  const kutu = new THREE.Box3().setFromObject(nesne);
  const boyut = new THREE.Vector3();
  kutu.getCenter(durum.modelMerkezi);
  kutu.getSize(boyut);
  durum.modelYaricapi = Math.max(boyut.x, boyut.y, boyut.z) * 0.5;

  // Modelin hemen altına koyu referans ızgarası yerleştir
  const izgaraBoyu = Math.max(durum.modelYaricapi * 3.2, 0.2);
  zeminIzgarasi = new THREE.GridHelper(izgaraBoyu, 20, 0x3b4252, 0x232832);
  zeminIzgarasi.position.set(
    durum.modelMerkezi.x,
    kutu.min.y - durum.modelYaricapi * 0.005,
    durum.modelMerkezi.z
  );
  zeminIzgarasi.visible = el.btnIzgara.classList.contains("secili");
  sahne.add(zeminIzgarasi);

  gorunumModuUygula(durum.gorunumModu);
  kamerayiKonumlandir("izometrik");
  el.yuklemeKatmani.hidden = true;
}

// --- İşaretçileri, Çizgileri ve Sağ Paneli Güncelle ---
function hedefSec(hedef) {
  durum.aktifHedef = hedef;
  el.btnHedefA.classList.toggle("dugme-secili", hedef === "A");
  el.btnHedefB.classList.toggle("dugme-secili", hedef === "B");
  el.btnHedefCd.classList.toggle("dugme-kontrol-secili", hedef === "C" || hedef === "D");
  if (hedef === "C") {
    el.btnHedefCd.textContent = "C Seçiliyor...";
  } else if (hedef === "D") {
    el.btnHedefCd.textContent = "D Seçiliyor...";
  } else {
    el.btnHedefCd.textContent = "C ↔ D Ölç";
  }
}

function cizgiGuncelle(cizgi, p1, p2) {
  if (!p1 || !p2) {
    cizgi.visible = false;
    return;
  }
  const olcek = Math.max(durum.modelYaricapi, 0.05);
  cizgi.geometry.setFromPoints([p1, p2]);
  cizgi.material.dashSize = olcek * 0.025;
  cizgi.material.gapSize = olcek * 0.016;
  cizgi.computeLineDistances();
  cizgi.visible = true;
}

function arayuzuGuncelle() {
  const r = Math.max(durum.modelYaricapi * 0.013, 0.0015);
  [
    [kureA, durum.noktaA],
    [kureB, durum.noktaB],
    [kureC, durum.noktaC],
    [kureD, durum.noktaD],
  ].forEach(([kure, nokta]) => {
    if (nokta) {
      kure.position.copy(nokta);
      kure.scale.setScalar(r);
      kure.visible = true;
    } else {
      kure.visible = false;
    }
  });

  cizgiGuncelle(cizgiAB, durum.noktaA, durum.noktaB);
  cizgiGuncelle(cizgiCD, durum.noktaC, durum.noktaD);

  el.degerNoktaA.textContent = koordinatMetni(durum.noktaA);
  el.degerNoktaB.textContent = koordinatMetni(durum.noktaB);

  const hamAB =
    durum.noktaA && durum.noktaB ? durum.noktaA.distanceTo(durum.noktaB) : null;
  el.degerHamMesafe.textContent =
    hamAB !== null ? `${hamAB.toFixed(5)} birim` : "-";

  const girilenMm = parseFloat(el.girdiGercekMm.value);
  el.btnOlcekKaydet.disabled = !(
    hamAB !== null &&
    hamAB > 1e-6 &&
    Number.isFinite(girilenMm) &&
    girilenMm > 0
  );

  // Üst rozet ve durum metinleri
  if (durum.olcekKatsayisi) {
    el.ustOlcekRozeti.className = "rozet rozet-olculdu";
    el.ustOlcekMetni.textContent = `Ölçeklendi • 1 birim = ${durum.olcekKatsayisi.toFixed(2)} mm`;
    el.abDurumRozeti.className = "rozet rozet-olculdu";
    el.abDurumRozeti.textContent = "Ölçüldü";
    el.bilgiDurum.textContent = "Ölçeklendi";
    el.btnOlcekSifirla.hidden = false;
  } else {
    el.ustOlcekRozeti.className = "rozet rozet-tahmin";
    el.ustOlcekMetni.textContent = "Ölçeklenmedi (Ham birim)";
    el.abDurumRozeti.className = "rozet rozet-tahmin";
    el.abDurumRozeti.textContent = "Ölçek bekleniyor";
    el.bilgiDurum.textContent = "Ölçek bekleniyor";
    el.btnOlcekSifirla.hidden = true;
  }

  // Kontrol ölçümü C-D
  if (durum.noktaC && durum.noktaD) {
    const hamCD = durum.noktaC.distanceTo(durum.noktaD);
    if (durum.olcekKatsayisi) {
      const mmCD = hamCD * durum.olcekKatsayisi;
      el.degerCdMesafe.textContent = `~${mmCD.toFixed(2)} mm (tahmin)`;
    } else {
      el.degerCdMesafe.textContent = `${hamCD.toFixed(4)} birim (ölçeksiz)`;
    }
  } else if (durum.noktaC) {
    el.degerCdMesafe.textContent = "D noktasına tıklayın...";
  } else {
    el.degerCdMesafe.textContent = "Seçilmedi";
  }

  // Zarf boyutu
  if (durum.tarama) {
    const [bx, by, bz] = durum.tarama.ham_zarf.boyut;
    if (durum.olcekKatsayisi) {
      const k = durum.olcekKatsayisi;
      el.degerZarf.textContent = `~${(bx * k).toFixed(1)} × ${(by * k).toFixed(1)} × ${(
        bz * k
      ).toFixed(1)} mm`;
    } else {
      el.degerZarf.textContent = `${bx.toFixed(3)} × ${by.toFixed(3)} × ${bz.toFixed(3)} birim`;
    }
  }
}

// --- 2D Yüzen Etiketlerin Her Karede 3D Konuma İzdüşümü ---
const geciciVektor = new THREE.Vector3();
function etiketKonumla(div, nokta3d, metin) {
  if (!nokta3d) {
    div.hidden = true;
    return;
  }
  geciciVektor.copy(nokta3d).project(kamera);
  if (geciciVektor.z > 1) {
    div.hidden = true;
    return;
  }
  const w = el.kapsayici.clientWidth;
  const h = el.kapsayici.clientHeight;
  const x = (geciciVektor.x * 0.5 + 0.5) * w;
  const y = (-geciciVektor.y * 0.5 + 0.5) * h;
  div.style.left = `${x}px`;
  div.style.top = `${y}px`;
  div.textContent = metin;
  div.hidden = false;
}

const ortaAB = new THREE.Vector3();
const ortaCD = new THREE.Vector3();

function etiketleriCiz() {
  etiketKonumla(etiketA, durum.noktaA, "A");
  etiketKonumla(etiketB, durum.noktaB, "B");

  if (durum.noktaA && durum.noktaB) {
    ortaAB.addVectors(durum.noktaA, durum.noktaB).multiplyScalar(0.5);
    const ham = durum.noktaA.distanceTo(durum.noktaB);
    const metin = durum.olcekKatsayisi
      ? `A ↔ B: ${(ham * durum.olcekKatsayisi).toFixed(2)} mm`
      : `A ↔ B (${ham.toFixed(3)} br)`;
    etiketKonumla(etiketAB, ortaAB, metin);
  } else {
    etiketAB.hidden = true;
  }

  etiketKonumla(etiketC, durum.noktaC, "C");
  etiketKonumla(etiketD, durum.noktaD, "D");

  if (durum.noktaC && durum.noktaD) {
    ortaCD.addVectors(durum.noktaC, durum.noktaD).multiplyScalar(0.5);
    const ham = durum.noktaC.distanceTo(durum.noktaD);
    const metin = durum.olcekKatsayisi
      ? `C ↔ D: ~${(ham * durum.olcekKatsayisi).toFixed(2)} mm`
      : `C ↔ D (${ham.toFixed(3)} br)`;
    etiketKonumla(etiketCD, ortaCD, metin);
  } else {
    etiketCD.hidden = true;
  }
}

// --- Raycasting (Model Üzerinde Tıklanan Noktayı Bulma) ---
const raycaster = new THREE.Raycaster();
const fareNDC = new THREE.Vector2();
let basmaAni = null;

renderer.domElement.addEventListener("pointerdown", (e) => {
  if (e.button !== 0) return;
  basmaAni = { x: e.clientX, y: e.clientY, t: performance.now() };
});

renderer.domElement.addEventListener("pointerup", (e) => {
  if (e.button !== 0 || !basmaAni) return;
  const dx = e.clientX - basmaAni.x;
  const dy = e.clientY - basmaAni.y;
  const mesafePx = Math.hypot(dx, dy);
  const gecenMs = performance.now() - basmaAni.t;
  basmaAni = null;

  // Kamera döndürme sürüklemesiyse nokta koyma
  if (mesafePx > 4 || gecenMs > 450) return;
  if (durum.yukluMeshler.length === 0) return;

  const rect = renderer.domElement.getBoundingClientRect();
  fareNDC.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
  fareNDC.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;

  raycaster.setFromCamera(fareNDC, kamera);
  const kesisimler = raycaster.intersectObjects(durum.yukluMeshler, false);
  if (kesisimler.length === 0) return;

  const secilenNokta = kesisimler[0].point.clone();
  bildirimGizle();

  if (durum.aktifHedef === "A") {
    durum.noktaA = secilenNokta;
    // A seçilince kullanıcı yeni bir ölçüm yapıyor demektir; B henüz yoksa B'ye geç
    if (!durum.noktaB) hedefSec("B");
  } else if (durum.aktifHedef === "B") {
    durum.noktaB = secilenNokta;
  } else if (durum.aktifHedef === "C") {
    durum.noktaC = secilenNokta;
    durum.noktaD = null;
    hedefSec("D");
  } else if (durum.aktifHedef === "D") {
    durum.noktaD = secilenNokta;
    hedefSec("C");
  }

  // A veya B değiştiyse henüz kaydedilmemiş yeni referans durumuna geç
  if (durum.aktifHedef === "A" || durum.aktifHedef === "B") {
    if (
      durum.tarama?.olcek &&
      durum.noktaA &&
      durum.noktaB
    ) {
      const k = durum.tarama.olcek;
      const ayniMi =
        durum.noktaA.distanceTo(new THREE.Vector3(...k.nokta_a)) < 1e-5 &&
        durum.noktaB.distanceTo(new THREE.Vector3(...k.nokta_b)) < 1e-5;
      if (!ayniMi) {
        durum.olcekKatsayisi = null;
      }
    }
  }

  arayuzuGuncelle();
});

// --- Sunucu İletişimi ---
function sunucuVerisiniUygula(bilgi) {
  durum.tarama = bilgi;
  el.aktifDosyaBilgisi.textContent = `${bilgi.klasor_yolu} / ${bilgi.obj_dosyasi}`;
  el.girdiKlasorYolu.value = bilgi.klasor_yolu;
  el.bilgiKose.textContent = sayiBicimle(bilgi.kose_sayisi);
  el.bilgiUcgen.textContent = sayiBicimle(bilgi.ucgen_sayisi);

  if (bilgi.olcek) {
    durum.noktaA = new THREE.Vector3(...bilgi.olcek.nokta_a);
    durum.noktaB = new THREE.Vector3(...bilgi.olcek.nokta_b);
    durum.olcekKatsayisi = bilgi.olcek.olcek_katsayisi;
    durum.kayitliGercekMm = bilgi.olcek.gercek_mesafe_mm;
    el.girdiGercekMm.value = bilgi.olcek.gercek_mesafe_mm;
    el.girdiAciklama.value = bilgi.olcek.aciklama || "";
    hedefSec("A");
  } else {
    durum.noktaA = null;
    durum.noktaB = null;
    durum.olcekKatsayisi = null;
    durum.kayitliGercekMm = null;
    el.girdiGercekMm.value = "";
    el.girdiAciklama.value = "";
    hedefSec("A");
  }
  arayuzuGuncelle();
}

async function baslangicYukle() {
  try {
    boyutGuncelle();
    const yanit = await fetch("/api/tarama");
    const veri = await yanit.json();
    if (!yanit.ok) throw new Error(veri.detail || "Tarama bilgisi alınamadı.");
    await modeliSahneyeYukle(veri);
    sunucuVerisiniUygula(veri);
  } catch (err) {
    el.yuklemeKatmani.textContent = `Hata: ${err.message}`;
    bildirimGoster(err.message, "hata");
  }
}

// --- Düğme Olayları ---
el.btnHedefA.addEventListener("click", () => hedefSec("A"));
el.btnHedefB.addEventListener("click", () => hedefSec("B"));

el.btnAbTemizle.addEventListener("click", () => {
  durum.noktaA = null;
  durum.noktaB = null;
  if (!durum.tarama?.olcek) durum.olcekKatsayisi = null;
  hedefSec("A");
  arayuzuGuncelle();
});

el.btnHedefCd.addEventListener("click", () => {
  if (durum.aktifHedef === "C" || durum.aktifHedef === "D") {
    hedefSec("A");
  } else {
    hedefSec("C");
  }
});

el.btnCdTemizle.addEventListener("click", () => {
  durum.noktaC = null;
  durum.noktaD = null;
  if (durum.aktifHedef === "C" || durum.aktifHedef === "D") hedefSec("A");
  arayuzuGuncelle();
});

el.girdiGercekMm.addEventListener("input", arayuzuGuncelle);

el.btnOlcekKaydet.addEventListener("click", async () => {
  if (!durum.noktaA || !durum.noktaB) return;
  const gercekMm = parseFloat(el.girdiGercekMm.value);
  if (!Number.isFinite(gercekMm) || gercekMm <= 0) {
    bildirimGoster("Lütfen sıfırdan büyük bir milimetre değeri girin.", "hata");
    return;
  }

  el.btnOlcekKaydet.disabled = true;
  try {
    const yanit = await fetch("/api/olcek", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        nokta_a: [durum.noktaA.x, durum.noktaA.y, durum.noktaA.z],
        nokta_b: [durum.noktaB.x, durum.noktaB.y, durum.noktaB.z],
        gercek_mesafe_mm: gercekMm,
        aciklama: el.girdiAciklama.value,
      }),
    });
    const veri = await yanit.json();
    if (!yanit.ok) throw new Error(veri.detail || "Ölçek kaydedilemedi.");
    sunucuVerisiniUygula(veri);
    bildirimGoster(
      `Ölçek kaydedildi (olcek.json): A ↔ B = ${gercekMm.toFixed(2)} mm.`,
      "basari"
    );
  } catch (err) {
    bildirimGoster(err.message, "hata");
    arayuzuGuncelle();
  }
});

el.btnOlcekSifirla.addEventListener("click", async () => {
  try {
    const yanit = await fetch("/api/olcek", { method: "DELETE" });
    const veri = await yanit.json();
    if (!yanit.ok) throw new Error(veri.detail || "Ölçek sıfırlanamadı.");
    durum.noktaC = null;
    durum.noktaD = null;
    sunucuVerisiniUygula(veri);
    bildirimGoster("Kayıtlı ölçek sıfırlandı.", "basari");
  } catch (err) {
    bildirimGoster(err.message, "hata");
  }
});

// Kamera ve Görünüm araç çubukları
document.querySelectorAll("[data-kamera]").forEach((btn) => {
  btn.addEventListener("click", () => kamerayiKonumlandir(btn.dataset.kamera));
});
el.btnKameraSifirla.addEventListener("click", () => kamerayiKonumlandir("izometrik"));

document.querySelectorAll("[data-gorunum]").forEach((btn) => {
  btn.addEventListener("click", () => gorunumModuUygula(btn.dataset.gorunum));
});

el.btnIzgara.addEventListener("click", () => {
  const yeni = !el.btnIzgara.classList.contains("secili");
  el.btnIzgara.classList.toggle("secili", yeni);
  if (zeminIzgarasi) zeminIzgarasi.visible = yeni;
});

// Tarama klasörü seçme çubuğu
function klasorCubuguAcKapat(acik) {
  el.klasorCubugu.hidden = !acik;
  el.calismaAlani.classList.toggle("klasor-acik", acik);
  boyutGuncelle();
}

el.btnKlasorAc.addEventListener("click", () => {
  klasorCubuguAcKapat(el.klasorCubugu.hidden);
});
el.btnKlasorKapat.addEventListener("click", () => klasorCubuguAcKapat(false));

el.btnKlasorYukle.addEventListener("click", async () => {
  const yol = el.girdiKlasorYolu.value.trim();
  if (!yol) return;
  try {
    const yanit = await fetch("/api/tarama/klasor", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ klasor_yolu: yol }),
    });
    const veri = await yanit.json();
    if (!yanit.ok) throw new Error(veri.detail || "Klasör yüklenemedi.");
    durum.noktaC = null;
    durum.noktaD = null;
    klasorCubuguAcKapat(false);
    await modeliSahneyeYukle(veri);
    sunucuVerisiniUygula(veri);
    bildirimGoster(`Tarama yüklendi: ${veri.obj_dosyasi}`, "basari");
  } catch (err) {
    bildirimGoster(err.message, "hata");
  }
});

// --- Çizim Döngüsü ---
function dongu() {
  requestAnimationFrame(dongu);
  kontroller.update();
  renderer.render(sahne, kamera);
  etiketleriCiz();
}

baslangicYukle();
dongu();
