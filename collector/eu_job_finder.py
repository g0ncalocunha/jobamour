#!/usr/bin/env python3
"""
eu_job_finder.py - search EURES and other European job sources, then filter the
results against your countries, experience, languages, area and degree.

SETUP
    pip install requests truststore       (Python 3.10 or newer)

EXAMPLES
    python eu_job_finder.py --countries NL,DE,SE --area software \
        --experience 3 --languages en:C1,pt:C2 --degree bachelor

    python eu_job_finder.py --countries EU --area "marine biologist" --degree master
    python eu_job_finder.py --countries PT --area nursing --languages pt --days 7

FILTERS (leave one out and it is not applied)
    --countries    ISO codes or English names, comma separated. EU = all 27, EEA = EU + IS LI NO CH
    --area         a built-in field (see --list-areas) or any job words, comma separated
    --experience   the years of experience YOU have
    --languages    the languages YOU speak, with optional CEFR level: en:C1,de:B1,pt
    --degree       the highest level YOU hold:
                   none, secondary, vocational, bachelor, master, phd

    A job is dropped when it clearly asks for more than you have. When an ad does not
    say, the job is kept and the point is listed under "check yourself".
    Use --strict to drop those too.

SOURCES
    Official, no key:  eures (all EU/EEA countries and Switzerland), ba (Germany), jobtech (Sweden),
                       jobnet (Denmark), nav (Norway), vdab and actiris (Belgium), empleate (Spain),
                       jobsireland (Ireland), anofm (Romania), sluzby (Slovakia), cvvp (Latvia),
                       tootukassa (Estonia), dypa (Greece),
                       uradprace (Czechia, only with --czech-register)
    Official, free key: francetravail   set FRANCE_TRAVAIL_CLIENT_ID and FRANCE_TRAVAIL_CLIENT_SECRET
                                        (francetravail.io)
                       nav works without a key; NAV can give you your own as NAV_FEED_TOKEN
    Other countries' official sites are reached through EURES. --list-official shows them all.
    Private, no key:   arbeitnow (mostly Germany), jobicy and himalayas (remote jobs)
    Private, free key: adzuna   set ADZUNA_APP_ID and ADZUNA_APP_KEY (developer.adzuna.com)
                       jooble   set JOOBLE_API_KEY (jooble.org/api/about)

OUTPUT
    <out>.html (readable list), <out>.csv (spreadsheet), <out>.json (everything)
"""
from __future__ import annotations

import argparse
import base64
import csv
import html
import json
import os
import re
import sys
import threading
import time
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from urllib.parse import quote, unquote, urljoin, urlsplit

import requests

try:                            # optional: use the computer's own certificate store (Spain needs it)
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

# --------------------------------------------------------------------------
# Reference data
# --------------------------------------------------------------------------

# code: (English name, languages normally used in job ads, other names)
COUNTRIES = {
    "AT": ("Austria", ["de"], ["osterreich"]),
    "BE": ("Belgium", ["nl", "fr"], ["belgie", "belgique"]),
    "BG": ("Bulgaria", ["bg"], []),
    "HR": ("Croatia", ["hr"], ["hrvatska"]),
    "CY": ("Cyprus", ["el"], []),
    "CZ": ("Czechia", ["cs"], ["czech republic"]),
    "DK": ("Denmark", ["da"], ["danmark"]),
    "EE": ("Estonia", ["et"], []),
    "FI": ("Finland", ["fi", "sv"], ["suomi"]),
    "FR": ("France", ["fr"], []),
    "DE": ("Germany", ["de"], ["deutschland"]),
    "GR": ("Greece", ["el"], []),
    "HU": ("Hungary", ["hu"], []),
    "IE": ("Ireland", ["en"], []),
    "IT": ("Italy", ["it"], ["italia"]),
    "LV": ("Latvia", ["lv"], []),
    "LT": ("Lithuania", ["lt"], []),
    "LU": ("Luxembourg", ["fr", "de"], []),
    "MT": ("Malta", ["en"], []),
    "NL": ("Netherlands", ["nl"], ["the netherlands", "nederland", "holland"]),
    "PL": ("Poland", ["pl"], ["polska"]),
    "PT": ("Portugal", ["pt"], []),
    "RO": ("Romania", ["ro"], []),
    "SK": ("Slovakia", ["sk"], []),
    "SI": ("Slovenia", ["sl"], []),
    "ES": ("Spain", ["es"], ["espana"]),
    "SE": ("Sweden", ["sv"], ["sverige"]),
    "IS": ("Iceland", ["is"], []),
    "LI": ("Liechtenstein", ["de"], []),
    "NO": ("Norway", ["no"], ["norge"]),
    "CH": ("Switzerland", ["de", "fr", "it"], ["schweiz", "suisse"]),
}
NON_EU = {"IS", "LI", "NO", "CH"}
EURES_CODE = {"GR": "el"}                       # EURES uses EL for Greece

# Search words per field and language. Add your own fields or languages here.
AREAS = {
    "software": {"en": ["software developer", "software engineer"], "de": ["Softwareentwickler"],
                 "fr": ["développeur logiciel"], "es": ["desarrollador software"],
                 "pt": ["programador"], "it": ["sviluppatore software"],
                 "nl": ["softwareontwikkelaar"], "sv": ["systemutvecklare"], "pl": ["programista"]},
    "data": {"en": ["data analyst", "data scientist"], "de": ["Datenanalyst"],
             "fr": ["analyste de données"], "es": ["analista de datos"],
             "pt": ["analista de dados"], "it": ["analista dati"], "nl": ["data-analist"],
             "sv": ["dataanalytiker"], "pl": ["analityk danych"]},
    "it-support": {"en": ["IT support", "system administrator"], "de": ["Systemadministrator"],
                   "fr": ["technicien informatique"], "es": ["técnico informático"],
                   "pt": ["técnico de informática"], "it": ["tecnico informatico"],
                   "nl": ["systeembeheerder"], "sv": ["IT-tekniker"],
                   "pl": ["administrator systemów"]},
    "mechanical": {"en": ["mechanical engineer"], "de": ["Maschinenbauingenieur"],
                   "fr": ["ingénieur mécanique"], "es": ["ingeniero mecánico"],
                   "pt": ["engenheiro mecânico"], "it": ["ingegnere meccanico"],
                   "nl": ["werktuigbouwkundig"], "sv": ["maskiningenjör"],
                   "pl": ["inżynier mechanik"]},
    "electrical": {"en": ["electrical engineer"], "de": ["Elektroingenieur"],
                   "fr": ["ingénieur électrique"], "es": ["ingeniero eléctrico"],
                   "pt": ["engenheiro eletrotécnico"], "it": ["ingegnere elettrico"],
                   "nl": ["elektrotechnisch"], "sv": ["elingenjör"],
                   "pl": ["inżynier elektryk"]},
    "nursing": {"en": ["nurse"], "de": ["Pflegefachkraft"], "fr": ["infirmier"],
                "es": ["enfermero"], "pt": ["enfermeiro"], "it": ["infermiere"],
                "nl": ["verpleegkundige"], "sv": ["sjuksköterska"], "pl": ["pielęgniarka"]},
    "hospitality": {"en": ["waiter", "cook", "hotel"], "de": ["Koch", "Kellner"],
                    "fr": ["serveur", "cuisinier"], "es": ["camarero", "cocinero"],
                    "pt": ["empregado de mesa", "cozinheiro"], "it": ["cameriere", "cuoco"],
                    "nl": ["kok", "horecamedewerker"], "sv": ["kock", "servitör"],
                    "pl": ["kucharz", "kelner"]},
    "construction": {"en": ["construction worker"], "de": ["Bauarbeiter"],
                     "fr": ["ouvrier bâtiment"], "es": ["albañil"], "pt": ["pedreiro"],
                     "it": ["operaio edile"], "nl": ["bouwvakker"], "sv": ["byggnadsarbetare"],
                     "pl": ["pracownik budowlany"]},
    "logistics": {"en": ["warehouse worker", "logistics"], "de": ["Lagermitarbeiter"],
                  "fr": ["magasinier"], "es": ["mozo de almacén"], "pt": ["operador de armazém"],
                  "it": ["magazziniere"], "nl": ["magazijnmedewerker"], "sv": ["lagerarbetare"],
                  "pl": ["magazynier"]},
    "finance": {"en": ["accountant", "financial analyst"], "de": ["Buchhalter"],
                "fr": ["comptable"], "es": ["contable"], "pt": ["contabilista"],
                "it": ["contabile"], "nl": ["boekhouder"], "sv": ["redovisningsekonom"],
                "pl": ["księgowy"]},
    "marketing": {"en": ["marketing"], "sv": ["marknadsförare"], "pl": ["specjalista marketing"]},
    "sales": {"en": ["sales representative"], "de": ["Vertriebsmitarbeiter"],
              "fr": ["commercial"], "es": ["comercial ventas"], "pt": ["comercial vendas"],
              "it": ["addetto vendite"], "nl": ["verkoper"], "sv": ["säljare"],
              "pl": ["handlowiec"]},
    "teaching": {"en": ["teacher"], "de": ["Lehrer"], "fr": ["enseignant"], "es": ["profesor"],
                 "pt": ["professor"], "it": ["insegnante"], "nl": ["leraar"], "sv": ["lärare"],
                 "pl": ["nauczyciel"]},
    "research": {"en": ["researcher", "scientist"], "de": ["wissenschaftlicher Mitarbeiter"],
                 "fr": ["chercheur"], "es": ["investigador"], "pt": ["investigador"],
                 "it": ["ricercatore"], "nl": ["onderzoeker"], "sv": ["forskare"],
                 "pl": ["badacz"]},
}

# The same fields in the languages of the other national services
MORE_WORDS = {
    "software": "da:softwareudvikler no:systemutvikler,programvareutvikler fi:ohjelmistokehittäjä cs:programátor sk:programátor ro:programator et:tarkvaraarendaja lv:programmētājs el:προγραμματιστής hu:szoftverfejlesztő",
    "data": "da:dataanalytiker no:dataanalytiker fi:data-analyytikko cs:datový_analytik sk:dátový_analytik ro:analist_date et:andmeanalüütik lv:datu_analītiķis el:αναλυτής_δεδομένων hu:adatelemző",
    "it-support": "da:it-supporter no:it-konsulent fi:it-tukihenkilö cs:správce_sítě sk:správca_siete ro:administrator_rețea et:it-spetsialist lv:sistēmu_administrators el:τεχνικός_υπολογιστών hu:rendszergazda",
    "mechanical": "da:maskiningeniør no:maskiningeniør fi:koneinsinööri cs:strojní_inženýr sk:strojný_inžinier ro:inginer_mecanic et:mehaanikainsener lv:inženieris_mehāniķis el:μηχανολόγος hu:gépészmérnök",
    "electrical": "da:elektroingeniør no:elektroingeniør fi:sähköinsinööri cs:elektroinženýr sk:elektroinžinier ro:inginer_electric et:elektriinsener lv:elektroinženieris el:ηλεκτρολόγος hu:villamosmérnök",
    "nursing": "da:sygeplejerske no:sykepleier fi:sairaanhoitaja cs:sestra sk:sestra ro:asistent_medical et:õde lv:medicīnas_māsa el:νοσηλευτής hu:ápoló",
    "hospitality": "da:kok,tjener no:kokk,servitør fi:kokki,tarjoilija cs:kuchař,číšník sk:kuchár,čašník ro:bucătar,ospătar et:kokk,kelner lv:pavārs,viesmīlis el:μάγειρας,σερβιτόρος hu:szakács,pincér",
    "construction": "da:bygningsarbejder no:bygningsarbeider fi:rakennustyöntekijä cs:zedník sk:murár ro:zidar et:ehitustööline lv:būvstrādnieks el:οικοδόμος hu:kőműves",
    "logistics": "da:lagermedarbejder no:lagermedarbeider fi:varastotyöntekijä cs:skladník sk:skladník ro:manipulant_mărfuri et:laotöötaja lv:noliktavas_darbinieks el:αποθηκάριος hu:raktáros",
    "finance": "da:bogholder no:regnskapsfører fi:kirjanpitäjä cs:účetní sk:účtovník ro:contabil et:raamatupidaja lv:grāmatvedis el:λογιστής hu:könyvelő",
    "marketing": "fi:markkinointi no:markedsføring da:markedsføring lv:mārketinga et:turundus el:μάρκετινγκ",
    "sales": "da:sælger no:selger fi:myyjä cs:prodavač sk:predavač ro:vânzător et:müüja lv:pārdevējs el:πωλητής hu:értékesítő",
    "teaching": "da:lærer no:lærer fi:opettaja cs:učitel sk:učiteľ ro:profesor et:õpetaja lv:skolotājs el:εκπαιδευτικός hu:tanár",
    "research": "da:forsker no:forsker fi:tutkija cs:výzkumný_pracovník sk:výskumný_pracovník ro:cercetător et:teadur lv:pētnieks el:ερευνητής hu:kutató",
}
for _field, _text in MORE_WORDS.items():
    for _part in _text.split():
        _code, _, _words = _part.partition(":")
        AREAS[_field][_code] = [w.replace("_", " ") for w in _words.split(",")]

# ISCED/EQF style ranks; EURES uses the same numbers in its vacancy details
DEGREE = {"none": 0, "secondary": 3, "vocational": 4, "bachelor": 6, "master": 7, "phd": 8}
DEGREE_NAME = {0: "none", 1: "primary school", 2: "lower secondary", 3: "secondary",
               4: "vocational", 5: "short higher education", 6: "bachelor", 7: "master", 8: "phd"}
CEFR = {"A1": 1, "A2": 2, "B1": 3, "B2": 4, "C1": 5, "C2": 6}

