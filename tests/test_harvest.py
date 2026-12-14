import unittest
from unittest import mock
from urllib.parse import quote

import yaml

from kgi_example_queries.harvest import (
    follow_short_link,
    harvest_links,
    harvest_source,
    harvest_wikitext,
    load_sources,
    query_of_link,
)

WIKITEXT = """
== Cats ==
All the cats.
{{SPARQL|query=SELECT ?item WHERE { ?item wdt:P31 wd:Q146. } }}
"""

HTML = """
<h2 id="examples">Example queries</h2>
<p>Example 1: all triples.</p>
<pre><code>SELECT * WHERE { ?s ?p ?o }</code></pre>
<p>Example 2: all subjects.</p>
<textarea>SELECT ?s WHERE { ?s ?p &lt;http://example.org/o&gt; }</textarea>
<pre>ex: &lt;http://example.org/&gt;</pre>
<h2>Counting</h2>
<pre>SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }</pre>
"""

SOURCE = {
    "id": "X1",
    "name": "Example",
    "namespace": "example",
    "domain": "example.org",
    "graph": "example",
    "url": "https://example.org/doc",
}

# the link forms of FactGrid:Sample_queries, InteractOA and the Culture Knowledge Graph (#6)
LINKS = """
<h1 id="firstHeading">Sample queries</h1>
<figure><a href="/wiki/File:Map.png"><img src="map.png"></a>
<figcaption><a href="https://query.example.org/#SELECT%20%3Fs%20WHERE%20%7B%20%3Fs%20%3Fp%20%3Fo%20%7D">Map of things</a>
</figcaption></figure>
<h2><span class="mw-headline" id="People">People</span></h2>
<ul>
<li>All people with their <b>names</b>. <a href="https://query.example.org/embed.html#SELECT%20%3Fp%20WHERE%20%7B%20%3Fp%20a%20%3APerson%20%7D">Table</a></li>
<li><a href="https://query.example.org/#SELECT%20%3Fs%20WHERE%20%7B%20%3Fs%20%3Fp%20%3Fo%20%7D">The same query again</a></li>
<li><a href="https://short.example/abc">Places by name</a> / <a href="https://short.example/def">Places by date</a></li>
<li><a href="https://short.example/gone">A dead short link</a></li>
<li><a href="https://short.example/ghi">https://short.example/ghi</a> how to ask for authors</li>
</ul>
<h2><span class="mw-headline" id="Other_forms">Other forms</span></h2>
<p><a href="https://sparql.example.org/?query=ASK+%7B+%3Fs+%3Fp+%3Fo+%7D">Try it</a></p>
<p><a href="https://yasgui.example.org/#query=DESCRIBE+%3Fs+WHERE+%7B+%3Fs+%3Fp+%3Fo+%7D&endpoint=x">Describe all the things</a></p>
<p><a href="https://query.example.org/sparql">the endpoint</a> and <a href="https://example.org/#top">the top</a></p>
"""

REDIRECTS = {
    "https://short.example/abc": "https://query.example.org/index.html#SELECT%20%3Fplace%20WHERE%20%7B%20%3Fplace%20%3Aname%20%3Fn%20%7D",
    "https://short.example/def": "https://query.example.org/#SELECT%20%3Fplace%20WHERE%20%7B%20%3Fplace%20%3Adate%20%3Fd%20%7D",
    "https://short.example/gone": "https://short.example/gone",
    "https://short.example/ghi": "https://query.example.org/#SELECT%20%3Fa%20WHERE%20%7B%20%3Fa%20%3Aauthor%20%3Fw%20%7D",
}

LINK_SOURCE = dict(SOURCE, format="links", short_links=["short.example"])

# the form of data.europa.eu's SPARQL page: each heading links to the query UI
# with the query, a comment line in it, as the query parameter of the fragment,
# and the same query follows as code in a table cell
HEADING_QUERY = "SELECT ?d WHERE {\n?d a dcat:Dataset; #all datasets\ndct:title ?t }"
HEADING_LINKS = f"""
<h2>Sample SPARQL Queries</h2>
<h3><a href="https://data.example.org/data/sparql?locale=en#query={quote(HEADING_QUERY, safe='')}&amp;endpoint=https%3A%2F%2Fdata.example.org%2Fsparql&amp;tabTitle=Query">Get all datasets with their titles</a></h3>
<p>This query retrieves all datasets.</p>
<table><tr><td><code>{HEADING_QUERY}</code></td></tr></table>
"""


