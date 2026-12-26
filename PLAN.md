# Proje: Parça Tersine Mühendislik Uygulaması (Plan v2.1)

## İlkeler
- Türkçe ve sade anlatım; teknik terimler ilk kullanıldığında açıklanır.
- Her adımda NE yapıldığı ve NEDEN yapıldığı belirtilir.
- Bir aşama çalışmadan ve onay alınmadan sonrakine geçilmez.
- Emin olunmayan API ve kütüphane özellikleri resmî belgeden doğrulanır.
- Sahte veri, sahte doğruluk değeri veya çalışmayan boş buton konulmaz.
- Test edilmeyen özelliğe "çalışıyor" denmez.

## Mimari (Hibrit)
- **Arayüz (Three.js) + Sunucu (Python 3.12 + FastAPI):** Mac üzerinde yerel (`localhost`).
- **Tarama Motoru:** Varsayılan olarak yerel **Apple Object Capture** (`RealityKit PhotogrammetrySession`, Swift CLI — `scanner/`). Mimari gerektiğinde başka bir motorla değiştirilebilir şekilde soyutlanır.
- **Geometri Analizi ve Altlık İşleme:** Yerelde zemin/kâğıt düzlemini otomatik kesip atar; kareli kâğıt (örn. 5 mm kare) kullanıldıysa dokudan ön-ölçek tahmin eder; parçanın ana eksenlerini bulup ilk referans okunu (A ↔ B) otomatik yerleştirir.
- **Belirsizlik Odaklı Ölçüm ve AI Katmanı:** Modeldeki tüm ölçüler ve varsayımlar başlangıçta **Tahmin/Varsayım (kırmızı)** listesindedir. Sistem (geometri analizi + bulut görsel AI) kullanıcıya nerenin nasıl ölçüleceğini elindeki ekipmanlara göre adım adım sorar; kullanıcı ölçüp girdikçe değer **Ölçüldü (yeşil)** olur ve `build123d` ile temiz, pürüzsüz CAD modeli üretilir. Ölçülemeyen yerler **Baskıyla denenecek (sarı)** olarak işaretlenir. Manuel nokta seçme/düzeltme her zaman yedek olarak açıktır.
- **Gizlilik ve Anahtarlar:** API anahtarları koda yazılmaz, `.env` içinde tutulur ve `.gitignore` ile dışarıda bırakılır.

## Aşamalar
1. **Tamamlandı:** Yerel Apple Object Capture tarama motoru (`scanner/`), 47 gerçek fotoğrafla doğrulama ve bulut maliyet karşılaştırması.
2. **Aktif:** Three.js 3D görüntüleyici, otomatik zemin (kâğıt) temizleme, kareli kâğıttan (5 mm) ön-ölçek tahmini, otomatik A ↔ B dış kenar önerisi ve elle iki noktalı ölçekleme.
3. Proje klasörleri, fotoğraflı proje kartlarıyla ana ekran, "Yeni parça" akışı, bulanık/eksik açı fotoğraf kontrolü ve arayüzden tarama başlatma.
4. Belirsizlik odaklı adım adım otomatik soru-cevap ölçüm döngüsü (Geometri analizi + Bulut AI + Ekipmanlarım + `build123d` pürüzsüz CAD üretimi + manuel düzeltme). *(Bulut AI sağlayıcısı ve ücreti başlamadan önce onaylanacak.)*
5. Sürümler/geri alma, deneme parçası (bölgesel kesit), baskı günlüğü, malzeme tolerans payı ve dışa aktarma (STL, STEP, ZIP).
