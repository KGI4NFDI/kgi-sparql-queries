"""
Source-specific harvest functions, for pages a shared reader of harvest.py
does not read completely (#14); a source selects one with format: <function name>
"""

from typing import Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from snapquery.snapquery_core import NamedQuery, NamedQuerySet

from kgi_example_queries.harvest import (
    USER_AGENT,
    HarvestError,
    fetch,
    harvest_html,
    harvest_links,
    query_of_link,
)


def factgrid_short_link(url: str) -> str:
    """
    follow one of FactGrid's short links: each of them redirects once to a
    query link (24 of 24 on 2026-12-14), so a short link that answers
    without a redirect, or redirects to no query, is an error and not a
    page without that query; the address it redirects to is not requested

    Args:
        url: the short link

    Returns:
        the query link it redirects to

    Raises:
        HarvestError: if the short link does not redirect to a query link
    """
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, allow_redirects=False, timeout=30)
    location = response.headers.get("Location")
    if not response.is_redirect or not location:
        raise HarvestError(f"short link {url} answered {response.status_code} without a redirect")
    target = urljoin(url, location)
    if query_of_link(target) is None:
        raise HarvestError(f"short link {url} redirects to {target}, which carries no query")
    return target


def harvest_factgrid(source: dict, html: Optional[str] = None) -> NamedQuerySet:
    """
    extract the example queries of FactGrid:Sample_queries: most of them
    are carried in links, which the link reader reads, but four are shown
    only as code blocks, which the HTML reader reads; a block is added
    after the linked queries unless a link carries the same query, up to
    whitespace (one block repeats the query of its "Try it" link);
    the short links are followed by factgrid_short_link

    Args:
        source: the source record
        html: the page content, fetched from the source url when None

    Returns:
        the snapquery named query set

    Raises:
        HarvestError: if a short link does not redirect to a query link
    """
    if html is None:
        html = fetch(source["url"])
    query_set = harvest_links(source, html, resolve=factgrid_short_link)
    linked = {" ".join(query.sparql.split()) for query in query_set.queries}
    for query in harvest_html(source, html).queries:
        if " ".join(query.sparql.split()) not in linked:
            query_set.add(query)
    return query_set


def harvest_linked_stage_graph(source: dict, html: Optional[str] = None) -> NamedQuerySet:
    """
    extract the example queries of the Linked Stage Graph's about page:
    each "Example Query" heading has a code block and a "Query Demo" link,
    but the code blocks leave out the PREFIX lines and the third one ends
    before its closing brace, so the query is read from the link; it is
    named by the heading, and the CRLF line ends of the form-encoded link
    become LF

    Args:
        source: the source record
        html: the page content, fetched from the source url when None

    Returns:
        the snapquery named query set

    Raises:
        HarvestError: if an "Example Query" heading has no "Query Demo" link
            with a query before the next heading
    """
    if html is None:
        html = fetch(source["url"])
    soup = BeautifulSoup(html, "html.parser")
    query_set = NamedQuerySet(domain=source["domain"], namespace=source["namespace"], target_graph_name=source["graph"])
    for heading in soup.find_all("h4"):
        title = " ".join(heading.get_text().split())
        if not title.startswith("Example Query"):
            continue
        link = heading.find_next(lambda tag: tag.name == "a" and tag.get_text().strip() == "Query Demo")
        sparql = query_of_link(link["href"]) if link is not None and link.find_previous("h4") is heading else None
        if sparql is None:
            raise HarvestError(f"{source['id']}: {title} has no Query Demo link with a query")
        query = NamedQuery(
            domain=source["domain"],
            namespace=source["namespace"],
            name=title,
            title=title,
            description="",
            url=source["url"],
            sparql=sparql.replace("\r\n", "\n"),
        )
        query_set.add(query)
    return query_set