# How each language is written in job ads (regex stems, lower case, no accents)
LANG_WORDS = {
    "en": r"english|englisch\w*|engels[ek]?\w*|engelsk\w*|anglais\w*|ingles[ae]?|angielsk\w*|anglick\w*|anglictin\w*|englanni\w*|engleza|anglu|inglise|αγγλικ\w*",
    "de": r"german(?!y)|deutsch(?!land)\w*|duits[e]?|tysk(?!land)\w*|allemand\w*|aleman(?!ia|ha)|alemao|tedesc\w*|niemieck\w*|nemeck\w*|nemcin\w*|saksa\w*|germana|vacu val\w*|γερμανικ\w*",
    "fr": r"french|franzosisch\w*|frans[e]?|fransk\w*|francais\w*|frances|francese|francusk\w*|francouz\w*|franceza|prantsuse|francu val\w*|γαλλικ\w*",
    "es": r"spanish|spanisch\w*|spaans\w*|spansk\w*|espagnol\w*|espanol\w*|espanhol|spagnolo|hiszpansk\w*",
    "pt": r"portuguese|portugiesisch\w*|portugees\w*|portugisisk\w*|portugais\w*|portugues|portoghese|portugalsk\w*",
    "it": r"italian|italienisch\w*|italiaans\w*|italiensk\w*|italien(?!ne)|italiano|wlosk\w*",
    "nl": r"dutch|niederlandisch\w*|nederlands\w*|nederlandsk\w*|neerlandais\w*|holandes|neerlandes|olandese|niderlandzk\w*",
    "sv": r"swedish|schwedisch\w*|zweeds\w*|svensk\w*|suedois\w*|sueco|svedese|szwedzk\w*|ruotsi\w*",
    "da": r"danish|danisch\w*|deens\w*|dansk\w*|danois\w*|dinamarques|danese|dunsk\w*",
    "no": r"norwegian|norwegisch\w*|noors\w*|norsk\w*|norvegien\w*|noruego|noruegues|norvegese|norwesk\w*",
    "fi": r"finnish|finnisch\w*|fins\b|finsk\w*|finnois\w*|finlandes|finlandese|finsk\w*|suomen kiel\w*",
    "pl": r"polish|polnisch\w*|pools\b|polsk[ai](?:ego)?\b|polonais\w*|polaco|polacco|jezyk\w* polsk\w*",
    "cs": r"czech(?!ia)|tschechisch\w*|tsjechisch\w*|tjeckisk\w*|tcheque|checo|ceco|cestin\w*|czesk\w*",
    "sk": r"slovak(?!ia)|slowakisch\w*|slovencin\w*|slowack\w*|slovensky jazyk",
    "hu": r"hungarian|ungarisch\w*|hongaars\w*|ungersk\w*|hongrois\w*|hungaro|ungherese|magyar nyelv\w*",
    "ro": r"romanian|rumanisch\w*|roemeens\w*|rumansk\w*|roumain\w*|rumano|romeno|rumeno|limba romana|romana",
    "bg": r"bulgarian|bulgarisch\w*|bulgaars\w*|bulgarisk\w*|bulgare",
    "el": r"greek|ελληνικ\w*|griechisch\w*|grieks\w*|grekisk\w*|grec\b|griego|grego\b|greco\b",
    "hr": r"croatian|kroatisch\w*|kroatisk\w*|croate|hrvatsk\w* jezik\w*",
    "sl": r"slovenian|slovene|slowenisch\w*|slovensk\w* jezik\w*",
    "et": r"estonian|eesti keel\w*|estnisch\w*|estnisk\w*",
    "lv": r"latvian|latviesu\w*|lettisch\w*|lettisk\w*",
    "lt": r"lithuanian|litauisch\w*|litauisk\w*",
    "is": r"icelandic|islandisch\w*|islandsk\w*",
}
LANG_NAME = {"en": "English", "de": "German", "fr": "French", "es": "Spanish", "pt": "Portuguese",
             "it": "Italian", "nl": "Dutch", "sv": "Swedish", "da": "Danish", "no": "Norwegian",
             "fi": "Finnish", "pl": "Polish", "cs": "Czech", "sk": "Slovak", "hu": "Hungarian",
             "ro": "Romanian", "bg": "Bulgarian", "el": "Greek", "hr": "Croatian",
             "sl": "Slovenian", "et": "Estonian", "lv": "Latvian", "lt": "Lithuanian",
             "is": "Icelandic"}

# Very common words, used to guess the language an ad is written in
STOPWORDS = {
    "en": "the and you with for our are will your have this that from work we of to in",
    "de": "und der die das mit wir sie fur ist ein eine zu den von ihre oder im bei auf",
    "fr": "les des vous nous est une dans pour avec votre sur et du la le au notre",
    "es": "los las que para con una por del en el y se como nuestra su experiencia trabajo",
    "pt": "uma para com que os as dos das em e voce nossa trabalho experiencia ou ao na no",
    "it": "il di che per con una gli della del nel e le sono lavoro siamo alla dei",
    "nl": "de het een en van je voor met wij jij ben bij op onze zijn naar jouw als",
    "sv": "och att som for med du vi ar en av till pa det har vara eller om hos",
    "da": "og at som til med du vi er en af det for har vores eller dig pa hos",
    "no": "og som til med du vi er en av det for har vare eller deg pa hos oss",
    "fi": "ja on tai olet meilla sinulla ovat kanssa seka tyo me etta voit",
    "pl": "i w na z do oraz dla jest praca nie sie od lub przy nasz ze",
    "cs": "a v na se pro je s prace nebo jsme do nabizime vam za",
    "ro": "si de la cu pentru in un o este sau sunt din care pe",
    "hu": "es az egy hogy vagy nem munka van a meg mint",
}


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def fold(text) -> str:
    """Lower case without accents, so 'Développeur' and 'developpeur' match."""
    text = str(text or "").lower().replace("ß", "ss").replace("ø", "o").replace("æ", "ae").replace("ł", "l")
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return text.replace("\u2019", "'").replace("\u2013", "-").replace("\u2014", "-")


def clean(text) -> str:
    """HTML to plain text, keeping line breaks."""
    text = str(text or "")
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>|</(p|li|ul|ol|div|h\d|tr)>", "\n", text)
    text = html.unescape(re.sub(r"<[a-zA-Z/!][^>]*>", " ", text))
    text = re.sub(r"[ \t\r\xa0]+", " ", text)
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def to_date(value) -> str:
    """Epoch seconds, epoch milliseconds or ISO text to YYYY-MM-DD ('' when unknown)."""
    if value in (None, "", 0) or isinstance(value, bool):
        return ""
    if isinstance(value, str) and value.strip().isdigit() and len(value.strip()) >= 10:
        value = int(value)
    if isinstance(value, (int, float)):
        try:
            seconds = value / 1000 if value > 1e11 else value
            return datetime.fromtimestamp(seconds, timezone.utc).date().isoformat()
        except (OverflowError, OSError, ValueError):
            return ""
    match = re.match(r"\d{4}-\d{2}-\d{2}", str(value))
    return match.group(0) if match else ""


def safe_url(url) -> str:
    url = str(url or "").strip()
    if url.lower().startswith("www."):
        url = "https://" + url
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    return url if parts.scheme in ("http", "https") and parts.netloc else ""


def money(low, high, currency="", period="") -> str:
    def number(value):
        try:
            return float(value) or None
        except (TypeError, ValueError):
            return None
    low, high = number(low), number(high)
    period = {"annual": "year", "yearly": "year", "annually": "year", "monthly": "month", "weekly": "week",
              "daily": "day", "hourly": "hour"}.get(str(period or "").lower(), period)
    if not low and not high:
        return ""
    if low and high and low != high:
        amount = f"{low:,.0f} - {high:,.0f}"
    elif low:
        amount = f"{low:,.0f}" if high else f"from {low:,.0f}"
    else:
        amount = f"up to {high:,.0f}"
    return " ".join(x for x in (amount, currency or "", f"per {period}" if period else "") if x)


def find_countries(text) -> list:
    """Country codes named in a free-text location."""
    folded = fold(text)
    return [code for code, (name, _, other) in COUNTRIES.items()
            if any(re.search(rf"\b{re.escape(n)}\b", folded) for n in [name.lower(), *other])]


# --------------------------------------------------------------------------
# Reading requirements out of ad text
# --------------------------------------------------------------------------

OPTIONAL = re.compile(
    r"\b(?:a|an|big|strong|is|are) (?:big |strong |real )?(?:plus|bonus|asset|advantage)\b|nice to have|preferred|preferably|"
    r"desirable|beneficial|ideally|advantageous|von vorteil|wunschenswert|idealerweise|"
    r"meriterande|\bmerit\b|\batout\b|souhait|\bun plus\b|valorad|valorar|valorizad|deseable|"
    r"preferencial|gradit[aoei]|titolo preferenziale|costituisce|mooi meegenomen|"
    r"\been pre\b|\been plus\b|gewenst|mile widzian|vyhod(?:ou|a|u)\b|\bvitan[aye]|avantaj|velama|tuleb kasuks|eduksi|en fordel|\bfordel\b")
NEGATED = re.compile(
    r"\bno\b[^.]{0,25}(?:required|needed|necessary)|not (?:required|needed|necessary|a must)|"
    r"\bkeine?\b|nicht (?:erforderlich|notwendig)|niet (?:vereist|nodig)|\bgeen\b|"
    r"pas (?:requis|necessaire|exige)|kravs (?:inte|ej)|sin necesidad|nao (?:e )?necessari|"
    r"(?:language|german|dutch|swedish|french|english)\s+(?:courses?|classes|lessons)|sprachkurs|"
    r"deutschkurs|taalcursus|taalles|sprakkurs|cours de")
LANG_CUE = re.compile(
    r"fluen|proficien|native|command of|spoken|written|speak|language|knowledge|skills|required|"
    r"mandatory|verhandlungssicher|fliessend|kenntnis|sprach|sprich|wort und schrift|sicher|"
    r"flytande|tal och skrift|kunskap|talar|beharsk|sprak|courant|maitrise|langue|parle|bilingue|"
    r"fluid|dominio|domini[oe]|nivel|idioma|hablad|falad|conhecimento|conocimiento|conoscenza|"
    r"lingua|parlat|vloeiend|beheers|\btaal|taalvaardig|woord en geschrift|spreek|flydende|sprog|"
    r"flytende|skriftlig|muntlig|behersk|kjennskap|\bkennis|kielitait|sujuva|znalost|ovlad|jazyk|"
    r"cunostint|cunoast|limba|valod|zinasan|\bkeele?\b|keeleosk|γνωσ|γλωσσ|"
    r"biegl|znajomosc|jezyk|\b[abc][12]\b")
ALTERNATIVE = re.compile(r"^[\s\w,'()-]{0,14}?(?:\bor\b|\boder\b|\bou\b|\bo\b|\bof\b|\beller\b|\blub\b|\bnebo\b|/)\W*$")
LEVEL = re.compile(r"\b([abc][12])\b")

YEARS = re.compile(
    r"(?<![\d.,])(\d{1,2})\s*(?:\+|(?:-|to|bis|tot|till|til|do|a|ou|or|oder)\s*\d{1,2})?\s*\+?\s*"
    r"(?:years?|yrs?|jahre?n?|ans|annees|anos?|anni|jaar|ars?|lat|let|roky|vuoden|vuotta)\b")
EXPERIENCE = re.compile(
    r"experien|erfahrung|praxis|esperien|ervaring|erfaren|erfaring|doswiadczen|praxe|kokemu|"
    r"background|track record")
COMPANY = re.compile(
    r"\b(?:our|we have|we've|since|founded|company|unsere?r?|seit|wir (?:haben|sind)|notre|depuis|"
    r"nuestra|nossa|nostra|onze|sinds|bestaat|var\b|foretag)\b")

DEGREE_PATTERNS = [
    (8, r"\bph\.?\s?d\b|doctorate|doctoral degree|abgeschlossene promotion|doktorgrad|"
        r"doktorsexamen|\bdoctorat\b|doctorado|doutoramento|dottorato|gepromoveerd|doktorat\b"),
    (7, r"\bmaster(?:'?s)?\s*(?:'s)?\s*(?:degree|of\b|in\b|level|diploma|abschluss|studi|or\b|oder\b|\))|"
        r"master(?:abschluss|studium|examen|diploma|opleiding)|\bm\.?\s?sc\b|bac\s?\+\s?5|"
        r"diplome d'ingenieur|laurea magistrale|mestrado|\bmaster universitario|civilingenjor|"
        r"\bdiplom(?:ingenieur|abschluss)\b|\bwo[- ]?(?:niveau|opleiding|diploma)|magister"),
    (6, r"bachelor|\bb\.?\s?sc\b|university degree|college degree|(?<!master's )(?<!masters )(?<!master )(?<!doctoral )\bdegree in\b|academic degree|"
        r"hochschulabschluss|abgeschlossenes (?:\w+ )?(?:hochschul|fachhochschul)?studium|"
        r"hochschulstudium|hogskoleutbildning|hogskoleexamen|kandidatexamen|universitetsutbildning|"
        r"akademisk|bac\s?\+\s?3|licenciatura|grado universitario|titulacion universitaria|"
        r"\blaurea\b|\bhbo\b|wyksztalcenie wyzsze"),
    (4, r"abgeschlossene (?:\w+ )?(?:berufs)?ausbildung|ausbildung (?:oder|als|zum|zur|im)\b|"
        r"vocational|apprenticeship (?:or|as|in)\b|\bmbo\b|bac\s?\+\s?2|\bbts\b|yrkesutbildning|"
        r"formacion profesional|curso profissional"),
    (3, r"high school|secondary (?:school|education)|\babitur\b|gymnasieutbildning|"
        r"gymnasial|baccalaureat|ensino secundario|12.? ano|bachillerato|\bvmbo\b|wyksztalcenie srednie"),
]
DEGREE_PATTERNS = [(rank, re.compile(p)) for rank, p in DEGREE_PATTERNS]
EQUIVALENT = re.compile(r"equivalent|comparable|vergleichbar|gleichwertig|equivalente|equivalente|motsvarande|gelijkwaardig")
SALARY = re.compile(
    r"(?:€|eur\b|£|\bsek\b|\bchf\b)\s?\d[\d.,' ]{2,10}\d(?:\s?k)?"
    r"(?:\s?(?:-|–|to|bis|tot|à|a|e)\s?(?:€|eur)?\s?\d[\d.,' ]{2,10}\d(?:\s?k)?)?"
    r"(?:\s?(?:€|eur\b))?(?:\s?(?:p\.?\s?m\.?|p\.?\s?a\.?|/\s?\w+|per \w+|pro \w+|brutto?|gross|bruto))*"
    r"|\d{1,3}[.,' ]\d{3}(?:\s?(?:-|–|to|bis|tot|à|a)\s?\d{1,3}[.,' ]\d{3})?\s?(?:€|euros?\b|eur\b|chf\b|kr\b)"
    r"(?:\s?(?:/\s?\w+|per \w+|pro \w+|brutto?|gross))*", re.I)


def sentences(text) -> list:
    return [s.strip() for s in re.split(r"[.!?;•·\n]+(?=\s|$)|\n+", fold(text)) if s.strip()]


def is_optional(sentence, start, end) -> bool:
    """Is the clause around a match only a nice-to-have?"""
    left = max(sentence.rfind(",", 0, start), sentence.rfind("(", 0, start),
               sentence.rfind(" but ", 0, start), sentence.rfind(" aber ", 0, start)) + 1
    right = sentence.find(",", end)
    clause = sentence[left:right if right >= 0 else len(sentence)]
    while right >= 0 and len(clause.split()) <= 3 and not LANG_CUE.search(clause):   # "French, Spanish or Italian are a plus"
        following = sentence.find(",", right + 1)
        clause = sentence[left:following if following >= 0 else len(sentence)]
        right = following
    return bool(OPTIONAL.search(clause))


