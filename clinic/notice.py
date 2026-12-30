"""The public privacy notice (DPDP Act section 5), in three languages."""
import html
from .db import settings

PARTS = {
    "en": ("Privacy notice", "Who we are", "What we keep", "Patient name, age, phone number, appointments, visit notes written by the doctor, bills and WhatsApp chat messages.",
           "Why", "To book and manage appointments, send reminders and messages about your care, keep clinical and billing records, and meet legal duties.",
           "Who handles it for us", "Meta (WhatsApp), Vercel (hosting) and Supabase (database). We do not sell your data or use it for advertising.",
           "How long", "Records are kept while needed for your care and as the law requires, and for at least one year after processing. After an erasure request your details are removed from daily use and the sealed copy is destroyed after one year.",
           "Your rights", "Ask for a copy, correction or erasure of your data, withdraw consent, nominate someone to act for you, or complain. On WhatsApp choose \"My data & privacy\", or contact us. We reply within 90 days. If you are not satisfied you may complain to the Data Protection Board of India.",
           "Children", "For patients under 18, a parent or legal guardian must book and agree."),
    "hi": ("निजता सूचना", "हम कौन हैं", "हम क्या रखते हैं", "मरीज़ का नाम, उम्र, फ़ोन नंबर, अपॉइंटमेंट, डॉक्टर के लिखे नोट, बिल और व्हाट्सऐप संदेश।",
           "क्यों", "अपॉइंटमेंट बुक करने और संभालने, याद दिलाने व इलाज से जुड़े संदेश भेजने, चिकित्सा व बिल रिकॉर्ड रखने और कानूनी ज़िम्मेदारियाँ निभाने के लिए।",
           "हमारी ओर से कौन संभालता है", "Meta (व्हाट्सऐप), Vercel (होस्टिंग) और Supabase (डेटाबेस)। हम आपका डेटा न बेचते हैं, न विज्ञापन में इस्तेमाल करते हैं।",
           "कब तक", "रिकॉर्ड इलाज की ज़रूरत और कानून के अनुसार, तथा कम से कम एक वर्ष तक रखे जाते हैं। मिटाने के अनुरोध पर आपकी जानकारी रोज़ के उपयोग से हटा दी जाती है और सुरक्षित प्रति एक वर्ष बाद नष्ट कर दी जाती है।",
           "आपके अधिकार", "डेटा की प्रति, सुधार या मिटाने का अनुरोध करें, सहमति वापस लें, अपनी ओर से किसी को नामित करें या शिकायत करें। व्हाट्सऐप पर \"मेरा डेटा और निजता\" चुनें या हमसे संपर्क करें। हम 90 दिनों में जवाब देते हैं। संतुष्ट न हों तो भारतीय डेटा संरक्षण बोर्ड से शिकायत कर सकते हैं।",
           "बच्चे", "18 वर्ष से कम के मरीज़ के लिए माता-पिता या कानूनी अभिभावक को ही बुक करना और सहमति देनी होगी।"),
    "mr": ("गोपनीयता सूचना", "आम्ही कोण", "आम्ही काय साठवतो", "रुग्णाचे नाव, वय, फोन नंबर, अपॉइंटमेंट, डॉक्टरांनी लिहिलेल्या नोंदी, बिले आणि व्हॉट्सअॅप संदेश.",
           "कशासाठी", "अपॉइंटमेंट बुक करणे व सांभाळणे, आठवण व उपचारासंबंधी संदेश पाठवणे, वैद्यकीय व बिलाच्या नोंदी ठेवणे आणि कायदेशीर जबाबदाऱ्या पार पाडणे.",
           "आमच्या वतीने कोण हाताळते", "Meta (व्हॉट्सअॅप), Vercel (होस्टिंग) आणि Supabase (डेटाबेस). आम्ही तुमचा डेटा विकत नाही किंवा जाहिरातीसाठी वापरत नाही.",
           "किती काळ", "नोंदी उपचारासाठी आवश्यक तोपर्यंत व कायद्यानुसार, तसेच किमान एक वर्ष ठेवल्या जातात. नष्ट करण्याच्या विनंतीनंतर तुमची माहिती दैनंदिन वापरातून काढली जाते आणि सीलबंद प्रत एक वर्षानंतर नष्ट केली जाते.",
           "तुमचे हक्क", "डेटाची प्रत, दुरुस्ती किंवा नष्ट करण्याची विनंती करा, संमती मागे घ्या, तुमच्या वतीने कोणाचे नामनिर्देशन करा किंवा तक्रार करा. व्हॉट्सअॅपवर \"माझा डेटा व गोपनीयता\" निवडा किंवा आमच्याशी संपर्क साधा. आम्ही 90 दिवसांत उत्तर देतो. समाधान न झाल्यास भारतीय डेटा संरक्षण मंडळाकडे तक्रार करू शकता.",
           "मुले", "18 वर्षांखालील रुग्णासाठी आई-वडील किंवा कायदेशीर पालकांनीच बुक करावे आणि संमती द्यावी."),
}


def page():
    s, e = settings(), html.escape
    out = ['<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
           f"<title>Privacy notice - {e(s['clinic_name'])}</title>",
           "<style>body{font:16px/1.55 system-ui,sans-serif;max-width:40rem;margin:auto;padding:1rem}</style>",
           '<p><a href="#en">English</a> | <a href="#hi">हिंदी</a> | <a href="#mr">मराठी</a></p>']
    for lang, p in PARTS.items():
        who = f"{s['clinic_name']}, {s['address']}. {s['privacy_contact']}"
        out.append(f'<section id="{lang}" lang="{lang}"><h1>{p[0]}</h1><h2>{p[1]}</h2><p>{e(who)}</p>')
        out += [f"<h2>{p[i]}</h2><p>{p[i + 1]}</p>" for i in range(2, len(p), 2)]
        out.append("</section>")
    return "".join(out)
