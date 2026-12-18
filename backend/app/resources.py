"""Static pointers to official help channels.

Kept in one place so the UI, the API and the model prompt all use the same
vetted list. The model is told NOT to quote any phone number or website that is
not in this list. Verify these on the official sites before a public launch.
"""

HELPLINES = [
    {"id": "emergency", "name": "National Emergency Number", "number": "112", "note": "Police, fire, ambulance"},
    {"id": "women", "name": "Women Helpline", "number": "181", "note": "Support for women in distress"},
    {"id": "women_police", "name": "Women in Distress (police)", "number": "1091", "note": ""},
    {"id": "child", "name": "CHILDLINE", "number": "1098", "note": "Children in need of care or protection"},
    {"id": "cyber", "name": "National Cyber Crime Helpline", "number": "1930", "note": "Report online financial fraud quickly"},
    {"id": "legal_aid", "name": "NALSA Legal Services Helpline", "number": "15100", "note": "Free legal aid information"},
    {"id": "consumer", "name": "National Consumer Helpline", "number": "1915", "note": "Consumer complaints"},
    {"id": "mental_health", "name": "Tele-MANAS", "number": "14416", "note": "Mental-health support"},
]

LINKS = [
    {"id": "indiacode", "name": "India Code (official Acts)", "url": "https://www.indiacode.nic.in"},
    {"id": "cybercrime", "name": "National Cyber Crime Reporting Portal", "url": "https://cybercrime.gov.in"},
    {"id": "consumer", "name": "National Consumer Helpline portal", "url": "https://consumerhelpline.gov.in"},
    {"id": "edaakhil", "name": "e-Daakhil (file consumer complaints online)", "url": "https://edaakhil.nic.in"},
    {"id": "nalsa", "name": "National Legal Services Authority", "url": "https://nalsa.gov.in"},
    {"id": "ecourts", "name": "eCourts Services", "url": "https://services.ecourts.gov.in"},
]

DISCLAIMER = {
    "en": "Nyaya AI gives general legal information for education. It is not legal advice and does not create a lawyer-client relationship. For your specific situation, consult a qualified advocate.",
    "ta": "நியாய AI கல்வி நோக்கத்திற்கான பொதுவான சட்டத் தகவலை மட்டுமே வழங்குகிறது. இது சட்ட ஆலோசனை அல்ல. உங்கள் குறிப்பிட்ட சூழலுக்கு தகுதிவாய்ந்த வழக்கறிஞரை அணுகவும்.",
}