LANG_FINDER = re.compile("|".join(rf"(?P<{code}>\b(?:{words}))" for code, words in LANG_WORDS.items()
                                  if code != "is") + rf"|(?P<isl>\b(?:{LANG_WORDS['is']}))")


def languages_in_text(text) -> list:
    """Required languages as groups of alternatives: [{'de': 5}, {'en': 0, 'sv': 0}].
    The number is the CEFR rank, or 0 when the ad gives no level."""
    groups = []
    for sentence in sentences(text):
        if NEGATED.search(sentence) or not LANG_CUE.search(sentence):
            continue
        previous_end, previous_group = None, None
        for match in LANG_FINDER.finditer(sentence):
            code = "is" if match.lastgroup == "isl" else match.lastgroup
            near = sentence[max(0, match.start() - 70):match.end() + 70]
            if not LANG_CUE.search(near) or is_optional(sentence, match.start(), match.end()):
                continue
            after = LEVEL.search(sentence[match.end():match.end() + 25])
            before = re.search(r"\b([abc][12])[ -]+(?:level )?(?:in )?$", sentence[:match.start()])
            found = after or before
            level = CEFR[found.group(1).upper()] if found else 0
            joined = previous_end is not None and ALTERNATIVE.match(sentence[previous_end:match.start()])
            if joined and previous_group is not None:
                previous_group[code] = max(level, previous_group.get(code, 0))
            else:
                previous_group = {code: level}
                groups.append(previous_group)
            previous_end = match.end()
    unique = []
    for group in groups:
        same = next((g for g in unique if set(g) == set(group)), None)
        if same:
            for code, level in group.items():
                same[code] = max(same[code], level)
        else:
            unique.append(group)
    return unique


def ad_language(text) -> str:
    words = re.findall(r"[a-z]+", fold(text))[:600]
    if len(words) < 25:
        return ""
    scores = sorted(((sum(w in set(stop.split()) for w in words) / len(words), code)
                     for code, stop in ((c, s) for c, s in STOPWORDS.items())), reverse=True)
    (best, code), (second, _) = scores[0], scores[1]
    return code if best >= 0.12 and best > second * 1.15 else ""


def experience_in_text(title, text):
    """(years required, how we know) or (None, '')."""
    found = []
    for sentence in sentences(text):
        for match in YEARS.finditer(sentence):
            years = int(match.group(1))
            near = sentence[max(0, match.start() - 60):match.end() + 60]
            before = sentence[max(0, match.start() - 45):match.start()]
            if (years <= 15 and EXPERIENCE.search(near) and not COMPANY.search(before)
                    and not is_optional(sentence, match.start(), match.end())):
                found.append(years)
    if found:
        return max(found), "ad text"
    title = fold(title)
    if re.search(r"\b(junior|trainee|intern|internship|graduate|entry[- ]level|praktikum|praktikant\w*|"
                 r"stage|stagiaire|werkstudent\w*|estagi\w*|becario|working student)\b", title):
        return 0, "job title"
    if re.search(r"\b(head of|director|principal|vp)\b", title):
        return 8, "assumed from job title"
    if re.search(r"\b(senior|sr|lead|staff)\b", title):
        return 5, "assumed from job title"
    return None, ""


def degree_in_text(title, text):
    """(lowest accepted rank, equivalent experience accepted?) or (None, False)."""
    if re.search(r"\bph\.?d\b.{0,12}(?:position|student|candidate|fellow)|doktorand|doctorant|promovendus|"
                 r"doctoral (?:student|candidate|researcher)", fold(title)):
        return 7, False
    ranks, equivalent = [], False
    for sentence in sentences(text):
        for rank, pattern in DEGREE_PATTERNS:
            match = pattern.search(sentence)
            if match and not NEGATED.search(sentence) and not is_optional(sentence, match.start(), match.end()):
                ranks.append(rank)
                equivalent = equivalent or bool(EQUIVALENT.search(sentence))
    return (min(ranks), equivalent) if ranks else (None, False)


# --------------------------------------------------------------------------
# Job record and filters
# --------------------------------------------------------------------------

@dataclass
class Job:
    source: str
    id: str
    title: str
    apply_url: str
    source_url: str = ""
    employer: str = ""
    countries: list = field(default_factory=list)
    location: str = ""
    remote: bool = False
    description: str = ""
    start_date: str = ""
    salary: str = ""
    contract: str = ""
    schedule: str = ""
    experience_years: float = None
    experience_note: str = ""
    degree_rank: int = None
    degree_equivalent_ok: bool = False
    languages: list = field(default_factory=list)      # groups of alternatives, see languages_in_text
    ad_language: str = ""
    published: str = ""
    deadline: str = ""
    positions: int = None
    occupation: str = ""
    how_to_apply: str = ""
    area_match: str = ""
    check_yourself: list = field(default_factory=list)
    also_on: list = field(default_factory=list)
    detailed: bool = True                               # False until the detail page is read
    searched: bool = True                               # the source did the keyword search itself
    feed_url: str = ""                                  # where NAV keeps the full ad
    snippet: bool = False                               # the source only gives the start of the ad
    score: int = 0

    def read_text(self):
        """Fill gaps from the ad text. Structured data from the source always wins."""
        if self.experience_years is None:
            self.experience_years, self.experience_note = experience_in_text(self.title, self.description)
        if self.degree_rank is None:
            self.degree_rank, self.degree_equivalent_ok = degree_in_text(self.title, self.description)
        for group in languages_in_text(self.title + "\n" + self.description):
            if not any(set(group) & set(known) for known in self.languages):
                self.languages.append(group)
        self.ad_language = self.ad_language or ad_language(self.description)
        if not self.salary:
            match = SALARY.search(self.description)
            if match:
                self.salary = re.sub(r"\s+", " ", match.group(0)).strip() + " (from ad text, check it)"

    def language_text(self):
        def one(code, level):
            name = LANG_NAME.get(code, code)
            return f"{name} {[k for k, v in CEFR.items() if v == level][0]}" if level else name
        return ", ".join(" or ".join(one(c, l) for c, l in group.items()) for group in self.languages)


@dataclass
class Filters:
    countries: list
    terms: dict                 # language -> search words; "*" = words used for every language
    experience: float = None
    languages: dict = None      # code -> CEFR rank
    degree: int = None
    days: int = None
    strict: bool = False
    foreign_ads: bool = False

    def can_read(self, code) -> bool:
        return self.languages is None or self.foreign_ads or self.languages.get(code, 0) >= CEFR["B1"]

    def all_terms(self) -> list:
        return list(dict.fromkeys(t for words in self.terms.values() for t in words))

    def base_terms(self) -> list:
        return self.terms.get("*") or self.terms.get("en") or []

    def local_terms(self, country) -> list:
        """Search words in the country's own language(s), if you could read those ads."""
        return [t for code in COUNTRIES[country][1] if code != "en" and self.can_read(code)
                for t in self.terms.get(code, [])]

    def search_plan(self) -> list:
        """[(search words, [countries])] with as few requests as possible."""
        plan = [(term, list(self.countries)) for term in self.base_terms()]
        local = {}
        for country in self.countries:
            for term in self.local_terms(country):
                local.setdefault(term, []).append(country)
        return plan + [(t, c) for t, c in local.items() if t not in self.base_terms()] or [("", list(self.countries))]


def matches_term(term, text) -> bool:
    """Every word of the term occurs in the text; endings may differ."""
    return all(re.search(r"(?:\b|(?<=[a-z]))" + re.escape(w[:max(4, len(w) - 2)] if len(w) > 4 else w)
                         + ("" if len(w) > 4 else r"\b"), text)
               for w in re.findall(r"[\w+#.]+", fold(term)))


def judge(job, filters, final=True) -> bool:
    """True = keep. Notes what the ad leaves open in job.check_yourself."""
    open_points = []

    # country
    if job.countries:
        if not set(job.countries) & set(filters.countries):
            return False
    else:
        open_points.append("country")

    # age and deadline
    today = date.today()
    if job.deadline and job.deadline < today.isoformat():
        return False
    if filters.days and job.published and job.published < (today - timedelta(days=filters.days)).isoformat():
        return False

    # area
    job.area_match = ""
    if filters.all_terms():
        title, body = fold(job.title), fold(job.occupation + " " + job.description)
        if any(matches_term(t, title) for t in filters.all_terms()):
            job.area_match = "title"
        elif any(matches_term(t, body) for t in filters.all_terms()):
            job.area_match = "ad text"
        elif not job.snippet and len(job.description) >= 200 and job.ad_language in filters.terms:
            return False                                # full ad, in a language we have search words for
        elif job.searched:
            job.area_match = "suggested by source"
            open_points.append("area")
        else:
            return False

    # experience
    if filters.experience is not None:
        if job.experience_years is None:
            open_points.append("experience")
        elif job.experience_years > filters.experience:
            return False

    # degree
    if filters.degree is not None:
        if job.degree_rank is None:
            open_points.append("degree")
        elif job.degree_rank > filters.degree:
            if not job.degree_equivalent_ok:
                return False
            open_points.append(f"degree ({DEGREE_NAME[job.degree_rank]} or equivalent)")

    # languages
    if filters.languages is not None:
        for group in job.languages:
            if not any(filters.languages.get(code, 0) >= (level or CEFR["B1"]) for code, level in group.items()):
                return False
        if not job.languages:
            if job.ad_language and not filters.can_read(job.ad_language):
                return False
            open_points.append("language")
        elif job.ad_language and not filters.can_read(job.ad_language):
            open_points.append(f"ad is written in {LANG_NAME.get(job.ad_language, job.ad_language)}")

    if not job.detailed and final:
        open_points.append("details not read (raise --max-details)")
    job.check_yourself = open_points
    if final and filters.strict and open_points:
        return False
    job.score = ({"title": 6, "ad text": 3}.get(job.area_match, 0) - len(open_points)
                 + bool(job.salary) + bool(job.start_date))
    return True


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

class SourceError(Exception):
    pass


class Http:
    """One polite client per source: waits between requests and retries when told to."""

    def __init__(self, delay=1.0, headers=None):
        self.delay, self.last = delay, 0.0
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "eu-job-finder/1.0 (personal job search)",
                                     "Accept": "application/json", **(headers or {})})

    def json(self, method, url, **kwargs):
        response = self.request(method, url, **kwargs)
        if response.status_code == 204:                 # "no results" on some services
            return {}
        try:
            return response.json()
        except ValueError:
            raise SourceError(f"{urlsplit(url).netloc} did not return JSON") from None

    def text(self, method, url, **kwargs) -> str:
        headers = {"Accept": "text/html,application/xml,text/plain;q=0.9", **kwargs.pop("headers", {})}
        response = self.request(method, url, headers=headers, **kwargs)
        if "charset" not in response.headers.get("Content-Type", "").lower():
            response.encoding = "utf-8"
        return response.text

    def download(self, url, path):
        response = self.request("GET", url, stream=True)
        try:
            with open(path + ".part", "wb") as handle:
                for chunk in response.iter_content(1 << 20):
                    handle.write(chunk)
        except requests.RequestException as error:
            raise SourceError(f"{urlsplit(url).netloc}: download stopped ({type(error).__name__})") from None
        os.replace(path + ".part", path)

    def request(self, method, url, **kwargs):
        host = urlsplit(url).netloc                    # never print the full URL: it can hold an API key
        for attempt in range(3):
            time.sleep(max(0.0, self.last + self.delay - time.monotonic()))
            wait = 5 * (attempt + 1)
            try:
                response = self.session.request(method, url, timeout=45, **kwargs)
                self.last = time.monotonic()
            except requests.exceptions.SSLError:
                raise SourceError(f"{host}: its security certificate could not be checked; "
                                  "try: pip install truststore") from None
            except requests.RequestException as error:
                self.last = time.monotonic()
                problem = type(error).__name__
            else:
                if response.ok:
                    return response
                problem = f"HTTP {response.status_code}"
                if response.status_code not in (429, 500, 502, 503, 504):
                    raise SourceError(f"{host}: {problem}")
                retry_after = response.headers.get("Retry-After", "")
                if retry_after.isdigit():
                    wait = min(int(retry_after), 90)
            if attempt < 2:
                time.sleep(wait)
        raise SourceError(f"{host}: {problem}, gave up after 3 tries")


# --------------------------------------------------------------------------
# Sources. search() returns Jobs; detail(job) fills in one Job.
# --------------------------------------------------------------------------

class Source:
    name = label = ""
    covers = None               # None = every country
    delay = 1.0
    has_details = False
    headers = None

    def __init__(self, filters, limit, delay=None):
        self.f, self.limit = filters, limit
        self.http = Http(self.delay if delay is None else delay, self.headers)
        self.warnings = []

    def missing(self) -> str:
        """Why this source cannot run, or ''."""
        if self.covers and not set(self.covers) & set(self.f.countries):
            return "does not cover the chosen countries"
        return ""

    def collect(self, tasks):
        """Run search tasks; one failing request does not lose the others."""
        jobs, done = {}, 0
        for task in tasks:
            try:
                for job in task():
                    if job.title and job.id:
                        jobs.setdefault(job.id, job)
                done += 1
            except SourceError as error:
                self.warnings.append(str(error))
                if not done and len(self.warnings) >= 2:
                    break                                # the source is down; stop asking
        return list(jobs.values())

    def detail(self, job):
        pass


