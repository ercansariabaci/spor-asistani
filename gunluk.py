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
- Antrenman: Kullanıcı mesajında "Bugünün antrenmanı (kod seçti)" varsa O antrenmanı koy ve "antrenman" alanına
  adını yaz; başka bir gün seçme. Yoksa haftalık plandan uygun olanı seç.
  Kod seçtiği antrenmanı değiştirme ama enerjiye göre AYARLA: tempo ve uyku kötüyse aynı antrenmanın hafif
  halini yaz (aynı hareketler, daha az set, daha hafif yük); çok yorgunsa aktif dinlenme öner ve "antrenman"
  alanına "Aktif dinlenme (<antrenman adı> yarına kaldı)" yaz.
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
- Plan bozulduysa (kullanıcı mesajında "Ne oldu" varsa): Sadece "Şu an" saatinden SONRASI için akış yaz.
  Kaçırılan öğünü günün geri kalanına yay; öğrenci bütçesiyle kantinde, markette veya yurtta bulunabilecek
  pratik seçenekler öner (tost, ayran, yoğurt, muz, simit+peynir, ton balıklı sandviç gibi). Öğün kaçtıysa
  antrenmandan 1-2 saat önce küçük bir atıştırmalık koy, gerekiyorsa antrenmanı kısalt veya hafiflet.
  Ders/program değiştiyse antrenmanı yeni boşluğa taşı. Kalori sayma, suçlayıcı olma; ton: "sorun değil, toparlıyoruz".
- Su: Gün içine 2-3 "su" hatırlatması koy (kreatin varsa bunu belirt).
- Uyku: Son madde yatış saati olsun ("uyku" türünde).
- Sağlık durumu varsa antrenmanı hafif tut, supplement yazma.

## Çıktı formatı
SADECE aşağıdaki yapıda geçerli bir JSON nesnesi döndür. Başına veya sonuna açıklama yazma.
{
  "ozet": "Günün 1-2 cümlelik özeti",
  "antrenman": "Haftalık plandan seçilen antrenmanın adı veya null",
  "dolu": [{"bas": "09:00", "bit": "17:00", "neden": "okul"}],
  "akis": [
    {"saat": "07:30", "aktivite": "Kahvaltı", "aciklama": "Yumurta, peynir, tam buğday ekmek (~30 g protein)", "tur": "ogun"}
  ]
}
- "dolu": Kullanıcının programından anladığın DOLU saat aralıkları ("20'ye kadar doluyum" = bit "20:00").
  Antrenmanı bu aralıkların hiçbirinin İÇİNE koyma; antrenmanın başlangıcı en erken dolu aralığın bitişi olabilir.
- "saat" her zaman 24 saatlik SS:DD biçiminde olsun (ör. "19:00").
- "tur" şunlardan biri olsun: antrenman, ogun, supplement, uyku, su, diger.
- Maddeleri saat sırasıyla yaz.
"""


GUN_CIKAR_PROMPTU = """
Sana bir haftalık antrenman programı verilecek. İçindeki ANTRENMAN günlerini programdaki sırasıyla çıkar.
Dinlenme günlerini yazma. Sadece şu yapıda geçerli JSON döndür:
{"gunler": [{"ad": "Gün 1 – Üst vücut", "odak": "göğüs, sırt, omuz; bench press ağırlıklı"}]}
- "ad": programda yazdığı gibi kısa adı. "odak": 3-8 kelimelik özet.
"""


def gunler_coz(metin):
    """GUN_CIKAR_PROMPTU'nun cevabını okur: [{"ad":..., "odak":...}] listesi döner. Sorun varsa ValueError."""
    metin = re.sub(r"^```(?:json)?\s*|\s*```$", "", (metin or "").strip())
    try:
        veri = json.loads(metin)
    except json.JSONDecodeError as hata:
        raise ValueError(f"Cevap geçerli JSON değil: {hata}")
    gunler = [{"ad": str(g.get("ad", "")).strip(), "odak": str(g.get("odak", "")).strip()}
              for g in (veri.get("gunler") or []) if isinstance(g, dict) and g.get("ad")]
    if not 1 <= len(gunler) <= 7:
        raise ValueError("Antrenman günleri çıkarılamadı.")
    return gunler


def siradaki_antrenman(gunler, son_index):
    """En son yapılan antrenmandan sonra sıradakini döndürür. Program bir döngü: son günden sonra başa döner.
    % (mod) işareti bölümden kalanı verir: 3 günlük programda (2 + 1) % 3 = 0, yani son günden sonra 1. gün.
    son_index None ise (henüz başlamadıysa) ilk gün."""
    if son_index is None:
        return 0
    return (son_index + 1) % len(gunler)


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
                         uyanis, yatis, antrenman_var, tempo, bugunku_antrenman=None):
    """Formdaki bilgileri yapay zekânın okuyacağı metne çevirir.
    bugunku_antrenman: kodun sıradan seçtiği antrenman ({"ad", "odak"}) ya da None."""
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
{f'Bugünün antrenmanı (kod seçti): {bugunku_antrenman["ad"]} – {bugunku_antrenman["odak"]}'
 if antrenman_var and bugunku_antrenman else ""}
