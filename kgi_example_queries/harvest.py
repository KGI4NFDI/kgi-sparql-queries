"""
Harvest the example queries of the sources in data/sources.yaml with snapquery
"""

import re
from collections import Counter
from typing import Dict, List, Optional, Union

import requests
import yaml
from bs4 import BeautifulSoup, Tag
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


def source_pages(source: dict) -> List[dict]:
    """
    get the pages of a source: the entries of its pages list, each a URL or
    a record with url and sections, or else its url alone

    Args:
        source: the source record

    Returns:
        the page records, each with a url and optionally sections
    """
    pages = source.get("pages", [source["url"]])
    page_records = [page if isinstance(page, dict) else {"url": page} for page in pages]
    return page_records


def in_sections(block: Tag, sections: List[str]) -> bool:
    """
    check whether a block lies in one of the given sections of its page:
    below a heading with one of the given ids, directly or under one of its
    subheadings

    Args:
        block: the pre or textarea element
        sections: the ids of the section headings

    Returns:
        True if the block lies in one of the sections
    """
    level = len(HEADINGS) + 1
    heading = block.find_previous(HEADINGS)
    while heading is not None:
        heading_level = HEADINGS.index(heading.name) + 1
        if heading_level < level:
            if heading.get("id") in sections:
                return True
            level = heading_level
        heading = heading.find_previous(HEADINGS)
    return False


def harvest_html(source: dict, html: Optional[Union[str, Dict[str, str]]] = None) -> NamedQuerySet:
    """
    extract the example queries of the HTML pages of a source: every pre or
    textarea element holding a SPARQL query, only in the sections a page
    lists where it lists any, named by the heading above it and numbered
    where several queries of the set share a heading

    Args:
        source: the source record
        html: the content of the source url, or the content of each page by
            its url; a page without content is fetched from its url

    Returns:
        the snapquery named query set

    Raises:
        ValueError: if a listed section id is not on its page, or a page yields no query
    """
    if isinstance(html, str):
        html = {source["url"]: html}
    found = []
    problems = []
    for page in source_pages(source):
        content = (html or {}).get(page["url"])
        if content is None:
            response = requests.get(page["url"], headers={"User-Agent": USER_AGENT}, timeout=30)
            response.raise_for_status()
            content = response.text
        soup = BeautifulSoup(content, "html.parser")
        for section in page.get("sections", []):
            if soup.find(HEADINGS, id=section) is None:
                problems.append(f"no heading with id {section} on {page['url']}")
        page_found = len(found)
        for block in soup.find_all(["pre", "textarea"]):
            if SPARQL.search(block.get_text()) and ("sections" not in page or in_sections(block, page["sections"])):
                found.append((page["url"], block, block.find_previous(HEADINGS)))
        if len(found) == page_found:
            problems.append(f"no query on {page['url']}")
    if problems:
        raise ValueError(f"{source['id']} {source['name']}: " + "; ".join(problems))
    titles = [" ".join(heading.get_text().split()) if heading else source["name"] for _url, _block, heading in found]
    total = Counter(titles)
    seen = Counter()
    query_set = NamedQuerySet(domain=source["domain"], namespace=source["namespace"], target_graph_name=source["graph"])
    for (page_url, block, heading), title in zip(found, titles):
        seen[title] += 1
        name = f"{title} {seen[title]}" if total[title] > 1 else title
        url = page_url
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


def harvest_source(source: dict, content: Optional[Union[str, Dict[str, str]]] = None) -> NamedQuerySet:
    """
    extract the example queries of a source with the extractor for its format

    Args:
        source: the source record
        content: the page content, or for an HTML source with several pages
            the content of each page by its url; fetched when None

    Returns:
        the snapquery named query set
    """
    if source.get("format") == "wikitext":
        query_set = harvest_wikitext(source, content)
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
        try:
            query_set = harvest_source(source)
        except ValueError as error:
            print(f"{error}, nothing written")
            exit_code = 1
            continue
        if len(query_set) == 0:
            print(f"{source['id']} {source['name']}: no queries found, nothing written")
            exit_code = 1
            continue
        path = f"query-sets/{query_set.namespace}@{query_set.domain}.yaml"
        query_set.save_to_yaml_file(path)
        print(f"{source['id']} {source['name']}: {len(query_set)} queries -> {path}")
    return exit_code