class Eures(Source):
    name, label = "eures", "EURES"
    delay = 10.0                # europa.eu/robots.txt asks for "Crawl-delay: 10"
    has_details = True
    API = "https://europa.eu/eures/api/jv-searchengine/public"
    plain = False               # True once EURES has refused the experience/degree codes

    def search(self):
        return self.collect([lambda t=t, c=c: self.pages(t, c) for t, c in self.f.search_plan()])

    def body(self, term, countries, page, size):
        experience, education = [], []
        if self.f.experience is not None and not self.plain:
            limits = [("none_required", 0), ("up_to_1_year", 0), ("between_1_and_2_years", 1),
                      ("between_2_and_5_years", 2), ("more_than_5_years", 5)]
            experience = [code for code, years in limits if self.f.experience >= years] + ["NS"]
        if self.f.degree is not None and not self.plain:
            limits = [("basic", 0), ("medium", 3), ("tertiary", 4), ("bachelor", 6), ("master", 7), ("doctoral", 8)]
            education = [code for code, rank in limits if self.f.degree >= rank] + ["NS"]
        period = None
        if self.f.days:
            period = next((name for days, name in [(1, "LAST_DAY"), (3, "LAST_THREE_DAYS"), (7, "LAST_WEEK"),
                                                   (30, "LAST_MONTH")] if self.f.days <= days), None)
        return {"resultsPerPage": size, "page": page, "sortSearch": "BEST_MATCH" if term else "MOST_RECENT",
                "keywords": [{"keyword": term, "specificSearchCode": "EVERYWHERE"}] if term else [],
                "publicationPeriod": period, "occupationUris": [], "skillUris": [],
                "requiredExperienceCodes": experience, "positionScheduleCodes": [], "sectorCodes": [],
                "educationAndQualificationLevelCodes": education, "positionOfferingCodes": [],
                "locationCodes": [EURES_CODE.get(c, c.lower()) for c in countries], "euresFlagCodes": [],
                "otherBenefitsCodes": [], "requiredLanguages": [], "minNumberPost": None,
                "sessionId": str(uuid.uuid4()), "userPreferredLanguage": None, "requestLanguage": "en"}

    def pages(self, term, countries):
        jobs, page = [], 1
        size = min(50, self.limit)
        while len(jobs) < self.limit:
            body = self.body(term, countries, page, size)
            try:
                data = self.http.json("POST", self.API + "/jv-search/search", json=body)
            except SourceError as error:
                if "HTTP 400" in str(error) and (body["requiredExperienceCodes"] or body["educationAndQualificationLevelCodes"]):
                    # Those filters are applied again on our side, so try without them
                    self.plain = True
                    body["requiredExperienceCodes"] = body["educationAndQualificationLevelCodes"] = []
                    data = self.http.json("POST", self.API + "/jv-search/search", json=body)
                elif jobs:
                    self.warnings.append(str(error))
                    break
                else:
                    raise
            found = data.get("jvs") or []
            jobs += [self.parse(item) for item in found]
            if len(found) < size:
                break
            page += 1
        return jobs[:self.limit]

    @staticmethod
    def parse(item):
        places = item.get("locationMap") or {}
        languages = item.get("availableLanguages") or []
        page = f"https://europa.eu/eures/portal/jv-se/jv-details/{quote(str(item.get('id') or ''), safe='')}?lang=en"
        return Job(
            source="EURES", id=str(item.get("id") or ""), title=clean(item.get("title")),
            apply_url=page, source_url=page, employer=clean((item.get("employer") or {}).get("name")),
            countries=["GR" if c.upper() == "EL" else c.upper() for c in places],
            location=", ".join(COUNTRIES.get("GR" if c.upper() == "EL" else c.upper(), (c,))[0] for c in places),
            description=clean(item.get("description")),
            schedule=", ".join(item.get("positionScheduleCodes") or []),
            contract=item.get("positionOfferingCode") or "", positions=item.get("numberOfPosts"),
            published=to_date(item.get("creationDate")),
            ad_language=languages[0] if len(languages) == 1 else "", detailed=False)

    def detail(self, job):
        data = self.http.json("GET", f"{self.API}/jv/id/{quote(job.id, safe='')}", params={"lang": "en"})
        profiles = data.get("jvProfiles") or {}
        p = profiles.get("en") or profiles.get(data.get("preferredLanguage")) or next(iter(profiles.values()), None)
        if not p:
            return
        job.description = clean(p.get("description")) or job.description
        job.ad_language = p.get("languageVersion") or job.ad_language
        period = p.get("employmentPeriod") or {}
        job.start_date = to_date(period.get("startDate")) or ("immediately" if p.get("immediateStartIndicator") else "")
        job.deadline = to_date(p.get("lastApplicationDate"))
        places = [", ".join(x for x in ((l.get("cityName") or "").title(),
                                       COUNTRIES.get("GR" if (l.get("countryCode") or "").upper() == "EL"
                                                     else (l.get("countryCode") or "").upper(), ("",))[0]) if x)
                  for l in p.get("locations") or []]
        job.location = "; ".join(dict.fromkeys(x for x in places if x)) or job.location

        pay = p.get("offeredRemunerationPackage") or {}
        for s in pay.get("salaries") or []:
            low, high = s.get("minimumSalary"), s.get("maximumSalary")
            if not low and not high:
                low = high = s.get("referenceSalary")
            job.salary = money(low, high, s.get("currencyCode"), s.get("payingIntervalCode"))
            if job.salary:
                break
        job.salary = job.salary or clean(pay.get("description"))[:200]

        # 0 is also what EURES sends when the employer left the field open, so only trust more than 0
        years = [p.get("requiredYearsOfExperience") or 0]
        for e in p.get("requiredExperiences") or []:
            measure = e.get("measure") or {}
            value = measure.get("value") or 0
            years.append(value / 12 if str(measure.get("unitCode")).startswith("month") else value)
        if max(years) > 0:
            job.experience_years, job.experience_note = round(max(years), 1), "EURES"
        ranks = [int(m.group()) for code in (p.get("requiredEducationLevelCode"), p.get("requiredQualificationLevelCode"))
                 if (m := re.search(r"[0-8]", str(code or "")))]
        if ranks:
            job.degree_rank, job.degree_equivalent_ok = max(ranks), False
        for item in p.get("positionLanguages") or []:
            code = (item.get("languageCode") or "").lower()
            required, desired = item.get("requiredSkillLevel"), item.get("desiredSkillLevel")
            if code and (required or not desired):
                job.languages.append({code: CEFR.get(str(required or "").upper(), 0)})

        instructions = " ".join(clean(x) for x in p.get("applicationInstructions") or [] if x)
        emails = [e.get("uri") for c in p.get("personContacts") or []
                  for e in (c.get("communications") or {}).get("emails") or [] if e.get("uri")]
        job.how_to_apply = "; ".join(x for x in [instructions[:400], *dict.fromkeys(emails)] if x)
        links = [html.unescape(u).rstrip(".,;)") for u in
                 re.findall(r"https?://[^\s<>\"']+", " ".join(p.get("applicationInstructions") or []))]
        links += [w.get("uri") for c in p.get("personContacts") or []        # often the employer's own page
                  for w in (c.get("communications") or {}).get("webProfiles") or [] if isinstance(w, dict)]
        job.apply_url = next((safe_url(u) for u in links if safe_url(u)), job.apply_url)


class Bundesagentur(Source):
    """Search is v6 (v4 search was switched off in 2026); details are still v4."""
    name, label, covers = "ba", "Bundesagentur für Arbeit", ["DE"]
    delay, has_details = 1.0, True
    headers = {"X-API-Key": "jobboerse-jobsuche"}       # public id used by the official site
    API = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc"

    def search(self):
        terms = list(dict.fromkeys(self.f.base_terms() + self.f.local_terms("DE"))) or [""]
        return self.collect([lambda t=t: self.pages(t) for t in terms])

    def pages(self, term):
        jobs, page, size = [], 1, min(100, self.limit)
        while len(jobs) < self.limit:
            params = {"angebotsart": 1, "page": page, "size": size}
            if term:
                params["was"] = term
            since = next((d for d in (1, 7, 14, 28) if self.f.days and self.f.days <= d), None)
            if since:
                params["veroeffentlichtseit"] = since
            found = self.http.json("GET", self.API + "/v6/jobs", params=params).get("ergebnisliste") or []
            jobs += [self.parse(x) for x in found]
            if len(found) < size:
                break
            page += 1
        return jobs[:self.limit]

    @staticmethod
    def parse(x):
        ref = str(x.get("referenznummer") or "")
        page = f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{quote(ref, safe='')}"
        address = ((x.get("stellenlokationen") or [{}])[0] or {}).get("adresse") or {}
        land = address.get("land") or ""
        kind = x.get("verguetungsangabe") or ""
        period = "year" if "JAHR" in kind else "month" if "MONAT" in kind else "hour" if "STUNDE" in kind else ""
        fixed = x.get("festgehalt")
        return Job(
            source="Bundesagentur für Arbeit", id=ref,
            title=clean(x.get("stellenangebotsTitel") or x.get("hauptberuf")),
            occupation=clean(x.get("hauptberuf")), employer=clean(x.get("firma")),
            apply_url=safe_url(x.get("externeURL")) or page, source_url=page,
            countries=find_countries(land) if land else ["DE"],
            location=", ".join(v for v in (address.get("ort"), (address.get("region") or "").title(), "Germany"
                                           if not land or "DEUTSCHLAND" in land.upper() else land.title()) if v),
            remote=x.get("homeofficemoeglich") is True,
            salary=money(x.get("gehaltsspanneVon") or fixed, x.get("gehaltsspanneBis") or fixed, "EUR", period),
            start_date=to_date((x.get("eintrittszeitraum") or {}).get("von")),
            contract=str(x.get("vertragsdauer") or "").replace("_", " ").lower(),
            schedule="fulltime" if x.get("arbeitszeitVollzeit") else "",
            published=to_date((x.get("veroeffentlichungszeitraum") or {}).get("von")
                              or x.get("datumErsteVeroeffentlichung")), detailed=False)

    def detail(self, job):
        code = quote(base64.b64encode(job.id.encode()).decode(), safe="=")
        d = self.http.json("GET", f"{self.API}/v4/jobdetails/{code}")
        job.description = clean(d.get("stellenangebotsBeschreibung") or d.get("stellenbeschreibung")) or job.description
        job.start_date = job.start_date or to_date((d.get("eintrittszeitraum") or {}).get("von") or d.get("eintrittsdatum"))
        job.salary = job.salary or clean(d.get("verguetung"))[:200]


class JobTech(Source):
    name, label, covers = "jobtech", "Arbetsförmedlingen", ["SE"]
    API = "https://jobsearch.api.jobtechdev.se/search"

    def search(self):
        terms = list(dict.fromkeys(self.f.base_terms() + self.f.local_terms("SE"))) or [""]
        return self.collect([lambda t=t: self.query(t) for t in terms])

    def query(self, term):
        params = {"limit": min(100, self.limit)}
        if term:
            params["q"] = term
        if self.f.days:
            params["published-after"] = (datetime.now() - timedelta(days=self.f.days)).strftime("%Y-%m-%dT%H:%M:%S")
        return [self.parse(x) for x in self.http.json("GET", self.API, params=params).get("hits") or []
                if not x.get("removed")]

    @staticmethod
    def parse(x):
        def label(key):
            return clean((x.get(key) or {}).get("label"))
        address, apply = x.get("workplace_address") or {}, x.get("application_details") or {}
        must = x.get("must_have") or {}
        page = safe_url(x.get("webpage_url"))
        languages = [{code: 0} for item in must.get("languages") or [] for code, words in LANG_WORDS.items()
                     if re.match(rf"(?:{words})", fold(item.get("label")))]
        rank = None
        for item in must.get("education_level") or []:
            text = fold(item.get("label"))
            value = (8 if "forskar" in text else 6 if "eftergymnasial" in text and "tre ar" in text
                     else 5 if "eftergymnasial" in text else 3 if "gymnasial" in text else None)
            rank = value if rank is None else min(rank, value or rank)
        country = find_countries(address.get("country") or "Sverige")
        return Job(
            source="Arbetsförmedlingen", id=str(x.get("id") or ""), title=clean(x.get("headline")),
            occupation=label("occupation"), employer=clean((x.get("employer") or {}).get("name")),
            apply_url=safe_url(apply.get("url")) or page, source_url=page, countries=country,
            location=", ".join(v for v in (address.get("city") or address.get("municipality"),
                                           COUNTRIES[country[0]][0] if country else address.get("country")) if v),
            description=clean((x.get("description") or {}).get("text")),
            salary=clean(x.get("salary_description"))[:200] or
            (f"{label('salary_type')} (amount not stated)" if label("salary_type") else ""),
            contract=" / ".join(v for v in (label("employment_type"), label("duration")) if v),
            schedule=label("working_hours_type"), start_date=clean(x.get("access"))[:80],
            published=to_date(x.get("publication_date")), deadline=to_date(x.get("application_deadline")),
            positions=x.get("number_of_vacancies"), languages=languages, degree_rank=rank,
            experience_years=0 if x.get("experience_required") is False else None,
            experience_note="Arbetsförmedlingen" if x.get("experience_required") is False else "",
            how_to_apply=apply.get("email") or "")


class Arbeitnow(Source):
    name, label, covers = "arbeitnow", "Arbeitnow", ["DE"]
    delay = 2.0
    PAGES = 5                   # newest jobs first; this API has no keyword search

    def search(self):
        return self.collect([lambda p=p: [self.parse(x) for x in self.http.json(
            "GET", "https://www.arbeitnow.com/api/job-board-api", params={"page": p}).get("data") or []]
            for p in range(1, self.PAGES + 1)])

    @staticmethod
    def parse(x):
        url = safe_url(x.get("url"))
        return Job(source="Arbeitnow", id=str(x.get("slug") or ""), title=clean(x.get("title")),
                   employer=clean(x.get("company_name")), apply_url=url, source_url=url,
                   countries=find_countries(x.get("location")),     # often only a city: then "check yourself"
                   location=clean(x.get("location")), remote=bool(x.get("remote")),
                   description=clean(x.get("description")), occupation=", ".join(x.get("tags") or []),
                   contract=", ".join(x.get("job_types") or []), published=to_date(x.get("created_at")),
                   searched=False)


class Jobicy(Source):
    name, label = "jobicy", "Jobicy"

    def search(self):
        slugs = ["europe"] + [COUNTRIES[c][0].lower() for c in self.f.countries if c not in ("LU", "MT", "IS", "LI")]
        params = {"count": 100, "geo": ",".join(slugs)}
        if self.f.base_terms():
            params["tag"] = ",".join(self.f.base_terms())[:140]
        return self.collect([lambda: [self.parse(x, self.f.countries) for x in self.http.json(
            "GET", "https://jobicy.com/api/jobs", params=params).get("jobs") or []]])

    @staticmethod
    def parse(x, wanted):
        geo = clean(x.get("jobGeo"))
        anywhere = re.search(r"\b(europe|emea|eu|eea|anywhere|worldwide)\b", geo, re.I)
        level = fold(x.get("jobLevel"))
        kind = x.get("jobType") or []
        years = 0 if re.search("junior|entry", level) else 5 if "senior" in level else 8 if "director" in level else None
        url = safe_url(x.get("url"))
        return Job(source="Jobicy", id=str(x.get("id") or ""), title=clean(x.get("jobTitle")),
                   employer=clean(x.get("companyName")), apply_url=url, source_url=url,
                   countries=list(wanted) if anywhere else find_countries(geo) or ["other"], location=f"Remote ({geo})",
                   remote=True, description=clean(x.get("jobDescription") or x.get("jobExcerpt")),
                   salary=money(x.get("salaryMin"), x.get("salaryMax"), x.get("salaryCurrency"), x.get("salaryPeriod")),
                   contract=", ".join(kind) if isinstance(kind, list) else str(kind),
                   experience_years=years, experience_note="assumed from level" if years is not None else "",
                   published=to_date(x.get("pubDate")), deadline=to_date(x.get("expiryDate")))


