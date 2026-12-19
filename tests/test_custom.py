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
