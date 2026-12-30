"""Every message a patient can receive, in English, Hindi and Marathi.

The admin can override any of these from the dashboard (table cms.texts).
Entries named tpl.* are also the WhatsApp templates; they use {{1}}, {{2}}; the rest use {name}.
"""
import re
from datetime import datetime
from .db import q, one

LANGS = {"en": "English", "hi": "हिंदी", "mr": "मराठी"}
T = {}


def _(key, en, hi, mr, max_len=1000):
    T[key] = {"en": en, "hi": hi, "mr": mr, "max": max_len}


def button(key, en, hi, mr):
    _(key, en, hi, mr, 20)


# ---------- menu and information ----------
_("welcome", "Welcome to {clinic}. How can we help?", "{clinic} में आपका स्वागत है। हम कैसे मदद करें?", "{clinic} मध्ये आपले स्वागत आहे. आम्ही कशी मदत करू?")
button("m.book", "Book appointment", "अपॉइंटमेंट लें", "अपॉइंटमेंट घ्या")
button("m.mine", "My appointments", "मेरी अपॉइंटमेंट", "माझ्या अपॉइंटमेंट")
button("m.info", "Clinic information", "क्लिनिक की जानकारी", "क्लिनिकची माहिती")
button("m.staff", "Talk to staff", "स्टाफ से बात करें", "स्टाफशी बोला")
button("m.lang", "भाषा / Language", "भाषा / Language", "भाषा / Language")
button("m.privacy", "My data & privacy", "मेरा डेटा और निजता", "माझा डेटा व गोपनीयता")
button("choose", "Choose", "चुनें", "निवडा")
_("lang.ask", "Please choose your language / अपनी भाषा चुनें / तुमची भाषा निवडा", "Please choose your language / अपनी भाषा चुनें / तुमची भाषा निवडा", "Please choose your language / अपनी भाषा चुनें / तुमची भाषा निवडा")
_("info", "{clinic}\nTimings: {timings}\nAddress: {address}\nServices: {services}\nFees:\n{fees}", "{clinic}\nसमय: {timings}\nपता: {address}\nसेवाएँ: {services}\nफ़ीस:\n{fees}", "{clinic}\nवेळ: {timings}\nपत्ता: {address}\nसेवा: {services}\nशुल्क:\n{fees}")
_("fallback", "Sorry, I can only help with clinic tasks. Please choose an option.", "माफ़ कीजिए, मैं केवल क्लिनिक के कामों में मदद कर सकता हूँ। कृपया एक विकल्प चुनें।", "क्षमस्व, मी फक्त क्लिनिकच्या कामांमध्ये मदत करू शकतो. कृपया एक पर्याय निवडा.")
_("not_set_up", "Online booking is not set up yet. Please choose Talk to staff.", "ऑनलाइन बुकिंग अभी शुरू नहीं हुई है। कृपया \"स्टाफ से बात करें\" चुनें।", "ऑनलाइन बुकिंग अजून सुरू झालेली नाही. कृपया \"स्टाफशी बोला\" निवडा.")

# ---------- registration and consent ----------
_("ask.name", "Please type the patient's full name.", "कृपया मरीज़ का पूरा नाम लिखें।", "कृपया रुग्णाचे पूर्ण नाव लिहा.")
_("ask.age", "Thanks. How old is {name}? Reply with a number.", "धन्यवाद। {name} की उम्र क्या है? अंकों में लिखें।", "धन्यवाद. {name} यांचे वय किती? अंकात लिहा.")
_("ask.age_again", "Please reply with the age as a number.", "कृपया उम्र अंकों में लिखें।", "कृपया वय अंकात लिहा.")
_("consent", "{clinic} will store the patient's name, age, this phone number, appointments and chat messages, to book and manage appointments and send messages about them. You can get a copy, correct or erase your data, withdraw consent (menu: My data & privacy) or complain to the clinic ({contact}) or the Data Protection Board of India. Details: {url}\n\nDo you agree?",
  "{clinic} अपॉइंटमेंट बुक करने, संभालने और उनसे जुड़े संदेश भेजने के लिए मरीज़ का नाम, उम्र, यह फ़ोन नंबर, अपॉइंटमेंट और चैट संदेश रखेगा। आप अपने डेटा की प्रति ले सकते हैं, उसे सुधार या मिटवा सकते हैं, सहमति वापस ले सकते हैं (मेनू: मेरा डेटा और निजता) या क्लिनिक ({contact}) अथवा भारतीय डेटा संरक्षण बोर्ड से शिकायत कर सकते हैं। विवरण: {url}\n\nक्या आप सहमत हैं?",
  "{clinic} अपॉइंटमेंट बुक करणे, सांभाळणे आणि त्याबद्दल संदेश पाठवणे यासाठी रुग्णाचे नाव, वय, हा फोन नंबर, अपॉइंटमेंट आणि चॅट संदेश साठवेल. तुम्ही तुमच्या डेटाची प्रत घेऊ शकता, तो दुरुस्त किंवा नष्ट करून घेऊ शकता, संमती मागे घेऊ शकता (मेनू: माझा डेटा व गोपनीयता) किंवा क्लिनिककडे ({contact}) अथवा भारतीय डेटा संरक्षण मंडळाकडे तक्रार करू शकता. तपशील: {url}\n\nतुम्ही सहमत आहात का?", 1000)
