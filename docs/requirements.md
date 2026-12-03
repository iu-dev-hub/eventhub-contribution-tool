# Gereksinimler — EventHub Katkı Aracı

Bu doküman, aracın ne yapması gerektiğini tanımlar. Her gereksinim test edilebilir
yazılmıştır ve bir kimlik numarası (REQ-x.y) taşır. Testler bu numaralara atıf yapar.

## Terimler

- **Öğrenci listesi:** Öğretim üyesinin hazırladığı, öğrenci başına ad soyad, rol ve
  e-posta ya da kullanıcı adı içeren CSV dosyası.
- **Hesap:** Bir öğrencinin GitHub veya Taiga kullanıcı adı. Bir öğrencinin birden
  fazla hesabı olabilir.
- **Rol:** Product Owner, Scrum Master, Back, Front, Testçi. Rol her rol döneminde değişir.
- **Rol medyanı:** Aynı roldeki öğrencilerin bir ölçüt veya puan için medyan değeri.

## 1. Veri toplama

**REQ-1.1** Araç, GitHub'daki depodan şunları okur: açılan ve birleşen PR'lar, PR
incelemeleri, inceleme yorumları, Discussions konu, yorum ve yanıtları.

**REQ-1.2** Araç, Taiga'nın CSV dışa aktarımından kullanıcı hikâyelerini, görevleri ve
hata kayıtlarını okur. CSV bir dosya yolu veya bağlantı olarak verilebilir.

**REQ-1.3** Bir tarih aralığı verildiğinde yalnızca o aralıktaki etkinlikler sayılır.
Başlangıç ve bitiş günleri aralığa dahildir. Tarihler Türkiye saatine (UTC+3) göre
değerlendirilir.

**REQ-1.4** Bot hesaplarının (`[bot]` ile biten adlar) etkinlikleri sayılmaz.

**REQ-1.5** Durumu "Reddedildi" olan hata kayıtları sayılmaz.

**REQ-1.6** Bir öğrencinin kendi PR'ına yaptığı inceleme, kod incelemesi olarak sayılmaz.

**REQ-1.7** Araç, Taiga CSV dışa aktarımındaki her kullanıcı hikâyesi, görev ve hata
kaydının değişiklik geçmişini Taiga API'sinden indirir. Kayıtlar CSV'deki `id`
sütunuyla bulunur.

**REQ-1.8** Bir kullanıcı hikâyesinin durumunu "bitti" grubundaki bir duruma (Bitti,
Done, Kapandı, Closed) geçiren kullanıcı için bir hikâye kabulü sayılır. Bitti
grubundaki bir durumdan bu gruptaki başka bir duruma geçiş sayılmaz. Görev ve hata
kayıtlarının durum değişiklikleri bu ölçüte girmez.
*Kaynak: kabul testinde, hikâyeleri test edip "Done" durumuna alan bir testçinin Taiga
CSV'sinde hiç görünmediği bulundu.*

**REQ-1.9** Kullanıcı hikâyesi, görev ve hata kayıtlarına yazılan yorumlar, yorumu
yazan kullanıcı için sayılır. Boş ve silinmiş yorumlar ile GitHub entegrasyonunun
otomatik yazdığı yorumlar ("This task has been mentioned…" gibi) sayılmaz.
*Kaynak: kabul testinde 3.853 Taiga yorumunun 3.769'unun entegrasyon mesajı olduğu
bulundu.*

**REQ-1.10** İndirilen Taiga geçmişleri saklanır. Bir kaydın CSV dışa aktarımındaki
değişme tarihi (`modified_date`) değişmediyse geçmişi yeniden indirilmez; indirilecek
kayıt yoksa Taiga'ya giriş yapılmaz.
*Kaynak: her çalıştırmada yüzlerce kaydın geçmişinin yeniden indirilmesi.*

## 2. Öğrenci eşleme

**REQ-2.1** Öğrenci listesinde her öğrenci için ad soyad zorunludur. Diğer sütunlar
e-posta veya kullanıcı adı içerebilir; araç hangisi olduğunu kendisi ayırt eder.

**REQ-2.2** E-posta adresi, depodaki commit'lerde o adresi kullanan GitHub hesabıyla
eşleştirilir.

**REQ-2.3** Taiga hesabı şu sırayla aranır: kullanıcı adı, ad soyad (Türkçe karakter
ve büyük-küçük harf farkı gözetilmeden), e-postanın @ öncesi kısmı.

**REQ-2.4** Hiçbir hesapla eşleşmeyen öğrenci, raporda açıkça "eşleşmedi" olarak
işaretlenir. Eşleşmeyen bir öğrenci sessizce 0 puan almaz. Yalnızca GitHub'la veya
yalnızca Taiga'yla eşleşen öğrenci için, eksik kaynağı belirten bir uyarı verilir.
Taiga verisi verilmediyse Taiga için uyarı verilmez.
*Kaynak: 1. rol dönemi değerlendirmesinde bir öğrencinin bildirdiği hata; kısmi
eşleşme, uçtan uca kabul testinde bulundu.*

