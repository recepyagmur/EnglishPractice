# English Practice — telefon (Android, internetsiz)

Bilgisayardaki uygulamanın **yapay zekâ gerektirmeyen** bölümleri telefonda, bilgisayar kapalıyken ve internetsiz
çalışır: Dersler (+ 📌 özetler, ders tekrarı), Kelime Çalış (seviye listeleri, En sık 3000), Kelime Defteri,
Kalıplar, Kendini Test Et (YDS) ve sözlük. Konuşma, öğretmen, senaryolar, yazma değerlendirmesi, "kendi cümleni
kur" kontrolleri ve seviye sınavları bilgisayarın yapay zekâsını ister; telefonda görünmezler.

## Nasıl çalışır

- **Aynı kod:** sayfa bilgisayardakinin aynısıdır (`app/frontend/`). Sayfanın `/api/…` istekleri sunucuya gitmez;
  tarayıcının içinde çalışan Python (**Pyodide**) bilgisayardaki **aynı** FastAPI uçlarıyla cevaplar
  (`app/backend/core_routes.py`). Ders ilerlemesi, tekrar takvimi, SM-2, test puanlama telefonda ve bilgisayarda
  birebir aynı kodla hesaplanır.
- **Veri:** telefonun tarayıcısında (IndexedDB) `app.db` olarak durur — bilgisayardaki `data/app.db` ile aynı biçim.
  Değişiklikten kısa süre sonra ve uygulama arka plana geçince kaydedilir.
- **İnternetsiz:** ilk açılışta her şey (~30 MB: Python, içerik, sözlük) servis çalışanıyla (`sw.js`) telefona
  iner; sonra internet gerekmez. Yeni sürüm yayınlanınca bir sonraki açılışta kendiliğinden alınır.
- **Ses:** "Dinle" alıştırmalarını telefonun kendi İngilizce sesi okur (Android: Google konuşma servisi).

## Dosyalar

| Dosya | Ne |
|---|---|
| `boot.js` | Pyodide'i açar, uygulamayı (`app-bundle.zip`) ve sözlüğü yükler, veriyi IndexedDB'ye bağlar; `fetch`'i sarar: `/api/` → Python |
| `py/ep_mobile.py` | Python tarafı: yapay zekâ modülleri yerine vekiller, FastAPI'yi iş parçacığısız çalıştırma, `core_routes` + telefonun `/api/health`'i, istek işleyici |
| `phone.js` | Sayfanın betiklerinden sonra: menü (6 bölüm, kısa adlar), telefonda olmayan ayarlar gizli **ve devre dışı** (kaydedilmez), sesli okuma telefonun sesiyle |
| `mobile.css` | Altta sekme çubuğu, parmağa göre büyük düğmeler; yalnız `html.phone` iken |
| `sw.js` | Servis çalışanı (sürüm ve dosya listesini derleme betiği doldurur) |
| `manifest.webmanifest` | "Ana ekrana ekle" için ad ve simgeler |

Paylaşılan sayfalarda telefona özgü küçük koşullar `window.EP_MOBILE` ile: `lessons.js`, `words.js`,
`patterns.js`, `vocab.js`.

## Derleme ve deneme

```bash
runtime\python\python.exe dev\tools\build_mobile.py         # → build/mobile (Pyodide indirmesi build/.cache'te)
runtime\python\python.exe dev\tools\serve_mobile.py 8190    # http://127.0.0.1:8190/
runtime\python\python.exe dev\tests\mobile_offline_test.py  # görünmez Edge: ilk açılış + internetsiz açılış
```

Yerel denemede Windows'un `python -m http.server`'ı `.mjs`'i yanlış türle gönderir: `serve_mobile.py` kullan.
Claude'un tarayıcı paneli servis çalışanına izin vermez; internetsiz denemeyi `mobile_offline_test.py` yapar.

Pyodide sürümü `build_mobile.py`'de (`PYODIDE_VERSION`); Python 3.14, FastAPI 0.136, pydantic 2.12 ile gelir
(bilgisayarda 3.12 / 0.142 / 2.13 — `core_routes.py` ikisinde de çalışır, testlerle doğrulanır).