_("consent.child", "The patient is under 18. Reply only if you are the parent or legal guardian.", "मरीज़ 18 साल से कम है। केवल माता-पिता या कानूनी अभिभावक ही जवाब दें।", "रुग्ण 18 वर्षांखालील आहे. फक्त आई-वडील किंवा कायदेशीर पालकांनीच उत्तर द्यावे.")
button("agree", "I agree", "मैं सहमत हूँ", "मी सहमत आहे")
button("no", "No", "नहीं", "नाही")

# ---------- booking ----------
_("who", "Who is this appointment for?", "यह अपॉइंटमेंट किसके लिए है?", "ही अपॉइंटमेंट कोणासाठी आहे?")
button("someone", "Someone else", "कोई और", "इतर कोणी")
_("pick.doctor", "Choose a doctor", "डॉक्टर चुनें", "डॉक्टर निवडा")
_("pick.date", "Choose a date", "तारीख चुनें", "तारीख निवडा")
_("pick.date_none", "No free times. Join the waitlist?", "कोई समय खाली नहीं है। प्रतीक्षा सूची में जुड़ें?", "कोणतीही वेळ रिकामी नाही. प्रतीक्षा यादीत नाव नोंदवायचे?")
_("pick.time", "Choose a time", "समय चुनें", "वेळ निवडा")
_("no_times", "No free times right now.", "अभी कोई समय खाली नहीं है।", "सध्या कोणतीही वेळ रिकामी नाही.")
button("later.dates", "Later dates", "आगे की तारीखें", "पुढील तारखा")
button("later.times", "Later times", "बाद के समय", "नंतरच्या वेळा")
button("join.waitlist", "Join waitlist", "प्रतीक्षा सूची", "प्रतीक्षा यादी")
_("held", "Held for 5 minutes: {when}. Confirm?", "{when} का समय 5 मिनट के लिए रोका गया है। पक्का करें?", "{when} ही वेळ 5 मिनिटांसाठी राखून ठेवली आहे. निश्चित करायची?")
button("confirm", "Confirm", "पक्का करें", "निश्चित करा")
button("cancel", "Cancel", "रद्द करें", "रद्द करा")
button("resch", "Reschedule", "समय बदलें", "वेळ बदला")
_("booked", "Booked: {doctor}, {when}.\nRef {ref}\n{clinic}, {address}", "बुक हो गई: {doctor}, {when}।\nसंदर्भ {ref}\n{clinic}, {address}", "बुक झाली: {doctor}, {when}.\nसंदर्भ {ref}\n{clinic}, {address}")
_("rescheduled", "Rescheduled: {doctor}, {when}.\nRef {ref}\n{clinic}, {address}", "नया समय तय हुआ: {doctor}, {when}।\nसंदर्भ {ref}\n{clinic}, {address}", "नवीन वेळ ठरली: {doctor}, {when}.\nसंदर्भ {ref}\n{clinic}, {address}")
_("wl.days", "Which days work for you?", "कौन से दिन ठीक रहेंगे?", "कोणते दिवस सोयीचे आहेत?")
button("wl.3", "Next 3 days", "अगले 3 दिन", "पुढील 3 दिवस")
button("wl.7", "Next 7 days", "अगले 7 दिन", "पुढील 7 दिवस")
button("wl.14", "Next 14 days", "अगले 14 दिन", "पुढील 14 दिवस")
_("wl.time", "What time of day?", "दिन का कौन सा समय?", "दिवसातील कोणती वेळ?")
button("morning", "Morning", "सुबह", "सकाळ")
button("afternoon", "Afternoon", "दोपहर", "दुपार")
button("evening", "Evening", "शाम", "संध्याकाळ")
button("any", "Any time", "कोई भी समय", "कोणतीही वेळ")
_("wl.joined", "You are on the waitlist. We will message you when a slot opens.", "आप प्रतीक्षा सूची में हैं। समय खाली होने पर हम संदेश भेजेंगे।", "तुमचे नाव प्रतीक्षा यादीत आहे. वेळ रिकामी झाल्यावर आम्ही संदेश पाठवू.")
_("wl.stay", "No problem. You stay on the waitlist.", "कोई बात नहीं। आप प्रतीक्षा सूची में बने रहेंगे।", "हरकत नाही. तुमचे नाव प्रतीक्षा यादीत राहील.")
_("none_upcoming", "You have no upcoming appointments.", "आपकी कोई आने वाली अपॉइंटमेंट नहीं है।", "तुमची कोणतीही आगामी अपॉइंटमेंट नाही.")
_("pick.appt", "Choose an appointment", "अपॉइंटमेंट चुनें", "अपॉइंटमेंट निवडा")
_("view", "{doctor}, {when}. Ref {ref}", "{doctor}, {when}। संदर्भ {ref}", "{doctor}, {when}. संदर्भ {ref}")
_("not_found", "That appointment was not found.", "वह अपॉइंटमेंट नहीं मिली।", "ती अपॉइंटमेंट सापडली नाही.")
_("confirmed", "Thank you, your appointment is confirmed.", "धन्यवाद, आपकी अपॉइंटमेंट पक्की है।", "धन्यवाद, तुमची अपॉइंटमेंट निश्चित झाली आहे.")
_("too_late", "It is too close to the appointment to change it here. Our staff will help you.", "अपॉइंटमेंट बहुत पास है, इसलिए यहाँ बदलाव नहीं हो सकता। हमारा स्टाफ मदद करेगा।", "अपॉइंटमेंट खूप जवळ आली आहे, त्यामुळे येथे बदल करता येणार नाही. आमचा स्टाफ मदत करेल.")
_("cancelled", "Your appointment is cancelled.", "आपकी अपॉइंटमेंट रद्द कर दी गई है।", "तुमची अपॉइंटमेंट रद्द केली आहे.")

