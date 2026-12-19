"""
Harvest the example queries of the sources in data/sources.yaml with snapquery
"""

import json
import re
from collections import Counter
from typing import Any, List, Optional

import requests
import yaml
from bs4 import BeautifulSoup
from snapquery.snapquery_core import NamedQuery, NamedQuerySet
from snapquery.wd_page_query_extractor import WikidataQueryExtractor

from kgi_example_queries import __version__

USER_AGENT = f"kgi-sparql-queries/{__version__} (https://github.com/KGI4NFDI/kgi-sparql-queries)"
HEADINGS = ["h1", "h2", "h3", "h4", "h5", "h6"]
SPARQL = re.compile(r"\b(SELECT|CONSTRUCT|ASK|DESCRIBE)\b.*\{", re.IGNORECASE | re.DOTALL)


def load_sources(path: str = "data/sources.yaml") -> List[dict]:
    """
    load the sources of the manifest

    Args:
        path: the path of the YAML file

    Returns:
        the source records
    """
    with open(path, encoding="utf-8") as yaml_file:
        sources = yaml.safe_load(yaml_file)["sources"]
    return sources


def harvest_html(source: dict, html: Optional[str] = None) -> NamedQuerySet:
    """
    extract the example queries of an HTML page: every pre or textarea
    element holding a SPARQL query, named by the heading above it and
    numbered where several queries share a heading

    A br element in a block is a line break, as a browser shows it
    (Docusaurus ends each code line with one). Zero-width spaces in a
    heading, such as the text of a Docusaurus anchor link, are dropped.

    Args:
        source: the source record
        html: the page content, fetched from the source url when None

    Returns:
        the snapquery named query set
    """
    if html is None:
        response = requests.get(source["url"], headers={"User-Agent": USER_AGENT}, timeout=30)
        response.raise_for_status()
        html = response.text
    soup = BeautifulSoup(html, "html.parser")
    for line_break in soup.select("pre br, textarea br"):
        line_break.replace_with("\n")
    blocks = [block for block in soup.find_all(["pre", "textarea"]) if SPARQL.search(block.get_text())]
    headings = [block.find_previous(HEADINGS) for block in blocks]
    titles = [
        " ".join(heading.get_text().replace("\u200b", "").split()) if heading else source["name"]
        for heading in headings
    ]
    total = Counter(titles)
    seen = Counter()
    query_set = NamedQuerySet(domain=source["domain"], namespace=source["namespace"], target_graph_name=source["graph"])
    for block, heading, title in zip(blocks, headings, titles):
        seen[title] += 1
        name = f"{title} {seen[title]}" if total[title] > 1 else title
        url = source["url"]
        if heading is not None and heading.get("id"):
            url = f"{url}#{heading['id']}"
        query = NamedQuery(
            domain=source["domain"],
            namespace=source["namespace"],
            name=name,
            title=name,
            description="",
            url=url,
            sparql=block.get_text().strip(),
        )
        query_set.add(query)
    return query_set


def harvest_wikitext(source: dict, wikitext: Optional[str] = None) -> NamedQuerySet:
    """
    extract the example queries of a Wikibase examples page

    Args:
        source: the source record
        wikitext: the page content, fetched from the source url when None

    Returns:
        the snapquery named query set
    """
    # nqm is only needed to store the queries in snapquery's database
    extractor = WikidataQueryExtractor(
        nqm=None,
        base_url=source["url"],
        domain=source["domain"],
        namespace=source["namespace"],
        target_graph_name=source["graph"],
    )
    extractor.extract_queries(wikitext)
    query_set = extractor.named_query_list
    return query_set


def json_value(record: Any, path: str) -> Any:
    """
    get a value of a JSON record by a dotted path

    Args:
        record: the parsed JSON
        path: the keys separated by dots, e.g. attributes.title; empty for the record itself

    Returns:
        the value, None where a key is missing
    """
    value = record
    for key in path.split(".") if path else []:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def harvest_json(source: dict, text: Optional[str] = None) -> NamedQuerySet:
    """
    extract the example queries of a JSON API, e.g. the one behind a
    JavaScript page; the fields mapping of the source gives the dotted path of
    the list of examples (items), of the number of examples the API has
    (total, optional) and, within an example, of its title, description and
    query text (sparql); like harvest_html, it skips a text that is no SPARQL
    query, names an example without a title after the source and numbers
    examples that share a title

    Args:
        source: the source record
        text: the API response, fetched from the source url when None

    Returns:
        the snapquery named query set

    Raises:
        ValueError: if the response has no list of examples, or fewer than its total
    """
    if text is None:
        response = requests.get(source["url"], headers={"User-Agent": USER_AGENT}, timeout=30)
        response.raise_for_status()
        text = response.text
    fields = source["fields"]
    document = json.loads(text)
    items = json_value(document, fields.get("items", ""))
    if not isinstance(items, list):
        raise ValueError(f"{source['id']}: no list of examples at '{fields.get('items', '')}'")
    if "total" in fields and json_value(document, fields["total"]) != len(items):
        total = json_value(document, fields["total"])
        raise ValueError(f"{source['id']}: {len(items)} of {total} examples in the response, ask for a larger page")
    examples = []
    for item in items:
        sparql = json_value(item, fields["sparql"])
        if not isinstance(sparql, str) or not SPARQL.search(sparql):
            continue
        title = json_value(item, fields["title"]) or source["name"]
        description = json_value(item, fields["description"]) if "description" in fields else None
        examples.append((title, description or "", sparql.strip()))
    total = Counter(title for title, _, _ in examples)
    seen = Counter()
    query_set = NamedQuerySet(domain=source["domain"], namespace=source["namespace"], target_graph_name=source["graph"])
    for title, description, sparql in examples:
        seen[title] += 1
        name = f"{title} {seen[title]}" if total[title] > 1 else title
        query = NamedQuery(
            domain=source["domain"],
            namespace=source["namespace"],
            name=name,
            title=name,
            description=description,
            url=source.get("page", source["url"]),
            sparql=sparql,
        )
        query_set.add(query)
    return query_set


def harvest_source(source: dict, content: Optional[str] = None) -> NamedQuerySet:
    """
    extract the example queries of a source with the extractor for its format

    Args:
        source: the source record
        content: the page content, fetched from the source url when None

    Returns:
        the snapquery named query set
    """
    if source.get("format") == "wikitext":
        query_set = harvest_wikitext(source, content)
    elif source.get("format") == "json":
        query_set = harvest_json(source, content)
    else:
        query_set = harvest_html(source, content)
    return query_set


def harvest() -> int:
    """
    harvest all sources and write one query set per source

    Returns:
        the process exit code
    """
    exit_code = 0
    for source in load_sources():
        if source.get("format") == "pinned":
            print(f"{source['id']} {source['name']}: pinned, query set kept")
            continue
        query_set = harvest_source(source)
        if len(query_set) == 0:
            print(f"{source['id']} {source['name']}: no queries found, nothing written")
            exit_code = 1
            continue
        path = f"query-sets/{query_set.namespace}@{query_set.domain}.yaml"
        query_set.save_to_yaml_file(path)
        print(f"{source['id']} {source['name']}: {len(query_set)} queries -> {path}")
    return exit_code
