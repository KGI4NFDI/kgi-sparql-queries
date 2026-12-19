import json
import os
import tempfile
import unittest
from unittest import mock

import requests

from kgi_example_queries import live
from kgi_example_queries.live import (
    changed_queries,
    check_robots,
    is_comparable,
    load_exceptions,
    read_query_sets,
    run_query,
    summary,
    unsent_queries,
)

ENDPOINT = "https://example.org/sparql"
SELECT = "SELECT ?s ?o WHERE { ?s <http://example.org/p> ?o }"


def bindings(*rows):
    """
    a SPARQL JSON result with the variables s and o
    """
    result = {"head": {"vars": ["s", "o"]}, "results": {"bindings": list(rows)}}
    return result


ROW_A = {
    "s": {"type": "uri", "value": "http://example.org/a"},
    "o": {"type": "literal", "value": "A", "xml:lang": "en"},
}
ROW_B = {"s": {"type": "bnode", "value": "x1"}}
# the rules of data.europa.eu and sparql.dblp.org that matter here
DATA_EUROPA_ROBOTS = "User-agent: *\nDisallow: /sparql*\nDisallow: /*?query=*\n"
DBLP_ROBOTS = "User-agent: *\nCrawl-delay: 10\nDisallow: /\nAllow: /sparql\n"


def robots_answer(status, text=""):
    """
    a fake requests.get that answers every robots.txt request the same way, and counts the calls
    """
    calls = []

    def get(url, headers, timeout):
        calls.append(url)
        if isinstance(status, Exception):
            raise status
        return mock.Mock(status_code=status, text=text)

    return get, calls


class FakeEndpoint:
    """
    a fake requests.post that answers from a list, one answer per call
    """

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, url, params, headers, timeout, stream):
        self.calls.append((url, params["query"], headers))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        response = mock.Mock()
        response.status_code, body = answer[:2]
        response.headers = answer[2] if len(answer) > 2 else {"Content-Type": "application/n-triples"}
        response.encoding = "utf-8"
        text = body if isinstance(body, str) else json.dumps(body)
        response.iter_content.return_value = [text.encode("utf-8")]
        return response


