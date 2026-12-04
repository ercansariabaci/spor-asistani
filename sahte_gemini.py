"""Test modu: Gemini'ye hiç gitmeden, hazır örnek cevaplarla çalışan "sahte" istemci (mock).

Neden? Ücretsiz kotayı arayüz denemelerine (renk, düzen, buton) harcamamak için.
.env dosyasına TEST_MODU=1 yazınca app.py gerçek istemci yerine bunu kullanır.

Nasıl çalışıyor? app.py istemciden sadece 3 şey istiyor:
  istemci.models.list(), istemci.models.generate_content_stream(...), istemci.models.generate_content(...)
Bu dosya aynı adlarla aynı şekilde cevap veren sınıflar tanımlıyor. app.py farkı anlamıyor;
buna "aynı arayüz" (interface) denir. Cevabı, hangi sistem prompt'uyla sorulduğuna bakarak seçiyoruz.
"""

import json
import re
import time
from types import SimpleNamespace

HAFTALIK_PLAN = """🧪 **Test modu:** Bu plan yapay zekâ tarafından değil, hazır örnekten geldi.

### 🏋️ Haftalık antrenman programı
**Gün 1 – Full Body A:** Squat 3x8, Bench press 3x8, Barbell row 3x10
**Gün 2 – Full Body B:** Deadlift 3x5, Omuz pres 3x8, Lat pulldown 3x10
**Gün 3 – Full Body C:** Lunge 3x10, Dips 3x8, 20 dk tempolu yürüyüş

### 🥗 Beslenme planı
Örnek beslenme metni (test modu).

### 💊 Supplement planı
Örnek supplement notları (test modu).

### ⚠️ Sağlık uyarısı
Bu bir sağlık tavsiyesi değildir. Yeni bir programa başlamadan önce bir uzmana danışmanı öneririm.
"""

SUPPLEMENT_PLANI = """🧪 **Test modu:** Örnek kullanım planı.

### 🗓️ Günlük kullanım düzenin
- Antrenman günü: sabah D3 (kahvaltıyla), antrenman sonrası kreatin bol suyla
- Dinlenme günü: kreatin her gün aynı saatte

### 💊 Ürün ürün notlar
**Kreatin monohidrat** – her gün, bol suyla. Etiketteki kullanım talimatına uy.

### ⚠️ Birlikte kullanım uyarıları
Listende birbiriyle çakışan ürün görünmüyor.
Bu bir sağlık tavsiyesi değildir. Supplement'e başlamadan önce bir uzmana danışmanı öneririm.
"""

ANTRENMAN_GUNLERI = {"gunler": [
    {"ad": "Gün 1 – Full Body A", "odak": "squat, bench press, row"},
    {"ad": "Gün 2 – Full Body B", "odak": "deadlift, omuz pres, pulldown"},
    {"ad": "Gün 3 – Full Body C", "odak": "lunge, dips, yürüyüş"},
]}


def _dolu_bitis(mesaj):
    """Çok basit bir tahmin: programdaki en büyük saat sayısını dolu saatlerin bitişi sayar.
    ("9-17 okul, 20'ye kadar doluyum" -> 20). Gerçek Gemini bunu çok daha iyi anlar; burası sadece test için."""
    satir = re.search(r"Bugünkü programım: (.*)", mesaj)
    sayilar = [int(x) for x in re.findall(r"\d{1,2}", satir.group(1) if satir else "") if 6 <= int(x) <= 23]
    return (min(sayilar), max(sayilar)) if sayilar else (9, 17)


