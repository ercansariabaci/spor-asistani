import datetime as dt  # tarih/saat işlemleri (Sürüm 2). "time" adı aşağıda bekleme için kullanıldığından kısaltma veriyoruz
import itertools
import json
import os
import re
import time

import streamlit as st
from dotenv import load_dotenv
from google import genai
from google.genai import types

from hesaplamalar import makro_hesapla
from supplementler import KATALOG, supplement_sec, alternatifler
from prompts import SISTEM_PROMPTU, kullanici_mesaji_olustur
from planlayici import (PLANLAYICI_PROMPTU, katalogla_eslestir, listeyi_ayir, listeyi_temizle, planlayici_mesaji, secenek_listesi,
                        uyarici_sayisi)
from gunluk import (GUN_CIKAR_PROMPTU, GUNLUK_PROMPTU, GUNLER, TEMPOLAR, TUR_SIMGELERI, antrenman_bolumu,
                    bozulma_mesaji, gunler_coz, gunluk_mesaj_olustur, guvenlik_kontrolu, json_coz, kaydedilebilir,
                    plani_birlestir, siradaki_antrenman, uyku_suresi)


st.set_page_config(page_title="Spor Başlangıç Asistanı", page_icon="💪", layout="wide")

# .env dosyasındaki anahtarı oku (anahtar kodda yazmıyor!)
load_dotenv()
# Test modu: .env'de TEST_MODU=1 varsa Gemini'ye hiç gitmeyiz, kota harcamadan hazır cevaplarla çalışırız.
# Canlı sitede (Streamlit Cloud) bu ayar yok, yani orada her zaman gerçek Gemini kullanılır.
TEST_MODU = os.getenv("TEST_MODU") == "1"
api_anahtari = os.getenv("GEMINI_API_KEY")
if TEST_MODU:
    from sahte_gemini import SahteIstemci  # sadece test modunda yüklenir
    istemci = SahteIstemci()
elif not api_anahtari:
    st.error("GEMINI_API_KEY bulunamadı. Proje klasöründe .env dosyası var mı?")
    st.stop()
else:
    # timeout: Google 3 dk içinde cevap vermezse beklemeyi bırak (milisaniye cinsinden).
    # Bu süre Google'a da "en geç bu kadar sürede bitir" diye iletiliyor; uzun planlar için geniş tutuyoruz.
    istemci = genai.Client(api_key=api_anahtari, http_options=types.HttpOptions(timeout=180_000))


@st.cache_resource  # sonucu hafızada tut, her tıklamada Google'a tekrar sorma
def model_adaylari(_istemci):
    """Kullanılabilir Flash modellerini en iyiden yedeğe doğru sıralı döndürür."""
    adlar = [m.name.removeprefix("models/") for m in _istemci.models.list()
             if "generateContent" in (m.supported_actions or [])]
    flashlar = [a for a in adlar if "flash" in a and not any(
        k in a for k in ("preview", "exp", "latest", "image", "tts", "audio", "live"))]
    normal = sorted([a for a in flashlar if "lite" not in a], reverse=True)
    lite = sorted([a for a in flashlar if "lite" in a], reverse=True)
    adaylar = (normal + lite) or adlar[:1]
    tercih = os.getenv("GEMINI_MODEL")  # .env'de bir model yazıldıysa listenin başına koy
    if tercih:
        adaylar = [tercih] + [a for a in adaylar if a != tercih]
    return adaylar


def kota_doldu(hata_metni):
    """429 = "çok fazla istek". Ücretsiz planda her modelin dakikalık ve günlük bir istek sınırı (kota) var."""
    return "429" in hata_metni or "RESOURCE_EXHAUSTED" in hata_metni


def kota_hatasi(hata):
    """Kota hatasını kullanıcının anlayacağı bir mesaja çevirir; başka hatalara dokunmaz."""
    if hata is not None and kota_doldu(str(hata)):
        return RuntimeError("Yapay zekânın ücretsiz kullanım hakkı şu an dolu. Dakikalık sınırsa 1-2 dakika sonra, "
                            "günlük sınırsa yarın (genelde Türkiye saatiyle 11:00 civarı) tekrar dene.")
    return hata


