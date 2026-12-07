"""Re-render a stratified sample of the frozen teacher corpus as short documents."""

import argparse
import json
import random
import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

from pii_pseudonymizer.form_donor_screen import (
    NAME_PARTS,
    PERSON,
    has_field_artifact,
    name_has_organization_context,
    reject_donor_value,
)
from pii_pseudonymizer.public_data import LANGUAGES
from pii_pseudonymizer.swiss import (
    avs_number,
    format_avs,
    format_iban,
    format_phone,
    iban_number,
    phone_number,
    read_jsonl,
)
from pii_pseudonymizer.swiss_training import TEST_SEEDS
from pii_pseudonymizer.t2_holdout import FINAL_FILENAME, Holdout, paths_alias, text_hash
from pii_pseudonymizer.teacher_data import (
    FINAL_MANIFEST,
    GRETEL_NAME,
    OPENPII_NAME,
    VALIDATION_EXCLUSIONS,
)
from pii_pseudonymizer.teacher_labels import gliner_label

INPUT = Path("data/train/teacher-v1.jsonl")
OUTPUT = Path("data/train/teacher-v2-aug.jsonl")
V3_OUTPUT = Path("data/train/teacher-v3-aug.jsonl")
HOLDOUTS = (
    *VALIDATION_EXCLUSIONS[1:],
    Path("data/val/t2-val.jsonl"),
    Path("data/test/teacher-public-val.jsonl"),
)
SEED = 10483
TABLES_PER_LANGUAGE = 750
EXTRACTS_PER_LANGUAGE = 375
PROSE_PER_LANGUAGE = 125
LAYOUT_COUNTS = {
    "table": TABLES_PER_LANGUAGE,
    "extract": EXTRACTS_PER_LANGUAGE,
    "prose": PROSE_PER_LANGUAGE,
}
DATES_PER_LANGUAGE = {"table": 150, "extract": 75, "prose": 25}
IBANS_PER_LANGUAGE = {"table": 75, "extract": 38, "prose": 12}
IBAN_STYLES = ("grouped", "compact", "lower", "lower_compact")
DATE_STYLES = ("dotted", "short_day", "short_year", "iso", "month_year")
TABLE_DELIMITERS = (",", ";", "\t", "|")
NEGATIVE_FIELDS = ("stock", "printed", "amount", "desk")
NEGATIVE_SHARE = 0.4

# Localized field names, in the order English, French, German, Italian.
FIELDS = {
    "first_name": ("Given name", "Prénom", "Vorname", "Nome"),
    "last_name": ("Surname", "Nom de famille", "Familienname", "Cognome"),
    "full_name": ("Account holder", "Titulaire", "Kontoinhaber", "Intestatario"),
    "title": ("Salutation", "Civilité", "Anrede", "Qualifica"),
    "birth": ("Born on", "Naissance", "Geburtsdatum", "Nascita"),
    "age": ("Age", "Âge", "Alter", "Età"),
    "sex": ("Sex", "Sexe", "Geschlecht", "Sesso"),
    "gender": ("Gender", "Genre", "Geschlechtsidentität", "Genere"),
    "employee_id": ("Staff code", "Matricule salarié", "Personalnummer", "Matricola dipendente"),
    "account_id": ("Client account", "Compte client", "Kundenkonto", "Conto cliente"),
    "username": ("User login", "Identifiant de connexion", "Benutzerkennung", "Nome utente"),
    "street_address": ("Mailing address", "Adresse postale", "Postanschrift", "Recapito postale"),
    "building_number": ("House no.", "N° de voie", "Hausnummer", "Numero civico"),
    "postal_code": ("Postcode", "Code postal", "Postleitzahl", "CAP"),
    "city": ("Locality", "Localité", "Ortschaft", "Località"),
    "iban": ("Account IBAN", "IBAN du compte", "Konto-IBAN", "IBAN del conto"),
    "payout": (
        "Reimbursement IBAN",
        "IBAN de remboursement",
        "Erstattungs-IBAN",
        "IBAN di rimborso",
    ),
    "bank_account": ("Bank account no.", "Numéro bancaire", "Bankkontonummer", "Numero di conto"),
    "national_id_number": (
        "Social insurance",
        "Assurance sociale",
        "Sozialversicherung",
        "Previdenza sociale",
    ),
    "phone_number": ("Direct line", "Ligne directe", "Direktwahl", "Linea diretta"),
    "email": ("Personal email", "Courriel personnel", "Private E-Mail", "Email personale"),
    "company": ("Client firm", "Entreprise cliente", "Kundenfirma", "Impresa cliente"),
    "government_id": (
        "Identity document",
        "Pièce d’identité",
        "Personalausweis",
        "Documento d’identità",
    ),
    "passport_number": ("Passport no.", "N° de passeport", "Passnummer", "Numero passaporto"),
    "drivers_license_number": ("Driving licence", "Permis de conduire", "Führerschein", "Patente"),
    "tax_number": ("Tax no.", "N° fiscal", "Steuernummer", "Codice fiscale"),
    "card_number": ("Card no.", "N° de carte", "Kartennummer", "Numero carta"),
    "routing_number": ("Bank routing", "Code de routage", "Bankleitzahl", "Codice banca"),
    "swift_bic_code": ("Bank BIC", "BIC bancaire", "Bank-BIC", "BIC della banca"),
    "card_cvv": ("Card verification", "Cryptogramme", "Kartenprüfnummer", "Codice di verifica"),
    "pin": ("Account PIN", "Code secret du compte", "Konto-PIN", "PIN del conto"),
    "password": ("Password", "Mot de passe", "Passwort", "Password"),
    "api_key": ("API key", "Clé d’API", "API-Schlüssel", "Chiave API"),
    "ip_address": ("Device IP", "IP de l’appareil", "Geräte-IP", "IP del dispositivo"),
    "coordinates": ("Coordinates", "Coordonnées", "Koordinaten", "Coordinate"),
    "time": ("Appointment time", "Heure du rendez-vous", "Terminzeit", "Ora dell’appuntamento"),
    "stock": ("Stock batch", "Lot de stock", "Warencharge", "Lotto di magazzino"),
    "printed": ("Form revision", "Révision du formulaire", "Formularstand", "Revisione del modulo"),
    "amount": ("Flat fee", "Forfait", "Pauschale", "Tariffa fissa"),
    "desk": ("Public helpdesk", "Accueil public", "Öffentliche Auskunft", "Sportello pubblico"),
}
LANG_INDEX = {lang: i for i, lang in enumerate(("en", "fr", "de", "it"))}
INTRO = (
    "The clerk checked the details entered on the request.",
    "Le secrétariat a vérifié les renseignements saisis dans la demande.",
    "Die Sachbearbeitung hat die Angaben im Antrag geprüft.",
    "La segreteria ha verificato i dati inseriti nella richiesta.",
)
PROSE_FIELD = (
    "The entry for {field} reads {value}",
    "La rubrique « {field} » indique {value}",
    "Unter „{field}“ steht {value}",
    "Alla voce «{field}» figura {value}",
)
MONTHS = {
    "en": "January February March April May June July August September October November December",
    "fr": "janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
    "de": "Januar Februar März April Mai Juni Juli August September Oktober November Dezember",
    "it": (
        "gennaio febbraio marzo aprile maggio giugno luglio agosto "
        "settembre ottobre novembre dicembre"
    ),
}
MONTH_NUMBER = {
    word.casefold(): i for words in MONTHS.values() for i, word in enumerate(words.split(), 1)
}
BIRTH_CONTEXT = re.compile(
    r"\b(?:date (?:de naissance|of birth)|birth date|born on|dob|"
    r"geburtsdatum|geboren am|dat[ae] di nascita|nat[oa] il|né[e]? le)"
    r'[\s:=(\[{"*–-]*$',
    re.IGNORECASE,
)
PRIORITY_FIELDS = {
    "table": (
        "birth",
        "employee_id",
        "account_id",
        "first_name",
        "last_name",
        "full_name",
        "username",
    ),
    "extract": (
        "street_address",
        "title",
        "last_name",
        "full_name",
        "account_id",
        "employee_id",
        "username",
    ),
    "prose": (
        "title",
        "first_name",
        "last_name",
        "full_name",
        "username",
        "employee_id",
        "account_id",
    ),
}