Tempo: {tempo}

Hedef: {profil["hedef"]} · Seviye: {profil["seviye"]} · Yer: {profil["yer"]}
Sağlık durumu: {profil["sağlık"]}
Günlük hedefler: {hedefler}
Supplementler: {supp}

Haftalık antrenman planım:
{antrenman_bolumu(plan_metni)}
"""


def bozulma_mesaji(gunluk, simdi, olay, supplementler):
    """"Plan bozuldu" için mesaj: eski planın JSON'u + şu anki saat + ne olduğu."""
    eski = json.dumps(kaydedilebilir(gunluk), ensure_ascii=False)
    supp = ", ".join(u["ad"] for u in supplementler) if supplementler else "Yok"
    return f"""
Bugünkü planım bozuldu, günün geri kalanını yeniden planla.
Şu an: {simdi:%H:%M}
Ne oldu: {olay}
Bugünün antrenmanı: {gunluk.get("antrenman") or "Yok"}
Supplementler: {supp}

Mevcut planım (JSON):
{eski}
"""


def plani_birlestir(eski, yeni, simdi):
    """Şu andan önceki maddeler eski plandan, sonrakiler yeni plandan gelir.
    Yapay zekâ geçmişi değiştirmeye kalksa bile kod geçmişi korur. Yeni maddeler "yeni" işaretiyle gösterilir."""
    gecmis = [m for m in eski["akis"] if m["saat"] < simdi]
    # Eski planda aynı saatte aynı aktivite zaten varsa "yeni" sayılmaz; sadece gerçekten değişenler 🆕 olur
    eskiler = {(m["saat"], m["aktivite"].lower()) for m in eski["akis"]}
    gelecek = [dict(m, yeni=(m["saat"], m["aktivite"].lower()) not in eskiler)
               for m in yeni["akis"] if m["saat"] >= simdi]
    if not gelecek:
        raise ValueError("Yeni planda şu andan sonrası için madde yok.")
    birlesik = {**eski, "ozet": yeni["ozet"] or eski["ozet"], "akis": gecmis + gelecek,
                "dolu": yeni["dolu"] or eski.get("dolu", []), "uyarilar": eski.get("uyarilar", [])}
    cakisma_kontrolu(birlesik)
    return birlesik


def _saat(yazi):
    """'19:00' -> time(19, 0). Bozuksa ValueError."""
    return datetime.strptime(str(yazi).strip(), "%H:%M").time()


def dolu_araliklari(veri):
    """JSON'daki "dolu" listesini (baş, bit, neden) üçlülerine çevirir; bozuk olanları atlar."""
    sonuc = []
    for a in veri.get("dolu") or []:
        try:
            bas, bit = _saat(a["bas"]), _saat(a["bit"])
        except (ValueError, KeyError, TypeError):
            continue
        if bas < bit:  # gece yarısını geçen aralıkları (ör. 23:00-01:00) şimdilik kontrol etmiyoruz
            sonuc.append((bas, bit, str(a.get("neden", ""))))
    return sonuc


def cakisma_kontrolu(plan):
    """Antrenman dolu bir saate denk geliyor mu? Geliyorsa ValueError: app.py Gemini'ye tekrar sorar.
    Neden kodda? Yapay zekâ "20'ye kadar doluyum"u anlasa bile antrenmanı 19:00'a koyabiliyor.
    Gemini'den hem planı hem de "anladığı dolu saatleri" istiyoruz; ikisi çelişirse kod yakalıyor."""
    for m in plan["akis"]:
        if m["tur"] != "antrenman":
            continue
        for bas, bit, neden in plan["dolu"]:
            if bas <= m["saat"] < bit:
                raise ValueError(f'Antrenman ({m["saat"]:%H:%M}) dolu saate denk geldi '
                                 f'({bas:%H:%M}-{bit:%H:%M} {neden}).')


def json_coz(metin, en_az=3):
    """Yapay zekânın cevabını JSON olarak okur ve kontrol eder.
    en_az: planda en az kaç madde olmalı (akşam yeniden planlarken 1-2 madde kalabilir, o yüzden ayarlanabilir).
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

    if len(temiz) < en_az:
        raise ValueError("Zaman çizelgesinde yeterli madde yok.")

    temiz.sort(key=lambda m: m["saat"])  # model sırayı karıştırsa bile kod saat sırasına dizer
    plan = {"ozet": str(veri.get("ozet") or ""), "antrenman": veri.get("antrenman"), "akis": temiz,
            "dolu": dolu_araliklari(veri)}
    cakisma_kontrolu(plan)
    return plan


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
    return {"ozet": plan.get("ozet", ""), "antrenman": plan.get("antrenman"),
            "dolu": [{"bas": f"{b:%H:%M}", "bit": f"{e:%H:%M}", "neden": n} for b, e, n in plan.get("dolu", [])],
            "akis": [{k: v for k, v in {**m, "saat": m["saat"].strftime("%H:%M")}.items() if k != "yeni"}
                     for m in plan["akis"]]}
