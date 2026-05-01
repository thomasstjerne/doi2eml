#!/usr/bin/env python3
"""
doi2eml.py

Generate a Darwin Core Archive eml.xml from a publication DOI.

Tries CrossRef first (journal articles), then DataCite (datasets on
Zenodo, Dryad, Figshare, etc.).

Usage:
    python doi2eml.py 10.1234/example
    python doi2eml.py https://doi.org/10.1234/example -o my_dataset.xml

Requires: pip install requests
"""

import html as html_module
import re
import sys
import argparse
from typing import Dict, Optional, Tuple
import requests
from datetime import date
from xml.etree.ElementTree import Element, SubElement, tostring, register_namespace
from xml.dom.minidom import parseString

# ---------------------------------------------------------------------------
# Namespace registration  (must happen before any Element is created)
# ---------------------------------------------------------------------------
EML_NS = "eml://ecoinformatics.org/eml-2.1.1"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"

register_namespace("eml", EML_NS)
register_namespace("xsi", XSI_NS)
register_namespace("dc", "http://purl.org/dc/terms/")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def strip_html(text: str) -> str:
    """Remove HTML tags and unescape HTML entities."""
    text = re.sub(r"<[^>]+>", "", text or "")
    return html_module.unescape(text).strip()


def normalize_doi(raw: str) -> str:
    raw = raw.strip()
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", raw)


# ---------------------------------------------------------------------------
# Metadata fetching — CrossRef
# ---------------------------------------------------------------------------

def fetch_crossref(doi: str) -> Optional[Dict]:
    url = f"https://api.crossref.org/works/{doi}"
    headers = {"User-Agent": "doi2eml/1.0 (https://github.com/; mailto:user@example.com)"}
    try:
        r = requests.get(url, headers=headers, timeout=15)
    except requests.RequestException:
        return None
    if r.status_code != 200:
        return None

    msg = r.json().get("message", {})

    authors = []
    for a in msg.get("author", []):
        orcid = (a.get("ORCID") or "")
        orcid = re.sub(r"https?://orcid\.org/", "", orcid)
        affs = a.get("affiliation") or []
        affiliation = affs[0].get("name", "") if affs else ""
        authors.append({
            "given": a.get("given", ""),
            "family": a.get("family", ""),
            "affiliation": affiliation,
            "orcid": orcid,
        })

    pub_date = ""
    for field in ("published", "published-print", "published-online", "issued"):
        parts = (msg.get(field) or {}).get("date-parts", [[]])
        if parts and parts[0]:
            pub_date = str(parts[0][0])
            break

    license_url = ""
    for lic in msg.get("license", []):
        u = lic.get("URL", "")
        if u:
            license_url = u
            break

    clean = html_module.unescape
    return {
        "source": "crossref",
        "doi": msg.get("DOI", doi),
        "title": clean((msg.get("title") or [""])[0]),
        "authors": authors,
        "abstract": strip_html(msg.get("abstract", "")),
        "pub_date": pub_date,
        "publisher": clean(msg.get("publisher", "")),
        "journal": clean((msg.get("container-title") or [""])[0]),
        "license_url": license_url,
    }


# ---------------------------------------------------------------------------
# Metadata fetching — DataCite
# ---------------------------------------------------------------------------

def fetch_datacite(doi: str) -> Optional[Dict]:
    url = f"https://api.datacite.org/dois/{doi}"
    try:
        r = requests.get(url, headers={"Accept": "application/json"}, timeout=15)
    except requests.RequestException:
        return None
    if r.status_code != 200:
        return None

    attrs = r.json().get("data", {}).get("attributes", {})

    authors = []
    for c in attrs.get("creators", []):
        name_ids = {
            n.get("nameIdentifierScheme", "").upper(): n.get("nameIdentifier", "")
            for n in (c.get("nameIdentifiers") or [])
        }
        orcid = re.sub(r"https?://orcid\.org/", "", name_ids.get("ORCID", ""))
        affs = c.get("affiliation") or []
        if affs:
            aff = affs[0].get("name", "") if isinstance(affs[0], dict) else str(affs[0])
        else:
            aff = ""
        authors.append({
            "given": c.get("givenName", ""),
            "family": c.get("familyName", ""),
            "name": c.get("name", ""),   # org / single-name fallback
            "affiliation": aff,
            "orcid": orcid,
        })

    abstract = ""
    for d in attrs.get("descriptions", []):
        if d.get("descriptionType") == "Abstract":
            abstract = strip_html(d.get("description", ""))
            break
    if not abstract:
        descs = attrs.get("descriptions", [])
        if descs:
            abstract = strip_html(descs[0].get("description", ""))

    license_url = ""
    for rl in attrs.get("rightsList", []):
        u = rl.get("rightsUri", "")
        if u:
            license_url = u
            break

    titles = attrs.get("titles", [])
    title = titles[0].get("title", "") if titles else ""

    return {
        "source": "datacite",
        "doi": attrs.get("doi", doi),
        "title": title,
        "authors": authors,
        "abstract": abstract,
        "pub_date": str(attrs.get("publicationYear", "")),
        "publisher": attrs.get("publisher", ""),
        "journal": "",
        "license_url": license_url,
    }