# The v3 exports use an independent header vocabulary. Each tuple contains a
# label in each language and a shared English shorthand for mixed-language exports.
EXPORT_HEADERS = {
    "street_address": (
        "Street and unit",
        "Voie et unité",
        "Straße mit Zusatz",
        "Via e interno",
        "street-line",
    ),
    "postal_code": ("Postal zone", "Secteur postal", "PLZ Zustellung", "Zona postale", "mail_zip"),
    "city": (
        "Delivery town",
        "Commune desservie",
        "Zustellgemeinde",
        "Comune recapito",
        "dest_town",
    ),
    "phone_number": (
        "Preferred tel.",
        "Tél. de référence",
        "Tel. bevorzugt",
        "Tel. preferito",
        "tel-preferred",
    ),
    "backup_phone": (
        "Alternate tel.",
        "Tél. de repli",
        "Tel. Ersatz",
        "Tel. alternativo",
        "tel_fallback",
    ),
    "email": (
        "Personal inbox",
        "Boîte privée",
        "Privatpostfach",
        "Casella privata",
        "contact_inbox",
    ),
    "first_name": (
        "Registered forename",
        "Prénom déclaré",
        "Amtlicher Vorname",
        "Nome dichiarato",
        "forename-reg",
    ),
    "last_name": (
        "Registered surname",
        "Patronyme déclaré",
        "Amtlicher Nachname",
        "Cognome dichiarato",
        "surname-reg",
    ),
    "full_name": (
        "Registrant name",
        "Identité déclarée",
        "Name der Anmeldung",
        "Nome del richiedente",
        "registrant_nm",
    ),
    "customer": (
        "Client register no.",
        "N° registre client",
        "Kundenregister-Nr.",
        "N. anagrafica cliente",
        "client-reg",
    ),
    "account": (
        "Ledger account ref.",
        "Réf. compte abonné",
        "Buchungskonto-Ref.",
        "Rif. conto abbonato",
        "ledger_acct",
    ),
    "employee": (
        "Personnel record no.",
        "N° dossier salarié",
        "Personalakten-Nr.",
        "N. fascicolo addetto",
        "staff_rec",
    ),
    "government": (
        "Official credential no.",
        "N° du titre officiel",
        "Amtliche Ausweisnr.",
        "N. titolo ufficiale",
        "official-doc",
    ),
    "birth": (
        "Birth recorded",
        "Date natale déclarée",
        "Geburt laut Meldung",
        "Data natale dichiarata",
        "birth-reg",
    ),
    "iban": (
        "Debit bank coord.",
        "IBAN de débit",
        "IBAN Lastschrift",
        "IBAN di addebito",
        "debit_iban",
    ),
    "payout": (
        "Settlement bank coord.",
        "IBAN de versement",
        "IBAN Gutschrift",
        "IBAN di accredito",
        "credit-iban",
    ),
    "state": (
        "Processing stage",
        "Étape du contrôle",
        "Vorgangsstufe",
        "Fase verifica",
        "flow_stage",
    ),
    "memo": (
        "Clerk remarks",
        "Note de saisie",
        "Bearbeitungshinweis",
        "Nota operativa",
        "desk_memo",
    ),
    "order": (
        "Dispatch batch ref.",
        "Repère de lot",
        "Versandlos-Ref.",
        "Rif. lotto invio",
        "dispatch_lot",
    ),
    "unit": (
        "Handling division",
        "Unité de traitement",
        "Zuständige Stelle",
        "Unità operativa",
        "handling_unit",
    ),
    "stock": (
        "Inventory run",
        "Série inventaire",
        "Inventurlauf",
        "Serie inventario",
        "inventory_run",
    ),
    "printed": (
        "Edition effective",
        "Édition en vigueur",
        "Ausgabe gültig ab",
        "Edizione in vigore",
        "edition_since",
    ),
    "amount": ("Fixed charge", "Montant fixe", "Fixer Ansatz", "Quota fissa", "fixed_charge"),
    "desk": (
        "Public reception",
        "Guichet public",
        "Empfangsstelle",
        "Ricezione pubblica",
        "public_reception",
    ),
}
ALT_EXPORT_HEADERS = {
    "street_address": (
        "Premises line",
        "Ligne de voirie",
        "Straßenzeile",
        "Riga civico",
        "premises_ln",
    ),
    "postal_code": (
        "Sorting postcode",
        "Indice d’acheminement",
        "Postleitkennzahl",
        "CAP di zona",
        "sorting_pc",
    ),
    "city": (
        "Postal municipality",
        "Ville d’acheminement",
        "Postort",
        "Centro di recapito",
        "postal-town",
    ),
    "phone_number": (
        "Direct telephone",
        "Appel principal",
        "Hauptanschluss",
        "Contatto primario",
        "call_main",
    ),
    "backup_phone": (
        "Reserve line",
        "Numéro de secours",
        "Reserveanschluss",
        "Linea di riserva",
        "reserve-line",
    ),
    "email": (
        "Private mailbox",
        "Courriel de retour",
        "Antwortpostfach",
        "Recapito email",
        "reply_addr",
    ),
    "first_name": (
        "Personal first name",
        "Prénom à l’état civil",
        "Rufname",
        "Nome di battesimo",
        "first_nm",
    ),
    "last_name": (
        "Family designation",
        "Nom à l’état civil",
        "Familienbez.",
        "Nome di famiglia",
        "family_nm",
    ),
    "full_name": (
        "Registered person",
        "Nom sur registre",
        "Erfasste Person",
        "Persona registrata",
        "person_name",
    ),
    "customer": (
        "Subscriber number",
        "Numéro d’abonné",
        "Teilnehmerkennung",
        "Codice abbonato",
        "subscriber-no",
    ),
    "account": (
        "Account register",
        "Numéro de compte interne",
        "Kontoregister-Nr.",
        "Numero scheda conto",
        "account_reg",
    ),
    "employee": (
        "Payroll reference",
        "Identifiant paie",
        "Lohnlistenkennung",
        "Rif. libro paga",
        "payroll-ref",
    ),
    "government": (
        "Credential serial",
        "Série du justificatif",
        "Dokumentenseriennr.",
        "Serie del documento",
        "credential_sn",
    ),
    "birth": (
        "Date at birth",
        "Naissance déclarée",
        "Geburtseintrag",
        "Nascita registrata",
        "dob_value",
    ),
    "iban": (
        "Withdrawal IBAN",
        "IBAN à prélever",
        "Einzugskonto IBAN",
        "IBAN per prelievo",
        "withdrawal-iban",
    ),
    "payout": (
        "Credit destination IBAN",
        "IBAN bénéficiaire du versement",
        "Zielkonto IBAN",
        "IBAN di destinazione",
        "settlement_iban",
    ),
    "state": (
        "Workflow status",
        "État du dossier",
        "Bearbeitungsphase",
        "Stato pratica",
        "workflow-state",
    ),
    "memo": ("Review note", "Remarque de contrôle", "Prüfnotiz", "Nota di verifica", "review_note"),
    "order": (
        "Fulfilment ref.",
        "Référence d’expédition",
        "Auslieferungskennung",
        "Codice spedizione",
        "fulfilment_ref",
    ),
    "unit": (
        "Processing office",
        "Bureau instructeur",
        "Bearbeitungsstelle",
        "Ufficio istruttore",
        "review-office",
    ),
    "stock": (
        "Stocktake reference",
        "Réf. inventaire",
        "Bestandsaufnahme-Nr.",
        "Rif. inventario",
        "stocktake_ref",
    ),
    "printed": (
        "Revision valid from",
        "Révision applicable",
        "Stand gültig seit",
        "Revisione valida dal",
        "rev-effective",
    ),
    "amount": (
        "Standard amount",
        "Tarif nominal",
        "Regelbetrag",
        "Importo standard",
        "base_charge",
    ),
    "desk": (
        "Public enquiry desk",
        "Point de contact public",
        "Öffentlicher Empfang",
        "Banco informazioni",
        "public-desk",
    ),
}
EXPORT_SCHEMAS = (
    ("street_address", "postal_code", "city", "phone_number", "backup_phone", "state", "unit"),
    ("customer", "first_name", "last_name", "full_name", "email", "state", "order"),
    ("account", "full_name", "street_address", "phone_number", "iban", "order", "memo"),
    ("employee", "government", "email", "phone_number", "backup_phone", "unit", "state"),
    ("government", "street_address", "postal_code", "city", "memo", "order"),
)
EXPORT_IDS = {
    "customer": ("account_id", "customer_id"),
    "account": ("account_id", "customer_id"),
    "employee": ("employee_id", "employee_id"),
    "government": ("government_id", "IDCARDNUM"),
}
EXPORT_NEGATIVES = {
    "state": (
        ("Filed", "In review", "On hold"),
        ("Classé", "En contrôle", "En attente"),
        ("Abgelegt", "In Prüfung", "Zurückgestellt"),
        ("Archiviato", "In verifica", "In sospeso"),
    ),
    "memo": (
        ("Image legible", "Check reverse side", "Scan attached"),
        ("Image lisible", "Contrôler le verso", "Scan joint"),
        ("Bild lesbar", "Rückseite prüfen", "Scan beigefügt"),
        ("Immagine leggibile", "Controllare il retro", "Scansione allegata"),
    ),
    "unit": (
        ("Imaging Operations", "Distribution Services", "Archive Office"),
        ("Service de numérisation", "Bureau de diffusion", "Cellule des archives"),
        ("Servicestelle Bilddigitalisierung", "Verteildienst", "Registratur"),
        ("Servizio scansioni", "Ufficio smistamento", "Sezione archivio"),
    ),
}
PARTIAL_DATE = re.compile(r"(?:\d{1,2}\s*[./-]\s*\d{4}|\d{4}\s*[./-]\s*\d{1,2}|\d{4})")


