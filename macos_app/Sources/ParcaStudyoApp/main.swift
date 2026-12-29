// Parça Stüdyosu — Yerel macOS Uygulama Kabuğu (AppKit + WKWebView)
// - Arka planda gömülü Python/build123d FastAPI sunucusunu (`parca-sunucu`) boş bir yerel portta başlatır.
// - Fotoğraf yükleme (`NSOpenPanel`), STL/STEP/ZIP indirme (`NSSavePanel` + `WKDownloadDelegate`),
//   uyarı/onay pencereleri (`NSAlert`) ve standart macOS klavye kısayollarını (`⌘C/⌘V/⌘A/⌘Q`) tam destekler.
// - Uygulama kapatıldığında arka plandaki sunucu sürecini temizce sonlandırır.

import AppKit
import Foundation
import WebKit
import Darwin

final class UygulamaYoneticisi: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate, WKDownloadDelegate {
    private var pencere: NSWindow!
    private var webView: WKWebView!
    private var sunucuSureci: Process?
    private var sigtermKaynagi: DispatchSourceSignal?
    private var port: Int = 0
    private var bekleyenKayitYollari: [ObjectIdentifier: URL] = [:]

    private lazy var veriDizini: URL = {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!
        let dir = base.appendingPathComponent("ParcaStudyo", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }()

    private lazy var gunlukDosyasi: URL = {
        let base = FileManager.default.urls(for: .libraryDirectory, in: .userDomainMask).first!
        let logDir = base.appendingPathComponent("Logs/ParcaStudyo", isDirectory: true)
        try? FileManager.default.createDirectory(at: logDir, withIntermediateDirectories: true)
        return logDir.appendingPathComponent("sunucu.log")
    }()

    func applicationDidFinishLaunching(_ notification: Notification) {
        Darwin.signal(SIGTERM, SIG_IGN)
        let kaynak = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
        kaynak.setEventHandler { [weak self] in
            self?.sunucuyuDurdur()
            NSApp.terminate(nil)
        }
        kaynak.resume()
        sigtermKaynagi = kaynak

        NSApp.setActivationPolicy(.regular)
        menuleriKur()
        pencereyiKur()
        acilisEkraniniGoster("Parça Stüdyosu başlatılıyor...", altMetin: "Yerel 3B CAD motoru (build123d) ve tarama servisi hazırlanıyor.")
        pencere.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)

        port = bosPortBul()
        do {
            try sunucuyuBaslat(port: port)
            sunucuHazirOluncaYukle(kalanDeneme: 160)
        } catch {
            acilisEkraniniGoster(
                "Yerel sunucu başlatılamadı",
                altMetin: error.localizedDescription + "\nGünlük dosyası: " + gunlukDosyasi.path
            )
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        return true
    }

    func applicationWillTerminate(_ notification: Notification) {
        sunucuyuDurdur()
    }

    // MARK: - Boş yerel port seçimi

    private func bosPortBul() -> Int {
        let fd = Darwin.socket(AF_INET, SOCK_STREAM, 0)
        guard fd >= 0 else { return 18765 }
        defer { Darwin.close(fd) }

        var adres = sockaddr_in()
        adres.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        adres.sin_family = sa_family_t(AF_INET)
        adres.sin_port = in_port_t(0).bigEndian
        adres.sin_addr = in_addr(s_addr: inet_addr("127.0.0.1"))

        let baglandi = withUnsafePointer(to: &adres) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                Darwin.bind(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
        guard baglandi == 0 else { return 18765 }

        var boy = socklen_t(MemoryLayout<sockaddr_in>.size)
        let okundu = withUnsafeMutablePointer(to: &adres) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                Darwin.getsockname(fd, $0, &boy)
            }
        }
        guard okundu == 0 else { return 18765 }
        return Int(UInt16(bigEndian: adres.sin_port))
    }

    // MARK: - Gömülü Python/FastAPI sunucusunu başlatma

