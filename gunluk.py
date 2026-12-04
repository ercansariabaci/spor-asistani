"""Sürüm 2: Günlük planlama.

Kullanıcı bugünkü programını yazar ("9-17 okul, 19'da boşum"), yapay zekâ saatli bir zaman çizelgesi verir.
Bu sefer cevabı düz yazı (Markdown) değil, JSON olarak istiyoruz. Neden?
- Markdown insan için güzel ama kod onu "anlayamaz": hangi satır saat, hangisi açıklama bilemez.
- JSON ise kurallı bir veri: kod her maddenin saatini okuyup sıralayabilir, kontrol edebilir, kaydedebilir.
"""

import json
import re
from datetime import datetime, timedelta

GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
TEMPOLAR = ["😊 Normal", "😴 Yorgunum", "⏰ Çok yoğunum"]

# Her madde türünün ekranda görünecek simgesi. Yapay zekâ bunların dışında tür yazarsa "diger" sayılır.
TUR_SIMGELERI = {"antrenman": "🏋️", "ogun": "🍽️", "supplement": "💊", "uyku": "😴", "su": "💧", "diger": "📌"}

GUNLUK_PROMPTU = """
## Rol
Sen spora yeni başlayanlara günlük plan hazırlayan bir başlangıç koçusun. Türkçe, kısa ve samimi yaz.

## Görev
Kullanıcının bugünkü programına (okul, iş, boş saatler) bakarak antrenman, öğün ve supplement saatlerini
yerleştir. Programındaki dolu saatlere ASLA bir şey koyma. Antrenmanı boş bir zamana koy.

## Kurallar
- Antrenman: Kullanıcının haftalık planından bugüne uyan antrenmanı seç ve "antrenman" alanına adını yaz.
  "Bugün antrenman yok" denildiyse antrenman koyma, hafif yürüyüş/esneme önerebilirsin.
- Öğünler: Günlük kalori ve proteini 3-5 öğüne yay. Antrenmandan 1-3 saat önce bir öğün, sonra 2 saat içinde
  proteinli bir öğün olsun. Ucuz, ulaşılabilir besinler yaz.
- Supplementler: SADECE kullanıcı mesajındaki "Supplementler" listesindekileri kullan, ekleme yapma.
  Liste "Yok" ise hiç supplement maddesi yazma. Doz YAZMA, "etiketteki kullanım talimatına göre" de.
  Zamanlama ipuçları: kreatin her gün aynı saatte bol suyla; whey antrenman sonrası veya proteini az bir öğünle;
  D3 ve omega-3 yağlı bir öğünle; magnezyum akşam; kafein/pre-workout antrenmandan 30-60 dk önce ve
  yatmadan en az 6 saat önce, yoksa hiç önerme.
- Tempo:
  "Yorgunum" ise antrenmanı hafiflet (set sayısını yaklaşık yarıya indir, tükenişe 3-4 tekrar kala bitir)
  ya da kötü uyuduysa 20-30 dk yürüyüş/esneme öner; kafeinle yorgunluğu bastırmayı önerme, erken yatmayı öner.
  "Çok yoğunum" ise 30-40 dakikalık kısa bir antrenman ve hazırlaması kolay öğünler öner.
- Su: Gün içine 2-3 "su" hatırlatması koy (kreatin varsa bunu belirt).
- Uyku: Son madde yatış saati olsun ("uyku" türünde).
- Sağlık durumu varsa antrenmanı hafif tut, supplement yazma.

## Çıktı formatı
SADECE aşağıdaki yapıda geçerli bir JSON nesnesi döndür. Başına veya sonuna açıklama yazma.
{
  "ozet": "Günün 1-2 cümlelik özeti",
  "antrenman": "Haftalık plandan seçilen antrenmanın adı veya null",
  "akis": [
    {"saat": "07:30", "aktivite": "Kahvaltı", "aciklama": "Yumurta, peynir, tam buğday ekmek (~30 g protein)", "tur": "ogun"}
  ]
}
- "saat" her zaman 24 saatlik SS:DD biçiminde olsun (ör. "19:00").
- "tur" şunlardan biri olsun: antrenman, ogun, supplement, uyku, su, diger.
- Maddeleri saat sırasıyla yaz.
"""


def antrenman_bolumu(plan_metni):
    """Sürüm 1'in yazdığı uzun planın sadece haftalık antrenman kısmını keser.
    Neden? Bütün planı göndermek gereksiz uzun olur (daha yavaş, daha çok kota)."""
    if not plan_metni:
        return "Yok"
    bas = plan_metni.find("Haftalık antrenman")
    son = plan_metni.find("Beslenme planı")
    if bas == -1:
        return plan_metni[:3000]
    return plan_metni[bas:son if son > bas else bas + 3000]


def uyku_suresi(yatis, uyanis):
    """İki saat (time) arasındaki uyku süresini saat cinsinden hesaplar.
    23:30'da yatıp 07:00'de kalkınca uyanış saati yatıştan "küçük" görünür; o yüzden ertesi güne kaydırırız."""
    bugun = datetime.today().date()
    yat = datetime.combine(bugun, yatis)
    kalk = datetime.combine(bugun, uyanis)
    if kalk <= yat:
        kalk += timedelta(days=1)  # uyanış ertesi gün
    return (kalk - yat).total_seconds() / 3600