def _gunluk_plan(mesaj):
    """Günlük plan JSON'u. Mesajdan seçilen antrenmanı ve dolu saatleri okuyup plana koyar."""
    secilen = re.search(r"Bugünün antrenmanı \(kod seçti\): (.+) – ", mesaj)  # son " – "ye kadar: tam ad
    antrenman = secilen.group(1) if secilen else "Gün 1 – Full Body A"
    bas, bit = _dolu_bitis(mesaj)
    antrenman_saati = f"{min(bit, 22):02d}:30"
    return {"ozet": "🧪 Test modu: örnek gün planı.", "antrenman": antrenman,
            "dolu": [{"bas": f"{bas:02d}:00", "bit": f"{bit:02d}:00", "neden": "program"}], "akis": [
        {"saat": "07:30", "aktivite": "Kahvaltı", "aciklama": "Yumurta, peynir, ekmek", "tur": "ogun"},
        {"saat": "08:00", "aktivite": "D3 vitamini", "aciklama": "Kahvaltıyla", "tur": "supplement"},
        {"saat": "12:30", "aktivite": "Öğle yemeği", "aciklama": "Kantinden tavuklu pilav", "tur": "ogun"},
        {"saat": "15:00", "aktivite": "Su", "aciklama": "Bir şişe su", "tur": "su"},
        {"saat": "17:30", "aktivite": "Ara öğün", "aciklama": "Muz + yoğurt", "tur": "ogun"},
        {"saat": antrenman_saati, "aktivite": antrenman, "aciklama": "Isınma + ana hareketler", "tur": "antrenman"},
        {"saat": f"{min(bit, 22) + 1:02d}:45", "aktivite": "Akşam yemeği", "aciklama": "Köfte, pilav, salata", "tur": "ogun"},
        {"saat": "23:30", "aktivite": "Uyku", "aciklama": "", "tur": "uyku"},
    ]}


def _toparlanmis_plan(mesaj):
    """"Plan bozuldu" cevabı: mesajdaki "Şu an" saatinden sonrası için örnek maddeler."""
    simdi = re.search(r"Şu an: (\d\d):(\d\d)", mesaj)
    saat = int(simdi.group(1)) if simdi else 14
    # Eski plandaki dolu saatlerin bitişini bul; antrenmanı ondan sonraya koy
    bitisler = [int(b[:2]) for b in re.findall(r'"bit": "(\d\d:\d\d)"', mesaj)]
    bos = max([saat + 1, *bitisler])
    akis = [{"saat": f"{min(saat + 1, 22):02d}:00", "aktivite": "Kantinden tost + ayran",
             "aciklama": "Kaçan öğünün yerine (test modu)", "tur": "ogun"}]
    if bos < 22:
        akis.append({"saat": f"{bos:02d}:30", "aktivite": "Kısaltılmış antrenman", "aciklama": "45 dk",
                     "tur": "antrenman"})
    akis.append({"saat": "23:30", "aktivite": "Uyku", "aciklama": "", "tur": "uyku"})
    return {"ozet": "🧪 Test modu: sorun değil, toparlıyoruz.", "antrenman": None, "akis": akis}


class _Parca:
    """Gerçek cevaptaki gibi .text özelliği olan küçük bir nesne."""
    def __init__(self, metin):
        self.text = metin


class _SahteModeller:
    def list(self):
        return [SimpleNamespace(name="models/test-flash (sahte)", supported_actions=["generateContent"])]

    def generate_content_stream(self, model, contents, config):
        """Akışlı cevap: metni satır satır, küçük beklemelerle verir (gerçekteki gibi akıyor görünsün)."""
        metin = SUPPLEMENT_PLANI if "supplement kullanımını" in config.system_instruction else HAFTALIK_PLAN
        for satir in metin.splitlines(keepends=True):
            time.sleep(0.02)
            yield _Parca(satir)

    def generate_content(self, model, contents, config):
        """JSON cevap: hangi prompt'la sorulduğuna göre örnek JSON döndürür."""
        time.sleep(0.5)
        if "ANTRENMAN günlerini" in config.system_instruction:
            veri = ANTRENMAN_GUNLERI
        elif "planım bozuldu" in contents:
            veri = _toparlanmis_plan(contents)
        else:
            veri = _gunluk_plan(contents)
        return _Parca(json.dumps(veri, ensure_ascii=False))


class SahteIstemci:
    """genai.Client yerine geçer: istemci.models.... çağrıları buraya gelir."""
    def __init__(self):
        self.models = _SahteModeller()
