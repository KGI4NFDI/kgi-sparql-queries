"""
Count the example queries in query-sets/ and the query sets they are in

One query set counts as one knowledge graph; the D3.1 set counts too.

Usage, from the repository root:
    python -m kgi_example_queries.counts          # print the counts line
    python -m kgi_example_queries.counts --write  # write it into README.md
"""

import glob
import re
import sys

import yaml

MARKERS = re.compile(r"(<!-- counts -->).*(<!-- /counts -->)")


def counts_line() -> str:
    """
    count the queries and the query sets in query-sets/

    Returns:
        the counts as one line of text
    """
    paths = sorted(glob.glob("query-sets/*.yaml"))
    queries = 0
    for path in paths:
        with open(path, encoding="utf-8") as yaml_file:
            queries += len(yaml.safe_load(yaml_file)["queries"])
    return f"{queries} example queries from {len(paths)} query sets"


if __name__ == "__main__":
    line = counts_line()
    if "--write" in sys.argv:
        with open("README.md", encoding="utf-8") as readme_file:
            readme = readme_file.read()
        with open("README.md", "w", encoding="utf-8") as readme_file:
            readme_file.write(MARKERS.sub(rf"\g<1>{line}\g<2>", readme))
    print(line)
