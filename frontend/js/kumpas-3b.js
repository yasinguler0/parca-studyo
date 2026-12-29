/**
 * Gerçekçi 3B Dijital Kumpas Üretici (kumpas-3b.js)
 * - Three.js sahnesi içinde paslanmaz çelik cetvelli (milimetre taksimatlı + turuncu şeritli),
 *   bıçak ağızlı alt dış çeneli, üst iç ölçüm boynuzlu, derinlik çubuklu, tırtıllı başparmak
 *   tekerlekli, üst sabitleme vidalı ve üzerinde canlı milimetre değeri yazan dijital LCD ekranlı
 *   endüstriyel 3B kumpas modeli oluşturur.
 * - Ölçüm kipine göre ('dis_cene', 'ic_cene', 'derinlik_cubugu') gerçek fiziksel kumpas nasıl
 *   tutuluyorsa 3B modelin ilgili yüzeyine o çenelerle oturur.
 */
import * as THREE from "three";

function cetvelDokusuUret() {
  const c = document.createElement("canvas");
  c.width = 1024;
  c.height = 160;
  const ctx = c.getContext("2d");

  // Fırçalanmış paslanmaz çelik zemin gradyanı
  const grad = ctx.createLinearGradient(0, 0, 0, 160);
  grad.addColorStop(0.0, "#cbd5e1");
  grad.addColorStop(0.32, "#e2e8f0");
  grad.addColorStop(0.68, "#94a3b8");
  grad.addColorStop(1.0, "#64748b");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 1024, 160);

  // Alt turuncu endüstriyel cetvel şeridi
  ctx.fillStyle = "#ea580c";
  ctx.fillRect(18, 102, 990, 34);
  ctx.fillStyle = "rgba(15, 23, 42, 0.22)";
  ctx.fillRect(18, 102, 990, 3);

  // Milimetre taksimat çizgileri (0 .. 150 mm)
  ctx.strokeStyle = "#0f172a";
  ctx.fillStyle = "#0f172a";
  ctx.font = "bold 20px ui-monospace, SFMono-Regular, Menlo, monospace";
  ctx.textAlign = "center";

  const basX = 28;
  const pxMm = 6.35;
  for (let mm = 0; mm <= 150; mm++) {
    const x = basX + mm * pxMm;
    if (x > 1008) break;
    const onluk = mm % 10 === 0;
    const beslik = mm % 5 === 0;
    const boy = onluk ? 42 : beslik ? 30 : 18;
    ctx.lineWidth = onluk ? 2.4 : 1.3;
    ctx.beginPath();
    ctx.moveTo(x, 102);
    ctx.lineTo(x, 102 - boy);
    ctx.stroke();

    if (onluk) {
      ctx.fillStyle = "#0f172a";
      ctx.fillText(String(mm), x, 46);
      // Turuncu şerit üzerinde de beyaz/açık referans noktası
      ctx.fillStyle = "#fff7ed";
      ctx.fillRect(x - 1, 124, 2, 10);
    }
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

export function lcdDokusuGuncelle(canvas, tex, degerMm, kip = "dis_cene") {
  const ctx = canvas.getContext("2d");
  const W = canvas.width;
  const H = canvas.height;

  // Koyu LCD çerçevesi
  ctx.fillStyle = "#11161d";
  ctx.fillRect(0, 0, W, H);

  // Gerçek dijital kumpas yeşilimsi-gri yansımalı LCD camı
  const lcdGrad = ctx.createLinearGradient(0, 18, 0, H - 18);
  lcdGrad.addColorStop(0.0, "#9ca99c");
  lcdGrad.addColorStop(0.5, "#aebcae");
  lcdGrad.addColorStop(1.0, "#8f9d8f");
  ctx.fillStyle = lcdGrad;
  ctx.beginPath();
  ctx.roundRect(14, 14, W - 28, H - 28, 12);
  ctx.fill();

  ctx.strokeStyle = "#334155";
  ctx.lineWidth = 3;
  ctx.stroke();

  // Üst mod yazısı
  ctx.fillStyle = "#1e293b";
  ctx.font = "bold 20px -apple-system, BlinkMacSystemFont, sans-serif";
  ctx.textAlign = "left";
  const kipMetin = kip === "ic_cene" ? "INNER / IC" : kip === "derinlik_cubugu" ? "DEPTH / DERINLIK" : "ABS / DIS";
  ctx.fillText(kipMetin, 28, 44);

  ctx.textAlign = "right";
  ctx.fillText("mm", W - 28, 152);

  // Ana dijital rakamlar
  const sayi = Number.isFinite(degerMm) && degerMm > 0 ? degerMm.toFixed(2) : "0.00";
  ctx.fillStyle = "#090d12";
  ctx.font = "bold 88px ui-monospace, SFMono-Regular, Menlo, Monaco, monospace";
  ctx.textAlign = "right";
  ctx.fillText(sayi, W - 74, 144);

  tex.needsUpdate = true;
}

let ortakCetvelDokusu = null;

/**
 * 3B sahne için gerçekçi dijital kumpas grubu üretir ve `p1 <-> p2` ölçüm noktalarına oturtur.
 */
export function gercekciKumpas3BOlustur({
  p1,
  p2,
  t1,
  t2,
  kip = "dis_cene",
  degerMm = 0,
  modelYaricapi = 0.25,
  yerelYukari = new THREE.Vector3(0, 1, 0),
  yerelMerkez = new THREE.Vector3(0, 0, 0),
  yerelKamera = null,
  eksenVek = null,
  dikVek = null,
}) {
  const kokGrup = new THREE.Group();
  const aciklik = p1.distanceTo(p2);
  if (aciklik < 1e-6) return { grup: kokGrup, lcdGuncelle: () => {} };

  const r = Math.max(modelYaricapi, 0.04);
  let basP = p1.clone();
  let bitP = p2.clone();
  let temas1 = (t1 || p1).clone();
  let temas2 = (t2 || p2).clone();

  // 1) Ortonormal (u, v, w) kumpas koordinat sistemi:
  //    u: ölçüm hareket ekseni (basP -> bitP)
  //    v: parçadan dışarı/yukarı (kumpas gövdesinin duracağı temiz taraf)
  //    w: kumpasın dijital LCD ekranının baktığı ön yüz (+w her zaman kameraya dönük olsun!)
  const u = eksenVek
    ? new THREE.Vector3(...eksenVek).normalize()
    : new THREE.Vector3().subVectors(bitP, basP).normalize();
  if (u.dot(new THREE.Vector3().subVectors(bitP, basP)) < 0) u.negate();

  const orta = new THREE.Vector3().addVectors(basP, bitP).multiplyScalar(0.5);
  const v = yerelYukari.clone().addScaledVector(u, -yerelYukari.dot(u));
  if (v.lengthSq() < 0.08) {
    v.subVectors(orta, yerelMerkez);
    v.addScaledVector(u, -v.dot(u));
  }
  if (v.lengthSq() < 1e-7 && dikVek) {
    v.set(...dikVek).addScaledVector(u, -v.dot(u));
  }
  if (v.lengthSq() < 1e-7) {
    const aday = Math.abs(u.y) < 0.85 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(0, 0, 1);
    v.copy(aday).addScaledVector(u, -aday.dot(u));
  }
  v.normalize();
  const w = new THREE.Vector3().crossVectors(u, v).normalize();

  // Dijital LCD ekranın arkası kameraya dönükse (derinlik çubuğu hariç) basP <-> bitP ve u -> -u çevir:
  // sağ-el kuralı (det=+1) bozulmaz, v yine yukarı bakar ve LCD ekran doğrudan kullanıcıya bakar!
  if (kip !== "derinlik_cubugu" && yerelKamera) {
    const kamYon = new THREE.Vector3().subVectors(yerelKamera, orta);
    if (w.dot(kamYon) < 0) {
      u.negate();
      w.negate();
      const gecP = basP;
      basP = bitP;
      bitP = gecP;
      const gecT = temas1;
      temas1 = temas2;
      temas2 = gecT;
    }
  }

  // Yerel kumpas grubu: X = u, Y = v, Z = w, Orijin = basP!
  const bazMatris = new THREE.Matrix4().makeBasis(u, v, w);
  const kuaterniyon = new THREE.Quaternion().setFromRotationMatrix(bazMatris);

  const aletGrubu = new THREE.Group();
  aletGrubu.position.copy(basP);
  aletGrubu.quaternion.copy(kuaterniyon);
  kokGrup.add(aletGrubu);

  // Gerçekçi kumpas oranları (tüm LCD ekran, vida ve tekerlek sahne kadrajına rahatça sığsın)
  const S = r * 0.78;
  const kalinlik = S * 0.052; // çelik gövde kalınlığı
  const kirisYuk = S * 0.22; // cetvel kirişi yüksekliği
  const disCeneBoy = Math.max(S * 0.68, Math.min(S * 1.05, aciklik * 0.42 + S * 0.35)); // alt dış çene uzunluğu
  const icBoynuzBoy = S * 0.34; // üst iç çene yüksekliği

  if (!ortakCetvelDokusu) ortakCetvelDokusu = cetvelDokusuUret();

  const celikMat = new THREE.MeshStandardMaterial({
    color: 0xdbe4ee,
    roughness: 0.26,
    metalness: 0.78,
  });
  const koyuCelikMat = new THREE.MeshStandardMaterial({
    color: 0x94a3b8,
    roughness: 0.34,
    metalness: 0.72,
  });
  const govdePlastikMat = new THREE.MeshStandardMaterial({
    color: 0x1e242c,
    roughness: 0.46,
    metalness: 0.18,
  });
  const turuncuVurguMat = new THREE.MeshBasicMaterial({
    color: kip === "ic_cene" ? 0x38bdf8 : 0xf97316,
  });

  const lcdCanvas = document.createElement("canvas");
  lcdCanvas.width = 512;
  lcdCanvas.height = 216;
  const lcdTex = new THREE.CanvasTexture(lcdCanvas);
  lcdTex.colorSpace = THREE.SRGBColorSpace;
  const gosterilenMm =
    Number.isFinite(degerMm) && degerMm > 0 ? degerMm : aciklik * 180.0;
  lcdDokusuGuncelle(lcdCanvas, lcdTex, gosterilenMm, kip);

  // Kumpas gövdesini yerel koordinatta (kirisAltY = kirişin alt kenarı) kuran yardımcı:
  // Normalde dış çenede p1=(0,0,0) ve p2=(aciklik,0,0) çene uçlarının biraz üstündedir, kiriş +Y'dedir.
  // İç çenede ise kumpasın iç boynuzları yarık içine (-Y yönüne) girecek şekilde ters/alçak konumlanır
  // ya da üst boynuzlar yarık içine oturur!
  let kirisAltY = disCeneBoy * 0.72;
  let tersBoynuzModu = false;
  if (kip === "ic_cene") {
    // İç çene modunda kumpas yukarıdan yarık/delik içine iç ölçüm boynuzlarını sokar!
    tersBoynuzModu = true;
    kirisAltY = icBoynuzBoy * 0.78;
  } else if (kip === "derinlik_cubugu") {
    kirisAltY = -kirisYuk * 0.5;
  }

  const extrudeAyar = { depth: kalinlik, bevelEnabled: true, bevelThickness: kalinlik * 0.08, bevelSize: kalinlik * 0.06, bevelSegments: 1 };

  if (kip === "derinlik_cubugu") {
    // DERİNLİK ÇUBUĞU KİPİ: Kumpas kuyruğu p2 (üst omuz) hizasında, ince çelik derinlik çubuğu p2 -> p1 (0) uzanır!
    const cubukGen = kirisYuk * 0.19;
    const cubukGeo = new THREE.BoxGeometry(aciklik + S * 0.25, cubukGen, kalinlik * 0.55);
    const cubuk = new THREE.Mesh(cubukGeo, celikMat);
    cubuk.position.set(aciklik * 0.5 + S * 0.125, 0, 0);
    aletGrubu.add(cubuk);

    // Kumpas ana cetvel gövdesi p2'den dışarı doğru (+u) uzanır
    const kirisBoy = Math.max(S * 1.55, aciklik * 0.85);
    const kirisGeo = new THREE.BoxGeometry(kirisBoy, kirisYuk, kalinlik);
    const cetvelOnMat = new THREE.MeshStandardMaterial({
      map: ortakCetvelDokusu,
      roughness: 0.3,
      metalness: 0.65,
    });
    const kiris = new THREE.Mesh(kirisGeo, [koyuCelikMat, koyuCelikMat, koyuCelikMat, koyuCelikMat, cetvelOnMat, koyuCelikMat]);
    kiris.position.set(aciklik + kirisBoy * 0.5, 0, 0);
    aletGrubu.add(kiris);

    // Dijital LCD gövdesi p2 omuzunun hemen arkasında
    _dijitalKizakEkle(aletGrubu, aciklik + S * 0.14, -kirisYuk * 0.5, kirisYuk, kalinlik, S, govdePlastikMat, koyuCelikMat, turuncuVurguMat, lcdTex);
  } else {
    // DIŞ ÇENE veya İÇ ÇENE KİPİ:
    // 1) Ana paslanmaz çelik cetvel kirişi
    const solPay = S * 0.20;
    const kirisBoy = Math.max(aciklik + S * 1.35, S * 2.35);
    const kirisGeo = new THREE.BoxGeometry(kirisBoy, kirisYuk, kalinlik);
    const cetvelOnMat = new THREE.MeshStandardMaterial({
      map: ortakCetvelDokusu,
      roughness: 0.28,
      metalness: 0.62,
    });
    const kiris = new THREE.Mesh(kirisGeo, [
      koyuCelikMat,
      koyuCelikMat,
      koyuCelikMat,
      koyuCelikMat,
      cetvelOnMat,
      koyuCelikMat,
    ]);
    kiris.position.set(-solPay + kirisBoy * 0.5, kirisAltY + kirisYuk * 0.5, 0);
    aletGrubu.add(kiris);

    if (!tersBoynuzModu) {
      // --- NORMAL DIŞ ÇENE KİPİ: Alt bıçak ağızlı çeneler x=0 ve x=aciklik düzlemlerini dıştan kavrar ---
      const disGen = S * 0.23;
      const altUcY = -disCeneBoy * 0.28;

      // Sabit Sol Dış Çene (ölçüm yüzeyi tam x = 0!)
      const solSekil = new THREE.Shape();
      solSekil.moveTo(0, kirisAltY + kirisYuk * 0.1);
      solSekil.lineTo(0, altUcY + disGen * 0.28);
      solSekil.lineTo(-disGen * 0.24, altUcY);
      solSekil.lineTo(-disGen * 0.52, altUcY + disGen * 0.22);
      solSekil.lineTo(-solPay, kirisAltY * 0.58);
      solSekil.lineTo(-solPay, kirisAltY + kirisYuk);
      solSekil.lineTo(0, kirisAltY + kirisYuk);
      solSekil.closePath();
      const solCene = new THREE.Mesh(new THREE.ExtrudeGeometry(solSekil, extrudeAyar), celikMat);
      solCene.position.z = -kalinlik * 0.5;
      aletGrubu.add(solCene);

      // Sabit Sol Üst İç Boynuz (dekoratif gerçekçilik, kirişin üstünde)
      const ustTabanY = kirisAltY + kirisYuk;
      const solBoynuz = new THREE.Shape();
      solBoynuz.moveTo(0, ustTabanY);
      solBoynuz.lineTo(0, ustTabanY + icBoynuzBoy);
      solBoynuz.lineTo(-disGen * 0.16, ustTabanY + icBoynuzBoy * 0.92);
      solBoynuz.lineTo(-disGen * 0.55, ustTabanY);
      solBoynuz.closePath();
      const solBoynuzMesh = new THREE.Mesh(new THREE.ExtrudeGeometry(solBoynuz, extrudeAyar), koyuCelikMat);
      solBoynuzMesh.position.z = -kalinlik * 0.5;
      aletGrubu.add(solBoynuzMesh);

      // Hareketli Sağ Dış Çene (ölçüm yüzeyi tam x = aciklik!)
      const sagSekil = new THREE.Shape();
      sagSekil.moveTo(aciklik, kirisAltY + kirisYuk * 0.1);
      sagSekil.lineTo(aciklik, altUcY + disGen * 0.28);
      sagSekil.lineTo(aciklik + disGen * 0.24, altUcY);
      sagSekil.lineTo(aciklik + disGen * 0.52, altUcY + disGen * 0.22);
      sagSekil.lineTo(aciklik + disGen * 1.05, kirisAltY * 0.62);
      sagSekil.lineTo(aciklik + disGen * 1.05, kirisAltY);
      sagSekil.closePath();
      const sagCene = new THREE.Mesh(new THREE.ExtrudeGeometry(sagSekil, extrudeAyar), celikMat);
      sagCene.position.z = -kalinlik * 0.5;
      aletGrubu.add(sagCene);

      // Hareketli Sağ Üst İç Boynuz
      const sagBoynuz = new THREE.Shape();
      sagBoynuz.moveTo(aciklik, ustTabanY);
      sagBoynuz.lineTo(aciklik, ustTabanY + icBoynuzBoy);
      sagBoynuz.lineTo(aciklik + disGen * 0.16, ustTabanY + icBoynuzBoy * 0.92);
      sagBoynuz.lineTo(aciklik + disGen * 0.55, ustTabanY);
      sagBoynuz.closePath();
      const sagBoynuzMesh = new THREE.Mesh(new THREE.ExtrudeGeometry(sagBoynuz, extrudeAyar), koyuCelikMat);
      sagBoynuzMesh.position.z = -kalinlik * 0.5;
      aletGrubu.add(sagBoynuzMesh);
    } else {
      // --- İÇ ÇENE KİPİ: Sivri iç ölçüm boynuzları yarık/delik içine (-Y yönüne) uzanıp dışa doğru x=0 ve x=aciklik duvarlarına değer! ---
      const boynuzGen = Math.min(S * 0.16, Math.max(aciklik * 0.42, S * 0.045));
      const ucY = -icBoynuzBoy * 0.32;

      // Sol iç boynuz (dış ölçüm yüzeyi x = 0'da sola doğru yarık duvarına değer!)
      const solIc = new THREE.Shape();
      solIc.moveTo(0, kirisAltY);
      solIc.lineTo(0, ucY);
      solIc.lineTo(boynuzGen * 0.32, ucY + icBoynuzBoy * 0.16);
      solIc.lineTo(boynuzGen, kirisAltY);
      solIc.closePath();
      const solIcMesh = new THREE.Mesh(new THREE.ExtrudeGeometry(solIc, extrudeAyar), celikMat);
      solIcMesh.position.z = -kalinlik * 0.5;
      aletGrubu.add(solIcMesh);

      // Sağ iç boynuz (dış ölçüm yüzeyi x = aciklik'te sağa doğru karşı yarık duvarına değer!)
      const sagIc = new THREE.Shape();
      sagIc.moveTo(aciklik, kirisAltY);
      sagIc.lineTo(aciklik, ucY);
      sagIc.lineTo(aciklik - boynuzGen * 0.32, ucY + icBoynuzBoy * 0.16);
      sagIc.lineTo(aciklik - boynuzGen, kirisAltY);
      sagIc.closePath();
      const sagIcMesh = new THREE.Mesh(new THREE.ExtrudeGeometry(sagIc, extrudeAyar), celikMat);
      sagIcMesh.position.z = -kalinlik * 0.5;
      aletGrubu.add(sagIcMesh);
    }

    // Dijital LCD Ekran Kızağı Gövdesi (x = aciklik'ten sağa doğru)
    _dijitalKizakEkle(
      aletGrubu,
      aciklik,
      kirisAltY,
      kirisYuk,
      kalinlik,
      S,
      govdePlastikMat,
      koyuCelikMat,
      turuncuVurguMat,
      lcdTex
    );
  }

  // 2) Çene Uçları Arasındaki Parlak Ölçü Oku (|<--- 20.30 mm --->|) ve Temas İzdüşümü
  const vurguHex = kip === "ic_cene" ? 0x38bdf8 : 0xf97316;
  const okMat = new THREE.LineBasicMaterial({
    color: vurguHex,
    depthTest: false,
    transparent: true,
    opacity: 0.96,
  });
  const okNoktalar = [
    new THREE.Vector3(0, 0, kalinlik * 0.7),
    new THREE.Vector3(aciklik, 0, kalinlik * 0.7),
  ];
  const okCizgi = new THREE.Line(new THREE.BufferGeometry().setFromPoints(okNoktalar), okMat);
  okCizgi.renderOrder = 22;
  aletGrubu.add(okCizgi);

  // İki uçta küçük koni ok başları ve dik sınır çizgileri
  const okBoy = Math.min(S * 0.085, aciklik * 0.28);
  const okYaricap = okBoy * 0.36;
  const koniGeo = new THREE.ConeGeometry(okYaricap, okBoy, 12);
  const koniMat = new THREE.MeshBasicMaterial({ color: vurguHex, depthTest: false });

  const solKoni = new THREE.Mesh(koniGeo, koniMat);
  solKoni.rotation.z = Math.PI * 0.5;
  solKoni.position.set(okBoy * 0.5, 0, kalinlik * 0.7);
  solKoni.renderOrder = 23;
  aletGrubu.add(solKoni);

  const sagKoni = new THREE.Mesh(koniGeo, koniMat);
  sagKoni.rotation.z = -Math.PI * 0.5;
  sagKoni.position.set(aciklik - okBoy * 0.5, 0, kalinlik * 0.7);
  sagKoni.renderOrder = 23;
  aletGrubu.add(sagKoni);

  // Yüzey temas noktalarına ince kesikli tanık çizgileri (dünya/yerel ağ koordinatında)
  const tanikMat = new THREE.LineDashedMaterial({
    color: vurguHex,
    dashSize: S * 0.028,
    gapSize: S * 0.018,
    depthTest: false,
    transparent: true,
    opacity: 0.78,
  });
  for (const [pn, tn] of [
    [basP, temas1],
    [bitP, temas2],
  ]) {
    if (pn.distanceTo(tn) > S * 0.015) {
      const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints([tn, pn]), tanikMat);
      l.computeLineDistances();
      l.renderOrder = 20;
      kokGrup.add(l);
    }
    const nokta = new THREE.Mesh(
      new THREE.SphereGeometry(S * 0.018, 14, 14),
      new THREE.MeshBasicMaterial({ color: 0xfef08a, depthTest: false })
    );
    nokta.position.copy(tn);
    nokta.renderOrder = 23;
    kokGrup.add(nokta);
  }

  return {
    grup: kokGrup,
    lcdGuncelle: (yeniMm) => lcdDokusuGuncelle(lcdCanvas, lcdTex, yeniMm, kip),
  };
}

