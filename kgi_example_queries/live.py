"""
Send the example queries that a pull request adds or changes to the endpoint
of their source, and fail when one does not pass (#40)
"""

import glob
import hashlib
import json
import re
import subprocess
import time
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional
from urllib.parse import urlparse

import requests
import yaml
from rdflib import Graph
from rdflib.compare import to_canonical_graph
from rdflib.plugins.sparql.algebra import translateQuery
from rdflib.plugins.sparql.parser import parseQuery
from snapquery.sparql_analyzer import SparqlAnalyzer

from kgi_example_queries import __version__
from kgi_example_queries.harvest import load_sources

USER_AGENT = f"kgi-sparql-queries/{__version__} (https://github.com/KGI4NFDI/kgi-sparql-queries)"
TIMEOUT = 60
RETRY_WAIT = 60
MAX_RETRY_WAIT = 300
MAX_BYTES = 100 << 20
HOST_WAIT = 1
ERROR_LENGTH = 400
EXCEPTIONS = "tests/live_query_exceptions.yaml"
ACCEPT = {
    "SELECT": "application/sparql-results+json",
    "ASK": "application/sparql-results+json",
    "CONSTRUCT": "application/n-triples, text/turtle;q=0.9",
    "DESCRIBE": "application/n-triples, text/turtle;q=0.9",
}
RDF_FORMATS = {"n-triples": "nt", "turtle": "turtle", "rdf+xml": "xml", "ld+json": "json-ld"}


def read_query_sets(rev: Optional[str] = None) -> Dict[str, dict]:
    """
    the queries of every set in query-sets/

    Args:
        rev: the git revision to read, the working tree when None

    Returns:
        the queries by query id
    """
    if rev is None:
        texts = []
        for path in sorted(glob.glob("query-sets/*.yaml")):
            with open(path, encoding="utf-8") as yaml_file:
                texts.append(yaml_file.read())
    else:
        git = ["git", "-c", "core.quotepath=off"]
        paths = subprocess.run(
            git + ["ls-tree", "--name-only", rev, "query-sets/"], capture_output=True, text=True, check=True
        ).stdout.split()
        texts = [
            subprocess.run(git + ["show", f"{rev}:{path}"], capture_output=True, encoding="utf-8", check=True).stdout
            for path in paths
            if path.endswith(".yaml")
        ]
    queries = {}
    for text in texts:
        for query in yaml.safe_load(text)["queries"]:
            queries[query["query_id"]] = query
    return queries


def changed_queries(base: Dict[str, dict], head: Dict[str, dict]) -> List[dict]:
    """
    the queries of head that base lacks or holds with another text

    Args:
        base: the queries of the base branch by query id
        head: the queries of the pull request by query id

    Returns:
        the added and changed queries, in the order of head
    """
    changed = [
        query for query_id, query in head.items() if query_id not in base or base[query_id]["sparql"] != query["sparql"]
    ]
    return changed


def query_form(sparql: str) -> str:
    """
    the form of a query

    Args:
        sparql: the query text

    Returns:
        SELECT, ASK, CONSTRUCT or DESCRIBE; SELECT when the text names none
    """
    try:
        form = parseQuery(sparql)[1].name.replace("Query", "").upper()
    except Exception:
        # dialects rdflib does not read: the first keyword outside comments and IRIs
        text = re.sub(r"#[^\n]*|<[^>\s]*>", " ", sparql)
        match = re.search(r"\b(SELECT|ASK|CONSTRUCT|DESCRIBE)\b", text, re.IGNORECASE)
        form = match.group(1).upper() if match else "SELECT"
    return form


def is_comparable(sparql: str) -> bool:
    """
    can the result be compared between runs on unchanged data?

    Args:
        sparql: the query text

    Returns:
        False if a LIMIT or OFFSET has no ORDER BY below it
    """
    try:
        algebra = translateQuery(parseQuery(SparqlAnalyzer.add_missing_prefixes(sparql))).algebra
    except Exception:
        text = re.sub(r"#[^\n]*", " ", sparql)
        has_slice = re.search(r"\b(LIMIT|OFFSET)\b", text, re.IGNORECASE)
        return not has_slice or bool(re.search(r"\bORDER\s+BY\b", text, re.IGNORECASE))
    comparable = True
    nodes = [algebra]
    while nodes:
        node = nodes.pop()
        if getattr(node, "name", None) == "Slice":
            below = node.p
            while getattr(below, "name", None) in ("Project", "Distinct", "Reduced", "ToMultiSet"):
                below = below.p
            comparable = comparable and getattr(below, "name", None) == "OrderBy"
        if isinstance(node, dict):
            nodes.extend(value for value in node.values() if isinstance(value, (dict, list)))
        elif isinstance(node, list):
            nodes.extend(value for value in node if isinstance(value, (dict, list)))
    return comparable