@dataclass(frozen=True)
class Span:
    label: str
    value: str


class BadSpan(ValueError):
    """A candidate whose annotation cannot be rendered safely."""


@dataclass
class Text:
    pieces: list[str] = field(default_factory=list)
    spans: list[tuple[int, int, Span]] = field(default_factory=list)
    length: int = 0

    def add(self, value: str | Span) -> None:
        raw = value.value if isinstance(value, Span) else value
        if isinstance(value, Span):
            self.spans.append((self.length, self.length + len(raw), value))
        self.length += len(raw)
        self.pieces.append(raw)

    def finish(self) -> tuple[str, list[dict]]:
        text = "".join(self.pieces)
        entities = []
        for start, end, span in self.spans:
            if not 0 <= start < end <= len(text) or text[start:end] != span.value:
                raise BadSpan(f"bad {span.label} span at {start}:{end}")
            entities.append({"start": start, "end": end, "label": span.label})
        return text, entities


def parse_date(value: str) -> date | None:
    """Read an explicit date without guessing the order of two ambiguous numbers."""
    value = value.strip().casefold()
    iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[t ]00:00:00)?", value)
    numeric = re.fullmatch(r"(\d{1,2})([./-])(\d{1,2})\2(\d{4})", value)
    day_pattern = r"(\d{1,2})(?:st|nd|rd|th|er|º|°|\.)?"
    day_first = re.fullmatch(day_pattern + r" ([^\W\d_]+) (\d{4})", value)
    month_first = re.fullmatch(r"([^\W\d_]+) " + day_pattern + r",? (\d{4})", value)
    if iso:
        year, month, day = map(int, iso.groups())
    elif numeric:
        first, _, second, year_text = numeric.groups()
        a, b, year = int(first), int(second), int(year_text)
        if a > 12 or a == b:
            day, month = a, b
        elif b > 12:
            month, day = a, b
        else:
            return None
    elif day_first or month_first:
        day_text, word, year_text = (
            day_first.groups() if day_first else (month_first[2], month_first[1], month_first[3])
        )
        day, month, year = int(day_text), MONTH_NUMBER.get(word, 0), int(year_text)
    else:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def format_date(value: date, style: str) -> str:
    day, month, year = value.day, value.month, value.year
    return {
        "dotted": f"{day:02d}.{month:02d}.{year:04d}",
        "short_day": f"{day}.{month}.{year:04d}",
        "short_year": f"{day:02d}.{month:02d}.{year % 100:02d}",
        "iso": value.isoformat(),
        "month_year": f"{month:02d}/{year:04d}",
    }[style]