**REQ-2.5** Etkinliği olup hiçbir öğrenciye bağlanamayan hesaplar raporda ayrıca
listelenir.

**REQ-2.6** Öğrenci listesinde `ekip` ile başlayan bir veya daha fazla ekip sütunu
olabilir (ör. `ekip_d1`, `ekip_d2`). Kullanılacak ekip sütunu, rol sütunu gibi seçilir;
seçilmezse ilk `ekip` sütunu kullanılır. Ekip sütunları kullanıcı adı olarak okunmaz.
Bir öğrencinin başka ekiplere katkısı yine kendisine sayılır; ekip sütunu yalnızca
hangi ekip puanından pay alacağını belirler.

**REQ-2.7** GitHub'la veya Taiga'yla eşleşmeyen bir öğrenci için, listedeki hiçbir etkin
hesapla eşleşmeyen kullanıcı adları ve e-postalar uyarıda gösterilir. İki kaynağa da
bağlanan öğrenci için bu değerler gösterilmez. Hiçbir hesapla eşleşmeyen öğrenci için
yalnızca REQ-2.4'teki uyarı verilir.
*Kaynak: kabul testinde, Taiga kullanıcı adı yerine görünen adın yazıldığı bulundu.
İlk sürümde uyarı her öğrencide çıkıyordu ve asıl uyarıları gölgeliyordu.*

## 3. Puanlama



**REQ-3.2** Bir öğrencinin puanı, ölçüt sayılarının kendi rolünün ağırlıklarıyla
çarpılıp toplanmasıdır.

**REQ-3.3** Bir rolün hedef puanı, o roldeki öğrencilerin puan medyanının hedef
katsayısıyla çarpımıdır. Varsayılan katsayı 1,0'dır; yani medyandaki öğrenci 100 alır.
Katsayı değiştirilebilir ve sıfırdan büyük olmalıdır. Hiçbir hesapla eşleşmeyen
öğrenciler (REQ-2.4) medyan hesabına katılmaz.

**REQ-3.4** Not, puanın hedef puana oranının 100 ile çarpımıdır, en yakın tam sayıya
yuvarlanır ve 100'ü geçmez.

**REQ-3.5** Hiç katkısı olmayan öğrencinin notu 0'dır. Roldeki herkesin puanı 0 ise,
o roldeki herkesin notu 0'dır.

**REQ-3.6** Rolü boş veya tanınmayan öğrenci "Diğer" rolüyle puanlanır ve araç bunun
için uyarı verir.

**REQ-3.7** Bir rolde tek öğrenci varsa araç uyarı verir, çünkü o öğrenci yalnızca
kendisiyle karşılaştırılır.

**REQ-3.11** Öğretim üyesi, ayrı bir düzeltme dosyasıyla bir öğrencinin nihai notuna
gerekçe yazarak puan ekleyebilir veya çıkarabilir. Gerekçesiz düzeltme ve listede
olmayan bir öğrenci için düzeltme kabul edilmez. Nihai not 0 ile 100 arasında kalır.
Raporda düzeltme ve gerekçesi notun yanında gösterilir. Eşleşmeyen öğrenciye düzeltme
uygulanmaz ve uyarı verilir.

## 4. Rehberlik

**REQ-4.1** Araç, her öğrenci için her ölçütte rol medyanına oranını gösterir.

**REQ-4.2** Ağırlığı rol için 1'in altında olan ölçütler ve roldeki medyanı 0 olan
ölçütler karşılaştırılmaz, boş bırakılır.

**REQ-4.3** Araç, her öğrenci için en zayıf önemli ölçütü, öğrencinin sayısı ve rol
medyanıyla birlikte tek cümle olarak yazar.

## 5. Çıktı

**REQ-5.1** Araç, sonuçları tek bir Excel dosyasına yazar.



**REQ-5.3** Araç tek bir komutla çalıştırılır. Öğrenci listesi, Taiga CSV klasörü
(isteğe bağlı), depo, tarih aralığı, rol sütunu ve hedef katsayısı komutta verilir.
Her öğrencinin rolü, notu, puanı ve hesapları, uyarılar ve hiçbir öğrenciye bağlanamayan
hesaplar ekrana yazılır. Taiga klasörü verildiğinde değişiklik geçmişi de indirilir ve
CSV verisiyle birleştirilir; bu adım bir seçenekle atlanabilir.

## 6. Gizlilik ve güvenlik

**REQ-6.1** Öğrenci listesi, çıktı dosyaları ve token depoya commit'lenemez.