class Himalayas(Source):
    name, label = "himalayas", "Himalayas"
    delay = 2.0

    def search(self):
        terms = self.f.base_terms()[:1] or [""]
        return self.collect([lambda c=c, t=t: self.query(c, t) for c in self.f.countries for t in terms])

    def query(self, country, term):
        params = {"country": country, "page": 1, "sort": "relevant" if term else "recent"}
        if term:
            params["q"] = term
        data = self.http.json("GET", "https://himalayas.app/jobs/api/search", params=params)
        return [self.parse(x, self.f.countries) for x in data.get("jobs") or []]

    @staticmethod
    def parse(x, wanted):
        places = [p if isinstance(p, str) else str((p or {}).get("name") or "") for p in x.get("locationRestrictions") or []]
        levels = [fold(s) for s in x.get("seniority") or []]
        ranks = [0 if "entry" in s else 2 if "mid" in s else 5 if "senior" in s or "manager" in s else 8 for s in levels]
        url = safe_url(x.get("applicationLink")) or safe_url(x.get("guid"))
        shown = ", ".join(places[:6]) + (f" and {len(places) - 6} more" if len(places) > 6 else "")
        return Job(source="Himalayas", id=str(x.get("guid") or url), title=clean(x.get("title")),
                   employer=clean(x.get("companyName")), apply_url=url, source_url=safe_url(x.get("guid")) or url,
                   countries=(find_countries("; ".join(places)) or ["other"]) if places else list(wanted),
                   location=f"Remote ({shown or 'worldwide'})", remote=True,
                   description=clean(x.get("description") or x.get("excerpt")),
                   occupation=", ".join(str(c).replace("-", " ") for c in x.get("categories") or []),
                   salary=money(x.get("minSalary"), x.get("maxSalary"), x.get("currency"), x.get("salaryPeriod")),
                   contract=clean(x.get("employmentType")), experience_years=min(ranks) if ranks else None,
                   experience_note="assumed from level" if ranks else "",
                   published=to_date(x.get("pubDate")), deadline=to_date(x.get("expiryDate")))


class Adzuna(Source):
    name, label = "adzuna", "Adzuna"
    covers = ["AT", "BE", "CH", "DE", "ES", "FR", "IT", "NL", "PL"]
    delay = 2.5
    CURRENCY = {"CH": "CHF", "PL": "PLN"}

    def missing(self):
        if not (os.getenv("ADZUNA_APP_ID") and os.getenv("ADZUNA_APP_KEY")):
            return "no key (set ADZUNA_APP_ID and ADZUNA_APP_KEY)"
        return super().missing()

    def search(self):
        return self.collect([lambda c=c, t=t: self.query(c, t) for c in self.f.countries if c in self.covers
                             for t in list(dict.fromkeys(self.f.base_terms() + self.f.local_terms(c))) or [""]])

    def query(self, country, term):
        params = {"app_id": os.environ["ADZUNA_APP_ID"], "app_key": os.environ["ADZUNA_APP_KEY"],
                  "results_per_page": min(50, self.limit)}
        if term:
            params["what"] = term
        if self.f.days:
            params["max_days_old"] = self.f.days
        data = self.http.json("GET", f"https://api.adzuna.com/v1/api/jobs/{country.lower()}/search/1", params=params)
        return [self.parse(x, country) for x in data.get("results") or []]

    @classmethod
    def parse(cls, x, country):
        url = safe_url(x.get("redirect_url"))
        salary = money(x.get("salary_min"), x.get("salary_max"), cls.CURRENCY.get(country, "EUR"), "year")
        if salary and str(x.get("salary_is_predicted")) == "1":
            salary += " (estimated by Adzuna)"
        return Job(source="Adzuna", id=str(x.get("id") or ""), title=clean(x.get("title")),
                   employer=clean((x.get("company") or {}).get("display_name")), apply_url=url, source_url=url,
                   countries=[country], location=clean((x.get("location") or {}).get("display_name")),
                   description=clean(x.get("description")), salary=salary,
                   occupation=clean((x.get("category") or {}).get("label")),
                   contract=clean(x.get("contract_type")), schedule=clean(x.get("contract_time")).replace("_", ""),
                   published=to_date(x.get("created")), snippet=True)


class Jooble(Source):
    name, label = "jooble", "Jooble"
    delay = 2.0

    def missing(self):
        return "" if os.getenv("JOOBLE_API_KEY") else "no key (set JOOBLE_API_KEY)"

    def search(self):
        return self.collect([lambda c=c, t=t: self.query(c, t) for c in self.f.countries
                             for t in list(dict.fromkeys(self.f.base_terms() + self.f.local_terms(c))) or [""]])

    def query(self, country, term):
        data = self.http.json("POST", "https://jooble.org/api/" + quote(os.environ["JOOBLE_API_KEY"], safe=""),
                              json={"keywords": term, "location": COUNTRIES[country][0], "page": "1"})
        return [self.parse(x, country) for x in data.get("jobs") or []]

    @staticmethod
    def parse(x, country):
        url = safe_url(x.get("link"))
        return Job(source="Jooble", id=str(x.get("id") or url), title=clean(x.get("title")),
                   employer=clean(x.get("company")), apply_url=url, source_url=url, countries=[country],
                   location=clean(x.get("location")), description=clean(x.get("snippet")),
                   salary=clean(x.get("salary")), contract=clean(x.get("type")), published=to_date(x.get("updated")),
                   snippet=True)


# --------------------------------------------------------------------------
# National public employment services
# --------------------------------------------------------------------------

class TitleSource(Source):
    """A service whose list has no keyword search: read the list, keep titles that match the area."""
    language = ""               # every ad is in this language

    def missing(self):
        reason = super().missing()
        if not reason and self.language and not self.f.can_read(self.language):
            reason = (f"its ads are in {LANG_NAME[self.language]}, which you did not list "
                      "(--include-foreign-ads searches it anyway)")
        return reason

    def fits(self, title) -> bool:
        terms = self.f.all_terms()
        return not terms or any(matches_term(t, fold(title)) for t in terms)

    def walk(self, read_page, max_pages, wanted=None):
        """read_page(n) -> (jobs, is_last). Stops at the end, at a repeated page or when there is enough."""
        kept, seen = [], set()
        for page in range(1, max_pages + 1):
            try:
                jobs, last = read_page(page)
            except SourceError as error:
                if not seen:
                    raise
                self.warnings.append(f"stopped at page {page}: {error}")
                break
            new = [j for j in jobs if j.id and j.id not in seen]
            seen.update(j.id for j in new)
            kept += [j for j in new if self.fits(j.title)]
            if last or not new or len(kept) >= (wanted or self.limit):
                break
        return kept[:self.limit]


class Jobnet(Source):
    name, label, covers = "jobnet", "Jobnet (Denmark)", ["DK"]
    headers = {"X-CSRF": "1"}                           # fixed header the site sends for every visitor

    def search(self):
        terms = list(dict.fromkeys(self.f.base_terms() + self.f.local_terms("DK"))) or [""]
        return self.collect([lambda t=t: self.query(t) for t in terms])

    def query(self, term):
        params = {"resultsPerPage": min(100, self.limit), "pageNumber": 1, "orderType": "BestMatch",
                  "kmRadius": 50, "searchString": term, "source": "FindJob"}
        data = self.http.json("GET", "https://jobnet.dk/bff/FindJob/Search", params=params)
        return [self.parse(x) for x in data.get("jobAds") or []]

    @staticmethod
    def parse(x):
        page = f"https://jobnet.dk/find-job/{quote(str(x.get('jobAdId') or ''), safe='')}"
        country = find_countries(x.get("country")) if x.get("country") else ["DK"]
        return Job(source="Jobnet", id=str(x.get("jobAdId") or ""), title=clean(x.get("title")),
                   occupation=clean(x.get("occupation")), employer=clean(x.get("hiringOrgName")),
                   apply_url=safe_url(x.get("jobAdUrl")) or page, source_url=page, countries=country or ["other"],
                   location=", ".join(v for v in (x.get("postalDistrictName") or x.get("municipality"),
                                                  COUNTRIES[country[0]][0] if country else x.get("country")) if v),
                   description=clean(x.get("description")), contract=clean(x.get("jobAnnouncementTypeName")),
                   schedule="" if x.get("workHourPartTime") is None else "parttime" if x["workHourPartTime"] else "fulltime",
                   published=to_date(x.get("publicationDate")), deadline=to_date(x.get("applicationDeadline")),
                   snippet=True)


class Nav(TitleSource):
    """NAV's official vacancy feed. (NAV's website itself forbids automated reading.)"""
    name, label, covers = "nav", "NAV (Norway)", ["NO"]
    has_details = True
    BASE = "https://pam-stilling-feed.nav.no"
    PAGES = 60

    def search(self):
        return self.collect([self.feed])

    def feed(self):
        token = os.getenv("NAV_FEED_TOKEN", "").strip()
        if not token:                                   # the token NAV publishes for trying the feed out
            found = re.search(r"eyJ[\w-]+\.[\w-]+\.[\w-]+", self.http.text("GET", self.BASE + "/api/publicToken"))
            if not found:
                raise SourceError("NAV's public token was not found; ask NAV for your own and set NAV_FEED_TOKEN")
            token = found.group(0)
        self.http.session.headers["Authorization"] = "Bearer " + token
        since = datetime.now(timezone.utc) - timedelta(days=min(self.f.days or 14, 180))
        latest, url = {}, "/api/v1/feed"
        for page in range(self.PAGES):
            extra = {} if page else {"headers": {"If-Modified-Since": format_datetime(since, usegmt=True)}}
            data = self.http.json("GET", self.address(url), **extra)
            for item in data.get("items") or []:
                entry = item.get("_feed_entry") or {}
                if entry.get("uuid"):
                    latest[entry["uuid"]] = (entry, item)      # the last entry is the ad's current state
            url = data.get("next_url")
            if not url:
                break
        else:
            self.warnings.append(f"read the first {self.PAGES} pages of the feed only; use a smaller --days")
        jobs = [self.parse(e, i) for e, i in latest.values() if e.get("status") == "ACTIVE"]
        return [j for j in jobs if self.fits(j.title)][-self.limit:]

    def address(self, url) -> str:
        url = urljoin(self.BASE + "/", str(url or ""))
        if urlsplit(url).scheme != "https" or urlsplit(url).netloc != urlsplit(self.BASE).netloc:
            raise SourceError("the feed pointed to another site")   # never send the token elsewhere
        return url

    @staticmethod
    def parse(entry, item):
        page = "https://arbeidsplassen.nav.no/stillinger/stilling/" + quote(str(entry["uuid"]), safe="")
        job = Job(source="NAV", id=str(entry["uuid"]), title=clean(entry.get("title") or item.get("title")),
                  employer=clean(entry.get("businessName")), apply_url=page, source_url=page, countries=["NO"],
                  location=", ".join(v for v in (clean(entry.get("municipal")).title(), "Norway") if v), detailed=False)
        job.feed_url = item.get("url")
        return job

    def detail(self, job):
        data = self.http.json("GET", self.address(job.feed_url))
        ad = data.get("json") or data.get("ad_content") or {}
        ad = json.loads(ad) if isinstance(ad, str) else ad
        if data.get("status") == "INACTIVE":
            job.deadline = "2000-01-01"                 # withdrawn: the deadline check removes it
            return
        job.description = clean(ad.get("description"))
        job.occupation = ", ".join([clean(ad.get("jobtitle"))] + [clean(c.get("level2")) for c in ad.get("occupationCategories") or []])
        job.apply_url = safe_url(ad.get("applicationUrl")) or safe_url(ad.get("sourceurl")) or job.apply_url
        job.contract, job.schedule = clean(ad.get("engagementtype")), clean(ad.get("extent"))
        job.start_date = to_date(ad.get("starttime")) or clean(ad.get("starttime"))[:60]
        job.published = to_date(ad.get("published"))
        job.deadline = to_date(ad.get("applicationDue")) or to_date(ad.get("expires"))
        job.positions = ad.get("positioncount")


class FranceTravail(Source):
    name, label, covers = "francetravail", "France Travail", ["FR"]
    API = "https://api.francetravail.io/partenaire/offresdemploi/v2/offres/search"

    def missing(self):
        reason = super().missing()
        if not reason and not (os.getenv("FRANCE_TRAVAIL_CLIENT_ID") and os.getenv("FRANCE_TRAVAIL_CLIENT_SECRET")):
            reason = "no key (set FRANCE_TRAVAIL_CLIENT_ID and FRANCE_TRAVAIL_CLIENT_SECRET)"
        return reason

    def search(self):
        try:
            token = self.http.json("POST", "https://entreprise.francetravail.fr/connexion/oauth2/access_token",
                                   params={"realm": "/partenaire"}, data={
                                       "grant_type": "client_credentials", "scope": "api_offresdemploiv2 o2dsoffre",
                                       "client_id": os.environ["FRANCE_TRAVAIL_CLIENT_ID"],
                                       "client_secret": os.environ["FRANCE_TRAVAIL_CLIENT_SECRET"]}).get("access_token")
        except SourceError as error:
            self.warnings.append(f"sign-in failed, check your key: {error}")
            return []
        self.http.session.headers["Authorization"] = f"Bearer {token}"
        terms = list(dict.fromkeys(self.f.base_terms() + self.f.local_terms("FR"))) or [""]
        # 1 = France Travail's own ads, 2 = its partners' ads; without this only its own are returned
        return self.collect([lambda t=t, o=o: self.query(t, o) for t in terms for o in (1, 2)])

    def query(self, term, origin):
        params = {"origineOffre": origin, "range": f"0-{min(150, self.limit) - 1}"}
        if term:
            params["motsCles"] = term
        since = next((d for d in (1, 3, 7, 14, 31) if self.f.days and self.f.days <= d), None)
        if since:
            params["publieeDepuis"] = since
        return [self.parse(x) for x in self.http.json("GET", self.API, params=params).get("resultats") or []]

    @staticmethod
    def parse(x):
        page = f"https://candidat.francetravail.fr/offres/recherche/detail/{quote(str(x.get('id') or ''), safe='')}"
        years = re.search(r"(\d+)\s*an", fold(x.get("experienceLibelle")))
        months = re.search(r"(\d+)\s*mois", fold(x.get("experienceLibelle")))
        needed = (0 if x.get("experienceExige") == "D" else int(years.group(1)) if years
                  else round(int(months.group(1)) / 12, 1) if months else None)
        ranks = []
        for item in x.get("formations") or []:
            level = re.search(r"bac\s*\+\s*(\d)", fold(item.get("niveauLibelle")))
            if level and item.get("exigence") == "E":
                ranks.append({1: 4, 2: 5}.get(int(level.group(1)), 6 if int(level.group(1)) < 5 else 7))
        languages = [{code: 0} for item in x.get("langues") or [] if item.get("exigence") == "E"
                     for code in language_codes(item.get("libelle"))]
        partners = ((x.get("origineOffre") or {}).get("partenaires") or [{}])[0] or {}
        return Job(source="France Travail", id=str(x.get("id") or ""), title=clean(x.get("intitule")),
                   occupation=clean(x.get("romeLibelle")), employer=clean((x.get("entreprise") or {}).get("nom")),
                   apply_url=safe_url((x.get("contact") or {}).get("urlPostulation")) or safe_url(partners.get("url")) or page,
                   source_url=page, countries=["FR"],
                   location=", ".join(v for v in (clean((x.get("lieuTravail") or {}).get("libelle")), "France") if v),
                   description=clean(x.get("description")), salary=clean((x.get("salaire") or {}).get("libelle")),
                   contract=clean(x.get("typeContratLibelle") or x.get("typeContrat")),
                   schedule=clean(x.get("dureeTravailLibelleConverti") or x.get("dureeTravailLibelle")),
                   experience_years=needed, experience_note="France Travail" if needed is not None else "",
                   degree_rank=min(ranks) if ranks else None, languages=languages,
                   positions=x.get("nombrePostes"), published=to_date(x.get("dateCreation")))