# ---------- errors ----------
_("e.day", "There is already an appointment with this doctor that day.", "उस दिन इस डॉक्टर के साथ पहले से अपॉइंटमेंट है।", "त्या दिवशी या डॉक्टरांकडे आधीच अपॉइंटमेंट आहे.")
_("e.taken", "That time was just taken. Please choose another.", "वह समय अभी-अभी भर गया। कृपया दूसरा चुनें।", "ती वेळ नुकतीच भरली. कृपया दुसरी निवडा.")
_("e.gone", "That time is no longer available. Please choose another.", "वह समय अब उपलब्ध नहीं है। कृपया दूसरा चुनें।", "ती वेळ आता उपलब्ध नाही. कृपया दुसरी निवडा.")
_("e.expired", "That hold has expired. Please choose the time again.", "रोका गया समय छूट गया। कृपया समय फिर चुनें।", "राखीव वेळेची मुदत संपली. कृपया वेळ पुन्हा निवडा.")
_("e.offer", "That offer was not found.", "वह प्रस्ताव नहीं मिला।", "तो प्रस्ताव सापडला नाही.")

# ---------- staff, safety, opt-out ----------
_("handover", "Our staff will reply or call you soon.", "हमारा स्टाफ जल्द ही जवाब देगा या फ़ोन करेगा।", "आमचा स्टाफ लवकरच उत्तर देईल किंवा फोन करेल.")
_("not_understood", "I could not understand that. Our staff will help you shortly.", "मैं समझ नहीं पाया। हमारा स्टाफ जल्द ही मदद करेगा।", "मला ते समजले नाही. आमचा स्टाफ लवकरच मदत करेल.")
_("emergency", "If this is an emergency, call 112 or go to the nearest hospital now. Our staff have been alerted.", "अगर यह आपात स्थिति है, तो तुरंत 112 पर फ़ोन करें या नज़दीकी अस्पताल जाएँ। हमारे स्टाफ को सूचना दे दी गई है।", "ही आणीबाणी असल्यास लगेच 112 वर फोन करा किंवा जवळच्या रुग्णालयात जा. आमच्या स्टाफला कळवले आहे.")
_("stop", "You will not receive promotional messages. Send STOP REMINDERS to also end appointment reminders.", "आपको प्रचार संदेश नहीं भेजे जाएँगे। अपॉइंटमेंट की याद दिलाने वाले संदेश भी बंद करने के लिए STOP REMINDERS भेजें।", "तुम्हाला प्रचार संदेश पाठवले जाणार नाहीत. अपॉइंटमेंटची आठवण करून देणारे संदेशही बंद करण्यासाठी STOP REMINDERS पाठवा.")
_("rem.off", "Reminders are off. Send START REMINDERS to turn them on.", "याद दिलाने वाले संदेश बंद हैं। चालू करने के लिए START REMINDERS भेजें।", "आठवण संदेश बंद आहेत. सुरू करण्यासाठी START REMINDERS पाठवा.")
_("rem.on", "Reminders are on.", "याद दिलाने वाले संदेश चालू हैं।", "आठवण संदेश सुरू आहेत.")

