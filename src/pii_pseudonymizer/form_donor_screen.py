"""Conservative lexical and shape checks for spans borrowed by the v3 generator."""

import re

PLACEHOLDER = re.compile(
    r"\[[^\]\r\n]*\]|<[^>\r\n]*>|\{[^}\r\n]*\}|\bX{3,}\b|_{2,}|\.{3,}|…",
    re.IGNORECASE,
)
FIELD_CODE = re.compile(r"^[A-Z][0-9]{1,2}(?![0-9])|:[A-Z][0-9]|(?<!\w)[A-Z][0-9]{1,2}$")
COMPANY_SUFFIX = r"(?:Inc|Ltd|LLC|GmbH|AG|SA|S\.A|S\.p\.A|SARL|Sàrl|SRL|BV|NV|Co)\.?(?!\w)"
PRODUCT_KEY = (
    r"(?<!\w)(?:Orologio|Produkt|Product|Produit|Prodotto|Marque|Marke|Brand|Marca|"
    r"Modello|Modell|Model|Modèle)[^\S\r\n]*:[^\S\r\n]*[\"'“«*]*"
)
WORDS = re.compile(r"[^\W\d_]+")
TEMPLATE_WORDS = {
    "placeholder",
    "redacted",
    "not applicable",
    "n a",
    "tbd",
    "to be completed",
    "à compléter",
    "à renseigner",
    "non renseigné",
    "masqué",
    "platzhalter",
    "auszufüllen",
    "nicht angegeben",
    "geschwärzt",
    "segnaposto",
    "da compilare",
    "non indicato",
    "omissis",
}
FIELD_WORDS = {
    "name",
    "first name",
    "last name",
    "full name",
    "address",
    "company address",
    "street address",
    "postal address",
    "customer name",
    "company name",
    "your address",
    "nom",
    "prénom",
    "nom complet",
    "adresse",
    "adresse complète",
    "adresse postale",
    "nom de l entreprise",
    "lieu de naissance",
    "votre adresse",
    "vorname",
    "nachname",
    "anschrift",
    "ihre adresse",
    "firmenname",
    "nome",
    "cognome",
    "nome azienda",
    "indirizzo",
    "indirizzo completo",
    "luogo di nascita",
}
NON_PERSON_PHRASES = {
    "en": (
        "hello|hi|dear sir|dear madam|dear colleague|good morning|good afternoon|thank you|"
        "thanks|kind regards|best regards|sincerely|distributor|employee|customer|borrower|"
        "policy summary|insurance policy|loan agreement|terms and conditions|bank statement"
    ),
    "fr": (
        "bonjour|bonsoir|merci|merci beaucoup|veuillez|cordialement|salutations|cher collègue|"
        "chère collègue|madame monsieur|contrat|résumé|résumé de la police|rincer|emprunteur|"
        "contrat de|rapport de|attestation de|résumé de|conditions générales|police d assurance"
    ),
    "de": (
        "hallo|guten tag|guten morgen|vielen dank|danke|gerne|damen|herren|sehr geehrte damen"
        " und herren|ihnen|im rahmen|ihr vertrauen|ihr konto|ihren einkauf|sitz|wasser|seife|"
        "drucker|kein erbrechen|der teilnehmer|benutzer|vertrag zur|zusammenfassung der"
    ),
    "it": (
        "ciao|buongiorno|buonasera|grazie|cordiali saluti|cara o collega|caro collega|cara collega|"
        "gentile cliente|datore di lavoro|danni|bonifico|importo capitale|importo interesse|"
        "contratto di|riepilogo della|condizioni generali"
    ),
}
NON_PERSON_PHRASES = {lang: set(phrases.split("|")) for lang, phrases in NON_PERSON_PHRASES.items()}
NAME_PARTS = {"first_name", "last_name"}
PERSON = {*NAME_PARTS, "full_name"}
NAMED_FIELDS = {"street_address", "postal_code", "city", "company"}
NAME_TOKEN = re.compile(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*|[^\W\d_]\.")
BLOCKED_NAME_EDGE = set(
    (
        "a about an and by for in of on the to your au aux ce de des du et l la le les un une "
        "am der die das den dem dieser ihr ihrem ihren im kein mit und von zum zur "
        "al alla degli del della di e il lo "
        "dear dr madam madame mme monsieur mr mrs ms prof sir cher chère frau herr "
        "bonjour cara caro dott merci signor veuillez "
        "dollar euro franc peso sterlina yen yuan "
        "address adresse client cliente company commissione customer dinastia ditta employee "
        "letzter messicano merce name nom numero"
    ).split()
)


def valid_name(value: str, label: str, evidence: dict[str, set[str]]) -> bool:
    tokens = value.split()
    min_tokens = 2 if label == "full_name" else 1
    if not min_tokens <= len(tokens) <= 4:
        return False
    if not all(
        NAME_TOKEN.fullmatch(token)
        and token[0].isupper()
        and (not token.isupper() or sum(char.isalpha() for char in token) <= 2)
        for token in tokens
    ):
        return False
    edges = (tokens[0], tokens[-1])
    if any(token.rstrip(".").casefold() in BLOCKED_NAME_EDGE for token in edges):
        return False
    if label == "full_name":
        return any(token in evidence[part] for token in edges for part in NAME_PARTS)
    return any(token in evidence[label] for token in edges)


def has_field_artifact(raw: str) -> bool:
    return "\n" in raw or "\r" in raw or bool(FIELD_CODE.search(raw.strip()))


def name_has_organization_context(value: str, text: str, companies: list[str]) -> bool:
    """Match the same name elsewhere in its row, with whole-word boundaries."""
    name = r"[^\S\r\n]+".join(re.escape(token) for token in value.split())
    phrase = rf"(?<!\w){name}(?!\w)"
    if any(re.search(phrase, company, re.IGNORECASE) for company in companies):
        return True
    return bool(
        re.search(rf"{phrase}(?:[^\S\r\n]+|,[^\S\r\n]*){COMPANY_SUFFIX}", text, re.IGNORECASE)
        or re.search(rf"{PRODUCT_KEY}{name}(?!\w)", text, re.IGNORECASE)
    )


def reject_donor_value(
    value: str, label: str, lang: str, name_evidence: dict[str, set[str]]
) -> bool:
    if PLACEHOLDER.search(value):
        return True
    words = WORDS.findall(value)
    phrase = " ".join(words).casefold()
    has_digits = any(char.isdigit() for char in value)
    if not has_digits and phrase in TEMPLATE_WORDS:
        return True
    if label in PERSON:
        return not valid_name(value, label, name_evidence)
    if not has_digits:
        if phrase in NON_PERSON_PHRASES[lang]:
            return True
        if label in NAMED_FIELDS and phrase in FIELD_WORDS:
            return True
    if label in {"street_address", "city"}:
        return not words
    if label == "phone_number":
        return sum(char.isdigit() for char in value) < 5
    if label == "email":
        return "@" not in value
    return False
