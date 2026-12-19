"""
Harvest the example queries of the sources in data/sources.yaml with snapquery
"""

import json
import logging
import re
from collections import Counter
from functools import partial
from typing import Any, Callable, Dict, List, Optional, Union
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

import requests
import yaml
from bs4 import BeautifulSoup, Tag
from snapquery.snapquery_core import NamedQuery, NamedQuerySet
from snapquery.wd_page_query_extractor import WikidataQueryExtractor

from kgi_example_queries import __version__

USER_AGENT = f"kgi-sparql-queries/{__version__} (https://github.com/KGI4NFDI/kgi-sparql-queries)"
HEADINGS = ["h1", "h2", "h3", "h4", "h5", "h6"]
SPARQL = re.compile(r"\b(SELECT|CONSTRUCT|ASK|DESCRIBE)\b.*\{", re.IGNORECASE | re.DOTALL)
# the headings of the sections of a page, below its h1 title
SECTION_HEADINGS = HEADINGS[1:]
# the elements whose text names a query link: list items, table cells, image captions, paragraphs
LINK_ITEMS = ["li", "dd", "td", "figcaption", "p"]
URL = re.compile(r"https?://\S+")
MAX_REDIRECTS = 5


class HarvestError(Exception):
    """
    a source that could not be harvested completely: the harvest writes
    nothing for it and ends with exit code 1
    """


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


def fetch(url: str) -> str:
    """
    fetch a page

    Args:
        url: the address of the page

    Returns:
        the page content
    """
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    return response.text


def source_pages(source: dict) -> List[dict]:
    """
    get the pages of a source: the entries of its pages list, each a URL or
    a record with url and sections, or else its url alone

    A br element in a block is a line break, as a browser shows it
    (Docusaurus ends each code line with one). Zero-width spaces in a
    heading, such as the text of a Docusaurus anchor link, are dropped.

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

    A br element in a block is a line break, as a browser shows it
    (Docusaurus ends each code line with one). Zero-width spaces in a
    heading, such as the text of a Docusaurus anchor link, are dropped.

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
        for line_break in soup.select("pre br, textarea br"):
            line_break.replace_with("\n")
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
    titles = [
        " ".join(heading.get_text().replace("\u200b", "").split()) if heading else source["name"]
        for _url, _block, heading in found
    ]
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


def follow_short_link(url: str, hosts: List[str]) -> str:
    """
    follow the redirects of a short link while they stay on a short-link host,
    without requesting the address they end at; asks for HTML, since some
    persistent identifiers, such as nfdi4culture.de/go/, redirect only then

    Args:
        url: the short link
        hosts: the short_links entries of the source: a host, or a host and
            path such as nfdi4culture.de/go/, which an address starts with

    Returns:
        the address the short link redirects to
    """
    for _ in range(MAX_REDIRECTS):
        parts = urlsplit(url)
        if not (parts.netloc + parts.path).startswith(tuple(hosts)):
            break
        headers = {"User-Agent": USER_AGENT, "Accept": "text/html"}
        response = requests.get(url, headers=headers, allow_redirects=False, timeout=30)
        location = response.headers.get("Location")
        if not location:
            break
        url = urljoin(url, location)
    return url


def query_of_link(url: str) -> Optional[str]:
    """
    read the SPARQL query a link carries: the query parameter of the address,
    the query parameter of its fragment, or else the whole fragment

    Args:
        url: the address of the link

    Returns:
        the query, or None when the link carries none
    """
    parts = urlsplit(url)
    values = parse_qs(parts.query).get("query")
    if not values and re.match(r"(.*&)?query=", parts.fragment):
        values = parse_qs(parts.fragment).get("query")
    text = values[0] if values else unquote(parts.fragment)
    query = text.strip() if SPARQL.search(text) else None
    return query


def link_title(link, item, item_links: int, heading) -> str:
    """
    name a query link by its link text, or by the text of the list item,
    caption or paragraph it sits in when it is the item's only query link
    or its text is just an address; addresses are left out of the name, and
    a name of fewer than three words, such as "Try it", gives way to the
    section heading above

    Args:
        link: the a element
        item: the enclosing list item, caption or paragraph, or None
        item_links: the number of query links in that item
        heading: the section heading above the link, or None

    Returns:
        the title, empty when there is none
    """
    title = " ".join(link.get_text().split())
    if item is not None and (item_links == 1 or URL.fullmatch(title)):
        title = " ".join(item.get_text().split())
    title = " ".join(URL.sub(" ", title).split()).strip(" /,;:-")
    if len(title.split()) < 3 and heading is not None:
        title = " ".join(heading.get_text().split())
    return title


def harvest_links(
    source: dict, html: Optional[str] = None, resolve: Optional[Callable[[str], str]] = None
) -> NamedQuerySet:
    """
    extract the example queries carried in the links of an HTML page: links
    whose address holds a SPARQL query in its fragment or in a query
    parameter, directly or after the redirect of a short link on one of the
    source's short_links hosts; each distinct query once, in page order,
    named by link_title and numbered where several share a name

    Args:
        source: the source record
        html: the page content, fetched from the source url when None
        resolve: maps a short link to the address it redirects to,
            follow_short_link with the source's short_links hosts when None

    Returns:
        the snapquery named query set
    """
    if html is None:
        html = fetch(source["url"])
    hosts = source.get("short_links", [])
    if resolve is None:
        resolve = partial(follow_short_link, hosts=hosts)
    soup = BeautifulSoup(html, "html.parser")
    found = []
    for link in soup.find_all("a", href=True):
        url = urljoin(source["url"], link["href"])
        parts = urlsplit(url)
        short = (parts.netloc + parts.path).startswith(tuple(hosts))
        if short:
            url = resolve(url)
        sparql = query_of_link(url)
        if sparql is None:
            if short:
                logging.warning("%s: short link %s carries no query", source["id"], link["href"])
            continue
        found.append((link, sparql))
    query_links = {id(link) for link, _sparql in found}
    entries = []
    seen_sparql = set()
    for link, sparql in found:
        if sparql in seen_sparql:
            continue
        seen_sparql.add(sparql)
        item = link.find_parent(LINK_ITEMS)
        item_links = 0
        if item is not None:
            item_links = sum(1 for other in item.find_all("a", href=True) if id(other) in query_links)
        heading = link.find_previous(SECTION_HEADINGS)
        title = link_title(link, item, item_links, heading) or source["name"]
        anchor = None
        if heading is not None:
            anchor = heading.get("id") or next((tag["id"] for tag in heading.find_all(id=True)), None)
        url = f"{source['url']}#{anchor}" if anchor else source["url"]
        entries.append((title, url, sparql))
    total = Counter(title for title, _url, _sparql in entries)
    seen = Counter()
    query_set = NamedQuerySet(domain=source["domain"], namespace=source["namespace"], target_graph_name=source["graph"])
    for title, url, sparql in entries:
        seen[title] += 1
        name = f"{title} {seen[title]}" if total[title] > 1 else title
        query = NamedQuery(
            domain=source["domain"],
            namespace=source["namespace"],
            name=name,
            title=name,
            description="",
            url=url,
            sparql=sparql,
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
    elif source.get("format") == "links":
        query_set = harvest_links(source, content)
    elif source.get("format") == "json":
        query_set = harvest_json(source, content)
    elif source.get("format"):
        # a source-specific function of custom.py (#14), which builds on this module
        from kgi_example_queries import custom

        query_set = getattr(custom, source["format"])(source, content)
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
        except HarvestError as error:
            print(f"{source['id']} {source['name']}: {error}, nothing written")
            exit_code = 1
            continue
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