# ---------- privacy requests ----------
_("p.ask", "What would you like to do with your data? Details: {url}", "आप अपने डेटा के साथ क्या करना चाहते हैं? विवरण: {url}", "तुम्हाला तुमच्या डेटाबाबत काय करायचे आहे? तपशील: {url}")
button("p.access", "Get a copy", "प्रति चाहिए", "प्रत हवी")
button("p.correction", "Correct my details", "जानकारी सुधारें", "माहिती दुरुस्त करा")
button("p.erasure", "Erase my data", "डेटा मिटाएँ", "डेटा नष्ट करा")
button("p.withdraw", "Withdraw consent", "सहमति वापस लें", "संमती मागे घ्या")
button("p.grievance", "Make a complaint", "शिकायत करें", "तक्रार करा")
_("p.logged", "Request {ref} is recorded. The clinic will respond by {due}. Contact: {contact}", "अनुरोध {ref} दर्ज हो गया है। क्लिनिक {due} तक जवाब देगा। संपर्क: {contact}", "विनंती {ref} नोंदवली आहे. क्लिनिक {due} पर्यंत उत्तर देईल. संपर्क: {contact}")
_("p.withdrawn", "Your consent is withdrawn and we will stop sending messages on our own. Existing appointments stay booked until you cancel them. Request {ref}.", "आपकी सहमति वापस ले ली गई है और अब हम अपनी ओर से संदेश नहीं भेजेंगे। पहले से बुक अपॉइंटमेंट रद्द करने तक बनी रहेंगी। अनुरोध {ref}।", "तुमची संमती मागे घेतली आहे आणि आम्ही स्वतःहून संदेश पाठवणार नाही. आधी बुक केलेल्या अपॉइंटमेंट रद्द करेपर्यंत कायम राहतील. विनंती {ref}.")

# ---------- messages the clinic starts (also the WhatsApp templates) ----------
_("tpl.appointment_reminder", "Hello {{1}}, a reminder of your appointment on {{2}} with {{3}}.", "नमस्ते {{1}}, आपको याद दिला दें कि {{2}} को {{3}} के साथ आपकी अपॉइंटमेंट है।", "नमस्कार {{1}}, आठवण: {{2}} रोजी {{3}} यांच्याकडे तुमची अपॉइंटमेंट आहे.")
_("tpl.appointment_soon", "Hello {{1}}, your appointment on {{2}} with {{3}} is coming up soon.", "नमस्ते {{1}}, {{2}} को {{3}} के साथ आपकी अपॉइंटमेंट जल्द ही है।", "नमस्कार {{1}}, {{2}} रोजी {{3}} यांच्याकडील तुमची अपॉइंटमेंट लवकरच आहे.")
_("tpl.appointment_confirmed", "Hello {{1}}, your appointment on {{2}} with {{3}} is booked.", "नमस्ते {{1}}, {{2}} को {{3}} के साथ आपकी अपॉइंटमेंट बुक हो गई है।", "नमस्कार {{1}}, {{2}} रोजी {{3}} यांच्याकडे तुमची अपॉइंटमेंट बुक झाली आहे.")
_("tpl.appointment_cancelled", "Sorry {{1}}, your appointment on {{2}} with {{3}} was cancelled by the clinic.", "क्षमा करें {{1}}, {{2}} को {{3}} के साथ आपकी अपॉइंटमेंट क्लिनिक ने रद्द कर दी है।", "क्षमस्व {{1}}, {{2}} रोजी {{3}} यांच्याकडील तुमची अपॉइंटमेंट क्लिनिकने रद्द केली आहे.")
_("tpl.missed_appointment", "Hello {{1}}, you missed your appointment on {{2}} with {{3}}.", "नमस्ते {{1}}, आप {{2}} को {{3}} के साथ अपनी अपॉइंटमेंट में नहीं आ सके।", "नमस्कार {{1}}, तुम्ही {{2}} रोजी {{3}} यांच्याकडील अपॉइंटमेंटला येऊ शकला नाहीत.")
_("tpl.follow_up", "Hello {{1}}, your follow-up with {{2}} is due.", "नमस्ते {{1}}, {{2}} के साथ आपकी अगली जाँच का समय हो गया है।", "नमस्कार {{1}}, {{2}} यांच्याकडे तुमच्या पुढील तपासणीची वेळ झाली आहे.")
_("tpl.waitlist_offer", "A slot with {{1}} on {{2}} is free. It is held for you for 15 minutes.", "आपके लिए {{1}} के साथ {{2}} का समय खाली हुआ है। यह 15 मिनट के लिए रोका गया है।", "तुमच्यासाठी {{1}} यांच्याकडे {{2}} ची वेळ रिकामी झाली आहे. ती 15 मिनिटांसाठी राखली आहे.")
button("b.pick_new", "Pick a new slot", "नया समय चुनें", "नवीन वेळ निवडा")
button("b.book_again", "Book again", "फिर बुक करें", "पुन्हा बुक करा")
button("b.book", "Book", "बुक करें", "बुक करा")
button("b.book_it", "Book it", "बुक करें", "बुक करा")
button("b.no_thanks", "No thanks", "नहीं, धन्यवाद", "नको, धन्यवाद")