# ---------------------------------------------------------------------------
# Fetch metadata (CrossRef → DataCite)
# ---------------------------------------------------------------------------

def fetch_metadata(doi: str) -> dict:
    doi = normalize_doi(doi)
    meta = fetch_crossref(doi)
    if meta and meta["title"]:
        return meta
    meta = fetch_datacite(doi)
    if meta and meta["title"]:
        return meta
    sys.exit(f"ERROR: Could not retrieve metadata for DOI '{doi}'.")


# ---------------------------------------------------------------------------
# License URL → human label
# ---------------------------------------------------------------------------

_LICENSE_MAP = {
    "creativecommons.org/publicdomain/zero/": ("CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/"),
    "creativecommons.org/licenses/by/":       ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"),
    "creativecommons.org/licenses/by-nc/":    ("CC BY-NC 4.0", "https://creativecommons.org/licenses/by-nc/4.0/"),
    "creativecommons.org/licenses/by-sa/":    ("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/"),
    "creativecommons.org/licenses/by-nd/":    ("CC BY-ND 4.0", "https://creativecommons.org/licenses/by-nd/4.0/"),
    "creativecommons.org/licenses/by-nc-sa/": ("CC BY-NC-SA 4.0", "https://creativecommons.org/licenses/by-nc-sa/4.0/"),
    "creativecommons.org/licenses/by-nc-nd/": ("CC BY-NC-ND 4.0", "https://creativecommons.org/licenses/by-nc-nd/4.0/"),
}


def resolve_license(url: str) -> Optional[Tuple[str, str]]:
    if not url:
        return None
    for fragment, (label, canonical) in _LICENSE_MAP.items():
        if fragment in url:
            return label, canonical
    return url, url  # unknown license: use URL as both label and link


# ---------------------------------------------------------------------------
# EML building
# ---------------------------------------------------------------------------

def _add_party(parent: Element, author: dict, tag: str) -> Element:
    party = SubElement(parent, tag)
    ind = SubElement(party, "individualName")
    given = author.get("given", "")
    family = author.get("family") or author.get("name", "")
    if given:
        SubElement(ind, "givenName").text = given
    SubElement(ind, "surName").text = family
    if author.get("affiliation"):
        SubElement(party, "organizationName").text = author["affiliation"]
    if author.get("orcid"):
        uid = SubElement(party, "userId")
        uid.set("directory", "http://orcid.org/")
        uid.text = author["orcid"]
    return party


def _citation_string(meta: dict) -> str:
    parts = []
    for a in meta["authors"]:
        family = a.get("family") or a.get("name", "")
        given = a.get("given", "")
        parts.append(f"{family}, {given}".strip(", "))
    authors_str = "; ".join(parts)
    venue = meta.get("journal") or meta.get("publisher", "")
    doi_uri = f"https://doi.org/{meta['doi']}"
    return (
        f"{authors_str} ({meta['pub_date']}). {meta['title']}. "
        f"{venue}. {doi_uri}"
    ).strip()


