"""
Source-specific harvest functions, for pages a shared reader of harvest.py
does not read completely (#14); a source selects one with format: <function name>
"""

from typing import Optional

from snapquery.snapquery_core import NamedQuerySet

from kgi_example_queries.harvest import fetch, harvest_html, harvest_links


def harvest_factgrid(source: dict, html: Optional[str] = None) -> NamedQuerySet:
    """
    extract the example queries of FactGrid:Sample_queries: most of them
    are carried in links, which the link reader reads, but four are shown
    only as code blocks, which the HTML reader reads; a block is added
    after the linked queries unless a link carries the same query, up to
    whitespace (one block repeats the query of its "Try it" link)

    Args:
        source: the source record
        html: the page content, fetched from the source url when None

    Returns:
        the snapquery named query set
    """
    if html is None:
        html = fetch(source["url"])
    query_set = harvest_links(source, html)
    linked = {" ".join(query.sparql.split()) for query in query_set.queries}
    for query in harvest_html(source, html).queries:
        if " ".join(query.sparql.split()) not in linked:
            query_set.add(query)
    return query_set
