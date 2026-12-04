# 💪 Spor Başlangıç Asistanı

Spora yeni başlayanlar için yapay zekâ destekli kişisel başlangıç planı. Kısa bir form dolduruyorsun; uygulama sana
**haftalık antrenman programı**, **kalori ve makro hedefleri**, **bütçene göre supplement planı** ve **sağlık uyarısı** veriyor.
Sonra gününü yazıyorsun; uygulama antrenman, öğün ve supplement saatlerini **senin programına yerleştiriyor**.
Gün içinde plan bozulursa ("kahvaltıyı kaçırdım") **günün geri kalanını yeniden düzenliyor**.

🔗 **Canlı demo:** https://spor-asistani-lzqknfyzgntgazn5fy62cc.streamlit.app/

![Ekran görüntüsü](ekran-goruntusu.png)

## Özellikler

- **Kişiye özel antrenman:** Gün sayısı, seviye, ev/salon ve hedefe göre bölünme (full body, üst/alt, PPL).
  Güncel spor bilimine dayanır (kademeli yüklenme, RIR, haftalık set hacmi).
- **Kalori ve makro hesabı:** Mifflin-St Jeor formülüyle; hedefe göre cut / lean bulk / koruma.
  Hesaplar yapay zekâ ile değil, kodla yapılır.
- **Bütçeye göre supplement planı:** Kanıtı olan ürünlerden oluşan bir katalogdan, seviyeye ve hedefe göre
  bütçeyi dolduran seçim; her ürün için kullanım notları.
- **Güvenlik kuralları:** 18 yaş altı veya sağlık durumu belirten kullanıcıya supplement ve kalori hedefi verilmez,
  uzmana yönlendirilir. Yağ yakıcı, hormon benzeri ürün ve aktar karışımları önerilmez. Doz yazılmaz.
- **Dayanıklı yapay zekâ bağlantısı:** Model meşgulse bekleyip tekrar dener, kotası dolan modeli atlayıp
  yedek modele geçer; cevap ekrana akarak gelir.

### Sürüm 2 ile gelenler

- **Günlük plan (zaman çizelgesi):** Bugünkü programını ("9-17 okul, 20'ye kadar doluyum") yazıyorsun;
  yapay zekâ günü JSON olarak döndürüyor, kod bunu kontrol edip saat saat kartlar halinde gösteriyor.
  Dolu saatlerine antrenman koyarsa cevap reddedilip hatası söylenerek tekrar istenir.
- **Antrenman sırası ve yorgunluk:** En son hangi antrenmanı yaptığını seçiyorsun, sıradakini kod buluyor.
  Yorgunsan o gün aktif dinlenme önerilir, antrenman yarına kalır. "Antrenmanı yaptım" ile sıra ilerler.
- **Günümü toparla:** Öğün kaçırdın, ders uzadı ya da plan değişti mi? Ne olduğunu ve saati seçiyorsun;
  geçmiş saatler korunur, günün geri kalanı yeniden planlanır ve değişen maddeler işaretlenir.
- **Kullandığın supplementler:** Zaten kullandığın ürünleri aranabilir listeden seçiyorsun; öneriler buna göre
  değişir, bütçeye sayılır. Tabloda 🔵 senin kullandıkların, 🟢 bizim önerilerimiz ayrı görünür.
- **Supplement planlayıcısı:** Kendi listeni (önerilerden seçip veya yeni ürün yazarak) oluşturuyorsun,
  uygulama ne zaman ve nasıl kullanacağını planlıyor. Riskli ürünler (SARM, steroid, yağ yakıcı vb.) uyarı alır.
- **Güvenlik kontrolleri kodda:** Yatmaya 6 saatten az kala kafein, supplement kullanmayan kişiye supplement
  maddesi gibi hatalar yapay zekâya bırakılmadan kodla yakalanır.
- **Test modu:** Yapay zekâ kotası bitince bile uygulamayı geliştirebilmek için sahte bir Gemini (`sahte_gemini.py`)
  hazır örnek cevaplar döndürür.

![Günlük plan](gunluk-plan.png)

## Kullanılan teknolojiler

Python · Streamlit · Google Gemini API (`google-genai`) · python-dotenv

## Bilgisayarında çalıştırma

```bash
git clone https://github.com/ercansariabaci/spor-asistani.git
cd spor-asistani
python -m venv .venv
.venv\Scripts\Activate.ps1        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Proje klasöründe `.env` dosyası oluştur (ücretsiz anahtar: https://aistudio.google.com):

```
GEMINI_API_KEY=senin-anahtarın
GEMINI_MODEL=gemini-3.5-flash
```

İstersen yapay zekâ kullanmadan denemek için `.env` dosyasına şu satırı ekle (kapatmak için sil):

```
TEST_MODU=1
```

Çalıştır:

```bash
streamlit run app.py
```

## Proje yapısı

| Dosya | Görevi |
|---|---|
| `app.py` | Arayüz (form, sonuçlar) ve Gemini bağlantısı |
| `prompts.py` | Haftalık plan için sistem prompt'u ve kullanıcı mesajı |
| `gunluk.py` | Günlük plan: prompt'lar, JSON kontrolü, antrenman sırası, dolu saat ve güvenlik kontrolleri, günü toparlama |
| `planlayici.py` | Supplement planlayıcısı: riskli ürün kontrolü, liste temizleme, katalogla eşleştirme |
| `sahte_gemini.py` | Test modu için sahte Gemini istemcisi |
| `hesaplamalar.py` | Kalori ve makro hesapları |
| `supplementler.py` | Supplement kataloğu ve bütçeye göre seçim |
| `test_gemini.py` | Gemini bağlantısını tek başına test eden küçük script |
| `.streamlit/config.toml` | Tema renkleri |

## Yol haritası

- [x] **Sürüm 1:** Başlangıç asistanı (form → plan)
- [x] **Sürüm 2:** Supplement planlayıcısı, günlük zaman çizelgesi ve "günümü toparla"
- [ ] **Sürüm 3:** Hesap sistemi, geçmiş planlar, ilerleme takibi (FastAPI + React)
- [ ] **Sürüm 4:** Topluluk ve deneyim paylaşımı

## ⚠️ Uyarı

Bu uygulama sağlık tavsiyesi vermez; genel bilgilendirme amaçlıdır. Yeni bir antrenman, beslenme veya supplement
programına başlamadan önce bir doktora veya uzmana danış. Fiyatlar tahminidir.