    private func sunucuyuBaslat(port: Int) throws {
        guard let resURL = Bundle.main.resourceURL else {
            throw NSError(domain: "ParcaStudyo", code: 1, userInfo: [NSLocalizedDescriptionKey: "Uygulama Resources klasörü bulunamadı."])
        }

        let sunucuExe = resURL.appendingPathComponent("sunucu/parca-sunucu")
        let arayuzDir = resURL.appendingPathComponent("frontend")
        let tarayiciExe = resURL.appendingPathComponent("bin/parca-tarama")

        guard FileManager.default.isExecutableFile(atPath: sunucuExe.path) else {
            throw NSError(
                domain: "ParcaStudyo",
                code: 2,
                userInfo: [NSLocalizedDescriptionKey: "Gömülü sunucu bulunamadı: \(sunucuExe.path)"]
            )
        }

        FileManager.default.createFile(atPath: gunlukDosyasi.path, contents: nil)
        let logHandle = try? FileHandle(forWritingTo: gunlukDosyasi)

        let p = Process()
        p.executableURL = sunucuExe
        p.arguments = [
            "--host", "127.0.0.1",
            "--port", String(port),
            "--ebeveyn-pid", String(ProcessInfo.processInfo.processIdentifier),
        ]

        var env = ProcessInfo.processInfo.environment
        env["PARCA_VERI_DIZINI"] = veriDizini.path
        env["PARCA_ENV_YOLU"] = veriDizini.appendingPathComponent(".env").path
        env["PARCA_KAYNAK_DIZINI"] = resURL.path
        env["PARCA_ARAYUZ_DIZINI"] = arayuzDir.path
        env["PARCA_TARAYICI_YOLU"] = tarayiciExe.path
        env["PYTHONUNBUFFERED"] = "1"
        p.environment = env
        p.currentDirectoryURL = veriDizini

        if let lh = logHandle {
            p.standardOutput = lh
            p.standardError = lh
        }

        try p.run()
        sunucuSureci = p
    }

    private func sunucuyuDurdur() {
        guard let p = sunucuSureci, p.isRunning else { return }
        p.terminate()
        let bitis = Date().addingTimeInterval(1.5)
        while p.isRunning && Date() < bitis {
            RunLoop.current.run(mode: .default, before: Date().addingTimeInterval(0.05))
        }
        if p.isRunning {
            Darwin.kill(p.processIdentifier, SIGKILL)
        }
        sunucuSureci = nil
    }