@dataclass
class Donor:
    row: dict
    fields: dict[str, list[Span]]
    birth: tuple[date, Span] | None


def annotated_name_values(rows: Sequence[dict]) -> dict[str, set[str]]:
    labels = {"GIVENNAME": "first_name", "SURNAME": "last_name", **{key: key for key in NAME_PARTS}}
    evidence: dict[str, set[str]] = {"first_name": set(), "last_name": set()}
    for row in rows:
        if row["source"] != OPENPII_NAME:
            continue
        for entity in row["entities"]:
            key = labels.get(entity["label"])
            if key is not None:
                value = row["text"][entity["start"] : entity["end"]].strip()
                if value:
                    evidence[key].add(value)
    return evidence


def donor_fields(
    row: dict,
    *,
    name_evidence: dict[str, set[str]] | None = None,
    rejected: Counter[str] | None = None,
) -> Donor:
    text = row["text"]
    fields = defaultdict(list)
    birth = None
    companies = [
        text[entity["start"] : entity["end"]]
        for entity in row["entities"]
        if name_evidence is not None and entity["label"] == "company"
    ]
    for entity in row["entities"]:
        start, end, label = entity["start"], entity["end"], entity["label"]
        value = text[start:end]
        if not 0 <= start < end <= len(text) or value != entity.get("value", value):
            raise BadSpan(f"{row['id']}: bad donor offsets")
        raw = value
        value = raw.strip()
        if not value:
            continue
        key = label if label in PERSON else gliner_label(label)
        if name_evidence is not None and (
            has_field_artifact(raw)
            or reject_donor_value(value, key, row["lang"], name_evidence)
            or (key in PERSON and name_has_organization_context(value, text, companies))
        ):
            if rejected is not None:
                rejected[label] += 1
            continue
        if key == "date":
            if label != "date_of_birth" and not BIRTH_CONTEXT.search(
                text[max(0, start - 64) : start]
            ):
                continue
            key = "birth"
            parsed = parse_date(value)
            if parsed is not None and birth is None:
                birth = parsed, Span(label, value)
            if not re.fullmatch(r"[\d./-]+", value):
                continue
        if key == "street_address":
            value = re.sub(r"[ \t]*[\r\n]+[ \t]*", " ", value)
        span = Span(label, value)
        if span not in fields[key]:
            fields[key].append(span)
    return Donor(row, dict(fields), birth)


def negative_value(key: str, rng: random.Random) -> str:
    return {
        "stock": f"MX-{rng.randrange(1700, 9700)}-{rng.choice('KNRT')}",
        "printed": f"{rng.randrange(1, 29):02d}.{rng.randrange(1, 13):02d}.2024",
        "amount": f"CHF {rng.randrange(15, 120)}.{rng.choice(('00', '25', '50', '75'))}",
        "desk": "info@service-annexe.example",
    }[key]