def term_text(term: Optional[dict]) -> Optional[str]:
    """
    a term of a SPARQL JSON result, written the same way in every run

    Args:
        term: the term, None when the variable is unbound

    Returns:
        the term in N-Triples style, with every blank node as _:b
    """
    if term is None:
        text = None
    elif term["type"] == "uri":
        text = f"<{term['value']}>"
    elif term["type"] == "bnode":
        text = "_:b"
    else:
        text = json.dumps(term["value"], ensure_ascii=False)
        if "xml:lang" in term:
            text += "@" + term["xml:lang"].lower()
        elif "datatype" in term:
            text += f"^^<{term['datatype']}>"
    return text


def checksum(lines: List[str]) -> str:
    """
    the checksum of a result

    Args:
        lines: one line per row or triple, in any order

    Returns:
        the SHA-256 of the sorted lines
    """
    digest = hashlib.sha256("\n".join(sorted(lines)).encode("utf-8")).hexdigest()
    return digest


def send(endpoint: str, sparql: str, form: str) -> dict:
    """
    send a query once

    Args:
        endpoint: the SPARQL endpoint
        sparql: the query text
        form: the query form

    Returns:
        the state, and the error or the result: rows with their lines, or the ASK answer
    """
    headers = {"Accept": ACCEPT[form], "User-Agent": USER_AGENT}
    started = time.monotonic()
    try:
        # GET: Nomisma refuses POST with 403; POST when an endpoint refuses GET or the URL is too long
        response = requests.get(endpoint, params={"query": sparql}, headers=headers, timeout=(10, TIMEOUT), stream=True)
        if response.status_code in (405, 413, 414):
            response = requests.post(
                endpoint, data={"query": sparql}, headers=headers, timeout=(10, TIMEOUT), stream=True
            )
        # the timeout of requests limits each wait for data, not the whole answer
        body = b""
        for chunk in response.iter_content(1 << 20):
            body += chunk
            if time.monotonic() - started > TIMEOUT:
                return {"state": "queryFailed", "error": f"no full answer within {TIMEOUT} s"}
            if len(body) > MAX_BYTES:
                return {"state": "queryFailed", "error": f"the answer is larger than {MAX_BYTES >> 20} MB"}
    except requests.ConnectionError as ex:
        return {"state": "unreachable", "error": str(ex)}
    except requests.Timeout:
        return {"state": "queryFailed", "error": f"no answer within {TIMEOUT} s"}
    except requests.RequestException as ex:
        return {"state": "queryFailed", "error": str(ex)}
    text = body.decode(response.encoding or "utf-8", errors="replace")
    if response.status_code >= 400:
        outcome = {"state": "queryFailed", "error": f"HTTP {response.status_code}: {text}"}
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After", "")
            outcome["retryAfter"] = min(int(retry_after), MAX_RETRY_WAIT) if retry_after.isdigit() else RETRY_WAIT
        return outcome
    try:
        if form in ("SELECT", "ASK"):
            result = json.loads(text)
            if "boolean" in result:
                return {"state": "ok", "boolean": result["boolean"]}
            variables = result["head"]["vars"]
            lines = [
                json.dumps([term_text(row.get(var)) for var in variables], ensure_ascii=False)
                for row in result["results"]["bindings"]
            ]
        else:
            mime = response.headers.get("Content-Type", "")
            rdf_format = next((fmt for key, fmt in RDF_FORMATS.items() if key in mime), "turtle")
            graph = to_canonical_graph(Graph().parse(data=text, format=rdf_format))
            lines = [line for line in graph.serialize(format="nt").splitlines() if line.strip()]
    except Exception as ex:
        return {"state": "queryFailed", "error": f"unreadable answer: {ex}"}
    return {"state": "ok", "lines": lines}


def passes(record: dict, form: str) -> bool:
    """
    does a record meet the rule of its query form?

    Args:
        record: the record of the query
        form: the query form

    Returns:
        True for ok with a true or false ASK answer, or with at least one row or triple
    """
    if record["state"] != "ok":
        return False
    passed = "boolean" in record if form == "ASK" else record.get("rows", 0) > 0
    return passed