class TestHarvest(unittest.TestCase):
    """
    Test the harvest, offline
    """

    def test_sources(self):
        """
        test that the shipped manifest loads
        """
        sources = load_sources()
        self.assertTrue(len(sources) > 0)
        for source in sources:
            self.assertTrue(source["url"].startswith("https://"), source["id"])
            # a source for every KG (graph: various) may have no endpoint
            if source["graph"] != "various" or "endpoint" in source:
                self.assertTrue(source["endpoint"].startswith("https://"), source["id"])

    def test_harvest_wikitext(self):
        """
        test that a page becomes a snapquery named query set
        """
        source = load_sources()[0]
        query_set = harvest_wikitext(source, WIKITEXT)
        self.assertEqual(1, len(query_set))
        query = query_set.queries[0]
        self.assertEqual("Cats", query.name)
        self.assertEqual("cats--examples@wikidata.org", query.query_id)
        self.assertIn("wd:Q146", query.sparql)

    def test_harvest_html(self):
        """
        test that an HTML page becomes a snapquery named query set
        """
        query_set = harvest_source(SOURCE, HTML)
        names = [query.name for query in query_set.queries]
        self.assertEqual(["Example queries 1", "Example queries 2", "Counting"], names)
        self.assertEqual("SELECT ?s WHERE { ?s ?p <http://example.org/o> }", query_set.queries[1].sparql)
        self.assertEqual("example-queries-2--example@example.org", query_set.queries[1].query_id)
        self.assertEqual("https://example.org/doc#examples", query_set.queries[0].url)
        self.assertEqual("https://example.org/doc", query_set.queries[2].url)

    def test_query_of_link(self):
        """
        test that a query is read from the fragment, the query parameter or the
        query parameter of the fragment, and that other links carry none
        """
        self.assertEqual(
            "SELECT * { ?s ?p ?o }", query_of_link("https://q.example/#SELECT%20*%20%7B%20%3Fs%20%3Fp%20%3Fo%20%7D")
        )
        self.assertEqual("ASK { ?s ?p ?o }", query_of_link("https://q.example/sparql?query=ASK+%7B+%3Fs+%3Fp+%3Fo+%7D"))
        self.assertEqual("ASK { 1+1 }", query_of_link("https://q.example/#query=ASK%20%7B%201%2B1%20%7D&endpoint=x"))
        self.assertIsNone(query_of_link("https://q.example/sparql"))
        self.assertIsNone(query_of_link("https://q.example/wiki/Page#Section"))

    def test_harvest_links(self):
        """
        test that the query links of a page become a named query set: direct,
        embed and short links, each query once, named by link text, list item
        or heading
        """
        query_set = harvest_links(LINK_SOURCE, LINKS, resolve=REDIRECTS.get)
        names = [query.name for query in query_set.queries]
        expected = [
            "Map of things",
            "All people with their names. Table",
            "Places by name",
            "Places by date",
            "how to ask for authors",
            "Other forms",
            "Describe all the things",
        ]
        self.assertEqual(expected, names)
        queries = {query.name: query for query in query_set.queries}
        self.assertEqual("SELECT ?p WHERE { ?p a :Person }", queries["All people with their names. Table"].sparql)
        self.assertEqual("SELECT ?place WHERE { ?place :name ?n }", queries["Places by name"].sparql)
        self.assertEqual("ASK { ?s ?p ?o }", queries["Other forms"].sparql)
        self.assertEqual("DESCRIBE ?s WHERE { ?s ?p ?o }", queries["Describe all the things"].sparql)
        self.assertEqual("https://example.org/doc", queries["Map of things"].url)
        self.assertEqual("https://example.org/doc#People", queries["Places by date"].url)
        self.assertEqual("places-by-date--example@example.org", queries["Places by date"].query_id)

    def test_harvest_links_in_headings(self):
        """
        test that a query link in a heading is named by its text, that the
        line break after a comment survives, and that the code block repeating
        the query is not read
        """
        query_set = harvest_links(LINK_SOURCE, HEADING_LINKS)
        self.assertEqual(["Get all datasets with their titles"], [query.name for query in query_set.queries])
        self.assertEqual(HEADING_QUERY, query_set.queries[0].sparql)

    def test_harvest_links_format(self):
        """
        test that format: links selects the link reader
        """
        with mock.patch("kgi_example_queries.harvest.follow_short_link", side_effect=lambda url, hosts: REDIRECTS[url]):
            query_set = harvest_source(LINK_SOURCE, LINKS)
        self.assertEqual(7, len(query_set))

    def test_follow_short_link(self):
        """
        test that a short link is followed while it redirects within the
        short-link hosts, and that the address it ends at is not requested
        """
        responses = {
            "https://short.example/abc": mock.Mock(headers={"Location": "/abc2"}),
            "https://short.example/abc2": mock.Mock(headers={"Location": "https://query.example.org/#SELECT"}),
        }
        with mock.patch(
            "kgi_example_queries.harvest.requests.get", side_effect=lambda url, **kwargs: responses[url]
        ) as get:
            url = follow_short_link("https://short.example/abc", ["short.example"])
        self.assertEqual("https://query.example.org/#SELECT", url)
        self.assertEqual(2, get.call_count)
        self.assertFalse(get.call_args.kwargs["allow_redirects"])

    def test_pinned_sources(self):
        """
        test that the committed query sets of the pinned sources are complete
        """
        expected = {"d3.1": 29, "checklist-ladder": 13, "interop-monitor": 1}
        for source in load_sources():
            if source.get("format") != "pinned":
                continue
            path = f"query-sets/{source['namespace']}@{source['domain']}.yaml"
            with open(path, encoding="utf-8") as yaml_file:
                query_set = yaml.safe_load(yaml_file)
            self.assertEqual(expected[source["namespace"]], len(query_set["queries"]), path)