    private func sunucuHazirOluncaYukle(kalanDeneme: Int) {
        if let p = sunucuSureci, !p.isRunning {
            let logMetni = (try? String(contentsOf: gunlukDosyasi, encoding: .utf8)) ?? ""
            let sonSatirlar = logMetni.split(separator: "\n").suffix(12).joined(separator: "\n")
            acilisEkraniniGoster("Sunucu beklenmedik şekilde kapandı", altMetin: sonSatirlar.isEmpty ? gunlukDosyasi.path : sonSatirlar)
            return
        }

        let kontrolURL = URL(string: "http://127.0.0.1:\(port)/api/ayarlar")!
        var istek = URLRequest(url: kontrolURL)
        istek.timeoutInterval = 0.6

        URLSession.shared.dataTask(with: istek) { [weak self] _, yanit, _ in
            guard let self = self else { return }
            if let http = yanit as? HTTPURLResponse, http.statusCode == 200 {
                DispatchQueue.main.async {
                    let anaURL = URL(string: "http://127.0.0.1:\(self.port)/")!
                    self.webView.load(URLRequest(url: anaURL))
                }
            } else if kalanDeneme > 0 {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.18) {
                    self.sunucuHazirOluncaYukle(kalanDeneme: kalanDeneme - 1)
                }
            } else {
                DispatchQueue.main.async {
                    self.acilisEkraniniGoster(
                        "Sunucu zaman aşımına uğradı",
                        altMetin: "Günlük dosyasını kontrol edin: \(self.gunlukDosyasi.path)"
                    )
                }
            }
        }.resume()
    }

    // MARK: - Pencere ve Menü Çubuğu

    private func pencereyiKur() {
        let ekran = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let genislik = min(max(1280, ekran.width * 0.88), 1680)
        let yukseklik = min(max(800, ekran.height * 0.88), 1060)
        let cerceve = NSRect(
            x: ekran.midX - genislik / 2,
            y: ekran.midY - yukseklik / 2,
            width: genislik,
            height: yukseklik
        )

        let wCfg = WKWebViewConfiguration()
        wCfg.preferences.setValue(true, forKey: "developerExtrasEnabled")

        webView = WKWebView(frame: cerceve, configuration: wCfg)
        webView.uiDelegate = self
        webView.navigationDelegate = self
        webView.setValue(false, forKey: "drawsBackground")

        pencere = NSWindow(
            contentRect: cerceve,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        pencere.title = "Parça Stüdyosu"
        pencere.minSize = NSSize(width: 1080, height: 680)
        pencere.backgroundColor = NSColor(calibratedRed: 0.08, green: 0.09, blue: 0.11, alpha: 1.0)
        pencere.appearance = NSAppearance(named: .darkAqua)
        pencere.contentView = webView
    }

    private func acilisEkraniniGoster(_ baslik: String, altMetin: String) {
        let guvenliBaslik = baslik
            .replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
        let guvenliAlt = altMetin
            .replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
        let html = """
        <!DOCTYPE html>
        <html lang="tr">
        <head><meta charset="utf-8"><style>
          body { margin:0; height:100vh; display:grid; place-items:center; background:#14171c; color:#f1f5f9;
                 font-family:-apple-system,BlinkMacSystemFont,sans-serif; }
          .kutu { max-width:520px; padding:32px; border-radius:14px; background:#1c2028; border:1px solid #2d3442; text-align:center; }
          .ikon { width:52px; height:52px; margin:0 auto 16px; border-radius:12px; background:rgba(249,115,22,0.16);
                  border:1px solid rgba(249,115,22,0.45); color:#f97316; display:grid; place-items:center; font-weight:800; font-size:20px; }
          h1 { font-size:18px; margin:0 0 10px; }
          p { font-size:13px; color:#94a3b8; line-height:1.5; white-space:pre-wrap; margin:0; }
        </style></head>
        <body><div class="kutu"><div class="ikon">3D</div><h1>\(guvenliBaslik)</h1><p>\(guvenliAlt)</p></div></body>
        </html>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    private func menuleriKur() {
        let anaMenu = NSMenu()

        // 1) Uygulama Menüsü
        let uygOgesi = NSMenuItem()
        anaMenu.addItem(uygOgesi)
        let uygMenu = NSMenu()
        uygOgesi.submenu = uygMenu
        uygMenu.addItem(withTitle: "Parça Stüdyosu Hakkında", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        uygMenu.addItem(.separator())
        let ayarOge = NSMenuItem(title: "AI Ayarları...", action: #selector(aiAyarlariniAc), keyEquivalent: ",")
        ayarOge.target = self
        uygMenu.addItem(ayarOge)
        let veriOge = NSMenuItem(title: "Proje Veri Klasörünü Finder'da Aç", action: #selector(veriKlasorunuAc), keyEquivalent: "")
        veriOge.target = self
        uygMenu.addItem(veriOge)
        let logOge = NSMenuItem(title: "Sunucu Günlüğünü Aç", action: #selector(gunluguAc), keyEquivalent: "")
        logOge.target = self
        uygMenu.addItem(logOge)
        uygMenu.addItem(.separator())
        uygMenu.addItem(withTitle: "Parça Stüdyosu'ndan Çık", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")

        // 2) Düzen Menüsü (⌘C / ⌘V / ⌘X / ⌘A / ⌘Z kısayollarının WKWebView'da çalışması için zorunludur)
        let duzenOgesi = NSMenuItem()
        anaMenu.addItem(duzenOgesi)
        let duzenMenu = NSMenu(title: "Düzen")
        duzenOgesi.submenu = duzenMenu
        duzenMenu.addItem(withTitle: "Geri Al", action: Selector(("undo:")), keyEquivalent: "z")
        duzenMenu.addItem(withTitle: "Yinele", action: Selector(("redo:")), keyEquivalent: "Z")
        duzenMenu.addItem(.separator())
        duzenMenu.addItem(withTitle: "Kes", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        duzenMenu.addItem(withTitle: "Kopyala", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        duzenMenu.addItem(withTitle: "Yapıştır", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        duzenMenu.addItem(withTitle: "Tümünü Seç", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")

        // 3) Görünüm Menüsü
        let gorunumOgesi = NSMenuItem()
        anaMenu.addItem(gorunumOgesi)
        let gorunumMenu = NSMenu(title: "Görünüm")
        gorunumOgesi.submenu = gorunumMenu
        let yenileOge = NSMenuItem(title: "Sayfayı Yenile", action: #selector(sayfayiYenile), keyEquivalent: "r")
        yenileOge.target = self
        gorunumMenu.addItem(yenileOge)

        // 4) Pencere Menüsü
        let pencereOgesi = NSMenuItem()
        anaMenu.addItem(pencereOgesi)
        let pencereMenu = NSMenu(title: "Pencere")
        pencereOgesi.submenu = pencereMenu
        pencereMenu.addItem(withTitle: "Simge Durumuna Küçült", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        pencereMenu.addItem(withTitle: "Büyüt", action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")

        NSApp.mainMenu = anaMenu
    }

    @objc private func aiAyarlariniAc() {
        webView.evaluateJavaScript("document.getElementById('btn-ayarlar')?.click();", completionHandler: nil)
    }

    @objc private func veriKlasorunuAc() {
        NSWorkspace.shared.open(veriDizini)
    }

    @objc private func gunluguAc() {
        NSWorkspace.shared.activateFileViewerSelecting([gunlukDosyasi])
    }

    @objc private func sayfayiYenile() {
        webView.reload()
    }

    // MARK: - WKUIDelegate (Fotoğraf seçme, Alert ve Confirm pencereleri)

    func webView(
        _ webView: WKWebView,
        runOpenPanelWith parameters: WKOpenPanelParameters,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping ([URL]?) -> Void
    ) {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.prompt = "Seç"
        panel.beginSheetModal(for: pencere) { yanit in
            completionHandler(yanit == .OK ? panel.urls : nil)
        }
    }

    func webView(
        _ webView: WKWebView,
        runJavaScriptAlertPanelWithMessage message: String,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping () -> Void
    ) {
        let uyari = NSAlert()
        uyari.messageText = "Parça Stüdyosu"
        uyari.informativeText = message
        uyari.addButton(withTitle: "Tamam")
        uyari.beginSheetModal(for: pencere) { _ in completionHandler() }
    }

    func webView(
        _ webView: WKWebView,
        runJavaScriptConfirmPanelWithMessage message: String,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping (Bool) -> Void
    ) {
        let onay = NSAlert()
        onay.messageText = "Onay"
        onay.informativeText = message
        onay.addButton(withTitle: "Evet")
        onay.addButton(withTitle: "Vazgeç")
        onay.beginSheetModal(for: pencere) { yanit in
            completionHandler(yanit == .alertFirstButtonReturn)
        }
    }

    // MARK: - WKNavigationDelegate & WKDownloadDelegate (STL / STEP / ZIP İndirme)

    func webView(
        _ webView: WKWebView,
        decidePolicyFor navigationAction: WKNavigationAction,
        preferences: WKWebpagePreferences,
        decisionHandler: @escaping (WKNavigationActionPolicy, WKWebpagePreferences) -> Void
    ) {
        if navigationAction.shouldPerformDownload {
            decisionHandler(.download, preferences)
            return
        }
        if let url = navigationAction.request.url,
           url.path.contains("/disa-aktar/indir/") || url.path.hasSuffix("/disa-aktar/zip") {
            decisionHandler(.download, preferences)
            return
        }
        decisionHandler(.allow, preferences)
    }

    func webView(
        _ webView: WKWebView,
        decidePolicyFor navigationResponse: WKNavigationResponse,
        decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void
    ) {
        if let http = navigationResponse.response as? HTTPURLResponse,
           let disp = http.value(forHTTPHeaderField: "Content-Disposition"),
           disp.lowercased().contains("attachment") {
            decisionHandler(.download)
            return
        }
        if !navigationResponse.canShowMIMEType {
            decisionHandler(.download)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }

    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        download.delegate = self
    }

    func download(
        _ download: WKDownload,
        decideDestinationUsing response: URLResponse,
        suggestedFilename: String,
        completionHandler: @escaping (URL?) -> Void
    ) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = suggestedFilename
        panel.canCreateDirectories = true
        panel.prompt = "Kaydet"
        if let indirilenler = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first {
            panel.directoryURL = indirilenler
        }
        panel.beginSheetModal(for: pencere) { [weak self] yanit in
            guard yanit == .OK, let hedef = panel.url else {
                completionHandler(nil)
                return
            }
            try? FileManager.default.removeItem(at: hedef)
            self?.bekleyenKayitYollari[ObjectIdentifier(download)] = hedef
            completionHandler(hedef)
        }
    }

    func downloadDidFinish(_ download: WKDownload) {
        if let hedef = bekleyenKayitYollari.removeValue(forKey: ObjectIdentifier(download)) {
            NSWorkspace.shared.activateFileViewerSelecting([hedef])
        }
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        bekleyenKayitYollari.removeValue(forKey: ObjectIdentifier(download))
        let uyari = NSAlert()
        uyari.messageText = "Dosya indirilemedi"
        uyari.informativeText = error.localizedDescription
        uyari.runModal()
    }
}

let app = NSApplication.shared
let delege = UygulamaYoneticisi()
app.delegate = delege
app.run()
