"""Sürüm 2: Supplement planlayıcısı.

Kullanıcı önerilen ürünlerden kullanacaklarını seçer ve kendi kullandıklarını ekler.
Uygulama bu listeye göre kişisel bir kullanım planı yazar: ne zaman, neyle, nelere dikkat.

İki katmanlı güvenlik:
1. KOD: Riskli ürünleri (SARM, steroid, yasaklı uyarıcı, yağ yakıcı, aktar karışımı...) yapay zekâya
   hiç göndermeden ayıklar ve kullanıcıyı uyarır. Kod her seferinde aynı kararı verir, "ikna edilemez".
2. PROMPT: Kalan ürünler için bile doz yazmaz, tanımadığı ürünü uydurmaz.
"""

import re

# Anahtar kelimeler küçük harfle yazılıyor; kullanıcının yazdığını da küçültüp içinde arıyoruz.
# "tehlikeli": sağlık riski ciddi veya sporda yasaklı. "onerilmez": kanıtı zayıf / denetimsiz.
RISKLI_GRUPLAR = [
    {"ad": "SARM / benzeri", "seviye": "tehlikeli",
     "kelimeler": ["sarm", "ostarin", "ostarine", "ligandrol", "lgd", "rad-140", "rad 140", "testolon",
                   "cardarine", "gw-501516", "mk-677", "mk677", "ibutamoren", "andarine", "s4"],
     "neden": "Onaylı bir ilaç değil; hormon dengesini bozabilir, karaciğer ve kalp riski var, sporda yasaklı."},
    {"ad": "Steroid / prohormon", "seviye": "tehlikeli",
     "kelimeler": ["steroid", "prohormon", "anavar", "oxandrolon", "dianabol", "winstrol", "trenbolon",
                   "turinabol", "deca", "sustanon", "testosteron enantat", "testosteron propiyonat"],
     "neden": "Reçetesiz kullanımı ciddi sağlık riskleri taşır (hormon, kalp, karaciğer); sporda yasaklı."},
    {"ad": "Yasaklı / tehlikeli uyarıcı", "seviye": "tehlikeli",
     "kelimeler": ["dmaa", "dmha", "efedrin", "ephedrine", "klenbuterol", "clenbuterol", "dnp", "sibutramin",
                   "yohimbin", "yohimbine"],
     "neden": "Kalp ritmi ve tansiyon için tehlikeli; bir kısmı yasaklı veya ilaç kapsamında."},
    {"ad": "Yağ yakıcı", "seviye": "onerilmez",
     "kelimeler": ["yağ yakıcı", "yag yakici", "fat burner", "yakıcı", "termojenik", "thermogenic",
                   "karnitin", "carnitine", "cla", "garcinia", "yeşil çay ekstresi"],
     "neden": "Kanıtı zayıf; çoğu yüksek kafeinli ve etkisi kalori açığının yanında çok küçük."},
    {"ad": "Testosteron artırıcı / aktar ürünü", "seviye": "onerilmez",
     "kelimeler": ["testo booster", "testosteron artırıcı", "testosteron arttırıcı", "tribulus", "maca",
                   "çemen", "macun", "ashwagandha", "tongkat", "aktar"],
     "neden": "Kanıtı zayıf, ürünler denetimsiz olabilir; yan etki ve ilaç etkileşimi riski var."},
]

# Katalogda olmayan ama sık kullanılan ürünler (seçim listesinde görünsün diye). Riskli ürünler bilerek yok.
YAYGIN_URUNLER = ["BCAA", "EAA", "L-Glutamin", "ZMA", "Kreatin HCL", "Ağırlık kazandırıcı (mass gainer)",
                  "C vitamini", "Demir", "Kalsiyum", "Probiyotik", "Biotin", "Kahve (kafein kaynağı olarak)"]

UYARICI_KELIMELER = ["kafein", "caffeine", "pre-workout", "pre workout", "preworkout", "enerji içeceği"]


def kucult(metin):
    """Türkçe uyumlu küçük harf. Python'un lower()'ı 'İ' harfini 'i̇' (noktalı) yapar,
    'I'yı da 'i' yapar (Türkçede 'ı' olmalı). O yüzden önce bu iki harfi kendimiz çeviriyoruz."""
    return metin.replace("İ", "i").replace("I", "ı").lower().strip()


def kelime_var_mi(kelime, metin):
    """Kelimeyi metnin içinde AYRI bir kelime olarak arar.
    Neden basit 'in' değil? "cla" (yağ yakıcı) kelimesi "Classic Whey" içinde de geçer; "deca", "decaf" içinde.
    (?<!\\w) ve (?!\\w): kelimenin önünde ve arkasında harf/rakam olmasın demek (regex = metin arama kalıbı)."""
    return re.search(r"(?<!\w)" + re.escape(kelime) + r"(?!\w)", metin) is not None


def risk_kontrol(urun_adi):
    """Ürün riskli bir gruba giriyorsa o grubun bilgisini, girmiyorsa None döndürür."""
    ad = kucult(urun_adi)
    for grup in RISKLI_GRUPLAR:
        for kelime in grup["kelimeler"]:
            if kelime_var_mi(kelime, ad):
                return grup
    return None


def listeyi_ayir(urunler):
    """Ürün listesini (güvenli, riskli) diye ikiye ayırır. Riskli olanlar (ad, grup) çifti olarak döner."""
    guvenli, riskli = [], []
    for urun in urunler:
        grup = risk_kontrol(urun)
        if grup:
            riskli.append((urun, grup))
        else:
            guvenli.append(urun)
    return guvenli, riskli


