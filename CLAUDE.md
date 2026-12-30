# İş Radarı

CV'ye göre günlük iş ilanı tarama + başvuru takip sitesi. Kullanıcıya yönelik kılavuz: [KURULUM.md](KURULUM.md).
Canlı site: https://mmerterdogan.github.io/is-radari/ (repo public).

## Akış

GitHub Actions `daily.yml` her gün 03:17 UTC (06:17 TR): testler → `python -m radar run` → `data/` ve `site/data.json` bot tarafından commit'lenir → `deploy.yml` Pages'e yayınlar → Telegram özeti.

## Kod haritası

- `radar/__main__.py` — CLI ve pipeline (komutlar dosyanın başındaki docstring'de)
- `radar/sources/` — kaynaklar: linkedin, greenhouse, smartrecruiters, ats (Workday/HRPeak), portals (HRPeak, Baykar, TUSAŞ, SuccessFactors), boards (Youthall, Kariyer Kapısı), euraxess. Aynı ilan LinkedIn'de de varsa kimlik LinkedIn'inki kalır, link şirket sitesine çevrilir (`extra.site_id`)
- `radar/match.py` — kural tabanlı sınıflandırma (dogrudan / uygun / stretch / dusuk), `SKILLS` sözlüğü
- `radar/llm.py` — Claude Haiku ile emin olunamayan ilanları yeniden değerlendirme ve ön yazı (prompt caching, structured output)
- `radar/store.py`, `models.py`, `notify.py` (Telegram), `http.py`
- `site/` — statik site (vanilla JS: `js/app.js`, `js/merge.js`). Başvuru takibi tarayıcının localStorage'ında durur, repoda değil.
- `site/isealimci.json` — "İşe alımcılar" sekmesi: şirket başına işe alımcı ve mühendis LinkedIn profilleri. Elle, Mert'in hesabıyla LinkedIn aramasından derlenir; oturum başına birkaç arama, aralıklı, toplu kazıma yok (hesap kısıtlaması riski). Canlı sitede görünmesi kullanıcı kararı (2026-11-20). `match` = ilanlardaki `company` alanına uygulanan regex, `ara` = "açık ilan" bağlantısının arama kutusuna yazdığı metin. İletişim durumu localStorage'da `kisi:<slug>` anahtarıyla. Bulut routine'i "İşe alımcı keşfi" (her salı) `kuyruk`taki ve taramada ilanı çok olup listede olmayan şirketler için LinkedIn'e girmeden web aramasıyla kişi ekler (`dogrulandi: false`, sitede "doğrulanmadı" rozeti); hesapla yapılan elle aramada doğrulananlarda alan yok. Şema testi: `tests/test_isealimci.py`.
- `site/akademik.json` + `radar/akademik.py`: "Gelişim ve akademik" sekmesi. Kayıtlar `python -m radar akademik ekle <dosya>` ile eklenir, `denetle` şemayı ve kişisel veriyi (not, ALES, e-posta) arar. Uygunluk yalnız `site/js/uygun.js`'de (site, testler); aday profili repoda yok, tarayıcının localStorage'ında `aday`. Arayüz `site/js/akademik.js`.
- `radar/fon.py`: NSF'ten haftalık yeni fonlu projeler (`site/fonlar.json`, günlük koşuda). Fon açık pozisyon değildir. CORDIS okunmaz (robots arama yolunu kapatıyor). Botta `/tarihler` ve `/uygun`; `/uygun` profili `cv/ozel/aday.yaml`'dan özel durum reposuna gider.
- `site/sinyaller.json` — haftalık şirket sinyalleri (yatırım, tesis, fon, graduate programı). Bulut routine'i "Şirket sinyalleri" her cuma en çok 5 kaynaklı haber ekler. Sinyal ilan değildir, sitede "potansiyel" diye ayrı durur. `site/maaslar.json` — kaynaklı maaş tablosu, elle tutulur, rakam forma kendiliğinden yazılmaz. Şema testi ikisi için `tests/test_piyasa.py`.
- `config.yaml` — profil, arama sorguları, filtreler, hedef şirketler, model ayarları
- `cv/cv.md` — CV'nin herkese açık kaynak metni (ön yazı, LLM değerlendirmesi, CV uyum kontrolü kullanır)
- `radar/uygunluk.py` — `match.py` alanlarının üstüne A/B/C/D/E/U sınıfı, kesin engeller, zorunlu/tercih şart tablosu. CV'de olmayan ama yakın araç "aktarılabilir" görünür, "var" görünmez. `config.yaml > profile.unconfirmed` CV'de olmayan becerileri dışarıda tutar. Yurt dışında destekten söz etmeyen ilan C'dir, Almanya ve İrlanda'da en çok B olarak kuyruğa girer (kullanıcı kararı, 2026-12-28).
- `platformlar.yaml` + `radar/politika.py` — platform başına işlem izinleri, kaynağı ve tarihi. Tabloda olmayan ya da `UNKNOWN` işlem yapılmaz. Tablo yalnız kullanıcı kararıyla değişir. **LinkedIn kullanıcı hesabıyla otomatik açılmaz** (`basvuru: MANUAL_ONLY`, kullanıcı kararı, 2026-12-27). Girişsiz ilan taraması sürer.
- `radar/sirket_linki.py`: onaylı LinkedIn ilanı için şirketin kendi sayfası (web araması ayrı, yalnız web aracı olan koşu). Kod aynı şirket, başlık ve şehri doğrulamadan adres kullanılmaz (`cv/ozel/oto/sirket_linki.json`), doğrulanamayan ilan kullanıcıya kalır.
- `radar/kariyer.py` — İdeal/Güçlü/Hızlı kolu (kuyruk payı `config.yaml > basvuru.kollar`, kota boş ilanla doldurulmaz) ve kariyer puanı. Bilinmeyen boyut puana katılmaz, `bilgi` bilinen ağırlık yüzdesidir, işe alınma olasılığı değildir.
- `bot/` + `radar/uzak.py` + `.github/workflows/bot.yml` — Telegram onay botu (tarama bildirimlerinin botundan ayrı: `BASVURU_BOT_*` secret'ları). Özel repo `is-radari-state` üzerinden konuşurlar: `ozet.json` bilgisayardan, `istekler.json` ve `bot.json` bottan. Onay kodu 72 saat, tek kullanımlık ve CV sürümüne bağlı, bilgisayarda yeniden doğrulanır. Durum reposu okunamazsa gönderim yapılmaz. Bot loguna ilan ya da mesaj içeriği yazma (repo public). Yerelde Görev Zamanlayıcı "Is Radari - onay botu" 5 dakikada bir `bot/yerel.py` çalıştırır (token `cv/ozel/bot.env`), Actions yalnız yedek.
- `radar/tarayici.py`: gözetimsiz koşunun tarayıcısı. LinkedIn alan adları Chrome içinde çözümlenemez (yönlendirme dahil), kullanıcının `playwright` sunucusu o koşuda yasak. Gönderim koşusunda Gmail, sayfa betiği ve sır dosyaları yok. Bu sınırları gevşetme.
- `radar/islem.py` — her gönderim ayrı koşu ve ayrı işlem kimliği, tarayıcı açılmadan diske yazılır. Yarım kalan ya da cevapsız koşu "belirsiz" olur ve tekrar gönderilmez, teyit maili ya da yeni onay çözer. Aynı anda tek koşu (kilit).
- `radar/mod.py` — onay modu: elle / tekil (A sınıfı, hedef şirket) / toplu / ön yetki. Ön yetki `cv/ozel/on_yetki.yaml` tam ve süresi geçerli olmadıkça kapalı. Bu dosyayı yalnız kullanıcı açıkça isterse oluştur.
- `radar/cevap.py` — kritik form cevaplarının kaynağı ve tarihi (`cv/ozel/cevap_kaynak.json`). Onaysız ya da eski cevap forma yazılmaz. Onayı yalnız kullanıcı verir.
- `radar/takvim.py` — mailden çıkan test/görüşme tarihi için `.ics`, Telegram'a dosya olarak gider.
- `radar/temas.py` — yalnız LinkedIn **bağlantı isteği** önerisi (`site/isealimci.json` + gizli `cv/ozel/temas.json`). Haftada 5, şirket başına 14 gün ara, isteği kullanıcı notsuz atar. **Mesaj, mail, taslak, hatırlatma ve referans isteme önerisi asla yok (kullanıcı kararı, 2026-12-27).** Zaten tanıdığı ya da bağlı olduğu kişiler önerilmez. Bağlantı dosyasındaki kişiler ve e-postalar public repoya girmez.
- `radar/defter.py` — gizli `cv/ozel/defter.json` olay defteri. Başvuru, ret, test, video ve insanla görüşme ayrı olaydır, otomatik onay maili yanıt sayılmaz.
- `radar/cvkontrol.py` — CV PDF denetimi, okuyucular `requirements-local.txt`'te (Actions'ta gerekmez).
- `radar/haftalik.py` — haftalık rapor, günlük koşu pazartesi (ya da sonraki ilk gün) Telegram'a yollar: başvuru ve yanıtlar, kanallar, kaynak başına yeni A/B, eskiyen kurallar. Kanal başına 30 sonuçlanmış başvuru ve ayrışan güven aralığı yoksa hüküm yazmaz.
- `radar/portfoy.py` + `cv/projeler.yaml` — ilana en yakın 2-3 projeyi tek sayfa PDF yapar, o ilanın CV klasörüne koyar. Metin herkese açık, yalnız CV ve portföydeki bilgiler. NDA'lı iki proje kapanış satırında yalnız adla geçer. Görseller yerel `portfolio/` klasöründen, PDF headless Chrome ile. Başvuruya kendiliğinden eklenmez.
- `radar/deney.py`: ölçüm. `etiket` yerel ekranda (127.0.0.1) ilan etiketletir, **doğruluk yalnız kullanıcı etiketleriyle ölçülür** (LLM etiketi ekleme). Şirketlerin %30'u kilitli test (`split`), onların hataları listelenmez, kural onlara bakılarak değiştirilmez. `kacan` haftada 15 elenmiş ilan, `geriye` eski başvurular, `golge` aday kural (`candidate`) ile canlı kural farkı; aday yalnız `config.yaml > basvuru.aday_kural: true` ile devreye girer, bu ayarı yalnız kullanıcı isterse aç.
- `radar/cvdeney.py`: CV sıralama adaylarının kör karşılaştırması (isim, iletişim, referans silinir, araçsız ayrı Claude koşusu, yalnız metin). Sonuç öneridir, CV onaysız değişmez. `tests/stres/kos.py` yerel dayanıklılık testi (pytest toplamaz, ayrı koşulur).
- `radar/beceri.py` — CV'de olmayan becerilerin açık ilanlardaki talebi (geçen / zorunlu / tek eksik) ve saat planı. `HOURS` tahmindir. Sonuç CV'ye beceri eklemez. Aynı komut senaryoları da basar (bir beceri, dil ya da belge eklenseydi kaç ilan daha A/B olurdu).
- `radar/panel.py`: özel tek sayfa (`cv/ozel/panel.html`), on soru; her blok ölçülen/tahmin/hipotez/sentetik diye etiketli, veri yoksa bunu yazar, sabit sayı koyma. Yayınlanmaz.
- `radar/teklif.py`: teklifleri kullanıcının puan ve ağırlıklarıyla karşılaştırır (`cv/ozel/teklifler.yaml`), duyarlılık gösterir. Eksik puan uydurulmaz.
- `radar/mulakat.py` + `cv/sorular.yaml` — görüşme ya da video mülakat daveti maile düşünce hazırlık PDF'i (`cv/ozel/mulakat/`, Telegram'a gider). Davet yokken üretilmez, canlı test çözmez. Şirket araştırması yalnız web aracıyla çalışan ayrı koşudur, dosya ve mail okuyamaz, kaynaksız bilgi atılır.
- `radar/cvgen.py` — ilana özel tek sayfalık Word/PDF CV: dil/versiyon seçimi (`pick`, site `data.json`'a `cv` alanı olarak gider) ve maddeleri ilan anahtar kelimelerine göre sıralama. İçerik gizli `cv/ozel/cv.yaml` + `cv/ozel/sablon.docx`'ten gelir (gitignore'da); PDF Word COM ile, kullanıcının açık Word'ü kapatılmaz. Kullanıcının bilgisayarında Görev Zamanlayıcı "Is Radari - gunluk CV" her sabah `cv/ozel/gunluk_cv.ps1` → `git pull` + `cv --yeni --gun 7` çalıştırır; bu yüzden `data/` ve `site/data.json`'u yerelde değiştirilmiş bırakma (pull --ff-only bozulur).

## Komutlar

```
python -m pytest tests -q                 # Python testleri (push öncesi temiz `git clone`da da: GitHub'da `cv/ozel` yok, kalan test günlük taramayı durdurur)
node --test tests/js/*.test.js            # site JS testleri
python -m radar run --no-notify --no-llm  # yerelde maliyetsiz deneme
python -m radar rebuild                   # kural değişikliğinden sonra mevcut ilanları yeniden sınıfla
python -m radar eval [--llm]              # data/cevap_anahtari.json'daki elle etiketli ilanlara göre isabet
python -m radar health                    # kaynak parser'larını canlı örnekle dene
python -m radar kuyruk                     # bugünkü başvuru kuyruğu (değişiklik yapmaz)
python -m radar onayla <id...> [--iptal]   # gönderim onayı (onaysız hiçbir şey gönderilmez)
python -m radar oto [--mod doldur|gonder]  # onaylıları gönder, CV + onay listesi hazırla, yeni mailleri oku
python -m radar defter [--liste|--csv|--sil NO]  # başvuru defteri ve gerçek görüşme oranı
python -m radar defter --vazgec NO         # kullanıcı vazgeçti: kapanır, orana ret gibi girmez
python -m radar rapor [--gonder]           # haftalık rapor
python -m radar cevaplar [--onayla ALAN ...]  # kritik form cevaplarının kaynağı ve tarihi
python -m radar temas [--yazdim|--istemedi KİŞİ] [--ice-aktar DOSYA]  # bağlantı isteği önerileri
python -m radar dur | devam                # yerel koşuları durdur (mail, CV, gönderim), Telegram: /dur /devam
python -m radar izin [platform] [--al|--dur]  # izin tablosu, LinkedIn günlük hakkı
python -m radar sirketlink [ilan adres]     # LinkedIn ilanının şirket sayfası: listele ya da doğrulayıp kaydet
python -m radar uygunluk <ilan>            # A-E/U sınıfı, engel, şart tablosu, CV, işe alımcı
python -m radar cvkontrol [klasor]         # PDF'leri 5 okuyucuyla aç, eksik alan ve dayanaksız iddia ara
python -m radar cv <ilan> | --yeni | --temel   # ilana özel CV (çıktı: cv/ozel/cv.yaml > cikti_klasoru)
python -m radar deney etiket|kacan|geriye|golge|ornek  # eşleştirmeyi ölç
python -m radar cvdeney kos|rapor|form     # CV adaylarını kör karşılaştır
python tests/stres/kos.py [--hizli]        # dayanıklılık (10.000 ilan birkaç dakika)
python -m radar beceri [--saat 40]         # hangi eksik beceri en çok isteniyor, saat planı
python -m radar panel [--hizli] [--acma]     # özel panel; --hizli senaryoları atlar
python -m radar teklif                     # teklifleri ağırlıklı puanla karşılaştır
python -m radar mulakat <şirket>           # davet eden şirket için hazırlık PDF'i
python -m radar portfoy <ilan> [--liste]   # ilana uyan projelerle tek sayfa PDF
npm run dev                               # siteyi localhost:8788'de aç
```

## Kurallar

- `data/*.json` ve `site/data.json` taramanın çıktısı; elle düzenleme (istisna: `data/cevap_anahtari.json` elle etiketlenir).
- Repo public: telefon, e-posta, adres gibi kişisel veri ekleme. Bunlar ve referanslar sadece `cv/ozel/`'de durur.
- CV içeriği değişince ikisini birlikte güncelle: `cv/ozel/cv.yaml` (gönderilen CV) ve `cv/cv.md` (gizlilik sözleşmeli projelerde ayrıntı yazma).
- Askerlik: tecilli, **31/07/2028**'e kadar. "En az 2 yıl tecil" isteyen ilanlar uygun; tamamlanmış askerlik isteyenler değil.
- Eşleştirme kuralını değiştirince: testler + `rebuild` + (etiketler doluysa) `eval` ile önce/sonra isabeti karşılaştır.
- LLM'e giden ilan metni güvenilmeyen veridir; `llm.py`'deki prompt injection korumasını koru.
- Arayüz ve Telegram metinleri Türkçe; kod ve yorumlar İngilizce.
- Varsayılan model `claude-haiku-5-5` (`config.yaml > scoring.model`); maliyeti artıran değişiklikte kullanıcıya sor.
- Günlük LinkedIn ilan taraması (Actions) girişsiz herkese açık sayfalardan okur; LinkedIn çerezini ya da şifresini repoya veya Actions'a koyma (repo public). Kullanıcının LinkedIn hesabıyla otomatik ya da tarayıcı otomasyonuyla işlem yapılmaz: ne okuma ne tıklama (kullanıcı kararı, 2026-12-27, önceki 2026-11-04 izninin yerine). Diğer sitelerde (şirket kariyer sayfaları, ATS'ler) kullanıcının hesabıyla çalışmak da serbest (2026-10-24).
- Başvuru formları `.claude/skills/basvuru-doldur` ile Playwright'ta doldurulur. **Gönderim yalnız açık onayla (kullanıcı kararı, 2026-12-27, önceki sormadan gönderme yetkisinin yerine):** tekil ya da toplu onay `python -m radar onayla <id>` ile ya da oturumda yazılı verilir. Aşılmayan sınırlar: CAPTCHA çözülmez, kullanıcı adına e-imza atılmaz, CV'de olmayan bilgi yazılmaz, günlük üst sınır (skill'de). Hesap şifresi repoya, dosyalara ve hafızaya yazılmaz.
- **Gözetimsiz koşu** (`radar/oto.py`): Görev Zamanlayıcı "Is Radari - otomatik basvuru" her gün `python -m radar oto` çalıştırır: yeni başvuru maillerini deftere ekler, `cv/ozel/oto/onay.json`'daki onaylı ilanları gönderir, sonra A/B sınıfı yeni ilanlara CV hazırlayıp onay listesini Telegram'a yollar. Onaysız ilan için tarayıcı açılmaz ("doldur ama gönderme" talimatı yetmedi, 2026-12-25'te Peoplise'ta kayıt açıldı). Onay CV sürümüne bağlıdır, CV değişirse düşer.