class Vdab(TitleSource):
    """Flanders. The site offers its ads through a sitemap; its search API is closed to robots."""
    name, label, covers = "vdab", "VDAB (Flanders)", ["BE"]
    has_details = True
    INDEX = "https://www.vdab.be/sitemap/vindeenjob/vacatures/index.xml"
    FILES = 5

    def search(self):
        return self.collect([self.newest])

    def newest(self):
        files = re.findall(r"<loc>\s*(https://www\.vdab\.be/sitemap/[^<\s]+\.xml)\s*</loc>\s*<lastmod>\s*([\d-]{10})",
                           self.http.text("GET", self.INDEX))
        if not files:
            raise SourceError("www.vdab.be: no ad list found")
        files.sort(key=lambda f: f[1], reverse=True)

        def page(number):
            text = self.http.text("GET", files[number - 1][0])
            found = re.findall(r"<loc>\s*(https://www\.vdab\.be/vindeenjob/vacatures/(\d+)/([^<\s/]+))\s*</loc>"
                               r"(?:\s*<lastmod>\s*([\d-]{10}))?", text)
            found.sort(key=lambda f: f[3], reverse=True)
            jobs = [Job(source="VDAB", id=number_, title=unquote(slug).replace("-", " ").capitalize(), apply_url=url,
                        source_url=url, countries=["BE"], location="Belgium", published=changed, detailed=False)
                    for url, number_, slug, changed in found]
            return jobs, number == min(self.FILES, len(files))
        return self.walk(page, self.FILES)

    def detail(self, job):
        ad = json_ld_job(self.http.text("GET", job.source_url))
        if not ad:
            raise SourceError("www.vdab.be: an ad page could not be read")
        fill_from_json_ld(job, ad)
        job.countries = ["BE"] if not job.location or "Belgium" in job.location else find_countries(job.location) or ["BE"]


class Actiris(Source):
    name, label, covers = "actiris", "Actiris (Brussels)", ["BE"]
    PAGES = 5                                           # ten ads a page

    def search(self):
        terms = list(dict.fromkeys(self.f.base_terms() + self.f.local_terms("BE"))) or [""]
        return self.collect([lambda t=t, p=p: self.query(t, p) for t in terms for p in range(1, self.PAGES + 1)])

    def query(self, term, page):
        body = {"pageOption": {"page": page, "from": 0, "pageSize": 10},
                "offreFilter": {"texte": term, "regimesTravail": [], "dateDerniereModification": None, "langue": None,
                                "codesPostal": [], "codesContrat": [], "domainesImt": [], "secteursPanorama": [],
                                "references": [], "localisation": "Tout", "keywordSearchType": "Partout",
                                "isOffreVdabForem": False, "isOffreHandicap": False, "employers": [],
                                "isOffreActiris": False, "isOfferPartner": False}}
        data = self.http.json("POST", "https://www.actiris.brussels/api/Offer/GetAllOffers", json=body,
                              headers={"Accept-Language": "fr"})
        return [self.parse(x) for x in data.get("offers") or []]

    @staticmethod
    def parse(x):
        ref = str(x.get("reference") or "")
        page = (f"https://www.actiris.brussels/fr/citoyens/detail-offre-d-emploi/?reference={quote(ref, safe='')}"
                f"&type={quote(str(x.get('typeOffer') or ''), safe='')}")
        employer = clean(x.get("employer"))
        country = str(x.get("codePays") or "BE").upper()
        return Job(source="Actiris", id=ref, title=clean(x.get("titreFr") or x.get("titreNl")),
                   employer="" if employer == "None" else employer, apply_url=page, source_url=page,
                   countries=[country], location=", ".join(v for v in (clean(x.get("communeFr")), COUNTRIES.get(country, (country,))[0]) if v),
                   contract=clean(x.get("typeContratLibelle") or x.get("typeContrat")),
                   schedule={"FT": "fulltime", "PT": "parttime"}.get(x.get("regimeTravail"), clean(x.get("regimeTravail"))),
                   published=to_date(x.get("dateCreation")), snippet=True)


class Empleate(Source):
    name, label, covers = "empleate", "Empléate (Spain)", ["ES"]
    API = "https://empleate.gob.es/empleate/open/offersearch/selectBuscador"
    CONTRACT = {"1": "indiferente", "2": "indefinido", "3": "temporal", "4": "mercantil", "5": "en prácticas",
                "6": "formación y aprendizaje"}

    def search(self):
        terms = list(dict.fromkeys(self.f.base_terms() + self.f.local_terms("ES"))) or [""]
        return self.collect([lambda t=t: self.query(t) for t in terms])

    def query(self, term):
        # Many old ads stay online, so look back six months unless told otherwise
        since = (date.today() - timedelta(days=self.f.days or 180)).isoformat()
        clauses = ["checkVisible:1"]
        if term:
            clauses.append('titulo:"%s"' % re.sub(r'["\\]', " ", term))
        clauses.append(f"fechaCreacionPortal:[{since}T00:00:00Z TO *]")
        data = self.http.json("GET", self.API, params={"q": "*", "wt": "json", "rows": min(100, self.limit), "start": 0,
                                                       "fq": " AND ".join(clauses), "sort": "fechaCreacionPortal desc"})
        return [self.parse(x) for x in (data.get("response") or {}).get("docs") or []]

    @staticmethod
    def parse(x):
        ident = str(x.get("id") or "")
        page = f"https://empleate.gob.es/empleo/#/oferta/{quote(ident, safe='')}"
        wanted, years = fold(x.get("experienciaF")), None
        if "no se requiere" in wanted or "sin experiencia" in wanted:
            years = 0
        elif re.search(r"\d+\s*ano", wanted):
            years = int(re.search(r"(\d+)\s*ano", wanted).group(1))
        study, rank = fold(x.get("educacionF")), None
        for pattern, value in ((r"doctor", 8), (r"master", 7), (r"grado superior|tecnico superior", 5),
                               (r"universitari|licenciad|diplomad", 6), (r"grado medio|profesional", 4),
                               (r"bachiller", 3), (r"obligatoria|primari|sin estudios", 2)):
            if re.search(pattern, study):
                rank = value
                break

        def amount(value):
            value = str(value or "").strip()
            value = value.replace(",", ".") if re.fullmatch(r"\d+,\d{2}", value) else value.replace(",", "")
            return value if re.fullmatch(r"\d+(\.\d+)?", value) else None
        low, high = amount(x.get("salarioMin")), amount(x.get("salarioMax"))
        top = float(high or low or 0)
        period = "year" if top >= 9000 else "month" if top >= 400 else "hour" if top else ""
        country = find_countries(x.get("paisF")) if x.get("paisF") else ["ES"]
        return Job(source="Empléate", id=ident, title=clean(x.get("titulo")), employer=clean(x.get("creador")),
                   apply_url=safe_url(x.get("url")) or page, source_url=page, countries=country or ["other"],
                   location=", ".join(dict.fromkeys(v for v in (clean(x.get("ciudadF")).title(), clean(x.get("provinciaF")).title(),
                                                               COUNTRIES[country[0]][0] if country else clean(x.get("paisF"))) if v)),
                   remote=str(x.get("modality")) in ("2", "3"),
                   description="\n".join(v for v in (clean(x.get("contenido")), clean(x.get("oReq")), clean(x.get("formacionReq"))) if v),
                   occupation=", ".join(clean(x.get(k)) for k in ("categoriaF", "subcategoriaF") if x.get(k)),
                   salary=money(low, high, "EUR", period), contract=Empleate.CONTRACT.get(str(x.get("tipoContratoN")), ""),
                   schedule=clean(x.get("jornadaF")).lower(), experience_years=years,
                   experience_note="Empléate" if years is not None else "", degree_rank=rank,
                   positions=x.get("trabajosOfertados"), published=to_date(x.get("fechaCreacionPortal")))


class JobsIreland(Source):
    name, label, covers = "jobsireland", "JobsIreland", ["IE"]
    has_details = True
    API = "https://jobsireland.ie/api/jobs"
    KINDS = {"VTY2": "apprenticeship", "VTY3": "state work placement, not a normal job",
             "VTY4": "community employment scheme, for long-term unemployed people"}

    def search(self):
        return self.collect([lambda t=t: self.query(t) for t in self.f.base_terms() or [""]])

    def query(self, term):
        params = {"offset": 0, "limit": min(100, self.limit)}
        if term:
            params["positionTitle"] = term
        return [self.parse(x) for x in self.http.json("GET", self.API, params=params).get("data") or []]

    @classmethod
    def parse(cls, x):
        page = f"https://jobsireland.ie/search-jobs?jobId={quote(str(x.get('id') or ''), safe='')}"
        place, kind = x.get("location") or {}, cls.KINDS.get(x.get("vacancyType"), "")
        return Job(source="JobsIreland", id=str(x.get("id") or ""), title=clean(x.get("positionTitle")),
                   employer="" if x.get("hideCompanyInformation") else clean(x.get("companyName")),
                   apply_url=page, source_url=page, countries=["IE"],
                   location=", ".join(dict.fromkeys(v for v in (place.get("CITY"), place.get("COUNTY"), "Ireland") if v)),
                   remote=(x.get("locationType") or {}).get("id") == "LTY3", contract=kind,
                   schedule=clean((x.get("employmentType") or {}).get("name")),
                   published=to_date(x.get("datePosted")), deadline=to_date(x.get("dateClosed")), detailed=False)

    def detail(self, job):
        x = self.http.json("GET", f"{self.API}/{quote(job.id, safe='')}")
        job.description = clean(x.get("jobDescription"))
        job.occupation = clean((x.get("occupation") or {}).get("name"))
        job.positions = x.get("openPositionCount")
        job.deadline = to_date(x.get("expiration")) or job.deadline
        job.apply_url = safe_url((x.get("application") or {}).get("url")) or job.apply_url
        level = re.search(r"level (\d+)", fold((x.get("educationDegree") or {}).get("name")))
        if level:                                       # Irish framework level to our scale
            job.degree_rank = {10: 8, 9: 7, 8: 6, 7: 6, 6: 5, 5: 4, 4: 3, 3: 2}.get(int(level.group(1)), 0)
        pay = x.get("offeredRemunerationPackages") or []
        lows, highs = [p["minimumAmount"] for p in pay if p.get("minimumAmount")], [p["maximumAmount"] for p in pay if p.get("maximumAmount")]
        if lows or highs:
            job.salary = money(min(lows or [0]), max(highs or [0]), "EUR", "year" if max(lows + highs) >= 5000 else "")


class Anofm(TitleSource):
    name, label, covers, language = "anofm", "ANOFM (Romania)", ["RO"], "ro"
    BASE = "https://mediere.anofm.ro"

    def search(self):
        return self.collect([lambda: self.walk(self.page, 60)])

    def page(self, number):
        data = self.http.json("POST", self.BASE + "/api/entity/vw_public_job_posting",
                              json={"current": number, "rowCount": 250, "sort": {"created_at": "desc"}})
        rows = data.get("rows") or []
        return [self.parse(x) for x in rows], len(rows) < 250

    @classmethod
    def parse(cls, x):
        page = f"{cls.BASE}/app/module/mediere/job/{quote(str(x.get('id') or ''), safe='')}"
        place = clean(html.unescape(str(x.get("address_locality_name") or "")).replace(">", ","))
        return Job(source="ANOFM", id=str(x.get("id") or ""), title=clean(x.get("occupation")).capitalize(),
                   employer=clean(x.get("employer_name")), apply_url=page, source_url=page, countries=["RO"],
                   location=", ".join(dict.fromkeys([v.strip().title() for v in place.split(",") if v.strip()] + ["Romania"])),
                   salary=money(x.get("minimum_salary"), None, "RON", "month"), positions=x.get("open_positions"),
                   published=to_date(x.get("created_at")), deadline=to_date(x.get("job_expiry_date")), ad_language="ro")


class Slovakia(TitleSource):
    name, label, covers, language = "sluzby", "Služby zamestnanosti (Slovakia)", ["SK"], "sk"
    has_details = True
    BASE = "https://www.sluzbyzamestnanosti.gov.sk"

    def search(self):
        return self.collect([lambda: self.walk(self.page, 160)])

    def page(self, number):
        data = self.http.json("GET", self.BASE + "/search/ponuky",
                              params={"pageNr": number, "pageSize": 100, "zdrojPonuky": "VPM"})
        rows = data.get("pracovnePonuky") or []
        return [self.parse(x) for x in rows], len(rows) < (data.get("pageSize") or 100)

    @classmethod
    def parse(cls, x):
        page = f"{cls.BASE}/pracovne-ponuky/{quote(str(x.get('uuid') or ''), safe='')}"
        period = {"mesiac": "month", "hodina": "hour", "rok": "year"}.get(fold(x.get("zakladnaMzdaZaObdobie")), "")
        return Job(source="Služby zamestnanosti", id=str(x.get("uuid") or ""), title=clean(x.get("nazovPracovnehoMiesta")),
                   employer=clean(x.get("zamestnavatelObchodneMeno")), apply_url=page, source_url=page, countries=["SK"],
                   location=", ".join(v for v in (clean(x.get("miestoVykonuPrace")), "Slovakia") if v),
                   salary=money(x.get("zakladnaMzda"), None, "EUR", period), published=to_date(x.get("naposledyZmenene")),
                   ad_language="sk", detailed=False)

    def detail(self, job):
        fields = {}
        for name, value in re.findall(r"<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>", self.http.text("GET", job.source_url), re.S):
            fields.setdefault(clean(name).rstrip(":"), clean(value))
        if not fields:
            raise SourceError("www.sluzbyzamestnanosti.gov.sk: an ad page could not be read")
        job.description = fields.get("Náplň práce", "")
        job.occupation = fields.get("Profesia (SK ISCO-08)", "")
        job.start_date = fields.get("Dátum nástupu na voľné pracovné miesto", "")[:60]
        job.contract = fields.get("Pracovný a mimopracovný pomer", "")
        job.schedule = fields.get("Zmennosť", "")
        study = fold(fields.get("Požadovaný stupeň vzdelania"))
        job.degree_rank = (8 if "iii. stup" in study or "3. stup" in study else 7 if "ii. stup" in study or "2. stup" in study
                           else 6 if "vysokoskol" in study else 5 if "vyssie" in study else 4 if "stredn" in study or "vyucen" in study
                           else 2 if "zakladn" in study else None)
        job.languages = [{code: 0} for code in language_codes(fields.get("Cudzí jazyk"))]