**REQ-6.2** GitHub token'ı koddan okunmaz. Önce `CONTRIBUTION_TOOL_TOKEN` ortam
değişkeninde, yoksa repo dışındaki ayar dosyasında aranır:
`~/.config/contribution-tool/token` (Windows: `%APPDATA%\contribution-tool\token`).
Dosyayı başka kullanıcılar okuyabiliyorsa uyarı verilir. Araç `GITHUB_TOKEN`
değişkenini kullanmaz, çünkü bu değişken git ve gh tarafından da kullanılır.

**REQ-6.3** Depodaki test verisi tamamen uydurmadır; gerçek öğrenci adı veya e-postası içermez.

**REQ-6.4** Araç, Taiga'ya öğretim üyesinin hesabıyla her çalıştırmada yeniden giriş
yapar. Kullanıcı adı `CONTRIBUTION_TOOL_TAIGA_USERNAME` ortam değişkeninden okunur.
Şifre `CONTRIBUTION_TOOL_TAIGA_PASSWORD` değişkeninden okunur; yoksa ekranda gösterilmeden
sorulur. Şifre ve erişim anahtarı hiçbir dosyaya yazılmaz.

**REQ-6.5** Taiga CSV dışa aktarım bağlantıları giriş gerektirmediği için şifre gibi
korunur: repo dışındaki ayar klasöründe `taiga-links.toml` dosyasında saklanır ve
repoya yazılmaz.

## 7. Nitel değerlendirme (v2)

**REQ-7.1** Araç her katkının türünü, yazarını, tarihini, metnini ve bağlantısını saklar:
PR açıklaması, kod incelemesi, Discussions yazısı, Taiga hikâyesi, hata kaydı ve Taiga
yorumu.

**REQ-7.2** Her katkı türü için repoda bir beklenti kartı bulunur. Karttaki her maddenin
bir kimliği, evet/hayır ile cevaplanabilen bir sorusu, kaynağı (eventhub kuralı veya
sektör uygulaması) ve bir önerisi vardır.

**REQ-7.3** Her katkı, türünün kartındaki her madde için yerel bir dil modeliyle
değerlendirilir: karşılandı, karşılanmadı veya uygulanamaz. Hiçbir öğrenci metni
bilgisayarın dışına gönderilmez.

**REQ-7.4** Model, öğrenci metnindeki talimatları uygulamaz. Değerlendirmeyi
yönlendirmeye çalışan bir ifade içeren katkı raporda işaretlenir.

**REQ-7.5** Her değerlendirme; katkının içeriği, kartın sürümü ve modelin adıyla
birlikte saklanır. Bunlardan hiçbiri değişmediyse katkı yeniden değerlendirilmez.

**REQ-7.6** Her öğrenci için, her kart maddesinin karşılanma oranı hesaplanır ve oranı
en düşük maddeler raporlanır (farklar).

**REQ-7.7** Aynı maddelerin rol dönemleri arasındaki karşılanma oranları karşılaştırılır
(ilerleme).

**REQ-7.8** Karşılanmayan maddeler için karttaki öneriler raporlanır. Öneriler modelden
üretilmez.

**REQ-7.9** Her öğrenci için yalnızca kendi verisini içeren ayrı bir Markdown raporu
`data/reports/` altında üretilir.

**REQ-7.10** Öğretim üyesinin elle değerlendirdiği örneklerle modelin uyuşma oranı
hesaplanır ve gösterilir. Uyuşma oranı belirlenen eşiğin altındaysa raporlar
üretilmez.

**REQ-7.11** Kalibrasyonda eşiği geçen en az üç model birlikte kullanılabilir: her
madde için modellerin çoğunluğunun cevabı geçerlidir. Çoğunluk yoksa madde "belirsiz"
sayılır; öğrencinin oranlarına girmez, öğretim üyesine gösterilir. Modeller birer birer
bütün katkılar üzerinde çalıştırılır ve cevapları saklanır; oylama saklanan cevaplardan
yapılır.

**REQ-7.12** Raporlar, öğrenci listesindeki e-posta adresine yalnızca o öğrencinin
dosyası olacak biçimde gönderilebilir. `--send` verilmeden hiçbir şey gönderilmez; önce
tek bir rapor öğretim üyesinin adresine deneme olarak gönderilebilir. Değişmeyen bir
rapor ikinci kez gönderilmez. SMTP parolası saklanmaz.

## Kapsam dışı (v1)

- **Ağırlıkların Excel'de değiştirilmesi** (eski REQ-3.1). Excel formülleri karmaşık ve
  test edilmesi zor. Ağırlıklar `src/contribution_tool/scoring.py` içinde tek bir
  tabloda duruyor; değiştirmek bir PR ile yapılır.
- **Her sayının kaynağına bağlantı** (eski REQ-5.2). Her PR ve Taiga kaydının ayrıca
  saklanmasını gerektiriyor. Kontrol için uyarılar, hesap listeleri ve GitHub ile
  Taiga'nın kendi arayüzleri yeterli.

- **Web arayüzü.**
