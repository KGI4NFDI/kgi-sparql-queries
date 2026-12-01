"""
Copy the federation test query of kgi-interop-monitor into a snapquery query set

The monitor's federation matrix sends this query to every endpoint that answers
its plain query, once for each other endpoint. It is not one of the checklist
ladder's queries, which scripts/extract_ladder.py copies.
This script is the record of how the query was copied.

Usage, from the repository root:
    python scripts/extract_monitor.py

The file is read at a fixed commit. Only the final newline is removed.

TARGET is a placeholder for the URL of the endpoint to call.
"""

from extract_ladder import DOMAIN, REPOSITORY, fetch_query, read_robots
from snapquery.snapquery_core import NamedQuery, NamedQuerySet

COMMIT = "3048a1a238f950bad29782c946a62d47c8d6c475"
PATH = "src/kgi_interop_monitor/resources/queries/federation.rq"
NAMESPACE = "interop-monitor"


def extract() -> NamedQuerySet:
    """
    copy the federation query into a snapquery query set

    Returns:
        the query set
    """
    query_set = NamedQuerySet(domain=DOMAIN, namespace=NAMESPACE, target_graph_name="various")
    named_query = NamedQuery(
        domain=DOMAIN,
        namespace=NAMESPACE,
        name="federation",
        title="federation",
        description="",
        url=f"https://github.com/{REPOSITORY}/blob/{COMMIT}/{PATH}",
        sparql=fetch_query(read_robots(), f"{COMMIT}/{PATH}"),
    )
    query_set.add(named_query)
    return query_set


def main():
    """
    copy the query and write the query set
    """
    query_set = extract()
    path = f"query-sets/{query_set.namespace}@{query_set.domain}.yaml"
    query_set.save_to_yaml_file(path)
    print(f"{len(query_set)} queries -> {path}")


if __name__ == "__main__":
    main()