def akis_baslat(mesaj, durum, deneme_sayisi=2, sistem=SISTEM_PROMPTU):
    """Cevabı parça parça (stream) almaya başlar.
    sistem: hangi sistem prompt'u kullanılacak. Varsayılanı haftalık plan prompt'u;
    supplement planlayıcısı kendi prompt'unu veriyor (aynı fonksiyon, iki farklı iş). Modelleri sırayla dener; meşgulse bekleyip tekrar dener.
    İlk parça gelene kadar bekler (hatalar genelde burada çıkar), sonra (ilk_parça, akış, model) döndürür.
    durum: ekranda ne olduğunu yazdığımız kutu."""
    son_hata = None
    dusuk_dusunme = True  # modelin "düşünme" süresini kısaltıp daha hızlı cevap almak için
    for model in MODELLER[:5]:              # en fazla 5 farklı model (lite'lar da dahil)
        for deneme in range(deneme_sayisi):  # her modelde 2 deneme
            durum.write(f"⏳ {model} deneniyor (deneme {deneme + 1})...")
            baslangic = time.time()
            ayarlar = types.GenerateContentConfig(
                system_instruction=sistem,
                temperature=0.7,
                thinking_config=types.ThinkingConfig(thinking_level="LOW") if dusuk_dusunme else None,
            )
            try:
                akis = iter(istemci.models.generate_content_stream(model=model, contents=mesaj, config=ayarlar))
                ilk_parca = next(akis)  # ilk parçayı bekle
                durum.write(f"✅ {model} {time.time() - baslangic:.0f} saniyede yazmaya başladı.")
                return ilk_parca, akis, model
            except Exception as hata:
                son_hata = hata
                metin = str(hata)
                durum.write(f"⚠️ {model}: {metin[:120]}")
                if "400" in metin and "think" in metin.lower():  # model bu ayarı desteklemiyorsa ayarsız dene
                    dusuk_dusunme = False
                    continue
                if kota_doldu(metin):  # bu modelin kotası bitti: beklemek işe yaramaz, hemen sıradaki modele geç
                    break
                if any(k in metin for k in ("503", "504", "UNAVAILABLE", "DEADLINE", "timed out", "Timeout")):
                    time.sleep(2 ** deneme * 2)  # 2 sn, sonra 4 sn
                    continue
                raise  # başka bir hataysa (ör. anahtar yanlış) hemen bildir
    raise kota_hatasi(son_hata)


def kelime_kelime(ilk_parca, akis):
    """Gelen parçaların metnini kelime kelime verir (generator). Hem haftalık plan hem supplement
    planlayıcısı kullanıyor; bu yüzden tek bir yerde duruyor (aynı kodu iki kez yazmamak için)."""
    for parca in itertools.chain([ilk_parca], akis):  # önce ilk parça, sonra gelmeye devam edenler
        if not parca.text:
            continue
        # Gemini bazen büyük parçalar gönderiyor; kelime kelime vererek akışı görünür kılıyoruz.
        # re.split boşlukları da ayrı parça olarak korur, metin bozulmaz.
        for kelime in re.split(r"(\s+)", parca.text):
            yield kelime
            if kelime.strip():
                time.sleep(0.004)  # kelime başına çok kısa bekleme: daktilo etkisi


def cizelge_goster(plan):
    """Zaman çizelgesini çizer: solda saat, sağda ne yapılacağı. İlk plan da toparlanmış plan da bunu kullanıyor."""
    for madde in plan["akis"]:
        with st.container(border=True):
            c1, c2 = st.columns([1, 6])
            c1.markdown(f'### {madde["saat"]:%H:%M}')
            yeni = " 🆕" if madde.get("yeni") else ""  # "plan bozuldu" sonrası değişen maddeler
            c2.markdown(f'{TUR_SIMGELERI[madde["tur"]]} **{madde["aktivite"]}**{yeni}')
            if madde["aciklama"]:
                c2.caption(madde["aciklama"])


def json_iste(mesaj, durum, sistem=GUNLUK_PROMPTU, cozucu=json_coz, deneme_sayisi=3):
    """Gemini'den JSON cevap ister. akis_baslat'tan farkları:
    - Akış (stream) yok: JSON yarım gelirse okunamaz, o yüzden cevabın tamamını bekliyoruz.
    - response_mime_type="application/json": Gemini'ye "sadece JSON yaz" diyen ayar.
    - Cevap bozuksa (cozucu ValueError verirse) aynı soruyu tekrar soruyoruz.
    sistem + cozucu: hangi prompt'la soracağımız ve cevabı hangi fonksiyonla okuyacağımız. Böylece aynı fonksiyon
    hem günlük planı, hem antrenman günlerini, hem "plan bozuldu" planını isteyebiliyor."""
    son_hata = None
    ilk_mesaj = mesaj
    ayarlar = types.GenerateContentConfig(
        system_instruction=sistem,
        temperature=0.4,  # daha düşük = daha tutarlı, kurallı cevap (JSON için iyi)
        response_mime_type="application/json",
    )
    for model in MODELLER[:5]:
        for deneme in range(deneme_sayisi):
            durum.write(f"⏳ {model} deneniyor (deneme {deneme + 1})...")
            try:
                cevap = istemci.models.generate_content(model=model, contents=mesaj, config=ayarlar)
                sonuc = cozucu(cevap.text)
                durum.write(f"✅ {model} geçerli bir cevap gönderdi.")
                return sonuc
            except ValueError as hata:  # JSON bozuk ya da kurala aykırı: hatayı söyleyerek tekrar sor
                son_hata = hata
                durum.write(f"⚠️ {hata} Tekrar soruluyor...")
                # Aynı soruyu aynen sormak aynı hatayı getirebilir; neyin yanlış olduğunu ekliyoruz
                mesaj = f"{ilk_mesaj}\n\nÖnceki cevabın reddedildi: {hata} Bu hatayı düzelterek tekrar yaz."
            except Exception as hata:
                son_hata = hata
                metin = str(hata)
                durum.write(f"⚠️ {model}: {metin[:120]}")
                if kota_doldu(metin):  # bu modelin kotası bitti: beklemek işe yaramaz, hemen sıradaki modele geç
                    break
                if any(k in metin for k in ("503", "504", "UNAVAILABLE", "DEADLINE", "timed out", "Timeout")):
                    time.sleep(2 ** deneme * 2)
                    continue
                raise
    raise kota_hatasi(son_hata)