def export_negative(key: str, rng: random.Random) -> str:
    if key == "stock":
        return export_code(rng)
    if key == "printed":
        return f"{rng.randrange(1, 29):02d}.{rng.randrange(1, 13):02d}.2023"
    if key == "amount":
        return f"CHF {rng.randrange(8, 90)}.40"
    return "reception@dispatch-office.example"


def export_code(rng: random.Random) -> str:
    """Use the same formats for generated IDs and operational reference codes."""
    digits = f"{rng.randrange(10**9):09d}"
    letters = "".join(rng.choices("ABCDEFGHJKLMNPRSTUVWYZ", k=2))
    return rng.choice(
        (
            digits,
            digits[:6],
            f"{digits[:4]}-{digits[4:]}",
            f"{digits[:3]}/{digits[3:7]}",
            f"{letters}{digits[:6]}",
            f"{letters}-{digits[:7]}",
            f"{digits[:6]} {letters}",
        )
    )


def csv_cell(out: Text, cell: str | Span, delimiter: str, quote_all: bool) -> None:
    value = cell.value if isinstance(cell, Span) else cell
    # The field wrapper is outside the gold span. Doubled interior quotes belong to it.
    quoted = quote_all or any(char in value for char in (delimiter, '"', "\r", "\n"))
    if quoted:
        out.add('"')
        value = value.replace('"', '""')
    out.add(replace(cell, value=value) if isinstance(cell, Span) else value)
    if quoted:
        out.add('"')


def render_table(
    records: list[dict[str, list[Span]]],
    keys: list[str],
    lang: str,
    *,
    delimiter: str,
    header: bool,
    quote_all: bool,
    negative: tuple[str, str] | None = None,
) -> Text:
    out = Text()
    locale = LANG_INDEX[lang]
    if negative is not None:
        key, public = negative
        keys = [*keys, key]
        if not header:
            public = f"{FIELDS[key][locale]} {public}"
    else:
        public = ""
    if header:
        for i, key in enumerate(keys):
            if i:
                out.add(delimiter)
            csv_cell(out, FIELDS[key][locale], delimiter, quote_all)
        out.add("\n")
    for row_index, fields in enumerate(records):
        if row_index:
            out.add("\n")
        for i, key in enumerate(keys):
            if i:
                out.add(delimiter)
            values = fields.get(key, [])
            cell = values[0] if values else ""
            if negative is not None and row_index == 0 and key == negative[0]:
                cell = public
            csv_cell(out, cell, delimiter, quote_all)
    return out


def export_record(
    fields: dict[str, list[Span]],
    keys: list[str],
    lang: str,
    rng: random.Random,
) -> dict[str, str | Span]:
    cells: dict[str, str | Span] = {key: fields[key][0] for key in keys if key in fields}
    street = fields.get("street_address", [])
    building = fields.get("building_number", [])
    if (
        "street_address" in cells
        and len(street) == len(building) == 1
        and street[0].label == "STREET"
    ):
        parts = (building[0].value, street[0].value)
        if lang in ("de", "it"):
            parts = parts[::-1]
        cells["street_address"] = Span(street[0].label, " ".join(parts))
    phones = fields.get("phone_number", [])
    if "backup_phone" in keys and phones:
        cells["backup_phone"] = (
            phones[1]
            if len(phones) > 1
            else Span("PHONE", format_phone(phone_number(rng), "intl_trunk"))
        )
    for key in keys:
        if key in EXPORT_IDS:
            field, label = EXPORT_IDS[key]
            ids = fields.get(field)
            cells[key] = ids[0] if ids else Span(label, export_code(rng))
        elif key in EXPORT_NEGATIVES:
            cells[key] = rng.choice(EXPORT_NEGATIVES[key][LANG_INDEX[lang]])
        elif key == "order":
            cells[key] = export_code(rng)
    return cells


def render_export(
    donor: Donor,
    index: dict[str, list[Donor]],
    fields: dict[str, list[Span]],
    negative: tuple[str, str] | None,
    rng: random.Random,
) -> tuple[Text, list[str]]:
    row = donor.row
    lang = row["lang"]
    schemas = [
        keys
        for keys in EXPORT_SCHEMAS
        if any(key in fields for key in keys if key not in EXPORT_NEGATIVES)
    ]
    keys = list(rng.choice(schemas or EXPORT_SCHEMAS))
    # Bring the anchor's complete address and targeted Swiss fields into any schema.
    for key in ("street_address", "payout", "birth", "iban"):
        if key in fields and key not in keys and len(keys) < 10 - bool(negative):
            keys.append(key)
    if negative:
        keys.append(negative[0])

    # Join only within the source/language index. Cycle through available columns
    # so a phone, address, or ID need not be present on every supplementary donor.
    join_keys = list(dict.fromkeys(EXPORT_IDS.get(key, (key,))[0] for key in keys))
    join_keys = [key for key in join_keys if key in index]
    rng.shuffle(join_keys)
    used = [row["id"]]
    records = [fields]
    for _ in range(rng.randint(2, 4) - 1):
        for key in join_keys:
            candidates = index[key]
            start = rng.randrange(len(candidates))
            other = next(
                (
                    candidates[(start + offset) % len(candidates)]
                    for offset in range(len(candidates))
                    if candidates[(start + offset) % len(candidates)].row["id"] not in used
                ),
                None,
            )
            if other is not None:
                records.append(other.fields)
                used.append(other.row["id"])
                join_keys = [k for k in join_keys if k != key] + [key]
                break
        else:
            # Tiny pools can run out of distinct donors. Operational cells still
            # describe a record, and gain no donor-derived annotations.
            records.append({})

    out = Text()
    delimiter = rng.choice(TABLE_DELIMITERS)
    quote_style = rng.random()
    quote_all = quote_style < 0.22
    quote_key = rng.choice(keys) if 0.22 <= quote_style < 0.27 else None
    locale = LANG_INDEX[lang]
    for column, key in enumerate(keys):
        if column:
            out.add(delimiter)
        header_locale = 4 if rng.random() < 0.35 else locale
        header = rng.choice(
            (EXPORT_HEADERS[key][header_locale], ALT_EXPORT_HEADERS[key][header_locale])
        )
        csv_cell(out, header, delimiter, quote_all)
    for i, fields in enumerate(records):
        out.add("\n")
        cells = export_record(fields, keys, lang, rng)
        if i == 0 and negative:
            cells[negative[0]] = negative[1]
        for column, key in enumerate(keys):
            if column:
                out.add(delimiter)
            cell = cells.get(key, "")
            csv_cell(out, cell, delimiter, bool(cell) and (quote_all or key == quote_key))
    return out, used


