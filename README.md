# Parça Stüdyosu (macOS Apple Silicon — v1.0)

Küçük plastik (özellikle motosiklet) parçalarının fotoğraflarından yerel 3B tarama üreten, Gemini AI + `build123d` ile parçayı **katmanlı (özellik bazlı)** parametrik CAD modeline dönüştüren, kumpas ölçülerini adım adım soran ve **Qidi Q2 / ASA** tolerans telafisiyle basılabilir STL / STEP / Deneme Parçası üreten hibrit macOS uygulaması.

---

## 1. DMG ile Kurulum ve Kullanım (Terminal Gerektirmez)

1. `dist/ParcaStudyo.dmg` dosyasını çift tıklayarak açın.
2. **`Parça Stüdyosu.app`** simgesini **`Applications` (`Uygulamalar`)** klasörüne sürükleyin.
3. Uygulamayı açtığınızda sağ üstteki **`⚙ AI Ayarları`** düğmesine tıklayıp Gemini API anahtarınızı (`GEMINI_API_KEY`) bir kez kaydedin.
4. Tüm projeleriniz, fotoğraflarınız ve ayarlarınız uygulama paketinden bağımsız olarak şu klasörde saklanır:
   ```text
   ~/Library/Application Support/ParcaStudyo/
   ```
   *(Menü çubuğundan `Parça Stüdyosu -> Proje Veri Klasörünü Finder'da Aç` ile doğrudan ulaşabilirsiniz.)*

> **Başka Bir Mac'e Taşıma Notu:** Uygulama yerel imza (*ad-hoc codesign*) ile imzalanmıştır. Farklı bir Mac'e kopyalandığında macOS ilk açılışta güvenlik onayı isterse uygulamaya **Sağ Tık → Aç** demeniz veya Terminal'de bir kez `xattr -cr "/Applications/Parça Stüdyosu.app"` çalıştırmanız yeterlidir.

---

## 2. İş Akışı (5 Adım)

1. **Fotoğraf:** Parça adını ve çalışma şeklini/açıklamasını girin, parçanın her açıdan çekilmiş fotoğraflarını (HEIC, JPG, PNG, TIFF) sürükleyip bırakın.
2. **3B Tarama:** Mac'inizde yerel Apple Object Capture (`PhotogrammetrySession`) ile 3B ağ üretilir; altlık kâğıdı otomatik temizlenir. Çekimde 5 mm kareli altlık kullanıldıysa 90° dik simetrili 2B FFT ile otomatik ön ölçek çıkarılır.
3. **Ölçek ve 3D Cetvel:** İsteğe bağlı kesin `A ↔ B` kumpas ölçeği veya iki nokta arası çoklu 3D Cetvel ölçümleri.
4. **AI Katmanlı CAD ve Adım Adım Ölçüm:**
   - Gemini; parça açıklamasını, gerçek fotoğrafları, 10 mm ızgaralı 4 açılı görünümleri, 2.5B oyuk/kademe tablosunu ve 3D cetvel verilerini birleştirerek sıralı `build123d` katmanları üretir.
   - Kırmızı (**Tahmin**) ölçüler adım adım sorulur; kumpasla ölçülenler yeşil (**Ölçüldü**) olarak kilitlenir, ölçülemeyenler sarı (**Baskıyla denenecek**) işaretlenir.
   - **Bozmadan Düzelt:** Kilitli katmanların koduna ve yeşil ölçülere dokunulmadan yeni özellik katmanı eklenir veya yalnızca seçilen katman düzeltilir.
5. **Baskıya Hazırlama ve Dışa Aktar:**
   - **Qidi Q2 / ASA Toleransı:** 4. adımdaki gerçek kumpas ölçüleri bozulmadan malzeme çekme payı (`XY +%0.50`, `Z +%0.20`) ve iç delik/pim geçme boşluğu (`+0.20 mm` / `-0.10 mm`) baskı dosyasına uygulanır.
   - **Seçili Bölge Deneme Parçası:** 3B turuncu kesim kutusuyla sadece kritik rulman/klips bölgesini kesip birkaç dakikada test baskısı alma.
   - **Baskı Günlüğü ve Sürüm Geçmişi:** Deneme baskısı uyum notları (AI sonraki revizyonlarda bu notları da okur) ve adlandırılmış sürüm geri yükleme.
   - **Çıktılar:** Baskıya Hazır `STL` & `STEP`, Deneme Parçası `STL` & `STEP`, Tam Ölçü `STL`, `build123d` Python kodu ve tam **Proje ZIP** paketi.

---

## 3. Geliştirici Komutları

- **Geliştirici modunda (tarayıcı üzerinden) çalıştırma:**
  ```zsh
  ./baslat.sh
  ```
- **Tam bağımsız `.app` ve `.dmg` kurulum paketini yeniden üretme:**
  ```zsh
  ./paketle_dmg.sh
  ```