try:
    MODELLER = ["test (sahte Gemini)"] if TEST_MODU else model_adaylari(istemci)
except Exception as hata:
    st.error(f"Model listesi alınamadı. API anahtarını kontrol et. Hata: {hata}")
    st.stop()

# Üstteki renkli karşılama kutusu: HTML (iskelet) + CSS (görünüm)
st.markdown("""
<style>
.hero {padding: 2rem; border-radius: 16px; color: white;
       background: linear-gradient(135deg, #FF4B6E, #FF9F43);}
.hero h1 {margin: 0;}
.hero p {margin: .5rem 0 0; font-size: 1.1rem;}
</style>
<div class="hero">
  <h1>💪 Spor Başlangıç Asistanı</h1>
  <p>Birkaç soruda sana özel antrenman, beslenme ve supplement planı.</p>
</div>
""", unsafe_allow_html=True)

# Sol kenar paneli
with st.sidebar:
    st.header("Nasıl çalışır?")
    st.markdown("1️⃣ Formu doldur\n\n2️⃣ Yapay zekâ planını hazırlasın\n\n3️⃣ Bugün başla!")
    st.caption("⚠️ Bu bir sağlık tavsiyesi değildir.")
    st.caption("🔒 Formdaki bilgiler plan hazırlamak için Google Gemini'ye gönderilir ve kaydedilmez. "
               "Kimliğini belli edecek bilgi yazma.")
    st.caption(f"🤖 Model: {MODELLER[0]}")
    if TEST_MODU:
        st.warning("🧪 Test modu açık: cevaplar hazır örnek, yapay zekâ kullanılmıyor. "
                   "Kapatmak için .env'deki TEST_MODU satırını sil.")

st.write("")

with st.form("profil_formu"):
    sol, sag = st.columns(2)  # sayfayı iki sütuna böl
    with sol:
        st.subheader("🎯 Hedef ve seviye")
        hedef = st.radio("Hedefin", ["🔥 Kilo verme", "💪 Kas kazanma", "❤️ Genel sağlık"], horizontal=True)
        seviye = st.radio("Seviyen", ["Yeni başlıyorum", "Biraz deneyimliyim", "Düzenliyim"], horizontal=True)
        yas = st.selectbox("Yaş aralığın", ["18 yaş altı", "18-25", "26-35", "36-45", "46+"], index=1)
        cinsiyet = st.radio("Cinsiyet", ["Erkek", "Kadın"], horizontal=True)
        k1, k2 = st.columns(2)
        boy = k1.number_input("Boy (cm)", 140, 220, 175)
        kilo = k2.number_input("Kilo (kg)", 40, 200, 70)
    with sag:
        st.subheader("📅 Program ve bütçe")
        gun = st.slider("Haftada kaç gün?", 1, 7, 3)
        uyku = st.slider("Günde kaç saat uyuyorsun?", 4, 10, 7)
        yer = st.radio("Nerede?", ["🏋️ Spor salonu", "🏠 Ev"], horizontal=True)
        butce = st.number_input("Aylık supplement bütçen (TL)", 0, 10000, 500, step=100)
        kullandiklarim = st.multiselect(
            # select_all=False: Streamlit yazınca "2 eşleşmeyi seç" diye bir satır çıkarıyor ve Enter hepsini
            # ekliyordu ("BCAA" yazınca kafein tableti de geliyordu). Bu satırı kapatıyoruz.
            # filter_mode="contains": harfleri sırayla içeren her şeyi değil, yazdığını aynen içerenleri göster.
            "Zaten kullandığın supplementler (varsa)", secenek_listesi(KATALOG), accept_new_options=True,
            placeholder="Ara ya da yaz: örn. kreatin", select_all=False, filter_mode="contains",
            help="Bunları listene katıp eksik olanları önereceğiz. "
            "Kullandıkların da aylık bütçene dahil sayılır.")
    saglik = st.text_area("🩺 Bilinen sağlık durumun var mı? (yoksa boş bırak)")
    gonder = st.form_submit_button("🚀 Planımı oluştur", use_container_width=True)

