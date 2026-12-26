// parca-tarama: Bir fotoğraf klasöründen Apple Object Capture ile 3D model (OBJ) üretir.
//
// Kullanım:
//   parca-tarama <fotoğraf klasörü> <çıktı klasörü> [seçenekler]
//
// Bu program sadece Aşama 1 içindir: arayüz yok, ölçek yok. Çıkan modelin boyutu
// gerçek ölçü DEĞİLDİR (fotoğraflarda derinlik verisi yoksa ölçek keyfidir).

import Foundation
import RealityKit

// MARK: - Yardımcılar

func yaz(_ s: String) {
    print(s)
    fflush(stdout)
}

func hata(_ s: String) -> Never {
    FileHandle.standardError.write(("HATA: " + s + "\n").data(using: .utf8)!)
    exit(1)
}

func sureMetni(_ saniye: TimeInterval) -> String {
    let s = Int(saniye.rounded())
    if s < 60 { return "\(s) sn" }
    if s < 3600 { return "\(s / 60) dk \(s % 60) sn" }
    return "\(s / 3600) sa \((s % 3600) / 60) dk"
}

/// Bu programın (ve içinde çalışan tarama motorunun) ulaştığı en yüksek bellek kullanımı.
func zirveBellekGB() -> Double {
    var kullanim = rusage()
    getrusage(RUSAGE_SELF, &kullanim)
    return Double(kullanim.ru_maxrss) / 1_073_741_824.0  // macOS'ta bayt cinsinden
}

func asamaAdi(_ a: PhotogrammetrySession.Output.ProcessingStage) -> String {
    switch a {
    case .preProcessing: return "Ön işleme"
    case .imageAlignment: return "Fotoğrafları hizalama"
    case .pointCloudGeneration: return "Nokta bulutu oluşturma"
    case .meshGeneration: return "Ağ (mesh) oluşturma"
    case .textureMapping: return "Doku (renk) kaplama"
    case .optimization: return "İyileştirme"
    @unknown default: return "Bilinmeyen aşama"
    }
}

let yardimMetni = """
Kullanım:
  parca-tarama <fotoğraf klasörü> <çıktı klasörü> [seçenekler]

Seçenekler:
  --detay <seviye>   preview | reduced | medium | full | raw   (varsayılan: medium)
                     Yüksek seviye = daha çok ayrıntı, daha uzun süre, daha çok bellek.
  --sirali           Fotoğraflar çekim sırasına göre dizildiyse (hizalamayı hızlandırır)
  --hassas           Az desenli / düz renkli parçalar için daha hassas nokta arama
  --maskesiz         Arka planı otomatik ayıklamayı kapat
  -h, --yardim       Bu metni göster

Örnek:
  parca-tarama ~/Desktop/fotolar ~/Desktop/sonuc --detay medium
"""

// MARK: - Argümanlar

var konumsal: [String] = []
var detay: PhotogrammetrySession.Request.Detail = .medium
var detayAdi = "medium"
var config = PhotogrammetrySession.Configuration()

var argumanlar = Array(CommandLine.arguments.dropFirst())
while !argumanlar.isEmpty {
    let a = argumanlar.removeFirst()
    switch a {
    case "-h", "--yardim", "--help":
        yaz(yardimMetni); exit(0)
    case "--detay":
        guard !argumanlar.isEmpty else { hata("--detay için bir seviye yazın.") }
        detayAdi = argumanlar.removeFirst()
        switch detayAdi {
        case "preview": detay = .preview
        case "reduced": detay = .reduced
        case "medium": detay = .medium
        case "full": detay = .full
        case "raw": detay = .raw
        default: hata("Bilinmeyen detay seviyesi: \(detayAdi)")
        }
    case "--sirali": config.sampleOrdering = .sequential
    case "--hassas": config.featureSensitivity = .high
    case "--maskesiz": config.isObjectMaskingEnabled = false
    default:
        if a.hasPrefix("-") { hata("Bilinmeyen seçenek: \(a)\n\n\(yardimMetni)") }
        konumsal.append(a)
    }
}

guard konumsal.count == 2 else {
    yaz(yardimMetni); exit(1)
}

let girdiURL = URL(fileURLWithPath: (konumsal[0] as NSString).expandingTildeInPath, isDirectory: true)
let ciktiURL = URL(fileURLWithPath: (konumsal[1] as NSString).expandingTildeInPath, isDirectory: true)
let fm = FileManager.default

// MARK: - Ön kontroller

guard PhotogrammetrySession.isSupported else {
    hata("Bu Mac'te Object Capture kullanılamıyor (PhotogrammetrySession.isSupported = false).")
}