def build_eml(meta: dict, dataset_id: Optional[str] = None) -> Element:
    doi_uri = f"https://doi.org/{meta['doi']}"
    pkg_id = dataset_id or doi_uri

    # Root — only this element carries the eml namespace prefix
    root = Element(f"{{{EML_NS}}}eml")
    root.set(
        f"{{{XSI_NS}}}schemaLocation",
        f"{EML_NS} http://rs.gbif.org/schema/eml-gbif-profile/1.2/eml.xsd",
    )
    root.set("packageId", pkg_id)
    root.set("system", "http://gbif.org")
    root.set("scope", "system")
    root.set("{http://www.w3.org/XML/1998/namespace}lang", "eng")

    # <dataset>
    ds = SubElement(root, "dataset")

    SubElement(ds, "alternateIdentifier").text = doi_uri

    title_el = SubElement(ds, "title")
    title_el.set("{http://www.w3.org/XML/1998/namespace}lang", "eng")
    title_el.text = meta["title"]

    for author in meta["authors"]:
        _add_party(ds, author, "creator")

    if meta["authors"]:
        _add_party(ds, meta["authors"][0], "metadataProvider")

    if meta["pub_date"]:
        SubElement(ds, "pubDate").text = meta["pub_date"]

    SubElement(ds, "language").text = "eng"

    if meta["abstract"]:
        abs_el = SubElement(ds, "abstract")
        SubElement(abs_el, "para").text = meta["abstract"]

    if meta.get("journal"):
        kws = SubElement(ds, "keywordSet")
        SubElement(kws, "keyword").text = meta["journal"]
        SubElement(kws, "keywordThesaurus").text = "Journal"

    lic = resolve_license(meta.get("license_url", "")) or (
        "CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/"
    )
    label, url = lic
    ir = SubElement(ds, "intellectualRights")
    para = SubElement(ir, "para")
    para.text = "This work is licensed under a "
    ulink = SubElement(para, "ulink")
    ulink.set("url", url)
    SubElement(ulink, "citetitle").text = url
    ulink.tail = "."

    if meta["authors"]:
        _add_party(ds, meta["authors"][0], "contact")

    methods = SubElement(ds, "methods")
    step = SubElement(methods, "methodStep")
    desc = SubElement(step, "description")
    SubElement(desc, "para").text = (
        f"Data derived from: {meta['title']}. DOI: {doi_uri}"
    )

    # <additionalMetadata>
    add_meta = SubElement(root, "additionalMetadata")
    meta_el = SubElement(add_meta, "metadata")
    gbif = SubElement(meta_el, "gbif")
    SubElement(gbif, "dateStamp").text = (
        date.today().isoformat() + "T00:00:00.000+00:00"
    )
    cite = SubElement(gbif, "citation")
    cite.set("identifier", doi_uri)
    cite.text = _citation_string(meta)

    return root


# ---------------------------------------------------------------------------
# Pretty-print XML
# ---------------------------------------------------------------------------

def pretty_xml(root: Element) -> str:
    raw = tostring(root, encoding="unicode")
    dom = parseString(raw)
    ugly = dom.toprettyxml(indent="  ", encoding=None)
    # Remove blank lines and fix the XML declaration
    lines = [ln for ln in ugly.splitlines() if ln.strip()]
    lines[0] = '<?xml version="1.0" encoding="utf-8"?>'
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate a Darwin Core Archive eml.xml from a publication DOI.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "doi",
        help="DOI, e.g. '10.1234/example' or 'https://doi.org/10.1234/example'",
    )
    parser.add_argument(
        "-o", "--output",
        default="eml.xml",
        metavar="FILE",
        help="Output file path (default: eml.xml)",
    )
    parser.add_argument(
        "--id",
        dest="dataset_id",
        default=None,
        metavar="ID",
        help="Override EML packageId (default: DOI URI)",
    )
    args = parser.parse_args()

    print(f"Fetching metadata for: {args.doi}")
    meta = fetch_metadata(args.doi)

    print(f"  Source   : {meta['source']}")
    print(f"  Title    : {meta['title'][:80]}")
    print(f"  Authors  : {len(meta['authors'])}")
    print(f"  Published: {meta['pub_date']}")
    if meta.get("license_url"):
        print(f"  License  : {meta['license_url']}")

    root = build_eml(meta, dataset_id=args.dataset_id)
    xml_text = pretty_xml(root)

    with open(args.output, "w", encoding="utf-8") as fh:
        fh.write(xml_text)

    print(f"\nWritten: {args.output}")


if __name__ == "__main__":
    main()
