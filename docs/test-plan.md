# Test Planı — EventHub Katkı Aracı

Dayanak: `docs/requirements.md` 

## 1. Amaç ve kapsam

Bu plan, aracın `docs/requirements.md` dosyasındaki tüm gereksinimleri karşıladığını
doğrulamak için izlenecek yaklaşımı tanımlar.

**Test edilecekler:** veri toplama, öğrenci eşleme, puanlama, rehberlik, Excel çıktısı,
gizlilik kuralları.

**Test edilmeyecekler:**
- GitHub ve Taiga'nın kendisi. Dış servislerin yanıtları sahte (mock) verilerle taklit edilir.
- Excel'in formül hesaplama motoru. Formüllerin doğru yazıldığı test edilir; Excel'in
  onları doğru hesapladığı varsayılır.
- Kapsam dışı (v1) özellikler: nitel değerlendirme, web arayüzü.
- Excel'in dosyayı nasıl gösterdiği. Dosyanın içeriği (değerler, sayfalar, renk
  skalası) test edilir.

## 2. Test seviyeleri

| Seviye | Ne test edilir? | Örnek |
|---|---|---|
| Birim | Tek bir fonksiyon, dış bağımlılık olmadan | Ad soyad sadeleştirme, not hesaplama |
| Entegrasyon | Birden fazla bileşenin birlikte çalışması | Taiga CSV'si okunup sayımların doğru çıkması |
| Sistem | Aracın uçtan uca çalışması | Uydurma veriyle Excel üretilip içeriğinin kontrolü |
| Kabul | Gerçek kullanım | Öğretim üyesinin gerçek veriyle çalıştırması (depo dışında, el ile) |

Birim, entegrasyon ve sistem testleri `pytest` ile otomatik çalışır ve her PR'da CI
tarafından koşturulur. Kabul testi gerçek öğrenci verisi gerektirdiği için depoda yer almaz.

## 3. Test tasarım teknikleri

| Teknik | Nerede kullanılır? | Örnek |
|---|---|---|
| Denklik sınıfı bölümleme | Girdinin türüne göre davranış değişen yerler | REQ-2.1: değer e-posta mı, kullanıcı adı mı, boş mu? |
| Sınır değer analizi | Aralık ve eşik içeren kurallar | REQ-1.3: başlangıç − 1 gün, başlangıç, bitiş, bitiş + 1 gün |
| Karar tablosu | Birden fazla koşulun birleştiği kurallar | REQ-3.5: öğrencinin puanı 0 mı × roldeki herkesin puanı 0 mı |
| Hata tahmini | Geçmiş hatalardan ve deneyimden çıkan durumlar | REQ-2.3: "İ/ı" harfleri, fazla boşluk, büyük harfli ad |

**Örnek: REQ-3.4 için sınır değerler** (hedef puan = 10 iken)

| Puan | Beklenen not | Neden |
|---|---|---|
| 0 | 0 | Alt sınır |
| 9,95 | 100 | Yuvarlama sınırı (99,5 → 100) |
| 9,94 | 99 | Yuvarlama sınırının hemen altı |
| 10 | 100 | Hedefe eşit |
| 15 | 100 | Hedefin üstü, 100 ile sınırlanır |

## 4. Test verisi

- Tüm test verisi uydurmadır ve `tests/data/` klasöründe durur (REQ-6.3).
- Öğrenci adları açıkça uydurma olduğu anlaşılacak şekilde seçilir
  (ör. "Test Öğrenci Bir").
- GitHub yanıtları, gerçek API çağrısı yapılmadan JSON dosyalarından okunur.

## 5. Giriş ve çıkış kriterleri

**Bir özelliğin testine başlamak için (giriş):**
- İlgili gereksinimler `docs/requirements.md` dosyasında yazılı ve `main`'e birleşmiş.
- CI yeşil.

**Bir sürümü yayınlamak için (çıkış):**
- Her gereksinimin en az bir geçen testi var (izlenebilirlik tablosu tam).
- Tüm testler geçiyor.
- Açık "yüksek" önemde hata kaydı yok.
- Satır kapsaması en az %80.

## 6. Riskler

| Risk | Tür | Etki | Önlem |
|---|---|---|
| Öğrenci yanlış eşleşir, yanlış not alır | Ürün | Yüksek | REQ-2.4 ve REQ-2.5 için testler; her çalıştırmada eşleşme raporu |
| Puanlama formülü hatalı | Ürün | Yüksek | Sınır değer ve karar tablosu testleri |
| Gerçek öğrenci verisi depoya girer | Ürün | Yüksek | `.gitignore`, PR kontrol listesi, REQ-6.x testleri |
| Taiga CSV sütun adları değişir | Ürün | Orta | Sütun adları tek bir yerde tanımlanır; eksik sütun açık hata verir |
| Tek geliştirici olduğu için bağımsız inceleme yok | Proje | Orta | Testler koddan önce gereksinimlerden yazılır; CI zorunlu; PR'da öz inceleme |

## 7. Hata yönetimi

- Her hata bir GitHub issue olarak `bug` etiketiyle açılır: adımlar, beklenen sonuç,
  gerçekleşen sonuç, önem derecesi.
- **Önem dereceleri:** *Yüksek* (yanlış not üretir veya veri sızdırır),
  *Orta* (yanlış rapor ama not doğru), *Düşük* (görünüm, metin).
- Her hata düzeltmesi, o hatayı yakalayan bir regresyon testiyle birlikte birleştirilir.

## 8. İzlenebilirlik

