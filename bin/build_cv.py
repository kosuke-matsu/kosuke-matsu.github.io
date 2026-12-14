#!/usr/bin/env python3
"""Generate the PDF CV from the al-folio data. Run from any directory."""

import argparse
import calendar
import html
import re
import subprocess
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path("assets/rendercv")
OUTPUT = CONFIG / "rendercv_output/Kosuke_Matsushima_CV.pdf"
PUBLICATION_SECTIONS = (
    "Publications",
    "Workshop Papers",
    "Preprints",
    "Domestic Conferences",
)
MONTHS = {
    name.lower(): number
    for names in (calendar.month_name, calendar.month_abbr)
    for number, name in enumerate(names)
    if number
}
ARXIV_ID = re.compile(r"\barXiv:\s*((?:\d{4}\.\d{4,5}|[a-z][\w.-]*/\d{7})(?:v\d+)?)\b", re.I)


def load_yaml(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def markdown_link(label, url):
    return f"[{label}]({url})" if url else ""


def cv_text(value, *, keep_links=True):
    markup = str(value or "")
    if keep_links:
        markup = re.sub(
            r"""<a\b[^>]*\bhref=["']([^"']+)["'][^>]*>(.*?)</a>""",
            lambda match: markdown_link(match[2], match[1]),
            markup,
            flags=re.I | re.S,
        )
    return html.unescape(re.sub(r"<[^>]+>", "", markup)).strip()


def bib_text(value):
    return cv_text(value).replace("{", "").replace("}", "")


def append_sentence(text, addition):
    if not text or not addition:
        return text or addition
    separator = " " if text.endswith((".", "!", "?")) else ". "
    return text + separator + addition


def research_interests(root):
    about = (root / "_pages/about.md").read_text(encoding="utf-8")
    section = re.search(r"^## Research Interests\s*\n(.*?)(?=^#{1,6} |\Z)", about, re.M | re.S)
    if not section:
        raise ValueError("Research Interests heading not found in _pages/about.md")
    items = re.findall(r"^\s*[-*]\s+(.+)$", section[1], re.M)
    if not items:
        raise ValueError("No Research Interests bullet items found in _pages/about.md")
    return [", ".join(map(cv_text, items))]


def load_bibliography(root):
    import bibtexparser
    from bibtexparser.bparser import BibTexParser

    parser = BibTexParser(common_strings=True, ignore_nonstandard_types=False)
    with (root / "_bibliography/papers.bib").open(encoding="utf-8") as bibliography:
        entries = bibtexparser.load(bibliography, parser=parser).entries
    if not entries:
        raise ValueError("No entries parsed from papers.bib")
    return entries


def publication_date(paper):
    year = str(paper.get("year", "")).strip()
    if not re.fullmatch(r"\d{4}", year):
        raise ValueError(f"{paper['ID']}: missing or invalid year")
    month = str(paper.get("month", "")).lower().strip().rstrip(".")
    number = int(month) if month.isdecimal() else MONTHS.get(month, 0)
    if month and not 1 <= number <= 12:
        raise ValueError(f"{paper['ID']}: invalid month {month!r}")
    date = f"{year}-{number:02d}" if month else year
    return str(paper.get("cv_date") or date)


def publication_authors(field, own_name):
    own_name = own_name.casefold()
    authors = []
    for raw in re.split(r"\s+and\s+", field.strip(), flags=re.I):
        name = bib_text(raw)
        equal_contribution = name.endswith("*")
        name = name.rstrip("*").strip()
        parts = [part.strip() for part in name.split(",")]
        if len(parts) in (2, 3):
            # BibTeX allows Last, First and Last, Suffix, First.
            name = " ".join((parts[-1], *parts[:-1]))
        if name.casefold() == own_name or name.replace(" ", "") in ("松島康祐", "康祐松島"):
            name = f"**{name}**"
        authors.append(name + ("†" if equal_contribution else ""))
    return authors


def publication_details(paper, venue):
    volume = bib_text(paper.get("volume"))
    issue = bib_text(paper.get("number"))
    pages = bib_text(paper.get("pages")).replace("--", "–")
    # Keep labels such as "pp." with their values at line breaks.
    parts = (
        venue,
        f"vol.\u00a0{volume}" if volume else "",
        f"no.\u00a0{issue}" if issue else "",
        f"pp.\u00a0{pages}" if pages else "",
    )
    return ", ".join(filter(None, parts))


def publication_reference(paper, authors):
    venue_fields = ("cv_venue", "booktitle", "journal", "additional_info", "publisher", "abbr")
    field = next((name for name in venue_fields if paper.get(name)), "")
    venue = bib_text(paper.get(field))
    is_preprint = "arxiv" in f"{paper.get('abbr', '')} {venue}".lower()

    doi = paper.get("doi")
    url = paper.get("html") or paper.get("url") or paper.get("pdf")
    if doi:
        url = "https://doi.org/" + doi.removeprefix("https://doi.org/")
    link = markdown_link(url if doi else "Paper", url)

    # A CV venue override is a complete citation and may contain Markdown.
    if field != "cv_venue":
        if is_preprint:
            identifier = ARXIV_ID.search(bib_text(paper.get("journal")) or venue)
            venue = f"arXiv:{identifier[1]}" if identifier else "arXiv preprint"
            if identifier and url and not doi:
                venue = markdown_link(venue, url)
                link = ""
        elif field in ("booktitle", "journal") and venue:
            venue = f"*{venue}*"
        venue = publication_details(paper, venue)

    annotation = bib_text(paper.get("annotation")).lower()
    if "equal contribution" in annotation and any(author.endswith("†") for author in authors):
        venue = append_sentence(venue, "† Equal contribution.")
    return append_sentence(venue, link), is_preprint


def publication_groups(entries, own_name):
    groups = {section: [] for section in PUBLICATION_SECTIONS}
    for paper in entries:
        if paper.get("cv_include", "true").strip().lower() in ("false", "no", "0"):
            continue
        date = publication_date(paper)
        title = bib_text(paper.get("cv_title") or paper.get("title"))
        author_field = paper.get("cv_authors") or paper.get("author")
        if not title or not author_field:
            raise ValueError(f"{paper['ID']}: title and author are required")
        authors = publication_authors(author_field, own_name)
        reference, is_preprint = publication_reference(paper, authors)

        section = "Publications"
        if is_preprint:
            section = "Preprints"
        elif paper.get("ENTRYTYPE", "").lower() == "techreport":
            section = "Domestic Conferences"
        groups.setdefault(paper.get("cv_section") or section, []).append({
            "title": title,
            "authors": authors,
            "date": date,
            "journal": reference,
        })
    return {
        section: sorted(items, key=lambda entry: entry["date"], reverse=True)
        for section, items in groups.items()
        if items
    }


def cv_entry(section, entry):
    if "label" in entry and "details" in entry:
        return {key: cv_text(entry[key]) for key in ("label", "details")}

    row = {key: str(entry[key]) for key in ("date", "start_date", "end_date") if entry.get(key)}
    for key in ("location", "summary"):
        if entry.get(key):
            row[key] = cv_text(entry[key])
    highlights = entry.get("highlights")
    if highlights:
        values = highlights if isinstance(highlights, list) else [highlights]
        row["highlights"] = [cv_text(value) for value in values]

    if "institution" in entry:
        row.update(
            institution=cv_text(entry["institution"]),
            area=cv_text(entry.get("area")),
            degree=cv_text(entry.get("degree") or entry.get("studyType")),
        )
    elif "company" in entry:
        row.update(company=cv_text(entry["company"]), position=cv_text(entry["position"]))
    elif "title" in entry:
        row["name"] = cv_text(entry["title"])
        organization = cv_text(entry.get("awarder") or entry.get("publisher"))
        summary = row.get("summary", "")
        separator = " " if summary.startswith("(") else " — "
        summary = separator.join(filter(None, (organization, summary)))
        row["summary"] = append_sentence(summary, markdown_link("Details", entry.get("url")))
    else:
        raise ValueError(f"Unsupported CV entry in {section}: {entry!r}")
    return row


def cv_sections(root, source, entries):
    sections = {"Research Interests": research_interests(root)}
    for section, items in source["sections"].items():
        if section != "Publications":
            sections[section] = [cv_entry(section, entry) for entry in items]

    if entries is None:
        entries = load_bibliography(root)
    publications = publication_groups(entries, source["name"])
    result = {}
    for section, items in sections.items():
        if section == "Invited Talks":
            result.update(publications)
        result[section] = items
    if "Invited Talks" not in sections:
        result.update(publications)
    return result


def build(root, entries=None):
    source = load_yaml(root / "_data/cv.yml")["cv"]
    site = load_yaml(root / "_config.yml")
    host = str(site.get("url") or "").rstrip("/")
    baseurl = str(site.get("baseurl") or "").strip("/")
    headline = " | ".join(filter(None, (
        cv_text(source.get("label")),
        cv_text(source.get("affiliation"), keep_links=False),
    )))
    cv = {
        "name": source["name"],
        "headline": headline,
        "email": re.sub(r"\s*\[at\]\s*", "@", source["email"]),
        "website": f"{host}/{baseurl}".rstrip("/") + "/",
        "sections": cv_sections(root, source, entries),
    }
    result = {
        "cv": cv,
        **load_yaml(root / CONFIG / "design.yaml"),
        **load_yaml(root / CONFIG / "locale.yaml"),
    }
    settings = load_yaml(root / CONFIG / "settings.yaml").get("settings", {})
    # The CLI supplies its own paths for this render.
    settings.pop("render_command", None)
    result["settings"] = settings
    return result


def render_pdf(content, target):
    with tempfile.TemporaryDirectory(prefix=".rendercv-", dir=target.parent) as output:
        input_file = Path(output) / "cv.yaml"
        pdf = input_file.with_suffix(".pdf")
        input_file.write_text(content, encoding="utf-8")
        subprocess.run([
            "rendercv", "render", str(input_file),
            "--pdf-path", str(pdf),
            "--typst-path", str(input_file.with_suffix(".typ")),
            "--dont-generate-markdown",
            "--dont-generate-html",
            "--dont-generate-png",
        ], check=True)
        if not pdf.is_file() or pdf.stat().st_size == 0:
            raise RuntimeError("RenderCV did not produce a PDF")
        pdf.replace(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yaml-only", type=Path, help="Write generated YAML instead of rendering")
    args = parser.parse_args()
    content = yaml.safe_dump(build(ROOT), allow_unicode=True, sort_keys=False, width=100)
    target = args.yaml_only or ROOT / OUTPUT
    target.parent.mkdir(parents=True, exist_ok=True)
    if args.yaml_only:
        target.write_text(content, encoding="utf-8")
    else:
        render_pdf(content, target)
    print(f"Generated {target}")


if __name__ == "__main__":
    main()