def render_fields(
    fields: dict[str, list[Span]],
    lang: str,
    layout: str,
    negative: tuple[str, str] | None,
) -> Text:
    out = Text()
    locale = LANG_INDEX[lang]
    limit = 2 if layout == "extract" else 1
    visible = {key: spans[:limit] for key, spans in fields.items()}
    if negative is not None:
        key, value = negative
        visible[key] = [value]
    if layout == "prose":
        out.add(INTRO[locale])
    for key, values in visible.items():
        label = FIELDS[key][locale]
        for value in values:
            if layout == "extract":
                if out.length:
                    out.add("\n")
                out.add(f"{label} : ")
                out.add(value)
            else:
                prefix, suffix = (
                    PROSE_FIELD[locale].format(field=label, value="{value}").split("{value}")
                )
                out.add(" " + prefix)
                out.add(value)
                out.add(suffix + ".")
    return out


def prepare_fields(
    donor: Donor,
    layout: str,
    date_style: str | None,
    iban_style: str | None,
    rng: random.Random,
    *,
    version: str = "v2",
) -> dict[str, list[Span]]:
    priority = PRIORITY_FIELDS[layout]
    keys = [*dict.fromkeys([*(k for k in priority if k in donor.fields), *donor.fields])]
    if layout != "table":
        lead = ("birth", "iban", "street_address") if version == "v3" else ("birth", "iban")
        keys = list(dict.fromkeys([*(k for k in lead if k in donor.fields), *keys]))
        keys = keys[: 10 if layout == "extract" else 5]
    fields = {key: donor.fields[key][:] for key in keys}
    if date_style is not None:
        if donor.birth is None:
            raise BadSpan("date rewrite has no unambiguous donor date")
        birth_date, span = donor.birth
        value = format_date(birth_date, date_style)
        if value == span.value:
            value = format_date(birth_date, "iso" if date_style != "iso" else "dotted")
        other_dates = [other for other in fields.get("birth", []) if other != span]
        fields["birth"] = [replace(span, value=value), *other_dates]
    if iban_style is not None:
        number = iban_number(rng)
        value = format_iban(number, "compact" if iban_style == "lower_compact" else iban_style)
        fields["payout"] = [Span("IBAN", value.lower() if iban_style == "lower_compact" else value)]
    for key, label in (("phone_number", "PHONE"), ("national_id_number", "AVS")):
        if key in fields and rng.random() < 0.3:
            if label == "PHONE":
                value = format_phone(phone_number(rng), "intl_trunk")
            else:
                value = format_avs(avs_number(rng), rng.choice(("compact", "spaces")))
            fields[key].insert(0, Span(label, value))
    return fields


def render_donor(
    donor: Donor,
    index: dict[str, list[Donor]],
    layout: str,
    seed: int,
    date_style: str | None,
    iban_style: str | None,
    negative_key: str | None,
    *,
    version: str = "v2",
) -> tuple[dict, list[str]]:
    row = donor.row
    rng = random.Random(f"teacher-form:{seed}:{layout}:{row['id']}")
    fields = prepare_fields(donor, layout, date_style, iban_style, rng, version=version)
    make_negative = export_negative if version == "v3" and layout == "table" else negative_value
    negative = (negative_key, make_negative(negative_key, rng)) if negative_key else None
    used = [row["id"]]
    if layout == "table" and version == "v3":
        out, used = render_export(donor, index, fields, negative, rng)
    elif layout == "table":
        forced = [key for key in ("birth", "payout", "iban") if key in fields]
        rest = [key for key in fields if key not in forced]
        keys = forced + rest[: rng.randint(2, 4)]
        rng.shuffle(keys)
        # Pick another record with a shared column. Leave unknown fields empty.
        shared_columns = [key for key in keys if len(index.get(key, [])) > 1]
        records = [fields]
        if shared_columns:
            candidates = index[shared_columns[0]]
            other = rng.choice(candidates)
            if other.row["id"] == row["id"]:
                other = candidates[(candidates.index(other) + 1) % len(candidates)]
            records.append(other.fields)
            used.append(other.row["id"])
        out = render_table(
            records,
            keys,
            row["lang"],
            delimiter=rng.choice(TABLE_DELIMITERS),
            header=rng.random() < 0.8,
            quote_all=rng.random() < 0.22,
            negative=negative,
        )
    else:
        out = render_fields(fields, row["lang"], layout, negative)
    text, entities = out.finish()
    if not entities:
        raise BadSpan("document has no gold spans")
    prefix = "form-v3" if version == "v3" else "form"
    new_id = f"{prefix}-{seed}-{layout}-{row['id']}"
    return {**row, "id": new_id, "text": text, "entities": entities}, used


def compound_address(value: str) -> bool:
    return any(char.isalpha() for char in value) and any(char.isdigit() for char in value)


def protected_date(value: str) -> bool:
    value = value.strip()
    return any(char.isalpha() for char in value) or bool(PARTIAL_DATE.fullmatch(value))


