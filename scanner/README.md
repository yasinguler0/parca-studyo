# parca-tarama (Aşama 1)

Bir fotoğraf klasöründen Apple Object Capture ile 3D model (OBJ) üreten komut satırı programı.
Bu aşamada arayüz yok. Çıkan modelin boyutu **gerçek ölçü değildir**; ölçekleme Aşama 2'de yapılacak.

## Gereksinimler (bu Mac'te kontrol edildi)
- macOS 26.4.1, Apple M5, 16 GB RAM
- Xcode Komut Satırı Araçları (Swift 6.3.1). Tam Xcode gerekmiyor.

## 1. Derleme (bir kez yapılır)
Terminal'i açın ve şunları yazın:
```
cd ~/.gemini/antigravity/scratch/parca-tarama
swift build -c release
```
`Build complete!` yazısını görmelisiniz. Program şu dosyadır: `.build/release/parca-tarama`

## 2. Çalıştırma
```
.build/release/parca-tarama ~/Desktop/fotolar ~/Desktop/sonuc --detay medium
```
- İlk yol: fotoğrafların olduğu klasör (HEIC, JPG, PNG veya TIFF)
- İkinci yol: çıktı klasörü. Yoksa oluşturulur; **boş olmalıdır**, önceki sonucun üzerine yazılmaz.
- `--detay`: `preview`, `reduced`, `medium` (varsayılan), `full` veya `raw`
- `--hassas`: az desenli, düz renkli parçalar için
- `--sirali`: fotoğraflar çekim sırasına göre dosya adlandırıldıysa
- `--yardim`: tüm seçenekleri gösterir

## 3. Sonuç
Çıktı klasöründe şu dosyalar oluşur:
- `.obj`: modelin şekli (geometri)
- `.mtl` ve `.png` dosyaları: modelin renk ve doku bilgisi
- `tarama_raporu.txt`: süre, reddedilen ve atlanan fotoğraflar, modele katılmayan dosyalar

Modeli görmek için `.obj` dosyasını Finder'da seçip **boşluk tuşuna** basın (Önizleme).

## Fotoğraf çekme rehberi
1. **30–80 fotoğraf** çekin. Ardışık iki fotoğraf en az **%70 ortak alan** göstermeli.
2. Parçanın etrafında **3 yükseklikten** tur atın: alçak, orta ve yukarıdan.
3. **Parçayı ters çevirip** alt yüzü için bir tur daha atın. Alttan çekilmeyen yüz modelde düz ve dokusuz bir kapak olarak çıkar; bu sanal testte görüldü.
4. Işık yumuşak ve eşit olsun; sert gölge ve parlama olmasın. Telefonun flaşını kapatın.
5. Parça kadrajın büyük kısmını doldursun ve net olsun.
6. Arka plan düz olsun ama parçayla aynı renkte olmasın.
7. **Siyah, parlak veya tamamen düz renkli** parçalar zordur. Önce `--hassas` seçeneğini deneyin. Olmazsa yüzeye geçici mat sprey veya pudra sürmek gerekebilir.

## Test durumu
- Derleme: başarılı.
- Hatalı girdi denemeleri: eksik argüman, olmayan klasör, fotoğrafsız klasör, yanlış detay adı ve dolu çıktı klasörü. Hepsi anlaşılır bir hata mesajı verdi.
- Sanal görüntü denemesi: 54 bilgisayarda çizilmiş görüntüyle `medium` detayda 27 saniyede tanınabilir model çıktı.
- **Gerçek fotoğraf denemesi:** iPhone 11 ile kareli kâğıt üzerinde çekilmiş **47 gerçek fotoğrafla** (`--detay medium --hassas --sirali`) **4 dk 42 sn** içinde, **4.5 GB** zirve bellekle 47/47 fotoğraf hizalandı ve 3 kademeli rulman yuvası dahil tanınabilir OBJ modeli üretildi.

## Bilinen notlar
- Çalışırken görülen `Warning (secondary thread) ... Failed to resolve reference` satırları Apple'ın kendi kütüphanesinden geliyor. Doku dosyaları buna rağmen üretiliyor ve modelde görünüyor.
- Rapordaki "zirve bellek" değeri sadece bu programın kendi bellek kullanımını ölçer. Apple'ın tarama motoru işin bir kısmını ayrı bir sistem sürecinde yapıyor olabilir, bu yüzden toplam kullanım daha yüksek olabilir. Kesin değer için Etkinlik Monitörü'ne bakın.