def secenek_listesi(katalog):
    """Seçim listesinde görünecek tüm ürünler: katalogdakiler + yaygın ürünler (tekrarsız, alfabetik)."""
    adlar = {u["ad"] for u in katalog} | set(YAYGIN_URUNLER)  # set = tekrarsız küme; | iki kümeyi birleştirir
    return sorted(adlar, key=kucult)


def listeyi_temizle(urunler):
    """Kullanıcının yazdığı ürünlerin boşluklarını kırpar, aynı ürünü iki kez yazdıysa (büyük/küçük harf farkıyla)
    tekini bırakır."""
    sonuc = []
    for urun in urunler:
        urun = urun.strip()
        if urun and kucult(urun) not in {kucult(u) for u in sonuc}:
            sonuc.append(urun)
    return sonuc


def katalogla_eslestir(urunler, katalog):
    """Kullanıcının yazdığı ürünleri ikiye ayırır: katalogda olanlar (katalogdaki asıl adıyla) ve olmayanlar.
    "kreatin MONOHİDRAT" yazsa bile kucult sayesinde "Kreatin monohidrat" ile eşleşir."""
    adlar = {kucult(u["ad"]): u["ad"] for u in katalog}  # küçük harfli ad -> asıl ad (sözlük)
    katalogdakiler, digerleri = [], []
    for urun in urunler:
        if kucult(urun) in adlar:
            katalogdakiler.append(adlar[kucult(urun)])
        else:
            digerleri.append(urun)
    return katalogdakiler, digerleri


def uyarici_sayisi(urunler):
    """Listede kaç tane kafein/uyarıcı kaynağı var? 2+ ise toplam kafein riski için kod uyarır."""
    return sum(1 for u in urunler if any(kelime_var_mi(k, kucult(u)) for k in UYARICI_KELIMELER))


PLANLAYICI_PROMPTU = """
## Rol
Sen spora yeni başlayanlara supplement kullanımını anlatan, dikkatli ve sade konuşan bir koçsun. Türkçe yaz.

## Görev
Kullanıcının listesindeki her ürün için kişisel bir kullanım planı hazırla. Listedeki ürünlere sadık kal:
ürün ekleme, çıkarma, yerine başka ürün önerme.

## Kurallar
- ASLA doz yazma (gram, mg, ölçek, kapsül sayısı yok). Her zaman "ürün etiketindeki kullanım talimatına uy" de.
- Tanımadığın ya da ne olduğundan emin olmadığın bir ürün varsa uydurma: "Bu ürünü tanımıyorum; içeriğini
  etiketten kontrol et ve kullanmadan önce bir eczacıya/uzmana danış" yaz.
- Her ürün için: ne zaman alınır (antrenman günü / dinlenme günü), neyle alınır (yemekle, suyla),
  dikkat edilecekler. Kısa ve uygulanabilir yaz.
- Birlikte kullanım: Listedeki ürünler arasında çakışma veya fazlalık varsa belirt
  (ör. iki protein tozu, birden fazla kafein kaynağı, çinko ile magnezyum/kalsiyum/demirin aynı anda alınması
  emilimi azaltabilir, multivitamin içindeki vitaminlerle ayrıca alınan vitaminlerin üst üste binmesi).
- Kreatin varsa su tüketimini artırmasını söyle. Kafein/pre-workout varsa: yatmadan en az 6 saat önce,
  kahve ve enerji içecekleriyle toplamı düşünsün, akşam antrenmanında kullanmasın.
- Supplement'in temel olmadığını hatırlat: önce yeterli protein, uyku ve düzenli antrenman.
- Teşhis koyma, ilaç önerme. Düzenli ilaç kullanıyorsa supplement'e başlamadan önce doktora danışmasını söyle.

## Çıktı formatı (Markdown)
### 🗓️ Günlük kullanım düzenin
Antrenman günü ve dinlenme günü için iki kısa liste: hangi saat diliminde (sabah / antrenman öncesi /
antrenman sonrası / akşam) hangi ürün.
### 💊 Ürün ürün notlar
Her ürün için: **Ürün adı** ve altında 2-3 madde (ne zaman, neyle, dikkat). Zaten kullandığı ürünlerin adının
yanına "(zaten kullanıyorsun)" yaz.
### ⚠️ Birlikte kullanım uyarıları
Çakışma yoksa "Listende birbiriyle çakışan ürün görünmüyor." yaz.
Son cümle: "Bu bir sağlık tavsiyesi değildir. Supplement'e başlamadan önce bir uzmana danışmanı öneririm."
"""


def planlayici_mesaji(profil, onerilenler, kullandiklari):
    """Yapay zekâya gidecek kullanıcı mesajı. Sadece güvenli listedeki ürünler gönderilir.
    Önerilenler ve kullanıcının kendi ürünleri ayrı yazılır ki plan ikisini ayırt edebilsin."""
    def liste(urunler):
        return "\n".join(f"- {u}" for u in urunler) or "- Yok"
    return f"""
Bilgilerim:
- Hedef: {profil["hedef"]} · Seviye: {profil["seviye"]} · Yaş aralığı: {profil["yaş"]}
- Haftada antrenman günü: {profil["gün"]} · Yer: {profil["yer"]}
- Günde uyku: {profil["uyku"]} saat

Uygulamanın önerdiği ve kullanmaya karar verdiğim supplementler:
{liste(onerilenler)}

Zaten kullandığım supplementler:
{liste(kullandiklari)}
"""
