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

## Android uygulaması (APK)

`android/` küçük bir Android projesi (Java, tek ekran): bu klasörden derlenen uygulamanın tamamı APK'nın içinde
(`assets/www`, derleme betiği kopyalar) ve bir WebView'de APK'nın kendi dosyalarından açılır
(`https://appassets.androidplatform.net/assets/www/`; `.mjs`/`.wasm` türleri `MainActivity`'deki dosya işleyicide).
İnternet gerekmez, servis çalışanı kullanılmaz. WebView'de olmayanlar `window.EPAndroid` ile gelir: Drive izni
telefonun Google hesabından (Google Identity `AuthorizationClient`; bir kez onaylanınca sessiz), İngilizce ses
(Android TextToSpeech), bağlantıyı tarayıcıda açma, sürüm. Yeni sürüm: GitHub Releases'te `android-v<sürüm>`
etiketli APK (uygulama günde bir bakar, üstte haber verir).

```bash
runtime\python\python.exe dev\tools\build_android.py                  # deneme APK'sı (build/EnglishPractice-debug.apk)
runtime\python\python.exe dev\tools\build_android.py --release 1.0.1  # imzalı yayın APK'sı
runtime\python\python.exe dev\tests\android_test.py                   # öykünücüde / USB'li telefonda
```

İmza anahtarı depoda DEĞİL: `../english_app-imza/signing.properties` (ya da `EP_SIGNING`). Kaybolursa yeni APK
eskisinin üzerine kurulamaz. Google Cloud'da Android OAuth istemcisi bu anahtarın SHA-1'i ve paket adıyla
(`io.github.recepyagmur.englishpractice`) kayıtlı olmalı; yoksa Drive izni "DEVELOPER_ERROR" verir. Deneme APK'sı
(debug) yalnız testler için: WebView hata ayıklaması açık, `driveTest` ile sahte Drive'a bağlanır.

## Eşitleme (Google Drive)

Telefonun diskinde Drive klasörü yok ve Google izni (`drive.file`) yalnız uygulamanın **kendi oluşturduğu**
dosyaları kapsar. Bu yüzden telefon Drive'da kendi klasörünü (`EnglishPractice-Sync`) açar ve bilgisayarların üç
eşitleme dosyasını (`app.db`, `sync.json`, `lock.json`) orada **kendisi** oluşturur. Bilgisayar bu klasörü kendi
klasörünün yanında görünce ona geçer (`sync.py`: `move_to_phone_folder`) ve o dosyaları hep **yerinde** yeniden
yazar: dosya kimlikleri değişmez, telefon onları görmeye devam eder.

Bir tur (`drive.js` → `ep_mobile.sync_round`): `sync.json`'ı (gerekirse `app.db`'yi) indir, bellekteki `/cloud`
klasörüne koy, bilgisayarların eşitleme kodunu (`sync.sync_now`) onun üzerinde çalıştır, değişen dosyaları yükle
(önce `app.db`, sonra `sync.json`). Veri değiştiyse sayfa yenilenir. İlk buluşmada bilgisayarın verisi esas alınır
(iki taraf: `move_to_phone_folder` ve `_meet_computer`). Google oturumu `localStorage`'da bir saat tutulur; dolunca
bir dokunuş ister (Google penceresi kullanıcı dokunmadan açılamaz). Deneme: `dev/tests/mobile_sync_test.py`
(sahte Drive, görünmez Edge, iki bilgisayar).

## Dosyalar

| Dosya | Ne |
|---|---|
| `boot.js` | Pyodide'i açar, uygulamayı (`app-bundle.zip`) ve sözlüğü yükler, veriyi IndexedDB'ye bağlar; `fetch`'i sarar: `/api/` → Python |
| `py/ep_mobile.py` | Python tarafı: yapay zekâ modülleri yerine vekiller, FastAPI'yi iş parçacığısız çalıştırma, `core_routes` + telefonun `/api/health`'i, istek işleyici |
| `drive.js` | Google oturumu (Identity Services), Drive klasörü ve dosyaları, eşitleme turu ve ne zaman yapılacağı |
| `phone.js` | Sayfanın betiklerinden sonra: menü (6 bölüm, kısa adlar), telefonda olmayan ayarlar gizli **ve devre dışı** (kaydedilmez), sesli okuma telefonun sesiyle, eşitleme bölümü ve "dokun" çubuğu |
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
runtime\python\python.exe dev\tests\mobile_sync_test.py     # sahte Drive + iki bilgisayar: eşitleme (kendi sunucusunu açar)
runtime\python\python.exe dev\tools\publish_mobile.py       # derle ve GitHub Pages'e (gh-pages dalı) gönder
```

Yerel denemede Windows'un `python -m http.server`'ı `.mjs`'i yanlış türle gönderir: `serve_mobile.py` kullan.
Claude'un tarayıcı paneli servis çalışanına izin vermez; internetsiz denemeyi `mobile_offline_test.py` yapar.

Pyodide sürümü `build_mobile.py`'de (`PYODIDE_VERSION`); Python 3.14, FastAPI 0.136, pydantic 2.12 ile gelir
(bilgisayarda 3.12 / 0.142 / 2.13 — `core_routes.py` ikisinde de çalışır, testlerle doğrulanır).