def replacement_priority(donor: Donor) -> tuple[int, bool]:
    # Prefer to retain names and compound addresses first, then written or
    # partial dates. Within a tier use the seeded shuffle's stable order.
    row = donor.row
    text = row["text"]
    protected = set()
    has_date = False
    for entity in row["entities"]:
        value = text[entity["start"] : entity["end"]].strip()
        if not value:
            continue
        label = entity["label"]
        key = label if label in PERSON else gliner_label(label)
        if key == "date":
            has_date |= protected_date(value)
        elif row["source"] == OPENPII_NAME and key == "first_name":
            protected.add(key)
        elif row["source"] == GRETEL_NAME and (
            key == "full_name" or (key == "street_address" and compound_address(value))
        ):
            protected.add(key)
    return len(protected), has_date


def select_candidates(
    donors: list[Donor],
    kind: str,
    rng: random.Random,
) -> list[Donor]:
    candidates = donors.copy()
    rng.shuffle(candidates)
    if kind == "date":
        return [donor for donor in candidates if donor.birth is not None]
    if kind == "iban":
        # Prefer donors with a bank field. A separate payout slot preserves the original.
        bank_fields = {"iban", "bank_account", "routing_number", "swift_bic_code", "account_id"}
        candidates.sort(key=lambda donor: not bank_fields.intersection(donor.fields))
    return [donor for donor in candidates if donor.fields]


def augment(
    rows: list[dict],
    holdout: Holdout,
    *,
    seed: int = SEED,
    layout_counts: dict[str, int] = LAYOUT_COUNTS,
    date_counts: dict[str, int] = DATES_PER_LANGUAGE,
    iban_counts: dict[str, int] = IBANS_PER_LANGUAGE,
    version: str = "v2",
) -> tuple[list[dict], list[dict], dict]:
    if version not in ("v2", "v3"):
        raise ValueError(f"unknown augmentation version {version!r}")
    if seed in TEST_SEEDS:
        raise ValueError(f"seed {seed} is reserved for evaluation")
    holdout.check_disjoint(rows)
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("duplicate IDs in the training input")
    pools = defaultdict(list)
    name_evidence = annotated_name_values(rows) if version == "v3" else None
    rejected = Counter()
    for row in rows:
        key = row["lang"], row["source"]
        if key[0] not in LANGUAGES or key[1] not in (OPENPII_NAME, GRETEL_NAME):
            raise ValueError(f"unsupported training stratum {key}")
        pools[key].append(donor_fields(row, name_evidence=name_evidence, rejected=rejected))

    replacements = {}
    totals = Counter({"dates_rewritten": 0, "ibans_added": 0, "rows_dropped": 0})
    cohorts = Counter()
    negative_counts = Counter()
    for lang in LANGUAGES:
        for source in (OPENPII_NAME, GRETEL_NAME):
            donors = pools[lang, source]
            index = defaultdict(list)
            for donor in donors:
                for key in donor.fields:
                    index[key].append(donor)
            rng = random.Random(f"teacher-form-selection:{seed}:{lang}:{source}")
            primary_ids = set()
            targets = []
            if version == "v3":
                ordered = donors.copy()
                random.Random(f"teacher-form-replacements:{seed}:{lang}:{source}").shuffle(ordered)
                targets = [donor.row["id"] for donor in sorted(ordered, key=replacement_priority)]
            for layout, count in layout_counts.items():
                if layout not in PRIORITY_FIELDS or count < 0 or count % 5:
                    raise ValueError(f"invalid layout quota {layout!r}: {count}")
                n = count // 5 if source == GRETEL_NAME else count * 4 // 5
                all_dates = date_counts.get(layout, 0)
                dates = all_dates // 5 if source == GRETEL_NAME else all_dates - all_dates // 5
                ibans = iban_counts.get(layout, 0) if source == GRETEL_NAME else 0
                if min(dates, ibans, n - dates - ibans) < 0:
                    raise ValueError(f"targeted quotas exceed {lang}/{source}/{layout} budget")
                accepted = 0
                negative_limit = round(n * NEGATIVE_SHARE)
                for kind, quota in (("date", dates), ("iban", ibans), ("other", n - dates - ibans)):
                    remaining = quota
                    for donor in select_candidates(donors, kind, rng) if remaining else ():
                        row_id = donor.row["id"]
                        if row_id in primary_ids:
                            continue
                        date_style = (
                            DATE_STYLES[(quota - remaining) % len(DATE_STYLES)]
                            if kind == "date"
                            else None
                        )
                        iban_style = (
                            IBAN_STYLES[(quota - remaining) % len(IBAN_STYLES)]
                            if kind == "iban"
                            else None
                        )
                        negatives_so_far = accepted * negative_limit // n
                        needs_negative = (accepted + 1) * negative_limit // n > negatives_so_far
                        negative_key = (
                            NEGATIVE_FIELDS[negatives_so_far % len(NEGATIVE_FIELDS)]
                            if needs_negative
                            else None
                        )
                        try:
                            new_row, used = render_donor(
                                donor,
                                index,
                                layout,
                                seed,
                                date_style,
                                iban_style,
                                negative_key,
                                version=version,
                            )
                        except BadSpan:
                            totals["rows_dropped"] += 1
                            continue
                        replaced_id = row_id
                        if version == "v3":
                            target = next(
                                (i for i, candidate in enumerate(targets) if candidate not in used),
                                None,
                            )
                            if target is None:
                                raise ValueError(
                                    f"no distinct replacement target for {lang}/{source}"
                                )
                            replaced_id = targets.pop(target)
                        replacements[replaced_id] = (new_row, layout, used)
                        primary_ids.add(row_id)
                        totals["dates_rewritten"] += kind == "date"
                        totals["ibans_added"] += kind == "iban"
                        if negative_key:
                            negative_counts[lang, negative_key] += 1
                        accepted += 1
                        remaining -= 1
                        if not remaining:
                            break
                    if remaining:
                        raise ValueError(
                            f"short by {remaining} {kind} donors for {lang}/{source}/{layout}"
                        )
                cohorts[lang, layout, source] = n

    emitted = []
    provenance = []
    donors_used = Counter()
    labels = {"original": Counter(), "augmented": Counter()}
    token_counts = Counter()
    for row in rows:
        output, layout, used = replacements.get(row["id"], (row, "original", [row["id"]]))
        emitted.append(output)
        provenance.append(
            {
                "id": output["id"],
                "layout": layout,
                "donor_ids": used,
                "text_sha256": text_hash(output["text"]),
            }
        )
        if version == "v3" and layout != "original":
            provenance[-1]["replaced_id"] = row["id"]
        if layout != "original":
            donors_used.update(used)
        bucket = "original" if layout == "original" else "augmented"
        labels[bucket].update(span["label"] for span in output["entities"])
        token_counts[bucket] += len(output["text"].split())

    holdout.check_disjoint(emitted)
    if len({row["id"] for row in emitted}) != len(emitted):
        raise ValueError("duplicate IDs after rendering")
    stats = {
        "rows": len(emitted),
        "replaced": len(replacements),
        **totals,
        "augmented_rows_by_language_layout_source": {
            "/".join(key): n for key, n in sorted(cohorts.items())
        },
        "output_rows_by_language_source": {
            "/".join(key): len(donors) for key, donors in sorted(pools.items())
        },
        "contextual_negatives_by_language_field": {
            "/".join(key): n for key, n in sorted(negative_counts.items())
        },
        "labels": {bucket: dict(sorted(counts.items())) for bucket, counts in labels.items()},
        "whitespace_tokens": dict(token_counts),
        "distinct_augmentation_donors": len(donors_used),
        "reused_augmentation_donors": sum(count > 1 for count in donors_used.values()),
        "augmentation_donor_uses": donors_used.total(),
    }
    if name_evidence is not None:
        stats["rejected_donor_spans_by_label"] = dict(sorted(rejected.items()))
    return emitted, provenance, stats