class TestLive(unittest.TestCase):
    """
    Test the live-queries check, offline, with a fake endpoint
    """

    def run_fake(self, sparql, *answers, not_sent=None):
        """
        run one query against a fake endpoint that gives the answers
        """
        fake = FakeEndpoint(*answers)
        query = {"query_id": "q--test@example.org", "sparql": sparql}
        with mock.patch.object(live.requests, "get", fake):
            record = run_query(query, ENDPOINT, sleep=lambda seconds: None, not_sent=not_sent)
        return record, fake

    def test_select_with_rows_passes(self):
        """
        a SELECT with rows passes, and its checksum does not depend on the row order
        """
        record, fake = self.run_fake(SELECT, (200, bindings(ROW_A, ROW_B)))
        other, _ = self.run_fake(SELECT, (200, bindings(dict(ROW_B, s={"type": "bnode", "value": "y"}), ROW_A)))
        self.assertTrue(record["passed"])
        self.assertEqual(("ok", 2, "accepts"), (record["state"], record["rows"], record["parser"]))
        self.assertEqual(record["checksum"], other["checksum"])
        self.assertIn("kgi-sparql-queries", fake.calls[0][2]["User-Agent"])

    def test_empty_select_fails(self):
        """
        an empty result is ok with 0 rows and fails
        """
        record, _ = self.run_fake(SELECT, (200, bindings()))
        self.assertEqual(("ok", 0, False), (record["state"], record["rows"], record["passed"]))
        self.assertNotIn("checksum", record)

    def test_ask_passes_on_false(self):
        """
        an ASK passes on true and on false
        """
        record, _ = self.run_fake("ASK { ?s ?p ?o }", (200, {"head": {}, "boolean": False}))
        self.assertEqual(("ok", False, True), (record["state"], record["boolean"], record["passed"]))

    def test_construct_needs_a_triple(self):
        """
        a CONSTRUCT passes with at least one triple
        """
        construct = "CONSTRUCT { ?s ?p ?o } WHERE { ?s ?p ?o }"
        triple = "<http://example.org/a> <http://example.org/p> _:b0 .\n"
        record, fake = self.run_fake(construct, (200, triple))
        empty, _ = self.run_fake(construct, (200, ""))
        html, _ = self.run_fake(construct, (200, "<html></html>", {"Content-Type": "text/html"}))
        self.assertEqual("queryFailed", html["state"])
        self.assertEqual((1, True), (record["rows"], record["passed"]))
        self.assertEqual((0, False), (empty["rows"], empty["passed"]))
        self.assertIn("n-triples", fake.calls[0][2]["Accept"])

    def test_http_error_is_query_failed(self):
        """
        an HTTP error is queryFailed, with the first 400 characters of the answer
        """
        record, fake = self.run_fake(SELECT, (400, "x" * 1000))
        self.assertEqual(("queryFailed", False, 1), (record["state"], record["passed"], len(fake.calls)))
        self.assertEqual(400, len(record["error"]))

    def test_unreadable_answer_says_what_came(self):
        """
        an answer that is no SPARQL result is queryFailed, with its status, type and start
        """
        page = (200, "<html><title>Checking your browser</title></html>", {"Content-Type": "text/html"})
        record, fake = self.run_fake(SELECT, page)
        self.assertEqual(("queryFailed", 1), (record["state"], len(fake.calls)))
        self.assertIn("HTTP 200, text/html, starting '<html><title>Checking", record["error"])

    def test_broken_answer_is_query_failed(self):
        """
        an answer that breaks off is queryFailed and not retried
        """
        record, fake = self.run_fake(SELECT, requests.exceptions.ChunkedEncodingError("ended prematurely"))
        self.assertEqual(("queryFailed", 1), (record["state"], len(fake.calls)))

    def test_too_many_requests_is_retried_once(self):
        """
        an HTTP 429 answer is retried once
        """
        waits = []
        fake = FakeEndpoint((429, ""), (200, bindings(ROW_A)))
        query = {"query_id": "q--test@example.org", "sparql": SELECT}
        with mock.patch.object(live.requests, "get", fake):
            record = run_query(query, ENDPOINT, sleep=waits.append)
        self.assertEqual(([live.RETRY_WAIT], True), (waits, record["passed"]))

    def test_timeout_is_query_failed(self):
        """
        a query that gets no answer in time is queryFailed and not retried
        """
        record, fake = self.run_fake(SELECT, requests.ReadTimeout("slow"))
        self.assertEqual(("queryFailed", 1), (record["state"], len(fake.calls)))

    def test_unreachable_is_retried_once(self):
        """
        an unreachable endpoint is retried once
        """
        record, fake = self.run_fake(SELECT, requests.ConnectionError("down"), requests.ConnectionError("down"))
        self.assertEqual(("unreachable", False, 2), (record["state"], record["passed"], len(fake.calls)))
        record, fake = self.run_fake(SELECT, requests.ConnectionError("down"), (200, bindings(ROW_A)))
        self.assertEqual(("ok", True), (record["state"], record["passed"]))

    def test_parser_rejects(self):
        """
        a query snapquery's parser rejects is still sent, and the record says so
        """
        record, _ = self.run_fake("SELECT (count(?s) AS ?n WHERE { ?s ?p ?o }", (200, bindings(ROW_A)))
        self.assertEqual(("rejects", True), (record["parser"], record["passed"]))
        self.assertIn("the endpoint disagrees", summary([record], {}))

    def test_no_endpoint(self):
        """
        a query whose source has no endpoint is not sent and does not pass
        """
        record = run_query({"query_id": "q--test@example.org", "sparql": SELECT}, None)
        self.assertEqual(("notTested", None), (record["state"], record.get("passed")))

    def test_not_comparable(self):
        """
        a LIMIT or OFFSET without ORDER BY makes the result not comparable
        """
        self.assertTrue(is_comparable(SELECT))
        self.assertFalse(is_comparable(SELECT + " LIMIT 5"))
        self.assertTrue(is_comparable(SELECT + " ORDER BY ?s LIMIT 5"))
        self.assertFalse(is_comparable("SELECT * WHERE { ?s <http://example.org/limit> ?o } OFFSET 2"))
        record, _ = self.run_fake(SELECT + " LIMIT 5", (200, bindings(ROW_A)))
        self.assertEqual("notComparable", record["checksum"])

    def test_changed_queries(self):
        """
        added and changed queries are sent, unchanged and removed ones are not
        """
        base = {"a": {"sparql": "A"}, "b": {"sparql": "B"}, "c": {"sparql": "C"}}
        head = {"a": {"sparql": "A"}, "b": {"sparql": "B2"}, "d": {"sparql": "D"}}
        self.assertEqual([{"sparql": "B2"}, {"sparql": "D"}], changed_queries(base, head))

    def test_summary_marks_failures(self):
        """
        the summary fails an unlisted query, names the cause of a listed one, and asks for a re-run when unreachable
        """
        records = [
            {"query": "a", "state": "unreachable", "parser": "accepts", "passed": False, "error": "down"},
            {"query": "b", "state": "notTested", "parser": "accepts"},
        ]
        text = summary(records, {"b": "no-endpoint"})
        self.assertIn("**fail**", text)
        self.assertIn("listed: no-endpoint", text)
        self.assertIn("Re-run failed jobs", text)

    def test_exceptions_exist(self):
        """
        every query in tests/live_query_exceptions.yaml is in a query set
        """
        missing = sorted(set(load_exceptions()) - set(read_query_sets()))
        self.assertEqual([], missing, "gone, remove from tests/live_query_exceptions.yaml")

    def test_robots_disallows(self):
        """
        a query that robots.txt disallows is not sent
        """
        get, calls = robots_answer(200, DATA_EUROPA_ROBOTS)
        with mock.patch.object(live.requests, "get", get):
            not_sent, _ = check_robots("https://data.europa.eu/sparql", SELECT, {})
        self.assertEqual(["https://data.europa.eu/robots.txt"], calls)
        self.assertIn("disallows", not_sent)
        record, fake = self.run_fake(SELECT, not_sent=not_sent)
        self.assertEqual(("notTested", None, []), (record["state"], record.get("passed"), fake.calls))

    def test_crawl_delay(self):
        """
        an allowed query waits for the host's Crawl-delay, and robots.txt is read once per host
        """
        get, calls = robots_answer(200, DBLP_ROBOTS)
        robots = {}
        with mock.patch.object(live.requests, "get", get):
            first = check_robots("https://sparql.dblp.org/sparql", SELECT, robots)
            second = check_robots("https://sparql.dblp.org/sparql", SELECT + " LIMIT 1", robots)
        self.assertEqual([(None, 10.0), (None, 10.0)], [first, second])
        self.assertEqual(1, len(calls))

    def test_robots_fetch_errors(self):
        """
        RFC 9309: a 4xx answer for robots.txt allows everything, a 5xx answer or none disallows everything
        """
        for status, allowed in ((404, True), (503, False), (requests.ConnectionError("down"), False)):
            get, _ = robots_answer(status)
            with mock.patch.object(live.requests, "get", get):
                not_sent, wait = check_robots(ENDPOINT, SELECT, {})
            self.assertEqual((allowed, live.HOST_WAIT), (not_sent is None, wait), status)

    def test_unsent_queries(self):
        """
        a cause with send: false keeps its queries from being sent, other causes do not
        """
        text = (
            "full-export:\n  description: x\n  send: false\n  queries: [a]\nempty:\n  description: y\n  queries: [b]\n"
        )
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8") as yaml_file:
            yaml_file.write(text)
        try:
            self.assertEqual({"a": "full-export"}, unsent_queries(yaml_file.name))
            self.assertEqual({"a": "full-export", "b": "empty"}, load_exceptions(yaml_file.name))
        finally:
            os.remove(yaml_file.name)