| Gereksinim | Teknik | Test dosyası |
|---|---|---|
| REQ-1.1 | Denklik sınıfı | `tests/test_github_collect.py` |
| REQ-1.2 | Denklik sınıfı | `tests/test_taiga_collect.py` |
| REQ-1.3 | Sınır değer | `tests/test_date_range.py` |
| REQ-1.4 | Denklik sınıfı | `tests/test_github_collect.py` |
| REQ-1.5 | Denklik sınıfı | `tests/test_taiga_collect.py` |
| REQ-1.6 | Hata tahmini | `tests/test_github_collect.py` |
| REQ-1.7 | Denklik sınıfı | `tests/test_taiga_api.py` |
| REQ-1.8 | Denklik sınıfı, sınır değer | `tests/test_taiga_history.py` |
| REQ-1.9 | Denklik sınıfı | `tests/test_taiga_history.py` |
| REQ-1.10 | Durum geçişi, hata tahmini | `tests/test_taiga_cache.py`, `tests/test_cli.py` |
| REQ-2.1 | Denklik sınıfı | `tests/test_students.py` |
| REQ-2.2 | Denklik sınıfı | `tests/test_matching.py` |
| REQ-2.3 | Denklik sınıfı, hata tahmini | `tests/test_matching.py` |
| REQ-2.4 | Hata tahmini (regresyon) | `tests/test_matching.py` |
| REQ-2.5 | Denklik sınıfı | `tests/test_matching.py` |
| REQ-2.6 | Denklik sınıfı | `tests/test_students.py` |
| REQ-2.7 | Denklik sınıfı, hata tahmini | `tests/test_matching.py`, `tests/test_report.py` |
| REQ-3.2 | Denklik sınıfı | `tests/test_scoring.py` |
| REQ-3.3 | Sınır değer | `tests/test_scoring.py` |
| REQ-3.4 | Sınır değer | `tests/test_scoring.py` |
| REQ-3.5 | Karar tablosu | `tests/test_scoring.py` |
| REQ-3.6 | Denklik sınıfı | `tests/test_scoring.py` |
| REQ-3.7 | Sınır değer | `tests/test_scoring.py` |
| REQ-3.11 | Sınır değer, hata tahmini | `tests/test_adjustments.py` |
| REQ-4.1 | Denklik sınıfı | `tests/test_guidance.py` |
| REQ-4.2 | Sınır değer | `tests/test_guidance.py` |
| REQ-4.3 | Hata tahmini | `tests/test_guidance.py` |
| REQ-5.1 | Sistem testi | `tests/test_excel_output.py` |
| REQ-5.3 | Sistem testi | `tests/test_cli.py` |
| REQ-6.1 | Denklik sınıfı | `tests/test_privacy.py` |
| REQ-6.2 | Denklik sınıfı | `tests/test_privacy.py` |
| REQ-6.3 | Hata tahmini | `tests/test_privacy.py` |
| REQ-6.4 | Denklik sınıfı | `tests/test_taiga_api.py` |
| REQ-6.5 | Denklik sınıfı | `tests/test_taiga_links.py` |
| REQ-7.2 | Denklik sınıfı | `tests/test_cards.py` |
| REQ-7.3 | Denklik sınıfı, sınır değer | `tests/test_review_assess.py`, `tests/test_review_llm.py` |
| REQ-7.4 | Hata tahmini | `tests/test_review_assess.py` |
| REQ-7.5 | Durum geçişi, hata tahmini | `tests/test_review_cache.py` |
| REQ-7.6 | Denklik sınıfı, sınır değer | `tests/test_review_report.py` |
| REQ-7.7 | Denklik sınıfı, hata tahmini | `tests/test_review_report.py` |
| REQ-7.8 | Denklik sınıfı | `tests/test_review_report.py` |
| REQ-7.9 | Hata tahmini | `tests/test_review_report.py` |
| REQ-7.10 | Denklik sınıfı, sınır değer, hata tahmini | `tests/test_review_calibration.py`, `tests/test_review_agreement.py`, `tests/test_review_report.py` |
| REQ-7.12 | Durum geçişi, hata tahmini | `tests/test_review_mail.py` |
| REQ-8.1 | Denklik sınıfı, sınır değer, hata tahmini | `tests/test_periods.py`, `tests/test_overall.py` |
| REQ-8.2 | Denklik sınıfı, hata tahmini | `tests/test_overall.py` |
| REQ-8.3 | Denklik sınıfı, sınır değer | `tests/test_review_quality.py` |
| REQ-8.5 | Sınır değer, denklik sınıfı | `tests/test_review_signals.py` |
| REQ-8.6 | Karar tablosu | `tests/test_policy.py`, `tests/test_overall.py` |
| REQ-8.7 | Sınır değer | `tests/test_policy.py`, `tests/test_overall.py` |
| REQ-8.8 | Karar tablosu, hata tahmini | `tests/test_review_agreement.py`, `tests/test_overall.py` |
| REQ-8.10 | Denklik sınıfı, hata tahmini | `tests/test_review_grade_section.py`, `tests/test_overall.py` (içeriksiz katkı listesi REQ-8.4 ile) |
| REQ-8.11 | Denklik sınıfı | `tests/test_students.py` |
| REQ-8.12 | Denklik sınıfı, hata tahmini | `tests/test_outcome.py` |
| REQ-8.13 | Denklik sınıfı, sınır değer | `tests/test_outcome.py`, `tests/test_overall.py` |
| REQ-8.14 | Sınır değer, karar tablosu | `tests/test_outcome.py`, `tests/test_policy.py` |
| REQ-8.15 | Durum geçişi, hata tahmini | `tests/test_snapshot.py` |
| REQ-8.16 | Denklik sınıfı | `tests/test_outcome.py`, `tests/test_overall.py` |
| REQ-8.9 | Denklik sınıfı | `tests/test_overall.py` |