class Latvia(TitleSource):
    name, label, covers, language = "cvvp", "NVA CVVP (Latvia)", ["LV"], "lv"

    def search(self):
        return self.collect([lambda: self.walk(self.page, 80)])

    def page(self, number):
        rows = self.http.json("GET", "https://cvvp.nva.gov.lv/data/pub_vakance_list",
                              params={"offset": (number - 1) * 100, "limit": 100})
        rows = rows if isinstance(rows, list) else []
        return [self.parse(x) for x in rows], len(rows) < 100

    @staticmethod
    def parse(x):
        page = f"https://cvvp.nva.gov.lv/#/pub/vakances/{quote(str(x.get('id') or ''), safe='')}"
        pay = re.findall(r"\d+(?:\.\d+)?", str(x.get("alga_no_lidz") or ""))
        period = "" if not pay else "month" if float(pay[-1]) >= 100 else "hour"
        return Job(source="NVA CVVP", id=str(x.get("id") or ""), title=clean(x.get("kla_profesija_nosaukums")).capitalize(),
                   employer=clean(x.get("uzn_uznemums_nosaukums")), apply_url=page, source_url=page, countries=["LV"],
                   location=", ".join(v for v in (clean(x.get("vieta")), "Latvia") if v),
                   salary=f"{' - '.join(pay[:2])} EUR per {period}" if pay else "",
                   published=to_date(x.get("publicesanas_laiks")), deadline=to_date(x.get("aktuala_lidz")), ad_language="lv")


class Estonia(TitleSource):
    """Only the sitemap is open to robots, so a job has a title and a link and nothing else."""
    name, label, covers, language = "tootukassa", "Töötukassa (Estonia)", ["EE"], "et"
    INDEX = "https://www.tootukassa.ee/web/joboffers/sitemap.xml"

    def search(self):
        return self.collect([self.offers])

    def offers(self):
        pages = list(dict.fromkeys(re.findall(r"<loc>\s*(https://www\.tootukassa\.ee/web/joboffers/sitemap\.xml\?page=\d+)\s*</loc>",
                                              self.http.text("GET", self.INDEX))))
        if not pages:
            raise SourceError("www.tootukassa.ee: no ad list found")
        return self.walk(lambda n: (self.parse(self.http.text("GET", pages[n - 1])), n == len(pages)), len(pages))

    @staticmethod
    def parse(text):
        jobs = []
        for block in re.findall(r"<url>(.*?)</url>", text, re.S):
            offer = re.search(r"<loc>\s*https://www\.tootukassa\.ee/et/toopakkumised/([a-z0-9-]+?)-(\d+)\s*</loc>", block)
            if offer:
                changed = re.search(r"<lastmod>\s*(\d{4}-\d{2}-\d{2})", block)
                url = f"https://www.tootukassa.ee/en/joboffers/{offer.group(1)}-{offer.group(2)}"
                jobs.append(Job(source="Töötukassa", id=offer.group(2), title=offer.group(1).replace("-", " ").capitalize(),
                                apply_url=url, source_url=url, countries=["EE"], location="Estonia",
                                published=changed.group(1) if changed else "", ad_language="et"))
        return jobs


class Greece(TitleSource):
    name, label, covers, language = "dypa", "DYPA (Greece)", ["GR"], "el"
    LIST = "https://www.dypa.gov.gr/hotjobs"

    def search(self):
        return self.collect([lambda: self.walk(self.page, 30)])

    def page(self, number):
        url = self.LIST if number == 1 else f"{self.LIST}?page={number}"
        jobs = self.parse(self.http.text("GET", url), url)
        return jobs, not jobs

    @staticmethod
    def parse(text, url):
        jobs, starts = [], list(re.finditer(r'<div\b[^>]*\bdata-unique-id="[^"]*"[^>]*>', text))
        for index, start in enumerate(starts):
            block = text[start.end():starts[index + 1].start() if index + 1 < len(starts) else start.end() + 20000]
            attribute = {k: html.unescape(v) for k, v in re.findall(r'\b(data-[\w-]+)="([^"]*)"', start.group(0))}
            title, ago = re.search(r"<h3\b[^>]*>(.*?)</h3>", block, re.S), re.search(r">\s*(\d+)\s+ημέρ(?:α|ες)\s+πριν", block)
            body = re.search(r'id="job-desc-[^"]*"[^>]*>(.*?)</div>', block, re.S)
            ident = attribute.get("data-job-id", "")
            jobs.append(Job(source="DYPA", id=ident, title=clean(title.group(1)) if title else "",
                            apply_url=f"{url}#job-desc-{quote(ident, safe='')}", source_url=url, countries=["GR"],
                            location=", ".join(v for v in (attribute.get("data-nomos-name", "").title(), "Greece") if v),
                            occupation=attribute.get("data-category-name", ""), description=clean(body.group(1)) if body else "",
                            published=(date.today() - timedelta(days=int(ago.group(1)))).isoformat() if ago else "",
                            ad_language="el"))
        return jobs


class CzechRegister(TitleSource):
    """The ministry publishes the whole register as one open-data file, renewed daily."""
    name, label, covers, language = "uradprace", "Úřad práce (Czechia)", ["CZ"], "cs"
    DATA = "https://data.mpsv.cz/od/soubory/"
    enabled = False                                     # set by --czech-register

    def missing(self):
        reason = super().missing()
        return reason or ("" if self.enabled else "its file is about 190 MB; add --czech-register to use it")

    def search(self):
        return self.collect([self.register])

    def cached(self, name):
        folder = os.path.join(os.path.expanduser("~"), ".cache", "eu_job_finder")
        path = os.path.join(folder, name.replace("/", "_"))
        if not (os.path.exists(path) and time.time() - os.path.getmtime(path) < 20 * 3600):
            os.makedirs(folder, exist_ok=True)
            log(f"[{self.label}] downloading {name} ...")
            self.http.download(self.DATA + name, path)
        try:
            with open(path, encoding="utf-8") as handle:
                return json.load(handle).get("polozky") or []
        except ValueError:
            os.remove(path)
            raise SourceError("data.mpsv.cz: the file was incomplete, run again") from None

    def register(self):
        towns = {t.get("id"): (t.get("nazev") or {}).get("cs") or "" for t in self.cached("ciselniky/obce.json")}
        items = self.cached("volna-mista/volna-mista.json")
        items.sort(key=lambda x: str(x.get("datumVlozeni") or ""), reverse=True)
        jobs = []
        for x in items:
            if self.fits((x.get("pozadovanaProfese") or {}).get("cs")):
                jobs.append(self.parse(x, towns))
                if len(jobs) >= self.limit:
                    break
        return jobs

    @staticmethod
    def parse(x, towns):
        def tail(ref):
            ref = ref.get("id") if isinstance(ref, dict) else ref
            return str(ref or "").rpartition("/")[2]
        page = f"https://up.gov.cz/volna-mista-v-cr#/volna-mista-detail/{quote(str(x.get('portalId') or ''), safe='')}"
        where = x.get("mistoVykonuPrace") or {}
        site = ((where.get("pracoviste") or [{}])[0] or {}).get("adresa") or {}
        town = towns.get((site.get("obec") or where.get("obec") or {}).get("id"), "")
        hidden = tail(x.get("zverejnovat")) == "anosp"  # employer asked not to be named
        languages = [{code: 0} for item in x.get("pozadovanaJazykovaZnalost") or [] if (code := tail(item.get("jazyk")).lower()) in LANG_NAME]
        return Job(source="Úřad práce", id=str(x.get("portalId") or ""), title=clean((x.get("pozadovanaProfese") or {}).get("cs")),
                   employer="" if hidden else clean((x.get("zamestnavatel") or {}).get("nazev")),
                   apply_url=safe_url(x.get("urlAdresa")) or page, source_url=page, countries=["CZ"],
                   location=", ".join(v for v in ("" if hidden else town, "Czechia") if v),
                   description=clean((x.get("upresnujiciInformace") or {}).get("cs")),
                   salary=money(x.get("mesicniMzdaOd"), x.get("mesicniMzdaDo"), "CZK",
                                {"mesic": "month", "hod": "hour"}.get(tail(x.get("typMzdy")), "")),
                   degree_rank=0 if tail(x.get("minPozadovaneVzdelani")) == "bezVzdel" else None, languages=languages,
                   start_date=to_date(x.get("terminZahajeniPracovnihoPomeru")), positions=x.get("pocetMist"),
                   published=to_date(x.get("datumVlozeni")), deadline=to_date(x.get("expirace")), ad_language="cs")


def language_codes(text) -> list:
    """Language codes named in a short text such as 'Anglais' or 'anglický jazyk - B2'."""
    return list(dict.fromkeys("is" if m.lastgroup == "isl" else m.lastgroup for m in LANG_FINDER.finditer(fold(text))))


def json_ld_job(page):
    """The schema.org JobPosting inside a web page, or None."""
    for block in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        stack = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack += item
            elif isinstance(item, dict):
                if item.get("@type") == "JobPosting":
                    return item
                stack += item.get("@graph") or []
    return None


def fill_from_json_ld(job, ad):
    def first(value):
        value = value[0] if isinstance(value, list) and value else value
        return value if isinstance(value, dict) else {}
    job.title = clean(ad.get("title")) or job.title
    job.description = clean(ad.get("description"))
    organisation = ad.get("hiringOrganization")
    job.employer = clean(organisation.get("name") if isinstance(organisation, dict) else organisation)
    address = first(first(ad.get("jobLocation")).get("address"))
    country = address.get("addressCountry")
    country = str((country.get("name") if isinstance(country, dict) else country) or "")
    country = COUNTRIES.get(country.upper(), (country,))[0]
    named = find_countries(country)
    country = COUNTRIES[named[0]][0] if named else country
    job.location = ", ".join(v for v in (clean(address.get("addressLocality")), country) if v) or job.location
    pay = first(ad.get("baseSalary"))
    value = first(pay.get("value")) or {"value": pay.get("value")}
    job.salary = money(value.get("minValue") or value.get("value"), value.get("maxValue") or value.get("value"),
                       pay.get("currency"), str(value.get("unitText") or "").lower())
    kinds = ad.get("employmentType")
    job.contract = ", ".join(str(k) for k in (kinds if isinstance(kinds, list) else [kinds]) if k).replace("_", " ").lower()
    job.start_date = to_date(ad.get("jobStartDate"))
    job.published = to_date(ad.get("datePosted")) or job.published
    job.deadline = to_date(ad.get("validThrough"))


# Every country's official job service. Second item: the source here that reads it, or why there is none.
# All of them pass their ads on to EURES, which the script always searches.
OFFICIAL = {
    "AT": [("AMS alle jobs", "https://www.ams.at/allejobs", "")],
    "BE": [("VDAB (Flanders)", "https://www.vdab.be/vindeenjob/vacatures", "vdab"),
           ("Actiris (Brussels)", "https://www.actiris.brussels/", "actiris"),
           ("Le Forem (Wallonia)", "https://www.leforem.be/recherche-offres", "closed to robots")],
    "BG": [("Employment Agency", "https://www.az.government.bg/", "")],
    "HR": [("HZZ Burza rada", "https://burzarada.hzz.hr/", "")],
    "CY": [("Public Employment Service", "https://www.pescps.dl.mlsi.gov.cy/", "needs a sign-in")],
    "CZ": [("Úřad práce", "https://up.gov.cz/volna-mista-v-cr", "uradprace")],
    "DK": [("Jobnet", "https://jobnet.dk/", "jobnet")],
    "EE": [("Töötukassa", "https://www.tootukassa.ee/en", "tootukassa")],
    "FI": [("Job Market Finland", "https://tyomarkkinatori.fi/en", "closed to robots")],
    "FR": [("France Travail", "https://candidat.francetravail.fr/offres/recherche", "francetravail")],
    "DE": [("Bundesagentur für Arbeit", "https://www.arbeitsagentur.de/jobsuche/", "ba")],
    "GR": [("DYPA", "https://www.dypa.gov.gr/hotjobs", "dypa")],
    "HU": [("Virtual Labour Market Portal", "https://vmp.munka.hu/", "")],
    "IE": [("JobsIreland", "https://jobsireland.ie/", "jobsireland")],
    "IT": [("SIISL", "https://siisl.lavoro.gov.it/", "needs a sign-in")],
    "LV": [("NVA CVVP", "https://cvvp.nva.gov.lv/", "cvvp")],
    "LT": [("Užimtumo tarnyba", "https://uzt.lt/", "blocks scripts")],
    "LU": [("ADEM JobBoard", "https://adem.public.lu/en/jobboard.html", "closed to robots")],
    "MT": [("Jobsplus", "https://jobsplus.gov.mt/", "")],
    "NL": [("werk.nl (UWV)", "https://www.werk.nl/", "needs a sign-in")],
    "PL": [("ePraca", "https://oferty.praca.gov.pl/", "")],
    "PT": [("IEFP Online", "https://iefponline.iefp.pt/IEFP/pesquisas/search.do?cat=ofertaEmprego", "")],
    "RO": [("ANOFM", "https://mediere.anofm.ro/app/module/mediere/jobs", "anofm")],
    "SK": [("Služby zamestnanosti", "https://www.sluzbyzamestnanosti.gov.sk/pracovne-ponuky", "sluzby")],
    "SI": [("ZRSZ", "https://www.ess.gov.si/iskalci-zaposlitve/iskanje-zaposlitve/iskanje-dela/", "its terms forbid scripts")],
    "ES": [("Empléate", "https://empleate.gob.es/", "empleate")],
    "SE": [("Arbetsförmedlingen", "https://arbetsformedlingen.se/platsbanken/", "jobtech")],
    "IS": [("Vinnumálastofnun", "https://island.is/s/vinnumalastofnun/laus-storf", "blocks scripts")],
    "LI": [("AMS FL", "https://www.amsfl.li/", "")],
    "NO": [("Arbeidsplassen (NAV)", "https://arbeidsplassen.nav.no/stillinger", "nav")],
    "CH": [("Job-Room", "https://www.job-room.ch/", "its terms forbid scripts")],
}


