"""Pull dates and key figures from the CMS article (MLN Matters PDF) behind a newsletter item.

Runs only in the fetch step, which holds no secrets. The PDF is read in memory and never
saved. Only short, code-free lines copied word for word leave this file.
"""
import datetime as dt
import io
import re

ARTICLE = re.compile(r"^https://www\.cms\.gov/files/document/mm\d{4,6}-[a-z0-9-]+\.pdf$", re.I)
MAX_BYTES = 3_000_000
MAX_PAGES = 10
MAX_FIGURES_TEXT = 1000
CODE = re.compile(r"\b(\d{4}[0-9FTU]|[A-V]\d{4})\b")
DATE = (r"(?:January|February|March|April|May|June|July|August|September|October|"
        r"November|December) \d{1,2}, 20\d\d")
HEADINGS = ("Affected Providers", "Action Needed", "Key Updates", "Background",
            "More Information", "Document History")
SUBHEADING = re.compile(r"\n[^\n]*\b(?:Hospital|Supplementary Medical) Insurance\b")
PAGE_NOISE = re.compile(r"^\s*(mln\s*matters.*|MM\d{4,6}|Page \d+ of \d+|"
                        r"ARTICLES ON MEDICARE.*)\s*$", re.I)


def link(hrefs, base):
    """The first link in an item that points to a CMS article, or None."""
    for href in hrefs:
        url = base + href if href.startswith("/") else href
        if ARTICLE.match(url):
            return url
    return None


def flat(text):
    return " ".join(text.split())


def sections(text):
    found, name = {}, None
    for line in text.splitlines():
        if PAGE_NOISE.match(line):
            continue
        if flat(line) in HEADINGS:
            name = flat(line)
            found.setdefault(name, [])
        elif name:
            found[name].append(line)
    return {key: "\n".join(lines) for key, lines in found.items()}


def bullets(block):
    """Top-level bullets, each kept together with its sub-bullets."""
    out = []
    for chunk in re.split(r"[\u2022\uf0b7]", block)[1:]:
        chunk = SUBHEADING.split(chunk)[0]  # a heading below a list is not part of it
        joined = re.sub(r"\n\s*(?:o|\u25cb|\u25e6)\s+", "; ", chunk)
        out.append(flat(joined).replace(" ;", ";").replace(":;", ":"))
    return [b for b in out if b]


def table_date(text, label):
    """The value printed beside a label such as 'Effective Date:', copied as written."""
    match = re.search(label + r":[ \t]*(.*?)(?=Implementation Date:|Release Date:|\n|$)", text)
    value = flat(match.group(1)) if match else ""
    return value if re.match(DATE, value) else ""


def facts(text):
    part = sections(text)
    effective = table_date(text, "Effective Date")
    implementation = table_date(text, "Implementation Date")
    # A date with a footnote or an exception is quoted, but never turned into a countdown.
    iso = None
    if re.fullmatch(DATE, effective) and not re.search(r"unless otherwise", text, re.I):
        iso = dt.datetime.strptime(effective, "%B %d, %Y").date().isoformat()

    key = part.get("Key Updates", "")
    figures, used, more = [], 0, False
    # A list of billing codes brings licensed descriptions with it, so quote none of it.
    if not (CODE.search(key) or re.search(r"\b(CPT|HCPCS)\b", key)):
        for bullet in bullets(key):
            if not re.search(r"\$\d|\d%|" + DATE, bullet):
                continue
            if used + len(bullet) > MAX_FIGURES_TEXT:
                more = True
                break
            figures.append(bullet)
            used += len(bullet) + 3

    def summary(name):
        block = part.get(name, "")
        items = bullets(block) or [flat(block)]
        return "; ".join(i for i in items if i and not CODE.search(i))[:600]

    return {
        "effective_on": iso,
        "dates": [f"{label}: {value}" for label, value in
                  (("Effective Date", effective), ("Implementation Date", implementation)) if value],
        "affected": summary("Affected Providers"),
        "action": summary("Action Needed"),
        "figures": figures,
        "more_figures": more,
    }


def pdf_text(data):
    from pypdf import PdfReader  # installed only in the fetch step
    pages = PdfReader(io.BytesIO(data)).pages
    return "\n".join(page.extract_text() or "" for page in pages[:MAX_PAGES])
