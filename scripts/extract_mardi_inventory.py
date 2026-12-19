"""
Copy the SPARQL queries the MaRDI portal itself runs into a snapquery query set

For the move of the portal's query backend from Blazegraph to QLever, MaRDI listed
every SPARQL query the portal runs in three files attached to
https://github.com/MaRDI4NFDI/MaRDIRoadmap/issues/232 on 2026-09-10, read from the
portal on 2026-09-09: 68 queries in Lua modules, 12 in templates and 1 built in
MediaWiki:Common.js. For each query a file gives the original with example values,
as sent to Blazegraph, and an adjusted version that runs on Blazegraph and QLever.
This script is the record of how the adjusted versions were copied (#8).

Usage, from the repository root:
    pip install .[pinned]
    python scripts/extract_mardi_inventory.py

Each query is the first sparql code block after the heading of its adjusted version,
unchanged. Its description is the list of changes the file gives for it.
The files are checked against the SHA-256 they had when this script was written.
github.com allows the attachment paths in its robots.txt, read with Protego because
the standard library's parser ignores its wildcard rules. The attachments redirect
to objects.githubusercontent.com, which has no robots.txt.

The adjusted queries run on both of the portal's endpoints: Blazegraph
https://query.portal.mardi4nfdi.de/sparql, the one data/sources.yaml names, and QLever
https://qlever.portal.mardi4nfdi.de/sparql.
"""

import hashlib
import re
import sys
from typing import Iterator, List, Tuple

import requests
from snapquery.snapquery_core import NamedQuery, NamedQuerySet

ISSUE = "https://github.com/MaRDI4NFDI/MaRDIRoadmap/issues/232"
HOST = "https://github.com"
USER_AGENT = "kgi-sparql-queries (https://github.com/KGI4NFDI/kgi-sparql-queries)"
DOMAIN = "portal.mardi4nfdi.de"
NAMESPACE = "sparql-inventory"

# attachment path and SHA-256 of each inventory file, in the order of the issue
FILES = [
    (
        "user-attachments/files/32057088/module_sparql_inventory_with_sparql.md",
        "1984141d303c58e1dfc9b1ab065a82708063709997d0ed2253f6f000a133cd44",
    ),
    (
        "user-attachments/files/32057137/template_sparql_inventory.md",
        "3fec7ec8140904a223c17707eebcedb6ef3628c44b25fcf033fe659655978351",
    ),
    (
        "user-attachments/files/32057235/live_sparql_inventory.md",
        "18ca829214142dc8651fda14e4c6684c60d5baf5dc9549afbb4e86ded311a3a1",
    ),
]

PAGE = re.compile(r"^== (.+) ==$")
# the heading of a query: "SPARQL #2 (source line 141)", or in live_sparql_inventory.md
# "The query, as `buildQuery()` assembles it"; other headings name results
QUERY = re.compile(r"^=== ((?:SPARQL|The query)\b.*) ===$")
ADJUSTED = re.compile(r"^={3,4} Adjusted (SPARQL|query) \(runs on Blazegraph and QLever\) ={3,4}$")
COMMON_JS = "MediaWiki:Common.js"


def fetch_file(robots, path: str, sha256: str) -> str:
    """
    download an inventory file, if robots.txt allows it, and check its SHA-256

    Args:
        robots: the robots.txt of github.com, parsed by Protego
        path: the attachment path
        sha256: the expected SHA-256 of the file

    Returns:
        the file content
    """
    url = f"{HOST}/{path}"
    if not robots.can_fetch(USER_AGENT, url):
        sys.exit(f"robots.txt disallows {url}")
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    if hashlib.sha256(response.content).hexdigest() != sha256:
        sys.exit(f"{url} has changed")
    markdown = response.content.decode("utf-8")
    return markdown


def adjusted_queries(markdown: str) -> Iterator[Tuple[str, str, List[str], str]]:
    """
    find the adjusted queries of an inventory file

    Args:
        markdown: the content of the inventory file

    Yields:
        page, query heading, list of changes and SPARQL of each adjusted query
    """
    lines = markdown.splitlines()
    page = COMMON_JS
    heading = ""
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if ADJUSTED.match(line):
            changes = []
            while not lines[index].startswith("```sparql"):
                if lines[index].startswith("- "):
                    changes.append(lines[index][2:])
                index += 1
            end = lines.index("```", index + 1)
            sparql = "\n".join(lines[index + 1 : end])
            index = end + 1
            yield page, heading, changes, sparql
        elif PAGE.match(line):
            page = PAGE.match(line).group(1)
        elif QUERY.match(line):
            heading = QUERY.match(line).group(1)


def query_name(page: str, heading: str) -> str:
    """
    name a query as the inventory refers to it: the page, and its number if the page has several

    Args:
        page: the module, template or page the query is in
        heading: the heading of the query in the inventory file

    Returns:
        the name
    """
    number = re.match(r"SPARQL #(\d+)", heading)
    name = f"{page}#{number.group(1)}" if number else page
    return name


def extract() -> NamedQuerySet:
    """
    copy the adjusted queries of the three inventory files into one snapquery query set

    Returns:
        the query set
    """
    # imported here so that the tests of adjusted_queries need no protego
    from protego import Protego

    response = requests.get(f"{HOST}/robots.txt", headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    robots = Protego.parse(response.text)
    query_set = NamedQuerySet(domain=DOMAIN, namespace=NAMESPACE, target_graph_name="mardi")
    for path, sha256 in FILES:
        file_name = path.rsplit("/", 1)[1]
        for page, heading, changes, sparql in adjusted_queries(fetch_file(robots, path, sha256)):
            name = query_name(page, heading)
            named_query = NamedQuery(
                domain=DOMAIN,
                namespace=NAMESPACE,
                name=name,
                title=f"{page}, {heading}",
                description=f"{file_name} of {ISSUE}, adjusted for QLever: " + "; ".join(changes),
                url=f"{HOST}/{path}",
                sparql=sparql,
            )
            query_set.add(named_query)
    return query_set


def main():
    """
    copy the queries and write the query set
    """
    query_set = extract()
    path = f"query-sets/{query_set.namespace}@{query_set.domain}.yaml"
    query_set.save_to_yaml_file(path)
    print(f"{len(query_set)} queries -> {path}")


if __name__ == "__main__":
    main()
