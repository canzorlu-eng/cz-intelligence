"""Interface language. English is the source text; Turkish comes from the dictionary below."""

_lang = "en"


def use(lang: str | None) -> None:
    """Follows the language of the last browser request, so background jobs write in it too. shortcut: one global, enough for a single user."""
    global _lang
    if lang in ("en", "tr"):
        _lang = lang


def language() -> str:
    return "Turkish" if _lang == "tr" else "English"


def tr(text: str, /, **values) -> str:
    text = TR.get(text, text) if _lang == "tr" else text
    return text.format(**values) if values else text


TAKEDOWN_KEY = """Subject: Request to erase personal data

To whom it may concern,

The page below publishes a photo of me without my explicit consent:

{url}

An image of my face is my personal data. Under Article 17 of the GDPR, or the equivalent law that applies to you, I ask you to:

1. Delete the image and all copies of it.
2. Tell any third parties who received the data about this request.
3. Confirm the outcome to me in writing within 30 days.

Full name:
Contact:
Date:
"""

TR = {
    "This result has no source address": "Bu sonucun kaynak adresi yok",
    "The site does not allow crawling in robots.txt": "Site robots.txt ile taramaya izin vermiyor",
    "{name} can be at most {n} characters": "{name} en fazla {n} karakter olabilir",
    "Enter at least one word to search for": "Aranacak en az bir kelime yaz",
    "A photo can be at most 10 MB": "Fotoğraf en fazla 10 MB olabilir",
    "A plan can have at most {n} steps": "Plan en fazla {n} adım olabilir",
    "A relation must join two different entities of the same case": "İlişki aynı vakadaki iki farklı varlık arasında olmalı",
    "A relation needs evidence from this case": "İlişki için bu vakadan bir kanıt gerekli",
    "A username is 2-40 characters: letters, digits, dot, dash and underscore": "Kullanıcı adı 2-40 karakter olmalı; harf, rakam, nokta, tire ve alt çizgi içerebilir",
    "A valid face search (under 48 hours old) is required": "Geçerli (48 saatten yeni) bir yüz araması gerekli",
    "Candidate match {score}%": "Aday eşleşme %{score}",
    "Case not found": "Vaka bulunamadı",
    "Choose at least one network": "En az bir ağ seç",
    "Choose at least one source": "En az bir kaynak seç",
    "Compared the photos of {n} out of {total} candidate profiles": "{total} aday profilden {n} tanesinin fotoğrafı karşılaştırıldı",
    "Could not open the page: {error}": "Sayfa açılamadı: {error}",
    "Could not read the image": "Görsel okunamadı",
    "Could not resolve {host}": "{host} çözülemedi",
    "Craft not found": "Araç bulunamadı",
    "External source did not respond: {error}": "Dış kaynak yanıt vermedi: {error}",
    "FACECHECK_API_TOKEN is not set": "FACECHECK_API_TOKEN tanımlı değil",
    "Face alerts can only be set for yourself or people who gave consent": "Yüz alarmı yalnızca kendin ya da rızası olan kişiler için kurulabilir",
    "Face match {score}% · {domain}": "Yüz eşleşmesi %{score} · {domain}",
    "Face match {score}%: {person}": "Yüz eşleşmesi %{score}: {person}",
    "FaceCheck timed out": "FaceCheck zaman aşımına uğradı",
    "Faces that look young enough to be under age are not searched (estimated age under 21)": "Reşit olmayabilecek kadar genç görünen yüzler aranmaz (tahmini yaş 21 altı)",
    "In the case: '{text}'": "Vaka içinde: '{text}'",
    "Invalid Telegram channel: {channel}": "Geçersiz Telegram kanalı: {channel}",
    "Invalid origin": "Geçersiz kaynak",
    "Local result not found": "Yerel sonuç bulunamadı",
    "Monitor not found": "İzleme bulunamadı",
    "Moving together ({kind})": "Birlikte hareket ({kind})",
    "No face found in photo {n}": "{n}. fotoğrafta yüz bulunamadı",
    "No match in the local index": "Yerel indekste eşleşme yok",
    "No step produced evidence": "Hiçbir adım kanıt üretmedi",
    "No thumbnail": "Küçük resim yok",
    "OPENAI_API_KEY is not set": "OPENAI_API_KEY tanımlı değil",
    "OpenAI request failed: {error}": "OpenAI isteği başarısız: {error}",
    "OpenAI returned invalid JSON": "OpenAI geçersiz JSON döndürdü",
    "Post not found": "Gönderi bulunamadı",
    "Precondition not met: {tools}": "Ön koşul sağlanmadı: {tools}",
    "Profile matching needs a name": "Profil eşleştirme için isim gerekli",
    "Proposal not found": "Öneri bulunamadı",
    "Result not found": "Sonuç bulunamadı",
    "Run not found": "Çalışma bulunamadı",
    "SEARCH4FACES_API_KEY is not set": "SEARCH4FACES_API_KEY tanımlı değil",
    "Scan for '{username}'": "'{username}' taraması",
    "Scanned {checked} sites: {found} matches, {unreachable} unreachable. The same name does not mean the same person.": "{checked} site tarandı: {found} eşleşme, {unreachable} siteye ulaşılamadı. Aynı ad aynı kişi demek değildir.",
    "Search not found": "Arama bulunamadı",
    "Sign in required": "Giriş gerekli",
    "Site crawl #{job} started": "Site taraması #{job} başladı",
    "Social networks are not crawled; use profile search instead": "Sosyal ağlar taranmaz; bunun için profil aramasını kullan",
    "Sources that did not respond": "Yanıt vermeyen kaynaklar",
    "Step {n} ({tool}): {error}": "Adım {n} ({tool}): {error}",
    "The OpenAI key is invalid. Check OPENAI_API_KEY in .env.": "OpenAI anahtarı geçersiz. .env içindeki OPENAI_API_KEY değerini kontrol et.",
    "The OpenAI response was incomplete or refused": "OpenAI yanıtı tamamlanamadı veya reddedildi",
    "The entity name cannot be empty": "Varlık adı boş olamaz",
    "The image is too large, 25 megapixels at most": "Görsel çok büyük, en fazla 25 megapiksel olabilir",
    "The page did not return HTML (HTTP {status})": "Sayfa HTML döndürmedi (HTTP {status})",
    "The photo must contain exactly one face": "Fotoğrafta tam olarak bir yüz olmalı",
    "The photo quality is low, results may be misleading": "Fotoğraf kalitesi düşük, sonuçlar yanıltıcı olabilir",
    "The photos seem to show different people": "Fotoğraflar farklı kişilere ait görünüyor",
    "The plan does not fit the ontology rules": "Plan ontoloji kurallarına uymuyor",
    "The plan is empty": "Plan boş",
    "The source address must start with http:// or https://": "Kaynak adresi http:// veya https:// ile başlamalı",
    "This person is on the opt-out list": "Bu kişi arama dışı (opt-out) listesinde",
    "This run is not waiting for approval": "Bu çalışma onay beklemiyor",
    "This search has expired, upload the photo again": "Aramanın süresi dolmuş, fotoğrafı yeniden yükle",
    "Too many failed attempts. Try again in 15 minutes.": "Çok fazla hatalı deneme. 15 dakika sonra tekrar dene.",
    "Traffic summary": "Trafik özeti",
    "Undefined effect: {effect}": "Tanımsız etki: {effect}",
    "Undefined entity type: {type}": "Tanımsız varlık tipi: {type}",
    "Undefined relation: {rel}": "Tanımsız ilişki: {rel}",
    "Undefined tool: {tool}": "Tanımsız araç: {tool}",
    "Unexpected error, details: make logs": "Beklenmeyen hata, ayrıntı: make logs",
    "Unknown search4faces database: {source}": "Bilinmeyen search4faces veritabanı: {source}",
    "Upload at most 20 photos": "En fazla 20 fotoğraf yüklenebilir",
    "Write a justification of at least 10 characters for this basis": "Bu dayanak için en az 10 karakterlik gerekçe yaz",
    "Wrong password": "Parola hatalı",
    "[no evidence]": "[kanıtsız]",
    "date unknown": "tarih bilinmiyor",
    "expected arguments: {args}": "beklenen argümanlar: {args}",
    "identity not verified": "kimlik doğrulanmadı",
    "no bio": "biyografi yok",
    "only http and https addresses are supported": "yalnızca http ve https adresleri desteklenir",
    "response is larger than {n} bytes": "yanıt {n} bayttan büyük",
    "search engines did not respond: ": "arama motorları yanıt vermedi: ",
    "search4faces found no face in the image": "search4faces görselde yüz bulamadı",
    "this case has no such face search, or it has expired": "bu vakada böyle bir yüz araması yok ya da süresi dolmuş",
    "{effect} is not permitted by the goal": "{effect} hedefte izinli değil",
    "{effect} is prohibited by the goal": "{effect} hedefte yasaklanmış",
    "{host} is not on the public internet": "{host} genel internette değil",
    "{name} must be of type {type}": "{name} tipi {type} olmalı",
    "{name} must be one of: {options}": "{name} şu değerlerden biri olmalı: {options}",
    "{tool} must run first": "önce {tool} çalışmalı",
    "{url} is being crawled in the background; results appear on the Faces screen": "{url} arka planda taranıyor, sonuçlar Yüz ekranında görünür",
    # Letter template in faces/routes.py
    TAKEDOWN_KEY: """Konu: Kişisel verilerin silinmesi talebi

Sayın yetkili,

Aşağıdaki adreste, açık rızam olmaksızın fotoğrafım yayımlanmaktadır:

{url}

Yüz görüntüm kişisel verimdir. 6698 sayılı KVKK'nin 7. ve 11. maddeleri ile, uygulanabildiği ölçüde GDPR'in 17. maddesi uyarınca:

1. Görselin ve kopyalarının silinmesini,
2. Verinin aktarıldığı üçüncü kişilere bu talebin bildirilmesini,
3. Sonucun en geç 30 gün içinde yazılı olarak tarafıma iletilmesini talep ederim.

Ad Soyad:
İletişim:
Tarih:
""",
}