# Buttons on each template, in the order Meta must have them.
TEMPLATES = {
    "appointment_reminder": ["confirm", "resch", "cancel"],
    "appointment_soon": [],
    "appointment_confirmed": ["resch", "cancel"],
    "appointment_cancelled": ["b.pick_new"],
    "missed_appointment": ["b.book_again"],
    "follow_up": ["b.book"],
    "waitlist_offer": ["b.book_it", "b.no_thanks"],
}

FIELD = re.compile(r"\{\{\d+\}\}|\{[a-z]+\}")


def overrides():
    return {(r["key"], r["lang"]): r["body"] for r in q("SELECT key,lang,body FROM cms.texts")}


def t(lang, key, **fields):
    lang = lang if lang in LANGS else "en"
    row = one("SELECT body FROM cms.texts WHERE key=%s AND lang=%s", key, lang)
    text = row["body"] if row else T[key][lang]
    return FIELD.sub(lambda m: str(fields.get(m.group().strip("{}"), m.group())), text)


def filled(lang, name, params):
    """A template body with {{n}} replaced by params."""
    return t(lang, "tpl." + name, **{str(i + 1): p for i, p in enumerate(params)})


def problem(key, body):
    """Why this wording cannot be saved, or None."""
    spec = T[key]
    if not body.strip():
        return "The message cannot be empty"
    if len(body) > spec["max"]:
        return f"Keep it within {spec['max']} characters"
    if sorted(FIELD.findall(body)) != sorted(FIELD.findall(spec["en"])):
        return "Keep exactly these placeholders: " + (" ".join(FIELD.findall(spec["en"])) or "none")
    if spec["max"] == 20 and "\n" in body:
        return "A button label must be one line"
    if key.startswith("tpl.") and (body.strip().startswith("{{") or body.strip().endswith("}}")):
        return "WhatsApp does not allow a template to start or end with a placeholder"
    return None


def lang_of(phone):
    c = one("SELECT language FROM cms.contacts WHERE phone=%s", phone)
    return (c and c["language"]) or "en"


DAYS = {"hi": ["सोम", "मंगल", "बुध", "गुरु", "शुक्र", "शनि", "रवि"], "mr": ["सोम", "मंगळ", "बुध", "गुरु", "शुक्र", "शनि", "रवि"]}
MONTHS = {"hi": ["जन", "फ़र", "मार्च", "अप्रैल", "मई", "जून", "जुल", "अग", "सित", "अक्टू", "नवं", "दिसं"],
          "mr": ["जाने", "फेब्रु", "मार्च", "एप्रिल", "मे", "जून", "जुलै", "ऑग", "सप्टें", "ऑक्टो", "नोव्हें", "डिसें"]}


def day_name(d, lang="en"):
    if lang not in DAYS:
        return d.strftime("%a %d %b")
    return f"{DAYS[lang][d.weekday()]} {d.day:02} {MONTHS[lang][d.month - 1]}"


def nice(s, lang="en"):
    d = datetime.fromisoformat(s)
    return f"{day_name(d, lang)}, {d.strftime('%I:%M %p')}"