function _dijitalKizakEkle(
  aletGrubu,
  basX,
  kirisAltY,
  kirisYuk,
  kalinlik,
  S,
  govdePlastikMat,
  koyuCelikMat,
  turuncuVurguMat,
  lcdTex
) {
  const kizakGen = S * 0.76;
  const kizakYuk = kirisYuk * 1.56;
  const kizakKalin = kalinlik * 2.15;
  const merkezX = basX + kizakGen * 0.48;
  const merkezY = kirisAltY + kirisYuk * 0.5;

  // Ana koyu antrasit dijital ekran kasası
  const kasaGeo = new THREE.BoxGeometry(kizakGen, kizakYuk, kizakKalin);
  const kasa = new THREE.Mesh(kasaGeo, govdePlastikMat);
  kasa.position.set(merkezX, merkezY, kalinlik * 0.24);
  aletGrubu.add(kasa);

  // Ön yüzdeki canlı LCD ekran paneli
  const ekranGen = kizakGen * 0.76;
  const ekranYuk = kizakYuk * 0.58;
  const ekranMat = new THREE.MeshBasicMaterial({ map: lcdTex });
  const ekran = new THREE.Mesh(new THREE.PlaneGeometry(ekranGen, ekranYuk), ekranMat);
  ekran.position.set(merkezX - kizakGen * 0.03, merkezY + kizakYuk * 0.08, kalinlik * 0.24 + kizakKalin * 0.51);
  aletGrubu.add(ekran);

  // LCD altındaki 3 gerçekçi kontrol düğmesi (ON/OFF turuncu, ZERO sarı, mm/in gri)
  const dugmeBoy = kizakGen * 0.14;
  const dugmeYuk = kizakYuk * 0.11;
  const dugmeY = merkezY - kizakYuk * 0.31;
  const dugmeZ = kalinlik * 0.24 + kizakKalin * 0.52;
  const dugmeRenkler = [0xea580c, 0xeab308, 0x64748b];
  dugmeRenkler.forEach((renk, i) => {
    const d = new THREE.Mesh(
      new THREE.BoxGeometry(dugmeBoy, dugmeYuk, kalinlik * 0.15),
      new THREE.MeshStandardMaterial({ color: renk, roughness: 0.4 })
    );
    d.position.set(merkezX - kizakGen * 0.24 + i * (dugmeBoy * 1.38), dugmeY, dugmeZ);
    aletGrubu.add(d);
  });

  // Üst sabitleme vidası (tırtıllı metal silindir + ince boyun)
  const vidaBoyun = new THREE.Mesh(
    new THREE.CylinderGeometry(S * 0.022, S * 0.022, S * 0.06, 14),
    koyuCelikMat
  );
  vidaBoyun.position.set(merkezX - kizakGen * 0.05, merkezY + kizakYuk * 0.5 + S * 0.03, kalinlik * 0.2);
  aletGrubu.add(vidaBoyun);

  const vidaBas = new THREE.Mesh(
    new THREE.CylinderGeometry(S * 0.048, S * 0.048, S * 0.048, 20),
    koyuCelikMat
  );
  vidaBas.position.set(merkezX - kizakGen * 0.05, merkezY + kizakYuk * 0.5 + S * 0.08, kalinlik * 0.2);
  aletGrubu.add(vidaBas);

  // Sağ altta tırtıllı başparmak kaydırma tekerleği (thumb roller)
  const tekerlek = new THREE.Mesh(
    new THREE.CylinderGeometry(S * 0.078, S * 0.078, kizakKalin * 0.78, 24),
    koyuCelikMat
  );
  tekerlek.rotation.x = Math.PI * 0.5;
  tekerlek.position.set(basX + kizakGen * 0.82, kirisAltY - S * 0.045, kalinlik * 0.2);
  aletGrubu.add(tekerlek);

  // Kasa etrafında ince turuncu/mavi şerit çerçeve
  const vurguCizgi = new THREE.Mesh(
    new THREE.BoxGeometry(kranCerceveBoy(ekranGen), kizakYuk * 0.025, kalinlik * 0.08),
    turuncuVurguMat
  );
  vurguCizgi.position.set(merkezX - kizakGen * 0.03, merkezY + kizakYuk * 0.40, dugmeZ);
  aletGrubu.add(vurguCizgi);
}

function kranCerceveBoy(ekranGen) {
  return ekranGen * 1.02;
}