def official_services(countries) -> list:
    """[(country, name, url, how it is covered)]"""
    return [(COUNTRIES[c][0], name, url,
             f"searched directly ({how})" if how in SOURCES else "through EURES" + (f"; {how}" if how else ""))
            for c in countries for name, url, how in OFFICIAL[c]]


SOURCES = {s.name: s for s in (
    Eures, Bundesagentur, JobTech, Jobnet, Nav, FranceTravail, Vdab, Actiris, Empleate, JobsIreland, Anofm, Slovakia,
    Latvia, Estonia, Greece, CzechRegister, Arbeitnow, Jobicy, Himalayas, Adzuna, Jooble)}


# --------------------------------------------------------------------------
# Pipeline
# --------------------------------------------------------------------------

print_lock = threading.Lock()


def log(message):
    with print_lock:
        print(message, file=sys.stderr, flush=True)


def spread(jobs) -> list:
    """Best matches first, taking turns between countries so a big one cannot use up the limit."""
    queues = {}
    for job in sorted(jobs, key=lambda j: -j.score):
        queues.setdefault(job.countries[0] if job.countries else "", []).append(job)
    ordered = []
    while any(queues.values()):
        ordered += [queue.pop(0) for queue in queues.values() if queue]
    return ordered


def run_source(source, max_details):
    reason = source.missing()
    if reason:
        return source, [], f"skipped: {reason}"
    log(f"[{source.label}] searching ...")
    found = source.search()
    for job in found:
        job.read_text()
    keep = [j for j in found if judge(j, source.f, final=False)]
    if source.has_details and keep:
        batch = spread(keep)[:max_details]
        minutes = len(batch) * source.http.delay / 60
        log(f"[{source.label}] {len(found)} found, {len(keep)} possible, reading {len(batch)} in full"
            + (f" (about {minutes:.0f} min at one request per {source.http.delay:g} s)" if minutes >= 1 else ""))
        failures = 0
        for job in batch:
            # Forget guesses made from the short text; the full ad replaces them
            job.experience_years, job.degree_rank, job.languages = None, None, []
            try:
                source.detail(job)
                job.detailed = True
                failures = 0
            except SourceError as error:
                failures += 1
                source.warnings.append(f"details: {error}")
                if failures == 3:
                    job.read_text()
                    break
            job.read_text()
        for job in batch:                               # after an early stop, restore the untouched ones
            if not job.detailed:
                job.read_text()
    final = [j for j in keep if judge(j, source.f)]
    status = f"{len(found)} found, {len(final)} match"
    if source.warnings:
        status = ("FAILED: " if not found else status + "; problems: ") + "; ".join(dict.fromkeys(source.warnings))
    log(f"[{source.label}] {status}")
    return source, final, status


def merge(jobs) -> list:
    """The same job is often on several sites: keep the fullest copy and note the others."""
    unique = {}
    for job in sorted(jobs, key=lambda j: (-j.score, -len(j.description))):
        employer = re.sub(r"\b(gmbh|ag|bv|b v|ab|sa|srl|ltd|se|co kg|nv|lda)\b|\W", "", fold(job.employer))
        title = re.sub(r"\W", "", re.sub(r"\([^)]{1,12}\)", "", fold(job.title)))
        place = fold(job.location).split(",")[0].strip()
        key = (title, employer, place) if employer else (job.source, job.id)
        first = unique.setdefault(key, job)
        if first is not job:
            if job.apply_url != first.apply_url:
                first.also_on.append({"source": job.source, "url": job.apply_url})
            for name in ("salary", "start_date", "deadline", "contract", "schedule"):
                if not getattr(first, name):
                    setattr(first, name, getattr(job, name))
    return sorted(unique.values(), key=lambda j: j.published or "", reverse=True)


def as_row(job) -> dict:
    return {
        "title": job.title, "employer": job.employer, "location": job.location, "remote": "yes" if job.remote else "",
        "apply_link": job.apply_url, "start_date": job.start_date or "not stated", "salary": job.salary or "not stated",
        "experience": "not stated" if job.experience_years is None else
        f"{job.experience_years:g}+ years ({job.experience_note})" if job.experience_years else f"none ({job.experience_note})",
        "languages": job.language_text() or "not stated",
        "degree": "not stated" if job.degree_rank is None else DEGREE_NAME.get(job.degree_rank, str(job.degree_rank)),
        "contract": job.contract, "schedule": job.schedule, "positions": job.positions or "",
        "published": job.published, "apply_before": job.deadline, "ad_language": LANG_NAME.get(job.ad_language, job.ad_language),
        "area_match": job.area_match, "check_yourself": ", ".join(job.check_yourself), "how_to_apply": job.how_to_apply,
        "source": job.source, "source_link": job.source_url,
        "also_on": ", ".join(x["url"] for x in job.also_on), "description": job.description,
    }


def write_files(rows, services, statuses, criteria, out):
    with open(out + ".json", "w", encoding="utf-8") as handle:
        json.dump({"criteria": criteria, "sources": statuses,
                   "official_job_services": [dict(zip(("country", "name", "url", "coverage"), s)) for s in services], "count": len(rows), "jobs": rows},
                  handle, ensure_ascii=False, indent=2)

    def cell(value):                                    # stop ad text from running as a spreadsheet formula
        value = str(value)
        return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value
    with open(out + ".csv", "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(list(as_row(Job("", "", "", ""))))
        writer.writerows([cell(v) for v in row.values()] for row in rows)

    e = lambda value: html.escape(str(value), quote=True)
    cards = []
    for row in rows:
        facts = "".join(f"<dt>{e(name)}</dt><dd>{e(row[key])}</dd>" for name, key in (
            ("Start", "start_date"), ("Salary", "salary"), ("Experience", "experience"), ("Languages", "languages"),
            ("Degree", "degree"), ("Contract", "contract"), ("Schedule", "schedule"), ("Published", "published"),
            ("Apply before", "apply_before"), ("How to apply", "how_to_apply")) if row[key])
        check = f'<p class="check">Check yourself: {e(row["check_yourself"])}</p>' if row["check_yourself"] else ""
        button = f'<a class="apply" href="{e(row["apply_link"])}" target="_blank" rel="noopener noreferrer">Open and apply</a>' if row["apply_link"] else ""
        source = f'<a href="{e(row["source_link"])}" target="_blank" rel="noopener noreferrer">{e(row["source"])}</a>' if row["source_link"] else e(row["source"])
        cards.append(f'<article><h2>{e(row["title"])}</h2><p>{e(row["employer"] or "Employer not named")} · {e(row["location"])}</p>'
                     f'{check}<dl>{facts}</dl><details><summary>Description</summary><div class="text">{e(row["description"] or "Not available")}</div></details>'
                     f'<p>{button} <small>Source: {source}</small></p></article>')
    source_list = "".join(f"<li>{e(name)}: {e(status)}</li>" for name, status in statuses.items())
    service_list = "".join(f'<li>{e(country)}: <a href="{e(url)}" target="_blank" rel="noopener noreferrer">{e(name)}</a>, {e(how)}</li>'
                           for country, name, url, how in services)
    with open(out + ".html", "w", encoding="utf-8") as handle:
        handle.write(f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Job matches</title><style>
:root{{color-scheme:light dark}}body{{font:16px/1.5 system-ui,sans-serif;max-width:820px;margin:auto;padding:1rem}}
article{{border:1px solid #8886;border-radius:10px;padding:1rem;margin:1rem 0;overflow-wrap:anywhere}}h2{{font-size:1.15rem;margin:0}}
p{{margin:.5rem 0}}dl{{display:grid;grid-template-columns:max-content 1fr;gap:.2rem 1rem;margin:.7rem 0}}dt{{opacity:.7}}dd{{margin:0}}
.check{{border-left:3px solid #c80;padding-left:.6rem}}.text{{white-space:pre-line;margin-top:.5rem}}
.apply{{display:inline-block;background:#0b57d0;color:#fff;padding:.45rem .9rem;border-radius:6px;text-decoration:none;margin-right:.6rem}}
input{{width:100%;box-sizing:border-box;padding:.6rem;font:inherit}}</style></head><body>
<h1>{len(rows)} matching jobs</h1><p>{e(", ".join(f"{k}: {v}" for k, v in criteria.items() if v not in (None, "")))}</p>
<details><summary>Sources searched</summary><ul>{source_list}</ul></details>
<details><summary>Official job sites for your countries</summary><ul>{service_list}</ul></details>
<p><input type="search" id="q" placeholder="Search these results" aria-label="Search these results"></p>
{"".join(cards) or "<p>No jobs matched. Try fewer filters or --days with a larger number.</p>"}
<script>document.getElementById("q").oninput=function(){{var q=this.value.toLowerCase();document.querySelectorAll("article").forEach(function(a){{a.hidden=a.textContent.toLowerCase().indexOf(q)<0}})}}</script>
</body></html>""")


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------

def parse_countries(text) -> list:
    names = {fold(n): code for code, (name, _, other) in COUNTRIES.items() for n in [name, *other]}
    chosen = []
    for part in (p.strip() for p in text.split(",") if p.strip()):
        upper = part.upper()
        if upper in ("EU", "EEA"):
            chosen += [c for c in COUNTRIES if upper == "EEA" or c not in NON_EU]
        elif upper == "EL":
            chosen.append("GR")
        elif upper in COUNTRIES:
            chosen.append(upper)
        elif fold(part) in names:
            chosen.append(names[fold(part)])
        else:
            raise argparse.ArgumentTypeError(f"unknown country '{part}' (use codes such as PT,DE or EU)")
    if not chosen:
        raise argparse.ArgumentTypeError("give at least one country")
    return list(dict.fromkeys(chosen))


def parse_languages(text) -> dict:
    by_name = {name.lower(): code for code, name in LANG_NAME.items()}
    result = {}
    for part in (p.strip() for p in text.split(",") if p.strip()):
        name, _, level = part.partition(":")
        code = by_name.get(name.strip().lower(), name.strip().lower())
        level = level.strip().upper() or "C2"
        if code not in LANG_NAME or level not in CEFR:
            raise argparse.ArgumentTypeError(f"cannot read language '{part}' (examples: en, en:C1, German:B2)")
        result[code] = CEFR[level]
    return result


def parse_area(text) -> dict:
    terms = {}
    for part in (p.strip() for p in text.split(",") if p.strip()):
        preset = AREAS.get(fold(part))
        for code, words in (preset or {"en": [part]}).items():
            terms.setdefault(code, []).extend(words)
    return terms


def positive(text) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def non_negative(text) -> float:
    value = float(text)
    if not 0 <= value < 1000:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add = parser.add_argument
    add("--countries", type=parse_countries, default="EU", help="e.g. PT,DE,Netherlands or EU / EEA (default EU)")
    add("--area", default="", help="built-in field or job words")
    add("--experience", type=non_negative, metavar="YEARS", help="years of experience you have")
    add("--languages", type=parse_languages, metavar="LIST", help="languages you speak, e.g. en:C1,pt")
    add("--degree", choices=list(DEGREE), help="highest level you hold")
    add("--days", type=positive, help="only jobs published in the last N days")
    add("--strict", action="store_true", help="drop jobs that leave any of your filters open")
    add("--include-foreign-ads", action="store_true",
        help="keep ads written in a language you did not list")
    add("--sources", default=",".join(SOURCES), help="comma separated, default all")
    add("--max-results", type=positive, default=100, help="results to read per search and source (default 100)")
    add("--max-details", type=positive, default=30, help="ads to open in full per source (default 30)")
    add("--eures-delay", type=non_negative, default=10.0,
        help="seconds between EURES requests; its robots.txt asks for 10")
    add("--out", default="jobs", help="output file name without extension (default jobs)")
    add("--czech-register", action="store_true", help="also search the Czech register (about 190 MB, once a day)")
    add("--list-official", action="store_true", help="show every country's official job site and stop")
    add("--list-areas", action="store_true", help="show the built-in fields and stop")
    args = parser.parse_args(argv)
    if args.list_areas:
        for name, words in AREAS.items():
            print(f"{name:13} {', '.join(words['en'])}")
        return 0
    if args.list_official:
        for country, name, url, how in official_services(COUNTRIES):
            print(f"{country:14} {name:30} {how}\n{'':14} {url}")
        return 0
    CzechRegister.enabled = args.czech_register
    chosen = list(dict.fromkeys(s.strip().lower() for s in args.sources.split(",") if s.strip()))
    unknown = [s for s in chosen if s not in SOURCES]
    if unknown or not chosen:
        parser.error(f"unknown source: {', '.join(unknown) or '(none)'}. Choose from {', '.join(SOURCES)}")

    filters = Filters(args.countries, parse_area(args.area), args.experience, args.languages,
                      DEGREE[args.degree] if args.degree else None, args.days, args.strict, args.include_foreign_ads)
    sources = [SOURCES[s](filters, args.max_results, args.eures_delay if s == "eures" else None) for s in chosen]

    jobs, statuses = [], {}

    def guarded(source):
        try:
            return run_source(source, args.max_details)
        except Exception as error:                      # one broken source must not lose the others
            log(f"[{source.label}] FAILED: {type(error).__name__}")
            return source, [], f"FAILED: unexpected {type(error).__name__} (the site may have changed its format)"
    with ThreadPoolExecutor(len(sources)) as pool:      # sources in parallel, one request at a time per site
        for source, found, status in pool.map(guarded, sources):
            jobs += found
            if "does not cover" not in status:
                statuses[source.label] = status
    jobs = merge(jobs)
    rows = [as_row(j) for j in jobs]
    levels = {v: k for k, v in CEFR.items()}
    criteria = {"countries": ", ".join(args.countries), "area": args.area, "experience": args.experience,
                "languages": ", ".join(f"{c}:{levels[l]}" for c, l in (args.languages or {}).items()),
                "degree": args.degree, "days": args.days}
    services = official_services(args.countries)
    write_files(rows, services, statuses, criteria, args.out)

    print(f"\n{len(rows)} matching jobs\n")
    for number, row in enumerate(rows[:25], 1):
        print(f"{number}. {row['title']} - {row['employer'] or 'employer not named'} ({row['location']})")
        print(f"   Start: {row['start_date']} | Salary: {row['salary']} | Experience: {row['experience']}")
        print(f"   Languages: {row['languages']} | Degree: {row['degree']}")
        if row["check_yourself"]:
            print(f"   Check yourself: {row['check_yourself']}")
        print(f"   {row['apply_link']}\n")
    if len(rows) > 25:
        print(f"... and {len(rows) - 25} more in the files.\n")
    print("Sources")
    for name, status in statuses.items():
        print(f"   {name}: {status}")
    print(f"\nSaved {args.out}.html, {args.out}.csv and {args.out}.json")
    ran = [s for s in statuses.values() if not s.startswith("skipped")]
    return 1 if ran and all(s.startswith("FAILED") for s in ran) else 0


if __name__ == "__main__":
    sys.exit(main())
