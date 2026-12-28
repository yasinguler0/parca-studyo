# Proje: Parça Tersine Mühendislik Uygulaması (Plan v3)

## Amaç
Küçük plastik (özellikle motosiklet) parçalarının fotoğraflarından 3D taslak çıkaran, AI desteğiyle
parçanın yapısını anlayıp kullanıcıya hangi ölçüyü alacağını adım adım soran ve sonunda
basılabilir bir deneme modeli üreten Mac uygulaması. Varsayılan yazıcı/malzeme: Qidi Q2 + ASA.

## İlkeler
- Türkçe ve sade anlatım; teknik terimler ilk kullanıldığında açıklanır.
- Her adımda NE yapıldığı ve NEDEN yapıldığı belirtilir.
- Bir aşama çalışmadan ve onay alınmadan sonrakine geçilmez.
- Emin olunmayan API ve kütüphane özellikleri resmî belgeden doğrulanır.
- Sahte veri, sahte doğruluk değeri veya çalışmayan boş buton konulmaz.
- Test edilmeyen özelliğe "çalışıyor" denmez.
- Kullanıcıyı gereksiz uyarı ve yönlendirmelerle yormayan sade iş akışı.

## Ana akış
Bol ve kaliteli fotoğraf → 3D tarama → AI ile parçayı anlama → sistemin sorduğu ölçüleri alma
→ AI desteğiyle basılabilir deneme modeline dönüştürme.
- **AI önerir → tarama kontrol eder → kumpas kesinleştirir.**
- Tüm değerler başlangıçta **Tahmin (kırmızı)**; ölçüldükçe **Ölçüldü (yeşil)**; ölçülemeyenler **Baskıyla denenecek (sarı)**.

## Mimari (Hibrit)
- **Arayüz (Three.js) + Sunucu (Python 3.12 + FastAPI):** Mac üzerinde yerel (`localhost`).
- **Tarama:** Yerel Apple Object Capture (`scanner/`, Swift komut satırı programı); sunucu arka planda çalıştırır.
- **Geometri:** Otomatik zemin/kâğıt temizleme, kareli altlıktan ön ölçek, otomatik A ↔ B önerisi.
- **AI (bulut):** Fotoğraf + tarama görüntülerinden parça yapısını ve tasarım niyetini çıkarma,
  `build123d` taslak kodu üretme, baskıya hazırlama. Sağlayıcı ve ücret başlamadan önce onaylanır.
- **Veri:** Her parça `data/projeler/<id>/` altında ayrı klasör (fotoğraflar, önizlemeler, tarama, ölçek, cetvel).
- **Gizlilik:** API anahtarları `.env` içinde; fotoğraf/tarama/veri dosyaları `.gitignore` ile depoya girmez.

## Aşamalar
1. **Tamamlandı:** Yerel tarama motoru (`scanner/`), 47 gerçek fotoğrafla doğrulama.
2. **Tamamlandı:** 3D görüntüleyici, otomatik zemin temizleme, otomatik A ↔ B, kareli altlıktan ön ölçek, elle ölçekleme.
3. **Aktif:** Proje klasörleri, fotoğraflı proje kartlarıyla ana ekran, "Yeni parça", fotoğraf yükleme,
   arayüzden tarama başlatma ve ilerleme takibi, 3D görünümde **iki nokta arası mesafe ölçen cetvel**.
4. **AI analizi:** Fotoğraflar + tarama görüntüleri → parça yapısı ve varsayımlar → `build123d` taslak modeli (tüm değerler tahmin).
5. **Ölçüm döngüsü:** CAD ile tarama arasındaki farkın otomatik kontrolü, sistemin öncelik sırasıyla ölçü sorması,
   ölçüldükçe yeşile dönme, elle düzeltme, ekipman listesi.
6. **AI ile baskıya hazırlama:** Q2/ASA toleransı, deneme parçası (seçili bölge), STL/STEP/ZIP dışa aktarma, sürüm geçmişi.

Sonraya kalanlar: simetri, parça kütüphanesi, eğri yüzeyli parçalar için hibrit model.
