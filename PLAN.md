# Proje: Parça Tersine Mühendislik Uygulaması (Plan v3.1)

## Amaç
Küçük plastik (özellikle motosiklet) parçalarının fotoğraflarından 3D taslak çıkaran, AI desteğiyle
parçanın yapısını **katmanlı (özellik bazlı)** CAD olarak kuran, kullanıcıya ölçüleri doğrudan CAD
üzerinden adım adım soran ve önceki çalışan kısımları bozmadan bölgesel düzeltme yapabilen Mac uygulaması.
Varsayılan yazıcı/malzeme: Qidi Q2 + ASA.

## İlkeler
- Türkçe ve sade anlatım; teknik terimler ilk kullanıldığında açıklanır.
- Her adımda NE yapıldığı ve NEDEN yapıldığı belirtilir.
- Bir aşama çalışmadan ve onay alınmadan sonrakine geçilmez.
- Emin olunmayan API ve kütüphane özellikleri resmî belgeden doğrulanır.
- Sahte veri, sahte doğruluk değeri veya çalışmayan boş buton konulmaz.
- Test edilmeyen özelliğe "çalışıyor" denmez.

## Ana akış
Fotoğraf → 3D Tarama → **Doğrudan 4. CAD Taslak ve Adım Adım Ölçüm** *(3. Ölçek & Cetvel isteğe bağlı
yan araç olarak her zaman açıktır; kareli altlık varsa ön ölçek otomatik alınır)* → **Katmanlı Bozmadan
Düzeltme** → AI desteğiyle basılabilir deneme modeline dönüştürme.
- **Katmanlı CAD Kuralı:** Model tek blok kod değil, sıralı özellik katmanlarından (`1. Ana Gövde`,
  `2. Delikler`, `3. Rulman Basamakları`...) oluşur. Bir bölgeyi düzeltmek veya yeni özellik eklemek
  istendiğinde önceki kilitli katmanların tek bir satırına bile dokunulmaz; bir yeri düzeltirken diğer yer bozulmaz.
- **Ölçü Durumu:** Tüm değerler başlangıçta **Tahmin (kırmızı)**; ölçüldükçe **Ölçüldü (yeşil)**;
  ölçülemeyenler **Baskıyla denenecek (sarı)**.

## Aşamalar
1. **Tamamlandı:** Yerel Apple Object Capture tarama motoru (`scanner/`), 47 gerçek fotoğrafla doğrulama.
2. **Tamamlandı:** 3D görüntüleyici, otomatik zemin temizleme, otomatik A ↔ B, 5 mm kareli altlıktan ön ölçek.
3. **Tamamlandı:** Proje klasörleri, ana ekran, fotoğraf yükleme, arayüzden tarama, 3D Cetvel.
4. **Tamamlandı:** Gemini API + bağımsız parametreli `build123d` taslak üretimi ve yan yana 3D görünüm.
5. **Tamamlandı:** Katmanlı (bozmadan) AI CAD revizyonu, CAD–tarama fark kontrolü (`scipy` KD-Tree),
   doğrudan CAD üzerinden adım adım ölçü sorma döngüsü, parça açıklaması AI bağlamı ve "Ekipmanlarım" listesi.
6. **Tamamlandı:** Baskıya hazırlama ve dışa aktarma — Qidi Q2/ASA tolerans ve çekme payı, 3D kesim kutulu
   seçili bölge deneme parçası, fotoğraflı baskı günlüğü, sürüm geçmişi ve STL/STEP/ZIP dışa aktarma.