def guard_paths(
    input_path: Path,
    output: Path,
    sidecar: Path,
    exclusions: Sequence[Path],
    manifest: Path,
    extra_manifests: Sequence[Path] = (),
) -> None:
    manifests = list(dict.fromkeys([FINAL_MANIFEST, manifest, *extra_manifests]))
    inputs = [input_path, *exclusions, *manifests]
    raw_final_paths = {
        FINAL_MANIFEST.with_name(FINAL_FILENAME),
        *[path.with_name(FINAL_FILENAME) for path in manifests],
        *[path.resolve().with_name(FINAL_FILENAME) for path in manifests],
    }
    for path in [*inputs, output, sidecar]:
        if FINAL_FILENAME in (path.name, path.resolve().name) or any(
            paths_alias(path, raw_final) for raw_final in raw_final_paths
        ):
            raise ValueError("keep t2-final.jsonl on the freeze side and give --exclude-manifest")
    for destination, protected in ((output, inputs), (sidecar, [*inputs, output])):
        for path in protected:
            if paths_alias(destination, path):
                raise ValueError(f"output aliases input or other output: {destination} and {path}")


def build_files(
    input_path: Path,
    output: Path,
    sidecar: Path,
    exclusions: Sequence[Path],
    manifest: Path,
    extra_manifests: Sequence[Path] = (),
    *,
    seed: int = SEED,
    layout_counts: dict[str, int] = LAYOUT_COUNTS,
    date_counts: dict[str, int] = DATES_PER_LANGUAGE,
    iban_counts: dict[str, int] = IBANS_PER_LANGUAGE,
    version: str = "v2",
) -> dict:
    guard_paths(input_path, output, sidecar, exclusions, manifest, extra_manifests)
    holdout = Holdout.read(manifest)
    for path in extra_manifests:
        if paths_alias(path, manifest):
            continue
        extra = Holdout.read(path)
        holdout.source_ids.update(extra.source_ids)
        holdout.text_sha256.update(extra.text_sha256)
    for path in exclusions:
        records = read_jsonl(path)
        if not records:
            raise ValueError(f"empty holdout: {path}")
        exclusion = Holdout.from_records(records)
        holdout.source_ids.update(exclusion.source_ids)
        holdout.text_sha256.update(exclusion.text_sha256)
    rows, provenance, stats = augment(
        read_jsonl(input_path),
        holdout,
        seed=seed,
        layout_counts=layout_counts,
        date_counts=date_counts,
        iban_counts=iban_counts,
        version=version,
    )
    staged = []
    try:
        for path, records in ((output, rows), (sidecar, provenance)):
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False
            ) as stream:
                staged.append((Path(stream.name), path))
                if path == output:
                    for row in records:
                        stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                else:
                    json.dump(records, stream, ensure_ascii=False, indent=2)
                    stream.write("\n")
        for temporary, path in staged:
            temporary.replace(path)
    finally:
        for temporary, _ in staged:
            temporary.unlink(missing_ok=True)
    return stats


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=INPUT)
    parser.add_argument("--version", choices=("v2", "v3"), default="v2")
    parser.add_argument(
        "--output", type=Path, help="default: the output path for the selected version"
    )
    parser.add_argument("--donors", type=Path, help="default: output with suffix .donors.json")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument(
        "--exclude", type=Path, action="append", default=[], help="extra raw holdout"
    )
    parser.add_argument(
        "--exclude-manifest",
        type=Path,
        action="append",
        default=[],
        help=f"extra T2-final manifest, added to the canonical {FINAL_MANIFEST}",
    )
    args = parser.parse_args(argv)
    output = args.output or (V3_OUTPUT if args.version == "v3" else OUTPUT)
    try:
        stats = build_files(
            args.input,
            output,
            args.donors or output.with_suffix(".donors.json"),
            [*HOLDOUTS, *args.exclude],
            FINAL_MANIFEST,
            args.exclude_manifest,
            seed=args.seed,
            version=args.version,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