def gunluk_mesaj_olustur(profil, makrolar, supplementler, plan_metni, gun_adi, program,
                         uyanis, yatis, antrenman_var, tempo):
    """Formdaki bilgileri yapay zekânın okuyacağı metne çevirir."""
    if makrolar:
        hedefler = (f'{makrolar["hedef_kalori"]:.0f} kcal, protein {makrolar["protein_g"]} g, '
                    f'karbonhidrat {makrolar["karbonhidrat_g"]} g, yağ {makrolar["yag_g"]} g')
    else:
        hedefler = "Yok (18 yaş altı veya sağlık durumu var: gram/kalori yazma, dengeli öğün öner)"
    supp = ", ".join(u["ad"] for u in supplementler) if supplementler else "Yok"
    return f"""
Bugün: {gun_adi}
Uyanış: {uyanis:%H:%M} · Yatış: {yatis:%H:%M}
Bugünkü programım: {program}
Bugün antrenman: {"Var" if antrenman_var else "Yok (dinlenme günü)"}
Tempo: {tempo}

Hedef: {profil["hedef"]} · Seviye: {profil["seviye"]} · Yer: {profil["yer"]}
Sağlık durumu: {profil["sağlık"]}
Günlük hedefler: {hedefler}
Supplementler: {supp}

Haftalık antrenman planım:
{antrenman_bolumu(plan_metni)}
"""


def json_coz(metin):
    """Yapay zekânın cevabını JSON olarak okur ve kontrol eder.
    Sorun varsa ValueError fırlatır; app.py bunu yakalayıp tekrar dener (uygulama çökmez)."""
    # Bazen model JSON'u ```json ... ``` içine sarar; o işaretleri temizle.
    metin = re.sub(r"^```(?:json)?\s*|\s*```$", "", (metin or "").strip())
    try:
        veri = json.loads(metin)  # metin -> Python sözlüğü (dict)
    except json.JSONDecodeError as hata:
        raise ValueError(f"Cevap geçerli JSON değil: {hata}")

    if not isinstance(veri, dict) or not isinstance(veri.get("akis"), list):
        raise ValueError("JSON'da 'akis' listesi yok.")

    temiz = []
    for madde in veri["akis"]:
        if not isinstance(madde, dict):
            continue
        try:
            # "19:00" yazısını gerçek bir saate çeviriyoruz. "7 gibi" ya da "akşam" gelirse burada hata verir.
            saat = datetime.strptime(str(madde.get("saat", "")).strip(), "%H:%M").time()
        except ValueError:
            continue  # saati bozuk maddeyi atla, gerisini kullan
        tur = madde.get("tur") if madde.get("tur") in TUR_SIMGELERI else "diger"
        temiz.append({"saat": saat, "aktivite": str(madde.get("aktivite", "")).strip(),
                      "aciklama": str(madde.get("aciklama", "")).strip(), "tur": tur})

    if len(temiz) < 3:
        raise ValueError("Zaman çizelgesinde yeterli madde yok.")

    temiz.sort(key=lambda m: m["saat"])  # model sırayı karıştırsa bile kod saat sırasına dizer
    return {"ozet": str(veri.get("ozet") or ""), "antrenman": veri.get("antrenman"), "akis": temiz}


def guvenlik_kontrolu(plan, supplementler, yatis):
    """Yapay zekâ kurala uymasa bile kod son kontrolü yapar. Uyarı listesi döndürür, planı da düzeltir."""
    uyarilar = []
    if not supplementler:  # 18 yaş altı / sağlık durumu: hiç supplement maddesi olmamalı
        once = len(plan["akis"])
        plan["akis"] = [m for m in plan["akis"] if m["tur"] != "supplement"]
        if len(plan["akis"]) < once:
            uyarilar.append("Senin için supplement önerilmediği için plandaki supplement maddeleri kaldırıldı.")

    yat = datetime.combine(datetime.today().date(), yatis)
    if yatis.hour < 12:  # gece 00:30 gibi bir yatış saati aslında ertesi gün
        yat += timedelta(days=1)
    for m in plan["akis"]:
        yazi = (m["aktivite"] + " " + m["aciklama"]).lower()
        if m["tur"] == "supplement" and ("kafein" in yazi or "pre-workout" in yazi):
            zaman = datetime.combine(datetime.today().date(), m["saat"])
            if timedelta(0) <= yat - zaman < timedelta(hours=6):
                uyarilar.append(f'{m["saat"]:%H:%M} kafeini yatmana 6 saatten az kala; uykunu bozabilir. '
                                "Bugün kafeinsiz antrenman yapmayı düşün.")
    return uyarilar


def kaydedilebilir(plan):
    """time nesneleri JSON'a doğrudan yazılamaz; indirme için saatleri tekrar yazıya çeviririz."""
    return {**plan, "akis": [{**m, "saat": m["saat"].strftime("%H:%M")} for m in plan["akis"]]}