var klasorMu: ObjCBool = false
guard fm.fileExists(atPath: girdiURL.path, isDirectory: &klasorMu), klasorMu.boolValue else {
    hata("Fotoğraf klasörü bulunamadı: \(girdiURL.path)")
}

let gecerliUzantilar: Set<String> = ["heic", "heif", "jpg", "jpeg", "png", "tif", "tiff"]
let fotograflar = ((try? fm.contentsOfDirectory(at: girdiURL, includingPropertiesForKeys: nil)) ?? [])
    .filter { gecerliUzantilar.contains($0.pathExtension.lowercased()) }
    .sorted { $0.lastPathComponent < $1.lastPathComponent }

guard !fotograflar.isEmpty else {
    hata("Klasörde desteklenen fotoğraf yok (HEIC, JPG, PNG, TIFF).")
}

let limitler = PhotogrammetrySession.limits
yaz("Fotoğraf klasörü : \(girdiURL.path)")
yaz("Bulunan fotoğraf : \(fotograflar.count)")
yaz("Motorun sınırları: en çok \(limitler.maximumNumberOfInputImages) fotoğraf, en büyük kenar \(limitler.maximumInputImageDimension) piksel")
if fotograflar.count < 20 {
    yaz("UYARI: \(fotograflar.count) fotoğraf az. Tanınabilir bir model için genellikle 30+ fotoğraf gerekir.")
}
if fotograflar.count > limitler.maximumNumberOfInputImages {
    yaz("UYARI: Fotoğraf sayısı motor sınırını aşıyor; bir kısmı kullanılmayabilir.")
}

if fm.fileExists(atPath: ciktiURL.path) {
    let icerik = (try? fm.contentsOfDirectory(atPath: ciktiURL.path))?.filter { !$0.hasPrefix(".") } ?? []
    if !icerik.isEmpty {
        hata("Çıktı klasörü boş değil: \(ciktiURL.path)\nÖnceki sonucu silmemek için boş ya da yeni bir klasör adı verin.")
    }
} else {
    do { try fm.createDirectory(at: ciktiURL, withIntermediateDirectories: true) }
    catch { hata("Çıktı klasörü oluşturulamadı: \(error.localizedDescription)") }
}

yaz("Çıktı klasörü    : \(ciktiURL.path)")
yaz("Detay seviyesi   : \(detayAdi)")
yaz("")

// MARK: - Tarama

let session: PhotogrammetrySession
do {
    session = try PhotogrammetrySession(input: girdiURL, configuration: config)
} catch {
    hata("Tarama oturumu başlatılamadı: \(error.localizedDescription)")
}

// Çıktı yolu bir KLASÖR olduğu için motor OBJ (+ MTL + doku) üretir.
let modelIstegi = PhotogrammetrySession.Request.modelFile(url: ciktiURL, detail: detay)
// Pozlar: hangi numaralı fotoğrafın hangi dosya olduğunu eşleştirmek için.
let pozIstegi = PhotogrammetrySession.Request.poses

let baslangic = Date()
var reddedilenler: [(id: Int, neden: String)] = []
var atlananlar: [Int] = []
var dosyaEslesme: [Int: URL] = [:]
var pozluNumaralar: Set<Int> = []
var pozAlindi = false
var modelBasarili = false
var modelHatasi: String?
var uyarilar: [String] = []
var sonYuzde = -1
var sonAsama: PhotogrammetrySession.Output.ProcessingStage?

