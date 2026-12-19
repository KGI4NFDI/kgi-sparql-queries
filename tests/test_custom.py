import unittest
from unittest import mock

from kgi_example_queries.harvest import HarvestError, harvest, harvest_source

# FactGrid:Sample_queries in small: a direct link, a short link, a code block
# that repeats a linked query with other whitespace, and a code block alone
FACTGRID = """
<h2><span class="mw-headline" id="People">People</span></h2>
<ul>
<li>All people. <a href="https://database.factgrid.de/query/#SELECT%20%3Fp%20WHERE%20%7B%20%3Fp%20wdt%3AP2%20wd%3AQ7%20%7D">Table</a></li>
<li><a href="https://tinyurl.com/abc">All places of residence</a></li>
</ul>
<h3><span class="mw-headline" id="Try">Places, tried</span></h3>
<pre>SELECT ?place
WHERE { ?place wdt:P2 wd:Q8 }</pre>
<h3><span class="mw-headline" id="Popular">Get popular items</span></h3>
<pre>SELECT ?item (COUNT(?s) AS ?n) WHERE { ?s ?p ?item } GROUP BY ?item</pre>
"""

SOURCE = {
    "id": "KGR16",
    "name": "FactGrid",
    "namespace": "examples",
    "domain": "database.factgrid.de",
    "graph": "factgrid",
    "format": "harvest_factgrid",
    "short_links": ["tinyurl.com"],
    "url": "https://database.factgrid.de/wiki/FactGrid:Sample_queries",
}


# the Linked Stage Graph's about page in small: a heading that is not an example,
# and an example whose code block lacks its prefix and closing brace, while its
# Query Demo link, form-encoded with CRLF line ends, holds the whole query
LINKED_STAGE_GRAPH = """
<h4>Linked Stage Graph Viewer</h4>
<p><a href="/#Viewer">Demo</a></p>
<pre><code>PREFIX schema: &lt;http://schema.org/&gt;</code></pre>
<h4>Example Query 1: Query Linked Stage Graph</h4>
<p>Select the genres. <br>
(<a href="https://slod.fiz-karlsruhe.de/sparql?default-graph-uri=&query=PREFIX+schema%3A+%3Chttp%3A%2F%2Fschema.org%2F%3E%0D%0A%0D%0ASELECT+%3Fr+WHERE+%7B%0D%0A%3Fr+schema%3Agenre+%3Fg+.%0D%0A%7D&format=text%2Fhtml">Query Demo</a>)</p>
<pre><code>
    SELECT ?r WHERE {
    ?r schema:genre ?g .
</code></pre>
"""

LINKED_STAGE_GRAPH_SOURCE = {
    "id": "KGR23",
    "name": "Linked Stage Graph",
    "namespace": "examples",
    "domain": "slod.fiz-karlsruhe.de",
    "graph": "linked-stage-graph",
    "format": "harvest_linked_stage_graph",
    "url": "https://slod.fiz-karlsruhe.de/about",
}


def redirect(location: str) -> mock.Mock:
    """
    a short-link host's answer that redirects to location
    """
    return mock.Mock(status_code=301, is_redirect=True, headers={"Location": location})


class TestCustom(unittest.TestCase):
    """
    Test the source-specific harvest functions of custom.py, offline
    """

    def test_harvest_factgrid(self):
        """
        test that FactGrid's linked queries come first, and that a code block
        is added unless a link carries the same query up to whitespace
        """
        answer = redirect(
            "https://database.factgrid.de/query/#SELECT%20%3Fplace%20WHERE%20%7B%20%3Fplace%20wdt%3AP2%20wd%3AQ8%20%7D"
        )
        with mock.patch("requests.get", return_value=answer) as get:
            query_set = harvest_source(SOURCE, FACTGRID)
        # one request, to the short link only, not to the query link it redirects to
        get.assert_called_once()
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        names = [query.name for query in query_set.queries]
        self.assertEqual(["All people. Table", "All places of residence", "Get popular items"], names)
        self.assertEqual(
            "SELECT ?item (COUNT(?s) AS ?n) WHERE { ?s ?p ?item } GROUP BY ?item", query_set.queries[2].sparql
        )

    def test_harvest_factgrid_short_link_fails(self):
        """
        test that a FactGrid short link that does not redirect to a query
        fails the source instead of leaving its query out
        """
        answers = {
            "refused": mock.Mock(status_code=429, is_redirect=False, headers={}),
            "interstitial": mock.Mock(status_code=200, is_redirect=False, headers={}),
            "no query": redirect("https://database.factgrid.de/wiki/Main_Page"),
        }
        for case, answer in answers.items():
            with self.subTest(case), mock.patch("requests.get", return_value=answer):
                with self.assertRaises(HarvestError):
                    harvest_source(SOURCE, FACTGRID)

    def test_harvest_writes_nothing_for_a_failed_source(self):
        """
        test that the harvest writes no query set for a source whose short
        link fails, and ends with exit code 1
        """
        refused = mock.Mock(status_code=429, is_redirect=False, headers={})
        with (
            mock.patch("kgi_example_queries.harvest.load_sources", return_value=[SOURCE]),
            mock.patch("kgi_example_queries.custom.fetch", return_value=FACTGRID),
            mock.patch("requests.get", return_value=refused),
            mock.patch("snapquery.snapquery_core.NamedQuerySet.save_to_yaml_file") as save,
        ):
            exit_code = harvest()
        self.assertEqual(1, exit_code)
        save.assert_not_called()

    def test_harvest_linked_stage_graph(self):
        """
        test that each Linked Stage Graph example query comes from its Query
        Demo link, named by its heading, and not from its cut-off code block
        """
        query_set = harvest_source(LINKED_STAGE_GRAPH_SOURCE, LINKED_STAGE_GRAPH)
        self.assertEqual(["Example Query 1: Query Linked Stage Graph"], [query.name for query in query_set.queries])
        self.assertEqual(
            "PREFIX schema: <http://schema.org/>\n\nSELECT ?r WHERE {\n?r schema:genre ?g .\n}",
            query_set.queries[0].sparql,
        )

    def test_harvest_linked_stage_graph_fails_without_link(self):
        """
        test that an example heading without a Query Demo link fails the
        source instead of leaving its query out
        """
        html = LINKED_STAGE_GRAPH.replace(">Query Demo<", ">Demo<")
        with self.assertRaises(HarvestError):
            harvest_source(LINKED_STAGE_GRAPH_SOURCE, html)
