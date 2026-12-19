"""
Copy the example queries of the NFDI4BIOIMAGE Knowledge Graph into a snapquery query set

The knowledge graph's website https://kg.nfdi4bioimage.de/ failed with an expired
TLS certificate on 2026-12-14 (#5). Its maintainers keep the example queries in
the Org mode file README.org of their public repository, section
"Graphs and queries", as SPARQL source blocks run with Org Babel.
This script is the record of how the queries were copied.

Usage, from the repository root:
    python scripts/extract_nfdi4bioimage.py

The file is read at a fixed commit. A query is a sparql source block of the
section that holds a query form (the pattern of kgi_example_queries.harvest).
The text is the one Org Babel sends to the endpoint, so:

- the common indentation of the block is removed, and the comma that escapes
  a line starting with * or #+ in Org mode
- <<name>> is replaced by the blocks named name or with :noweb-ref name,
  anywhere in the file, joined by newlines; the file sets :noweb yes for all blocks
- leading and trailing whitespace is removed

Blocks with :noweb-ref are parts of other queries and are not copied on their own.
A query is named by the heading above it, numbered where several share a heading.
"""

import re
import sys
from collections import Counter
from typing import Dict, List

import requests

sys.path.insert(0, ".")

from extract_ladder import RAW_HOST, USER_AGENT, read_robots  # noqa: E402
from snapquery.snapquery_core import NamedQuery, NamedQuerySet  # noqa: E402

from kgi_example_queries.harvest import SPARQL  # noqa: E402

REPOSITORY = "NFDI4BIOIMAGE/NFDI4BI-KG"
COMMIT = "f222aa51839e286457353c369351770b1656446b"
PATH = "README.org"
SECTION = "Graphs and queries"
DOMAIN = "kg.nfdi4bioimage.de"
NAMESPACE = "examples"
GRAPH = "nfdi4bioimage"

HEADING = re.compile(r"^(\*+)\s+(?:(?:TODO|DONE)\s+)?(.*?)(?:\s+:[\w@#%:]+:)?\s*$")
BEGIN = re.compile(r"^\s*#\+begin_src\s+(\S+)(.*)$", re.IGNORECASE)
END = re.compile(r"^\s*#\+end_src\b", re.IGNORECASE)
NAME = re.compile(r"^\s*#\+name:\s*(\S+)\s*$", re.IGNORECASE)
NOWEB_REF = re.compile(r":noweb-ref\s+(\S+)")
REFERENCE = re.compile(r"^(\s*)<<([^<>\s]+)>>\s*$")
ESCAPE = re.compile(r"^(\s*),(\*|#\+)")


def remove_indentation(lines: List[str]) -> List[str]:
    """
    remove the common indentation of the non-blank lines, as Org mode does

    Args:
        lines: the lines of a block

    Returns:
        the lines without the common indentation
    """
    indents = [len(line) - len(line.lstrip()) for line in lines if line.strip()]
    indent = min(indents, default=0)
    return [line[indent:] for line in lines]


def read_blocks(org: str) -> List[Dict]:
    """
    read the source blocks of an Org mode file

    Args:
        org: the file content

    Returns:
        one record per block: language, header arguments, name, the heading
        path above it, its line number and its lines
    """
    blocks = []
    headings = []
    name = None
    block = None
    for number, line in enumerate(org.splitlines(), start=1):
        if block is not None:
            if END.match(line):
                block["lines"] = remove_indentation([ESCAPE.sub(r"\1\2", text) for text in block["lines"]])
                blocks.append(block)
                block = None
            else:
                block["lines"].append(line)
            continue
        heading = HEADING.match(line)
        if heading:
            level = len(heading.group(1))
            headings = headings[: level - 1] + [heading.group(2)]
            name = None
            continue
        named = NAME.match(line)
        if named:
            name = named.group(1)
            continue
        begin = BEGIN.match(line)
        if begin:
            block = {
                "language": begin.group(1).lower(),
                "header": begin.group(2),
                "name": name,
                "headings": list(headings),
                "line": number,
                "lines": [],
            }
        if line.strip():
            name = None
    return blocks


def expand(lines: List[str], blocks: List[Dict], depth: int = 0) -> List[str]:
    """
    replace each <<name>> line by the blocks it references, as Org Babel's noweb expansion does

    Args:
        lines: the lines of a block
        blocks: all blocks of the file
        depth: the nesting depth, to stop a reference cycle

    Returns:
        the expanded lines
    """
    if depth > 10:
        raise ValueError("noweb references nested too deep")
    expanded = []
    for line in lines:
        reference = REFERENCE.match(line)
        if not reference:
            expanded.append(line)
            continue
        indent, ref = reference.groups()
        parts = [block for block in blocks if block["name"] == ref or ref in NOWEB_REF.findall(block["header"])]
        if not parts:
            raise ValueError(f"no block for <<{ref}>>")
        body = "\n".join("\n".join(expand(part["lines"], blocks, depth + 1)) for part in parts)
        expanded.extend(indent + text for text in body.split("\n"))
    return expanded


def extract_queries(org: str, section: str = SECTION) -> List[Dict]:
    """
    extract the SPARQL queries of a top-level section of an Org mode file

    Args:
        org: the file content
        section: the title of the top-level section

    Returns:
        one record per query: title, line number and SPARQL text
    """
    blocks = read_blocks(org)
    queries = []
    for block in blocks:
        if block["language"] != "sparql" or not block["headings"] or block["headings"][0] != section:
            continue
        if NOWEB_REF.search(block["header"]):
            continue
        sparql = "\n".join(expand(block["lines"], blocks)).strip()
        if not SPARQL.search(sparql):
            continue
        queries.append({"title": block["headings"][-1], "line": block["line"], "sparql": sparql})
    return queries


def to_query_set(queries: List[Dict]) -> NamedQuerySet:
    """
    turn the extracted queries into a snapquery query set

    Args:
        queries: the records of extract_queries

    Returns:
        the query set
    """
    total = Counter(query["title"] for query in queries)
    seen = Counter()
    query_set = NamedQuerySet(domain=DOMAIN, namespace=NAMESPACE, target_graph_name=GRAPH)
    for query in queries:
        title = query["title"]
        seen[title] += 1
        name = f"{title} {seen[title]}" if total[title] > 1 else title
        named_query = NamedQuery(
            domain=DOMAIN,
            namespace=NAMESPACE,
            name=name,
            title=name,
            description="",
            url=f"https://github.com/{REPOSITORY}/blob/{COMMIT}/{PATH}?plain=1#L{query['line']}",
            sparql=query["sparql"],
        )
        query_set.add(named_query)
    return query_set


def fetch_org() -> str:
    """
    download README.org at the fixed commit, if robots.txt allows it

    Returns:
        the file content
    """
    url = f"{RAW_HOST}/{REPOSITORY}/{COMMIT}/{PATH}"
    if not read_robots().can_fetch(USER_AGENT, url):
        sys.exit(f"robots.txt disallows {url}")
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    return response.content.decode("utf-8")


def main():
    """
    copy the queries and write the query set
    """
    query_set = to_query_set(extract_queries(fetch_org()))
    path = f"query-sets/{query_set.namespace}@{query_set.domain}.yaml"
    query_set.save_to_yaml_file(path)
    print(f"{len(query_set)} queries -> {path}")


if __name__ == "__main__":
    main()