# st.session_state = sayfanın hafızası. Streamlit her tıklamada dosyayı baştan çalıştırır;
# normal değişkenler o an sıfırlanır, session_state'tekiler ise kalır.
hafiza = st.session_state

if gonder:  # sadece "Planımı oluştur"a basıldığı turda True
    profil = {"hedef": hedef, "seviye": seviye, "yaş": yas, "cinsiyet": cinsiyet,
              "boy": boy, "kilo": kilo, "gün": gun, "yer": yer, "bütçe": butce, "uyku": uyku,
              "sağlık": saglik.strip() or "Yok"}
    # Kullandıklarını 3'e ayır: riskli (uyarı), katalogda olan (öneriye katılır), katalog dışı (plan yorumlar)
    guvenli, hafiza.kullanim_riskli = listeyi_ayir(listeyi_temizle(kullandiklarim))
    profil["kullandıkları"], profil["diğer_kullandıkları"] = katalogla_eslestir(guvenli, KATALOG)
    hafiza.profil = profil
    hafiza.makrolar = makro_hesapla(profil)  # kesin hesap kodla, yapay zekâyla değil
    hafiza.cikarilanlar = []   # "Değiştir" ile listeden çıkarılan ürünler
    hafiza.eklenenler = []     # kullanıcının yerine kendi seçtiği ürünler
    hafiza.plan = None         # yapay zekânın yazdığı plan metni
    hafiza.plan_yaz = True     # bu turda yeni plan yazılsın mı?
    hafiza.liste_degisti = False
    hafiza.gunluk = None       # Sürüm 2: bugünkü zaman çizelgesi
    hafiza.benim_listem = None # Sürüm 2: kullanıcının seçtiği + eklediği supplementler
    hafiza.riskliler = []      # listeden ayıklanan riskli ürünler (ad, grup)
    hafiza.supp_plan = None    # kişisel kullanım planı metni

