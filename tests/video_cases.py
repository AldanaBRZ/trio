"""Invented names shared by the matcher, video search and Studio page tests."""

# Title, language field and MP4 names. Ranks are 2 for full names, 1 for partial matches and 0 for no match.
FILES = [
    ("04 EN Lantern", "English", {
        "04 EN Lantern": 2, "04_EN_LANTERN": 2, "04_Lantern_EN": 2, "4 [EN] Lantern": 2, "EN_04_Lantern": 1, "04 – EN – Lantern": 2,
        "04_ES_Lantern": 1, "04 EN Lantern 2": 1, "04-05 Lantern EN": 1, "04 EN Lantern 1080p": 1, "04B EN Lantern": 1,
        "2026-12-31_Lantern_EN": 1, "Lantern": 1, "04": 1, "04 Harbor": 1, "05 EN Harbor": 0, "Sunset_v2": 0}),
    ("04 EN Room 101", "English", {"04 EN Room 101": 2, "04 EN Room 102": 1}),
    ("AI 101 Basics", "English", {"UX 101 Guide": 0}),
    ("04 EN Apollo 11", "English", {"04 EN Apollo 11": 2, "04 EN Apollo 13": 1}),
    ("04 EN Back to the 80s", "", {"04 EN Back to the 80s": 2, "04 EN Back to the 90s": 1}),
    ("04 EN French Press", "English", {"04 EN French Press": 2, "04 French Press EN": 2, "04 EN Press": 1}),
    ("04 EN Short Film", "", {"04 EN Short Film": 2, "04 EN Short": 1, "04 EN Short Episode": 1}),
    ("04b DE NOCHE", "Spanish", {"04B De Noche": 2, "04B_DE_NOCHE_ES": 2, "04b_ES_de_noche": 2, "04 De Noche": 1}),
    ("01 De Noche", "Spanish", {"01 De Noche": 2, "01_ES_De_Noche": 2, "01_DE_NOCHE_ES_v2": 1, "01_FR_De_Noche": 1}),
    ("01 It Moves", "English", {"01_EN_It_Moves": 2, "01 It Moves": 2, "01 Moves": 1}),
    ("SUNSET EN", "", {"Sunset_EN": 2, "Sunset": 1, "Sunset_ES": 1}),
    ("Sunset", "Spanish", {"Sunset": 2, "Sunset (ES)": 2, "Sunset [EN]": 1, "Sunset_ES_final": 1, "Harbor": 0}),
    ("04 JA 桜", "Japanese", {"04 JA 桜": 2, "04 EN 桜": 1}),
    ("04 HI मेरा", "Hindi", {"04 HI मेरा": 2, "04 HI मेरे": 1}),
    ("Espan\u0303a", "", {"Espa\u00f1a": 2, "Espana": 0}),
    ("9" * 5000, "", {"Lantern": 0}),
    ("!!!", "", {"---": 0}),
    ("0A Intro", "", {"0A Intro": 2, "A Intro": 1}),
    ("04 EN 2.05", "", {"04 EN 2.05": 2, "04 EN 2.5": 1}),
]

# Title, language field, number and language that join two languages into one entry.
ENTRIES = [
    ("04 EN Lantern", "", "4", "en"), ("04 ES Farol", "", "4", "es"), ("04B Lantern EN", "", "4b", "en"),
    ("01 De Noche", "Spanish", "1", "es"),
    ("04 - 1984 EN", "English", "4", "en"), ("04. 2001 ES", "Spanish", "4", "es"),
    ("05 ES Harbor", "English", "5", "en"), ("Sunset ES", "", None, "es"), ("04 – EN – Lantern", "", "4", "en"),
    # Unsure: these stay entries of their own.
    ("01 DE NOCHE", "", "1", ""), ("04b DE NOCHE", "", "4b", ""), ("04b IT MOVES", "", "4b", ""), ("04 EN 桜", "", "4", ""),
    ("04 It Moves", "", "4", ""), ("1080p Lantern EN", "", None, "en"), ("2026-01-01 Lantern ES", "", None, "es"),
    ("AI 101 Basics", "English", None, "en"), ("UX 101 Guide", "Spanish", None, "es"), ("EN 04B Lantern", "", None, "en"),
    ("04-05 Lantern EN", "", None, "en"), ("1.5 Interlude EN", "", None, "en"), ("16:9 Trailer", "English", None, "en"),
    ("04 - 05 Lantern EN", "", None, "en"), ("1. 5 Interlude EN", "", None, "en"),
    ("24/7 News", "English", None, "en"), ("50% Off", "English", None, "en"),
    ("04 DE NOCHE v2", "", "4", ""), ("04 DE NOCHE (cut)", "", "4", ""), ("0A Intro", "", "0a", ""),
    ("04 EN Lantern ES", "", "4", ""), ("Apollo Mission 11 EN", "", None, "en"),
]

PAIRS = [(f"{n} {words}" if n == "01" else f"{n} {tag} {words}", field if n == "01" else "")
         for n in ("01", "02", "03", "04", "04B", "05", "06", "07", "08", "09")
         for tag, field, words in (("EN", "English", "It Floats"), ("ES", "Spanish", "En el Mar de Papel"))]
