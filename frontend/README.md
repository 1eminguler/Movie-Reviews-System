# Movie Reviews: Frontend

Movie Reviews sinema portalının web arayüzü. Canlı sürüm: **https://1eminguler.github.io/Movie-Reviews-System/**

Projenin genel tanıtımı, mimarisi ve ekibi için [kök README](../README.md)'ye bakın.

<p align="center">
  <img src="../docs/images/yorumlar.jpg" alt="Film sayfasında yorumlar ve izleyici duygusu özeti" width="820">
</p>

## İçindekiler

- [Teknolojiler](#teknolojiler)
- [Kurulum](#kurulum)
- [Komutlar](#komutlar)
- [Ortam değişkenleri](#ortam-değişkenleri)
- [Demo modu](#demo-modu)
- [Sayfalar](#sayfalar)
- [Klasör yapısı](#klasör-yapısı)
- [Testler](#testler)
- [Yayın](#yayın)

## Teknolojiler

| Alan | Kullanılan |
|---|---|
| Arayüz | React 19, TypeScript |
| Derleme | Vite |
| Yönlendirme | React Router 7 (sayfalar ayrı parçalara bölünerek gerektiğinde yüklenir) |
| Sunucu verisi | TanStack Query, Axios |
| Stil | Tailwind CSS 4, Fraunces ve Geist yazı tipleri |
| Animasyon | Motion, Web Animations API |
| Demo verisi | MSW (Mock Service Worker) |
| Test ve lint | Playwright, oxlint |

## Kurulum

Gereksinim: **Node.js** (LTS sürümü).

```bash
cd frontend
npm ci
copy .env.example .env         # macOS / Linux: cp .env.example .env
npm run dev
```

Uygulama `http://localhost:5173` adresinde açılır. Gerçek veriyle çalışmak için backend'in `VITE_API_URL` adresinde açık olması gerekir (kurulumu: [kök README](../README.md#2-backend)). Backend yoksa [demo modunu](#demo-modu) kullanın.

## Komutlar

| Komut | Ne yapar |
|---|---|
| `npm run dev` | Geliştirme sunucusunu başlatır (anlık yenileme ile) |
| `npm run build` | TypeScript denetimi (`tsc -b`) ve üretim derlemesi; çıktı `dist/` klasörüne yazılır |
| `npm run preview` | `dist/` klasöründeki derlemeyi yerelde sunar |
| `npm run lint` | oxlint ile kod denetimi |
| `npm run test:e2e` | Playwright uçtan uca testleri (bkz. [Testler](#testler)) |

## Ortam değişkenleri

`VITE_API_URL` ve `VITE_USE_MOCK` değerleri `frontend/.env` dosyasından okunur; şablon [`.env.example`](.env.example) dosyasındadır. Bu değerler derleme anında koda gömülür ve tarayıcıda görülebilir, bu yüzden buraya gizli bilgi yazılmaz.

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `VITE_API_URL` | `http://localhost:8000` | Backend API adresi |
| `VITE_USE_MOCK` | `false` | `true` olursa backend yerine tarayıcı içindeki demo verisi kullanılır |
| `VITE_BASE_PATH` | `/` | Sitenin yayınlandığı alt yol (GitHub Pages derlemesinde `/Movie-Reviews-System/`). `vite.config.ts` bunu `.env`'den değil, komutun çalıştığı ortamdan okur; yerelde genellikle değiştirmeye gerek yoktur. |

## Demo modu

`VITE_USE_MOCK=true` ile uygulama hiçbir sunucuya bağlanmaz: API istekleri tarayıcıda MSW tarafından karşılanır ve [`src/mocks/demo-data.json`](src/mocks/demo-data.json) içindeki örnek filmler, kullanıcılar ve yorumlar kullanılır.

- Kayıt, giriş, yorum, profil ve liste işlemlerinin tamamı çalışır. Hazır demo hesabı: kullanıcı adı `demo`, parola `demo1234`.
- Yapılan değişiklikler tarayıcının `localStorage` alanında tutulur, bu yüzden sayfa yenilenince kaybolmaz.
- Gerçek bir model çalışmaz: yeni yorumlara birkaç saniye sonra puana göre bir duygu etiketi verilir (4-5 olumlu, 3 nötr, 1-2 olumsuz); böylece arka plandaki analiz taklit edilir.
- Alt bilgide ve giriş sayfasında bunun bir demo olduğunu belirten kısa bir not görünür.

Uçtan uca testler de bu modda çalışır.

## Sayfalar

| Yol | Sayfa | Giriş gerekir mi? |
|---|---|---|
| `/` | Ana sayfa: haftanın seçkileri, en iyi filmler, yorumlardan seçmeler | Hayır |
| `/movies` | Film listesi: arama, filtreler, sıralama, sayfalama | Hayır |
| `/movies/:id` | Film detayı, yorumlar, duygu özeti, yorum yazma | Yorum yazmak ve listeye eklemek için evet |
| `/u/:username` | Herkese açık kullanıcı profili | Hayır |
| `/lists/:id` | Liste sayfası (özel listeleri yalnızca sahibi görür) | Özel listeler için evet |
| `/login`, `/register` | Giriş ve kayıt | Yalnızca giriş yapmamış kullanıcılar |
| `/profile` | Kendi profilim, yorumlarım ve listelerim | Evet |
| `/settings/profile` | Profil düzenleme ve profil fotoğrafı | Evet |

Giriş gerektiren bir sayfaya oturum açmadan gidilirse giriş sayfasına yönlendirilir; giriş yapıldıktan sonra kullanıcı aynı sayfaya geri döner.

## Klasör yapısı

```
frontend/
├── e2e/                  # Playwright testleri
├── public/               # Statik dosyalar ve MSW service worker'ı
└── src/
    ├── api/              # Backend istekleri (Axios istemcisi, uç nokta fonksiyonları, hata dönüştürme)
    ├── auth/             # Oturum bağlamı, korumalı yollar
    ├── components/       # Sayfalarda kullanılan bileşenler (home, movies, reviews, lists, profile, layout, ui ...)
    ├── hooks/            # TanStack Query kancaları (filmler, yorumlar, profiller, listeler)
    ├── lib/              # Yardımcılar (biçimlendirme, haftalık seçki, animasyon ayarları)
    ├── mocks/            # Demo modu: MSW işleyicileri ve örnek veri
    ├── pages/            # Sayfa bileşenleri
    ├── config.ts         # Ortam değişkenlerinin okunduğu yer
    ├── router.tsx        # Yollar
    └── main.tsx          # Giriş noktası
```

## Testler

Uçtan uca testler Playwright ile yazılmıştır ve backend gerektirmez: komut, siteyi demo modunda derleyip `http://localhost:4174/Movie-Reviews-System/` adresinde açar ve testleri bu adrese karşı çalıştırır.

```bash
npx playwright install chromium   # yalnızca ilk seferde
npm run test:e2e
```

Testler ana sayfa, film listesi ve filtreler, film detayı, kayıt ve giriş, form doğrulamaları, yorumlar, profiller, listeler ve demo verisinin kalıcılığını kapsar. Başarısız bir çalışmanın raporu `playwright-report/` klasörüne yazılır (`npx playwright show-report` ile açılır).

GitHub Actions'ta [Frontend CI](../.github/workflows/frontend-ci.yml) her pull request'te şu adımları çalıştırır:

- **`check`:** `npm run lint`, `npm run build` ve demo modunda `npm run build`
- **`e2e`:** `npm run test:e2e`

## Yayın

`main` dalına `frontend/` altında bir değişiklik birleştiğinde [Frontend Pages](../.github/workflows/frontend-pages.yml) iş akışı:

1. Siteyi `VITE_USE_MOCK=false`, Render'daki backend adresi ve `VITE_BASE_PATH=/Movie-Reviews-System/` ile derler.
2. `dist/index.html` dosyasını `404.html` olarak kopyalar; böylece `/movies/34` gibi alt sayfalar doğrudan açıldığında ya da yenilendiğinde de çalışır.
3. Sonucu GitHub Pages'e yayınlar.

Yayın yalnızca depo sahibinin tetiklediği çalışmalarda yapılır; iş akışı **Actions** sekmesinden elle de başlatılabilir.

Backend Render'ın ücretsiz planında çalıştığı için uzun bir aradan sonraki ilk istek 40-60 saniye sürebilir. Bu durumda arayüz, ekranın altında "Waking up the server…" uyarısını kendiliğinden gösterir.