let bekleyici = Task {
    do {
        for try await cikti in session.outputs {
            switch cikti {
            case .inputComplete:
                yaz("Fotoğraflar okundu, işleme başladı.")

            case .requestProgress(let istek, let oran):
                guard istek == modelIstegi else { break }
                let yuzde = Int(oran * 100)
                if yuzde != sonYuzde {
                    sonYuzde = yuzde
                    yaz(String(format: "İlerleme: %%%d   (geçen: %@)", yuzde, sureMetni(Date().timeIntervalSince(baslangic))))
                }

            case .requestProgressInfo(let istek, let bilgi):
                guard istek == modelIstegi else { break }
                if let asama = bilgi.processingStage, asama != sonAsama {
                    sonAsama = asama
                    var satir = "Aşama: \(asamaAdi(asama))"
                    if let kalan = bilgi.estimatedRemainingTime { satir += "   (tahmini kalan: \(sureMetni(kalan)))" }
                    yaz(satir)
                }

            case .invalidSample(let id, let neden):
                reddedilenler.append((id, neden))
                yaz("REDDEDİLDİ: fotoğraf #\(id) — \(neden)")

            case .skippedSample(let id):
                atlananlar.append(id)
                yaz("ATLANDI: fotoğraf #\(id)")

            case .automaticDownsampling:
                let u = "Bellek yetmediği için fotoğraflar otomatik küçültüldü; ayrıntı azalabilir."
                uyarilar.append(u); yaz("UYARI: " + u)

            case .stitchingIncomplete:
                let u = "Bazı fotoğraflar ana gruba bağlanamadı; modelde eksik bölge olabilir."
                uyarilar.append(u); yaz("UYARI: " + u)

            case .requestComplete(let istek, let sonuc):
                switch sonuc {
                case .modelFile(let url):
                    modelBasarili = true
                    yaz("Model dosyası yazıldı: \(url.path)")
                case .poses(let pozlar):
                    pozAlindi = true
                    dosyaEslesme = pozlar.urlsBySample
                    pozluNumaralar = Set(pozlar.posesBySample.keys)
                default:
                    _ = istek
                }

            case .requestError(let istek, let err):
                if istek == modelIstegi {
                    modelHatasi = err.localizedDescription
                    yaz("MODEL HATASI: \(err.localizedDescription)")
                } else if modelHatasi == nil {
                    yaz("Not: Fotoğraf eşleştirme bilgisi alınamadı (\(err.localizedDescription)).")
                }

            case .processingComplete:
                return

            case .processingCancelled:
                yaz("İşlem iptal edildi.")
                return

            @unknown default:
                break
            }
        }
    } catch {
        modelHatasi = error.localizedDescription
        yaz("OTURUM HATASI: \(error.localizedDescription)")
    }
}

do {
    try session.process(requests: [pozIstegi, modelIstegi])
} catch {
    hata("İşlem başlatılamadı: \(error.localizedDescription)")
}

await bekleyici.value

// MARK: - Özet

func dosyaAdi(_ id: Int) -> String {
    dosyaEslesme[id]?.lastPathComponent ?? "dosya adı eşleştirilemedi"
}

var rapor: [String] = []
rapor.append("===== TARAMA ÖZETİ =====")
rapor.append("Fotoğraf klasörü : \(girdiURL.path)")
rapor.append("Detay seviyesi   : \(detayAdi)")
rapor.append("Toplam fotoğraf  : \(fotograflar.count)")
rapor.append("Süre             : \(sureMetni(Date().timeIntervalSince(baslangic)))")
rapor.append(String(format: "Zirve bellek     : %.1f GB", zirveBellekGB()))
rapor.append("Reddedilen       : \(reddedilenler.count)")
for r in reddedilenler { rapor.append("   #\(r.id) (\(dosyaAdi(r.id))): \(r.neden)") }
rapor.append("Atlanan          : \(atlananlar.count)")
for id in atlananlar { rapor.append("   #\(id) (\(dosyaAdi(id)))") }

if pozAlindi {
    let kullanilanDosyalar = Set(pozluNumaralar.compactMap { dosyaEslesme[$0]?.standardizedFileURL.path })
    let disaridaKalan = fotograflar.filter { !kullanilanDosyalar.contains($0.standardizedFileURL.path) }
    rapor.append("Modele katılan   : \(pozluNumaralar.count) / \(fotograflar.count) fotoğraf")
    if !disaridaKalan.isEmpty {
        rapor.append("Konumu bulunamayan fotoğraflar (modele katkı vermedi):")
        for f in disaridaKalan { rapor.append("   \(f.lastPathComponent)") }
    }
} else {
    rapor.append("Modele katılan   : bilinmiyor (eşleştirme bilgisi alınamadı)")
}
for u in uyarilar { rapor.append("UYARI: \(u)") }

let uretilenler = ((try? fm.contentsOfDirectory(atPath: ciktiURL.path)) ?? []).filter { !$0.hasPrefix(".") }.sorted()
rapor.append("Üretilen dosyalar: \(uretilenler.isEmpty ? "yok" : uretilenler.joined(separator: ", "))")

if modelBasarili {
    rapor.append("SONUÇ: Model üretildi. Not: boyutlar gerçek ölçü değildir; ölçekleme Aşama 2'de yapılacak.")
} else {
    rapor.append("SONUÇ: Model üretilemedi. \(modelHatasi ?? "")")
}

yaz("")
rapor.forEach { yaz($0) }

let raporURL = ciktiURL.appendingPathComponent("tarama_raporu.txt")
try? (rapor.joined(separator: "\n") + "\n").write(to: raporURL, atomically: true, encoding: .utf8)
yaz("Rapor kaydedildi: \(raporURL.path)")

exit(modelBasarili ? 0 : 2)
