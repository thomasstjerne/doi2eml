# doi2eml

Generate a Darwin Core Archive `eml.xml` from a publication DOI.

Fetches metadata (title, authors, abstract, license, etc.) via the CrossRef API for journal articles, with automatic fallback to the DataCite API for datasets hosted on Zenodo, Dryad, Figshare, and similar repositories.

## Requirements

```bash
pip install requests
```

## Usage

```bash
python3 doi2eml.py <DOI> [options]
```

| Option | Description |
|---|---|
| `-o FILE` | Output file path (default: `eml.xml`) |
| `--id ID` | Override the EML `packageId` (default: DOI URI) |

## Examples

```bash
# Journal article
python3 doi2eml.py 10.1038/s41559-023-02066-0

# Dataset on Zenodo
python3 doi2eml.py 10.5281/zenodo.7460935 -o my_dataset.xml

# Full DOI URL also works
python3 doi2eml.py https://doi.org/10.1234/example

# Set a GBIF dataset UUID as the packageId
python3 doi2eml.py 10.1234/example --id urn:uuid:f3b45e12-8c3a-4e1d-9f2b-1234567890ab
```

## What gets populated

| EML field | Source |
|---|---|
| `title` | CrossRef / DataCite |
| `creator` | All authors, with ORCID and affiliation where available |
| `pubDate` | Publication year |
| `abstract` | Abstract (HTML stripped) |
| `intellectualRights` | License from metadata, defaults to **CC0 1.0** if not found |
| `contact` | First author |
| `citation` | Formatted citation string |

## Notes

- **License** defaults to CC0 1.0 when no license is found in the DOI metadata. Change this manually in the output file if needed.
- **Affiliations** are often missing from CrossRef records — authors may need to be filled in manually.
- The `<methods>` block contains only a reference back to the source publication. Add actual sampling and processing methods manually before publishing.
- The `packageId` should match your GBIF dataset UUID once you have registered the dataset. You can set it at generation time with `--id`, or edit the attribute directly in the output file.
