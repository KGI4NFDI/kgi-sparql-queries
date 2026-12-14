"""
Copy the test queries of kgi-interop-monitor's checklist ladder into a snapquery query set

The first version of kgi-interop-monitor tested the KGI infrastructure in three
layers: A (addressing), B (protocol) and C (content). Its queries are kept under
the tag archive/checklist-ladder (#33).
This script is the record of how its queries were copied.

Usage, from the repository root:
    python scripts/extract_ladder.py

The files are read at the tag's commit. Only the final newline is removed.

%%ENDPOINT%% and %%NAMESPACE%% are placeholders to fill in before a query is run.
b_malformed is invalid SPARQL on purpose.
registry_records.rq is left out: it reads the registry for the monitor and
belongs to no layer.
"""

import sys
from urllib.robotparser import RobotFileParser

import requests
from snapquery.snapquery_core import NamedQuery, NamedQuerySet

REPOSITORY = "KGI4NFDI/kgi-interop-monitor"
COMMIT = "2c21557e6ca5429cdbbc4c8a4640bce08d3760be"
FOLDER = "src/kgi_interop_monitor/queries"
RAW_HOST = "https://raw.githubusercontent.com"
USER_AGENT = "kgi-sparql-queries (https://github.com/KGI4NFDI/kgi-sparql-queries)"
DOMAIN = "kgi.services.base4nfdi.de"
NAMESPACE = "checklist-ladder"

LAYERS = {
    "A": ["a_ask"],
    "B": [
        "b_select",
        "b_malformed",
        "b_count_all",
        "b_count_distinct",
        "b_service_bound",
        "b_service_variable",
    ],
    "C": [
        "c_graph_counts",
        "c_graph_list",
        "c_nothing",
        "c_reflexive",
        "c_ontologies",
        "c_labelled_classes",
    ],
}


def read_robots() -> RobotFileParser:
    """
    read the robots.txt of the host

    Returns:
        the robots.txt
    """
    robots = RobotFileParser(f"{RAW_HOST}/robots.txt")
    robots.read()
    return robots


def fetch_query(robots: RobotFileParser, path: str) -> str:
    """
    download a query file, if robots.txt allows it

    Args:
        robots: the robots.txt of the host
        path: the commit and path of the file in the repository

    Returns:
        the query text without the final newline
    """
    url = f"{RAW_HOST}/{REPOSITORY}/{path}"
    if not robots.can_fetch(USER_AGENT, url):
        sys.exit(f"robots.txt disallows {url}")
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    sparql = response.content.decode("utf-8").removesuffix("\n")
    return sparql


def extract() -> NamedQuerySet:
    """
    copy the queries of all layers into one snapquery query set

    Returns:
        the query set
    """
    robots = read_robots()
    query_set = NamedQuerySet(domain=DOMAIN, namespace=NAMESPACE, target_graph_name="various")
    for layer, names in LAYERS.items():
        for name in names:
            named_query = NamedQuery(
                domain=DOMAIN,
                namespace=NAMESPACE,
                name=name,
                title=f"Layer {layer}: {name}",
                description="",
                url=f"https://github.com/{REPOSITORY}/blob/{COMMIT}/{FOLDER}/{name}.rq",
                sparql=fetch_query(robots, f"{COMMIT}/{FOLDER}/{name}.rq"),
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