def run_query(query: dict, endpoint: Optional[str], sleep: Callable[[float], None] = time.sleep) -> dict:
    """
    send one query to its endpoint, with one retry when unreachable or answered with HTTP 429, and record the outcome

    Args:
        query: the query
        endpoint: the endpoint of its source, None when the source has none
        sleep: the wait function

    Returns:
        the record
    """
    sparql = query["sparql"]
    valid = SparqlAnalyzer.is_valid(SparqlAnalyzer.add_missing_prefixes(sparql))
    record = {"query": query["query_id"], "parser": "accepts" if valid else "rejects"}
    if endpoint is None:
        record["state"] = "notTested"
        record["error"] = "the source has no endpoint"
        return record
    form = query_form(sparql)
    record["probedURL"] = endpoint
    for attempt in range(2):
        if attempt:
            sleep(outcome.get("retryAfter", RETRY_WAIT))
        record["checked"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        outcome = send(endpoint, sparql, form)
        if outcome["state"] != "unreachable" and "retryAfter" not in outcome:
            break
    record["state"] = outcome["state"]
    if "error" in outcome:
        record["error"] = outcome["error"][:ERROR_LENGTH]
    if "boolean" in outcome:
        record["boolean"] = outcome["boolean"]
    if "lines" in outcome:
        record["rows"] = len(outcome["lines"])
        if outcome["lines"]:
            record["checksum"] = checksum(outcome["lines"]) if is_comparable(sparql) else "notComparable"
    record["passed"] = passes(record, form)
    return record


def load_exceptions(path: str = EXCEPTIONS) -> Dict[str, str]:
    """
    the queries that may fail the check

    Args:
        path: the exception file

    Returns:
        the cause by query id
    """
    with open(path, encoding="utf-8") as yaml_file:
        causes = yaml.safe_load(yaml_file)
    exceptions = {query_id: cause for cause, entry in causes.items() for query_id in entry["queries"]}
    return exceptions


def summary(records: List[dict], exceptions: Dict[str, str]) -> str:
    """
    the records as a markdown job summary

    Args:
        records: the records of the run
        exceptions: the cause by query id

    Returns:
        the summary
    """
    lines = [f"## Live queries: {len(records)} added or changed", ""]
    if records:
        lines += ["| query | state | rows | checksum | parser | result |", "|---|---|---:|---|---|---|"]
    for record in records:
        rows = record.get("rows", str(record.get("boolean", "")).lower())
        if record.get("passed"):
            result = "pass"
        elif record["query"] in exceptions:
            result = f"listed: {exceptions[record['query']]}"
        else:
            result = "**fail**"
        answered = record["state"] in ("ok", "queryFailed")
        disagree = answered and (record["parser"] == "rejects") == (record["state"] == "ok")
        parser = record["parser"] + (", the endpoint disagrees" if disagree else "")
        state = record["state"] + (f": {record['error']}" if "error" in record else "")
        state = state.replace("|", "\\|").replace("\n", " ")
        checksum_text = record.get("checksum", "")[:12]
        lines.append(f"| `{record['query']}` | {state} | {rows} | {checksum_text} | {parser} | {result} |")
    if any(record["state"] == "unreachable" for record in records):
        lines += [
            "",
            "An endpoint was unreachable. Re-run the job later with **Re-run failed jobs**. If the host stays "
            f"unreachable from GitHub's runners, list the query under `unreachable-from-ci` in `{EXCEPTIONS}`.",
        ]
    return "\n".join(lines) + "\n"


def live(base: str, out: str) -> int:
    """
    send the queries added or changed since base, write the records and print the summary

    Args:
        base: the git revision to compare with
        out: the path of the JSON records file

    Returns:
        1 if a query that is not listed fails, else 0
    """
    endpoints = {(s["namespace"], s["domain"]): s.get("endpoint") for s in load_sources()}
    exceptions = load_exceptions()
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    records = []
    last_sent: Dict[str, float] = {}
    for query in changed_queries(read_query_sets(base), read_query_sets()):
        endpoint = endpoints.get((query["namespace"], query["domain"]))
        if endpoint:
            host = urlparse(endpoint).netloc
            time.sleep(max(0.0, last_sent.get(host, 0.0) + HOST_WAIT - time.monotonic()))
        records.append(run_query(query, endpoint))
        if endpoint:
            last_sent[host] = time.monotonic()
    ended = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    document = {"run": {"started": started, "ended": ended, "base": base, "software": USER_AGENT}, "records": records}
    with open(out, "w", encoding="utf-8") as json_file:
        json.dump(document, json_file, indent=1, ensure_ascii=False)
    print(summary(records, exceptions))
    failed = [r["query"] for r in records if not r.get("passed") and r["query"] not in exceptions]
    exit_code = 1 if failed else 0
    return exit_code