if "profil" in hafiza:  # form en az bir kez gönderildiyse sonuçları göster
    profil, makrolar = hafiza.profil, hafiza.makrolar
    butce = profil["bütçe"]
    if not makrolar:
        st.info("ℹ️ 18 yaş altı ya da bir sağlık durumu seçtiğin için supplement ve kalori hedefi verilmeyecek; "
                "bunun yerine bir doktora/diyetisyene yönlendireceğiz.")
    if makrolar:
        st.subheader("📊 Günlük hedeflerin")
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Kalori", f'{makrolar["hedef_kalori"]:.0f} kcal')
        m2.metric("Protein", f'{makrolar["protein_g"]} g')
        m3.metric("Karbonhidrat", f'{makrolar["karbonhidrat_g"]} g')
        m4.metric("Yağ", f'{makrolar["yag_g"]} g')
        st.caption(f'Faz: {makrolar["faz"]} · Koruma kalorin yaklaşık {makrolar["koruma_kalorisi"]:.0f} kcal')

    # bütçeyi kod doldurur; çıkarılanları atlar, kullanıcının seçtiklerini önce koyar
    # Kullandığı riskli ürünler için uyarı (18 yaş altı olsa bile gösterilir)
    for urun, grup in hafiza.get("kullanim_riskli", []):
        kutu = st.error if grup["seviye"] == "tehlikeli" else st.warning
        kutu(f'**{urun}** kullandığını yazdın ({grup["ad"]}). {grup["neden"]} '
             + ("Bırakıp bir doktora danışmanı öneririz." if grup["seviye"] == "tehlikeli"
                else "Bu ürünü listene katmadık; paranı kanıtı güçlü ürünlere ayırmak daha verimli."))

    supplementler = supplement_sec(profil, makrolar, hafiza.cikarilanlar, hafiza.eklenenler,
                                   profil.get("kullandıkları", ()))
    if supplementler:
        st.subheader("💊 Bütçene göre supplement seçimi")
        st.dataframe(
            [{"Ürün": u["ad"], "Durum": "🔵 Kullanıyorsun" if u.get("kullaniliyor") else "🟢 Öneri",
              "Kanıt": u["kanit"], "Aylık (TL, tahmini)": u["aylik_tl"]} for u in supplementler],
            hide_index=True, use_container_width=True)
        toplam = sum(u["aylik_tl"] for u in supplementler)
        st.caption(f"Toplam ~{toplam} TL / bütçe {butce} TL (%{toplam * 100 // max(butce, 1)} kullanıldı)")
        if toplam > butce:
            st.info("ℹ️ Kullandığın ürünler bütçeni dolduruyor, o yüzden yeni ürün eklemedik.")
        elif toplam < butce * 0.85:
            st.info(f"ℹ️ Seviyene uygun ve etkisi araştırmalarla desteklenen ürünlerin hepsi listede. "
                    f"Kalan ~{butce - toplam} TL için, sırf bütçe dolsun diye kanıtı zayıf ürün önermiyoruz. "
                    "Seviyen arttıkça (ör. 'Biraz deneyimliyim') yeni performans ürünleri açılır.")

        # 🔄 Değiştir: listedeki bir ürünü çıkar, yerine alternatif koy
        with st.expander("🔄 Listede istemediğin bir ürün mü var? Değiştir"):
            d1, d2 = st.columns(2)
            cikan = d1.selectbox("Çıkarılacak ürün", supplementler, format_func=lambda u: u["ad"])
            secenekler = [None] + alternatifler(profil, supplementler, cikan, hafiza.cikarilanlar)
            yerine = d2.selectbox("Yerine ne gelsin?", secenekler, format_func=lambda u:
                                  "Otomatik seç (bütçeye göre)" if u is None
                                  else f'{u["ad"]} · ~{u["aylik_tl"]} TL · Kanıt: {u["kanit"]}')
            if st.button("🔄 Değiştir"):
                asil_ad = cikan.get("kaynak", cikan["ad"])  # "gün aşırı" gibi ekler olmadan asıl ad
                hafiza.cikarilanlar.append(asil_ad)
                if asil_ad in hafiza.eklenenler:
                    hafiza.eklenenler.remove(asil_ad)
                if yerine is not None:
                    hafiza.eklenenler.append(yerine["ad"])
                hafiza.liste_degisti = True
                st.rerun()  # sayfayı yeni listeyle hemen baştan çiz
            if hafiza.cikarilanlar:
                st.caption("Çıkardıkların: " + ", ".join(hafiza.cikarilanlar))
                if st.button("↩️ İlk öneriye dön"):
                    hafiza.cikarilanlar, hafiza.eklenenler = [], []
                    hafiza.liste_degisti = True
                    st.rerun()

        if hafiza.liste_degisti:
            st.info("Supplement listen değişti. Aşağıdaki plan hâlâ eski listeye göre.")
            if st.button("📝 Planı yeni listeyle güncelle"):
                hafiza.plan, hafiza.plan_yaz, hafiza.liste_degisti = None, True, False
                st.rerun()

    if hafiza.plan:  # plan daha önce yazıldıysa Gemini'ye tekrar sormadan hafızadan göster
        st.markdown(hafiza.plan)
    elif hafiza.plan_yaz:
        hafiza.plan_yaz = False  # hata olsa bile her tıklamada tekrar tekrar Gemini'ye gitmesin
        akis = None
        with st.status("Plan hazırlanıyor... 🏃", expanded=True) as durum:
            try:
                ilk_parca, akis, kullanilan_model = akis_baslat(
                    kullanici_mesaji_olustur(profil, makrolar, supplementler), durum)
                durum.update(label="Plan yazılıyor ✍️", state="complete", expanded=False)
            except Exception as hata:
                durum.update(label="Plan oluşturulamadı", state="error")
                st.error(f"Biraz sonra tekrar dene. Hata: {hata}")

        if akis:
            try:
                hafiza.plan = st.write_stream(kelime_kelime(ilk_parca, akis))  # ekrana yazar ve bitince metnin tamamını döndürür
                st.caption(f"Bu planı {kullanilan_model} hazırladı.")
            except Exception as hata:
                st.error(f"Plan yazılırken bağlantı koptu, tekrar dene. Hata: {hata}")


    # ───────────── Sürüm 2: Supplement planlayıcım ─────────────
    # Sadece supplement önerilebilen kullanıcıya açılır (18 yaş altı / sağlık durumu varsa makrolar boş gelir).
    if hafiza.plan and makrolar:
        st.divider()
        st.subheader("💊 Supplement planlayıcım")
        st.caption("🟢 Yeşiller bizim önerilerimiz, 🔵 maviler senin kullandıkların. İstemediğini ✕ ile çıkar; "
                   "kullandığın bir ürün eksikse sağdaki kutuda ara ya da adını yazıp Enter'a bas.")
        oneriler = [u["ad"] for u in supplementler if not u.get("kullaniliyor")]
        kullandiklari = ([u["ad"] for u in supplementler if u.get("kullaniliyor")]
                         + profil.get("diğer_kullandıkları", []))
        kendi_secenekleri = kullandiklari + [a for a in secenek_listesi(KATALOG)
                                             if a not in kullandiklari and a not in oneriler]
        # Etiket renkleri: st.container(key="...") sayfada "st-key-..." adlı bir CSS sınıfı oluşturur.
        # CSS ile sadece o kutunun içindeki etiketleri ([data-tag]) boyuyoruz. Etiketin sayfadaki adını
        # tarayıcıda sağ tık > "İncele" ile bulduk; Streamlit sürüm değiştirirse bu ad değişebilir.
        st.markdown("""<style>
        .st-key-oneri_kutusu [data-tag] {background-color: #2E7D32 !important;}
        .st-key-kendi_kutusu [data-tag] {background-color: #1565C0 !important;}
        </style>""", unsafe_allow_html=True)
        with st.form("planlayici_formu"):
            p1, p2 = st.columns(2)
            with p1, st.container(key="oneri_kutusu"):
                oneri_secimi = st.multiselect("🟢 Bizim önerilerimiz", oneriler, default=oneriler,
                                              placeholder="Önerilerden seç", select_all=False,
                                              filter_mode="contains")
            with p2, st.container(key="kendi_kutusu"):
                # accept_new_options=True: listede olmayan bir ürünü de yazıp ekleyebilsin
                kendi_secimi = st.multiselect("🔵 Senin kullandıkların", kendi_secenekleri, default=kullandiklari,
                                              accept_new_options=True, placeholder="Ara ya da yaz: örn. BCAA",
                                              select_all=False, filter_mode="contains")
            planlayici_gonder = st.form_submit_button("📋 Kullanım planımı çıkar", use_container_width=True)

        if planlayici_gonder:
            # riskli ürünler yapay zekâya hiç gitmez
            kendi_guvenli, riskli = listeyi_ayir(listeyi_temizle(kendi_secimi))
            oneri_guvenli = [u for u in listeyi_temizle(oneri_secimi) if u not in kendi_guvenli]
            guvenli = oneri_guvenli + kendi_guvenli
            hafiza.benim_listem, hafiza.riskliler, hafiza.supp_plan = guvenli, riskli, None
            if guvenli:
                with st.status("Kullanım planın hazırlanıyor... 💊", expanded=True) as durum:
                    try:
                        ilk_parca, akis, _ = akis_baslat(planlayici_mesaji(profil, oneri_guvenli, kendi_guvenli), durum,
                                                         sistem=PLANLAYICI_PROMPTU)
                        durum.update(label="Plan yazılıyor ✍️", state="complete", expanded=False)
                    except Exception as hata:
                        akis = None
                        durum.update(label="Plan oluşturulamadı", state="error")
                        st.error(f"Biraz sonra tekrar dene. Hata: {hata}")
                if akis:
                    try:
                        hafiza.supp_plan = st.write_stream(kelime_kelime(ilk_parca, akis))
                    except Exception as hata:
                        st.error(f"Plan yazılırken bağlantı koptu, tekrar dene. Hata: {hata}")
            elif not riskli:
                st.warning("Listen boş. En az bir ürün seç ya da kullandığını yaz.")
        elif hafiza.supp_plan:
            st.markdown(hafiza.supp_plan)  # başka bir butona basılınca plan kaybolmasın

        # Kodun kendi uyarıları: yapay zekâ ne yazarsa yazsın bunlar her zaman görünür
        for urun, grup in hafiza.riskliler:
            kutu = st.error if grup["seviye"] == "tehlikeli" else st.warning
            kutu(f'**{urun}** planına eklenmedi ({grup["ad"]}). {grup["neden"]} '
                 + ("Kullanıyorsan bırakıp bir doktora danışmanı öneririz." if grup["seviye"] == "tehlikeli"
                    else "Paranı kanıtı güçlü temel ürünlere, iyi uykuya ve yeterli proteine harcamak daha verimli."))
        if hafiza.benim_listem and uyarici_sayisi(hafiza.benim_listem) >= 2:
            st.warning("Listende birden fazla kafein kaynağı var. Aynı gün birlikte kullanma; "
                       "kahve ve enerji içecekleriyle toplam kafeini de hesaba kat.")

    # ───────────── Sürüm 2: Günlük planlama ─────────────
    # Haftalık plan yazıldıktan sonra açılır; çünkü bugünkü antrenmanı o plandan seçiyoruz.
    if hafiza.plan:
        st.divider()
        st.subheader("🗓️ Bugünü planla")
        st.caption("Bugünkü programını yaz; antrenman, öğün ve supplement saatlerini senin gününe yerleştirelim.")

        # Haftalık plandaki antrenman günlerini bir kez çıkar ve hafızada tut (plan değişince yeniden çıkar).
        # Neden? "Bugün hangi antrenman?" kararını yapay zekâ tahmin etmesin, kod sıradan seçsin.
        if hafiza.get("gun_kaynagi") != hafiza.plan:
            with st.status("Haftalık planındaki antrenman günleri okunuyor...", expanded=False) as durum:
                try:
                    hafiza.antrenman_gunleri = json_iste(antrenman_bolumu(hafiza.plan), durum,
                                                         sistem=GUN_CIKAR_PROMPTU, cozucu=gunler_coz)
                    durum.update(label="Antrenman günlerin hazır ✅", state="complete")
                except Exception:
                    hafiza.antrenman_gunleri = None  # olmazsa eski usul: yapay zekâ plandan seçer
                    durum.update(label="Antrenman günleri okunamadı, yapay zekâ seçecek", state="error")
            hafiza.gun_kaynagi = hafiza.plan
            hafiza.son_index = None
        gunler = hafiza.get("antrenman_gunleri")

        with st.form("gunluk_formu"):
            g1, g2, g3 = st.columns(3)
            bugun_no = dt.date.today().weekday()  # Pazartesi = 0 ... Pazar = 6
            gun_adi = g1.selectbox("Bugün", GUNLER, index=bugun_no)
            uyanis = g2.time_input("Uyanış saatin", dt.time(7, 30))
            yatis = g3.time_input("Yatış saatin", dt.time(23, 30))
            program = st.text_area("Bugünkü programın", placeholder="Örn: 9-17 okul, 19'da boşum, 21'de arkadaşlarla buluşma")
            t1, t2 = st.columns(2)
            antrenman_var = t1.radio("Bugün antrenman var mı?", ["Evet", "Hayır, dinlenme günü"], horizontal=True) == "Evet"
            tempo = t2.radio("Bugün nasılsın?", TEMPOLAR, horizontal=True)
            if gunler:
                # Seçenekler gün numaraları (None = henüz başlamadım); ekranda adları görünsün diye format_func
                son_index = st.selectbox(
                    "En son hangi antrenmanı yaptın?", [None, *range(len(gunler))],
                    index=0 if hafiza.get("son_index") is None else hafiza.son_index + 1,
                    format_func=lambda i: "Henüz başlamadım" if i is None else f'{gunler[i]["ad"]} ({gunler[i]["odak"]})')
            gunluk_gonder = st.form_submit_button("🗓️ Günümü planla", use_container_width=True)

        if gunluk_gonder:
            if not program.strip():
                st.warning("Önce bugünkü programını yaz (ör. 9-17 okul).")
            else:
                sure = uyku_suresi(yatis, uyanis)
                with st.status("Günün planlanıyor... 🗓️", expanded=True) as durum:
                    try:
                        # Supplement planlayıcısında kendi listeni oluşturduysan bugünün planı da onu kullanır
                        bugunku_supp = ([{"ad": u} for u in hafiza.benim_listem] if makrolar and hafiza.get("benim_listem")
                                        else supplementler)
                        # Bugünün antrenmanını KOD seçiyor: en son yapılandan bir sonraki
                        bugunku = gunler[siradaki_antrenman(gunler, son_index)] if gunler else None
                        mesaj = gunluk_mesaj_olustur(profil, makrolar, bugunku_supp, hafiza.plan, gun_adi,
                                                     program.strip(), uyanis, yatis, antrenman_var, tempo, bugunku)
                        gunluk = json_iste(mesaj, durum)
                        gunluk["uyarilar"] = guvenlik_kontrolu(gunluk, bugunku_supp, yatis)
                        if sure < 7:
                            gunluk["uyarilar"].append(f"Bu düzende yaklaşık {sure:.1f} saat uyuyorsun. "
                                                      "Toparlanma için 7-9 saat hedefle.")
                        hafiza.gunluk = gunluk
                        hafiza.gunluk_revize = None  # yeni gün planı: eski toparlama silinir
                        hafiza.gunluk_yatis, hafiza.gunluk_supp = yatis, bugunku_supp  # "plan bozuldu" için lazım
                        hafiza.bugunku_index = gunler.index(bugunku) if bugunku else None
                        durum.update(label="Günün hazır ✅", state="complete", expanded=False)
                    except Exception as hata:
                        durum.update(label="Günlük plan oluşturulamadı", state="error")
                        st.error(f"Biraz sonra tekrar dene. Hata: {hata}")

        if hafiza.get("gunluk"):
            gunluk = hafiza.gunluk
            if gunluk["ozet"]:
                st.info(gunluk["ozet"])
            if gunluk.get("dolu"):  # kullanıcı yapay zekânın neyi anladığını görsün, yanlışsa programı düzeltsin
                st.caption("📌 Anladığım dolu saatlerin: " + ", ".join(
                    f"{b:%H:%M}–{e:%H:%M}" + (f" ({n})" if n else "") for b, e, n in gunluk["dolu"]))
            if gunluk.get("antrenman"):
                a1, a2 = st.columns([3, 1])
                a1.caption(f'🏋️ Bugünkü antrenman: {gunluk["antrenman"]}')
                if hafiza.get("bugunku_index") is not None:
                    if hafiza.get("son_index") == hafiza.bugunku_index:
                        a2.caption("✅ Kaydedildi, sıradaki seçildi 💪")
                    elif a2.button("✅ Antrenmanı yaptım"):
                        hafiza.son_index = hafiza.bugunku_index  # bir dahaki planda sıradaki gün gelsin
                        st.rerun()  # yukarıdaki form "en son yaptığın" kutusunu yeni değerle çizsin
            for uyari in gunluk["uyarilar"]:
                st.warning(uyari)
            cizelge_goster(gunluk)
            # ── Plan bozuldu mu? Günün geri kalanını şimdiden itibaren yeniden planla ──
            st.markdown("#### 🔄 Plan bozuldu mu?")
            with st.form("bozulma_formu"):
                hizli = st.pills("Hızlı seç", ["🍽️ Öğün kaçırdım", "📚 Ders/iş uzadı", "❌ Ders iptal oldu",
                                               "😴 Çok yoruldum"], selection_mode="multi")
                b1, b2 = st.columns([3, 1])
                ayrinti = b1.text_input("Ne oldu? (istersen ayrıntı yaz)", placeholder="Örn: öğle yemeğini kaçırdım")
                # Türkiye 2016'dan beri yıl boyu UTC+3. Sunucu (Streamlit Cloud) UTC saatinde çalıştığı için
                # şu anki saati Türkiye saatine çeviriyoruz; yoksa 3 saat geri görünür.
                tr_saati = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).time().replace(second=0, microsecond=0)
                simdi = b2.time_input("Saat", tr_saati)
                bozuldu = st.form_submit_button("🔄 Günümü toparla", use_container_width=True)
            if bozuldu:
                olay = ", ".join(h.split(" ", 1)[1] for h in hizli) + (f". {ayrinti.strip()}" if ayrinti.strip() else "")
                if not olay.strip(". "):
                    st.warning("Ne olduğunu seç ya da yaz.")
                else:
                    # Daha önce toparladıysan en son hali üzerine kur (gün içinde birden fazla kez bozulabilir)
                    guncel = hafiza.get("gunluk_revize") or gunluk
                    with st.status("Günün yeniden planlanıyor... 🔄", expanded=True) as durum:
                        try:
                            # geçmiş saatler korunur; önceki toparlamanın 🆕 işaretleri silinir, sadece bu seferkiler kalır
                            onceki = {**guncel, "akis": [{k: v for k, v in m.items() if k != "yeni"} for m in guncel["akis"]]}
                            # Birleştirmeyi de "çözücü"nün içine koyduk: birleşik plan kurala aykırıysa
                            # (ör. antrenman dolu saatte) ValueError çıkar ve Gemini'ye hatayı söyleyerek tekrar sorulur.
                            birlesik = json_iste(bozulma_mesaji(guncel, simdi, olay, hafiza.gunluk_supp), durum,
                                                 cozucu=lambda m: plani_birlestir(onceki, json_coz(m, en_az=1), simdi))
                            birlesik["uyarilar"] = guvenlik_kontrolu(birlesik, hafiza.gunluk_supp, hafiza.gunluk_yatis)
                            birlesik["olay"] = f"{simdi:%H:%M} · {olay}"
                            hafiza.gunluk_revize = birlesik  # ilk plan üstte olduğu gibi kalır
                            durum.update(label="Günün toparlandı ✅", state="complete", expanded=False)
                        except Exception as hata:
                            durum.update(label="Yeniden planlanamadı", state="error")
                            st.error(f"Biraz sonra tekrar dene. Hata: {hata}")

            revize = hafiza.get("gunluk_revize")
            if revize:
                st.markdown("#### ✅ Toparlanmış planın")
                st.caption(f'Ne oldu: {revize["olay"]} · 🆕 işaretliler değişen maddeler. Üstteki ilk plan karşılaştırma için duruyor.')
                if revize["ozet"]:
                    st.info(revize["ozet"])
                for uyari in revize["uyarilar"]:
                    st.warning(uyari)
                cizelge_goster(revize)

            son_hal = revize or gunluk  # JSON ve indirme her zaman en güncel plan için
            with st.expander("🔍 Bu planın JSON hali (kodun gördüğü veri)"):
                st.json(kaydedilebilir(son_hal))
            st.download_button("⬇️ Günlük planı indir (JSON)",
                               json.dumps(kaydedilebilir(son_hal), ensure_ascii=False, indent=2),
                               file_name="gunluk-plan.json", mime="application/json")

    # Yapay zekâ unutsa bile uyarı her zaman görünsün diye kodla da ekliyoruz
    st.warning("⚠️ Bu bir sağlık tavsiyesi değildir. Yeni bir programa başlamadan önce bir uzmana danışın.")
