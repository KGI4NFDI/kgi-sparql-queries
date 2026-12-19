import json
import unittest
from unittest import mock
from urllib.parse import quote

import yaml
from snapquery.snapquery_core import NamedQuerySet

from kgi_example_queries.harvest import (
    follow_short_link,
    harvest,
    harvest_links,
    harvest_source,
    harvest_wikitext,
    json_value,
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

# a page of several sections, of which the source takes only the one with id locate
PARTNER_HTML = """
<h1 id="partner">Partner KG</h1>
<h2 id="query-interfaces">Query interfaces</h2>
<pre>curl --data-urlencode 'query=SELECT * WHERE { ?s ?p ?o }' https://partner.example.org/sparql</pre>
<h2 id="locate">Locate it</h2>
<pre>SELECT ?dataset WHERE { ?dataset a &lt;http://example.org/Dataset&gt; }</pre>
<h3>Counting</h3>
<pre>SELECT ?g WHERE { GRAPH ?g { } }</pre>
<h2 id="competency-questions">Competency questions</h2>
<h3 id="cq1">CQ1</h3>
<pre>SELECT ?material WHERE { ?material a &lt;http://example.org/Material&gt; }</pre>
"""

# the shape of ORKG's Strapi API, https://orkg.org/strapi/api/sparql-examples/
JSON = """
{"data": [
  {"id": 1, "title": "Comparisons", "content": "# Comparisons\\nSELECT ?c WHERE { ?c a orkgc:Comparison }\\n",
   "description": "Get the list of comparisons"},
  {"id": 2, "title": "Shapes", "content": "CONSTRUCT { ?s ?p ?o } WHERE { ?s ?p ?o }", "description": null}
 ],
 "meta": {"pagination": {"page": 1, "pageSize": 100, "pageCount": 1, "total": 2}}}
"""

# a Docusaurus code block, as on UnHide's sample queries page: one div per line,
# each ending with a br, and an anchor link holding a zero-width space in the heading
DOCUSAURUS = """
<h4 class="anchor" id="list-software">List Software.<a class="hash-link" href="#list-software">\u200b</a></h4>
<pre class="prism-code language-sparql"><code class="codeBlockLines">\
<div class="token-line"><span class="token plain">SELECT ?software</span><br/></div>\
<div class="token-line"><span class="token plain">WHERE {</span><br/></div>\
<div class="token-line"><span class="token plain" style="display:inline-block"></span><br/></div>\
<div class="token-line"><span class="token plain">  ?software a &lt;https://schema.org/SoftwareSourceCode&gt; .</span><br/></div>\
<div class="token-line"><span class="token plain">}</span><br/></div>\
</code></pre>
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
        self.assertEqual("text/html", get.call_args.kwargs["headers"]["Accept"])

    def test_follow_short_link_path(self):
        """
        test that a short_links entry with a path, as nfdi4culture.de/go/,
        covers only the addresses under it: the page a short link redirects
        to on the same host is not requested
        """
        target = "https://kg.example/sparql-ui#query=ASK%20%7B%7D"
        with mock.patch(
            "kgi_example_queries.harvest.requests.get", return_value=mock.Mock(headers={"Location": target})
        ) as get:
            self.assertEqual(target, follow_short_link("https://kg.example/go/ask", ["kg.example/go/"]))
            self.assertEqual(
                "https://kg.example/about", follow_short_link("https://kg.example/about", ["kg.example/go/"])
            )
        self.assertEqual(["https://kg.example/go/ask"], [call.args[0] for call in get.call_args_list])

    def test_harvest_html_pages(self):
        """
        test that the pages of a source become one query set, taking only
        the listed sections of a page, and that a heading shared across the
        pages is numbered
        """
        source = dict(SOURCE)
        source["pages"] = [
            "https://example.org/doc",
            {"url": "https://example.org/partner", "sections": ["locate"]},
        ]
        pages = {"https://example.org/doc": HTML, "https://example.org/partner": PARTNER_HTML}
        query_set = harvest_source(source, pages)
        names = [query.name for query in query_set.queries]
        self.assertEqual(["Example queries 1", "Example queries 2", "Counting 1", "Locate it", "Counting 2"], names)
        self.assertEqual("https://example.org/partner#locate", query_set.queries[3].url)
        self.assertEqual("SELECT ?g WHERE { GRAPH ?g { } }", query_set.queries[4].sparql)

    def test_harvest_html_pages_fail(self):
        """
        test that a listed section id missing from its page, or a page
        without a query, fails the source, and that the harvest then writes
        nothing for it and returns exit code 1
        """
        source = dict(SOURCE)
        source["pages"] = [
            "https://example.org/doc",
            {"url": "https://example.org/partner", "sections": ["locate-it"]},
        ]
        pages = {"https://example.org/doc": "<h2>Empty</h2>", "https://example.org/partner": PARTNER_HTML}
        with self.assertRaises(ValueError) as context:
            harvest_source(source, pages)
        message = str(context.exception)
        self.assertIn("no query on https://example.org/doc", message)
        self.assertIn("no heading with id locate-it on https://example.org/partner", message)
        self.assertIn("no query on https://example.org/partner", message)
        with mock.patch("kgi_example_queries.harvest.load_sources", return_value=[source]):
            with mock.patch("kgi_example_queries.harvest.harvest_source", side_effect=ValueError("X1 Example: broken")):
                with mock.patch.object(NamedQuerySet, "save_to_yaml_file") as save:
                    self.assertEqual(1, harvest())
        save.assert_not_called()

    def test_harvest_json(self):
        """
        test that the examples of a JSON API become a snapquery named query set
        """
        source = dict(SOURCE, format="json", url="https://example.org/api/examples", page="https://example.org/sparql/")
        source["fields"] = {"items": "data", "title": "title", "description": "description", "sparql": "content"}
        query_set = harvest_source(source, JSON)
        names = [query.name for query in query_set.queries]
        self.assertEqual(["Comparisons", "Shapes"], names)
        self.assertEqual("# Comparisons\nSELECT ?c WHERE { ?c a orkgc:Comparison }", query_set.queries[0].sparql)
        self.assertEqual("Get the list of comparisons", query_set.queries[0].description)
        self.assertEqual("", query_set.queries[1].description)
        self.assertEqual("https://example.org/sparql/", query_set.queries[1].url)
        self.assertEqual("shapes--example@example.org", query_set.queries[1].query_id)
        self.assertEqual("Shapes", json_value({"attributes": {"title": "Shapes"}}, "attributes.title"))

    def test_harvest_json_checks(self):
        """
        test that the JSON reader numbers examples that share a title, skips a
        text that is no query, and fails on a changed API or a cut page
        """
        source = dict(SOURCE, format="json", url="https://example.org/api/examples")
        source["fields"] = {"items": "data", "total": "meta.total", "title": "title", "sparql": "content"}
        ask = "ASK { ?s ?p ?o }"
        items = [{"title": "Same", "content": ask}, {"title": "Same", "content": ask}, {"content": ask}]
        items.append({"title": "Note", "content": "see the manual"})
        text = json.dumps({"data": items, "meta": {"total": 4}})
        names = [query.name for query in harvest_source(source, text).queries]
        self.assertEqual(["Same 1", "Same 2", "Example"], names)
        with self.assertRaises(ValueError):
            harvest_source(source, json.dumps({"data": items, "meta": {"total": 5}}))
        with self.assertRaises(ValueError):
            harvest_source(source, '{"error": "moved"}')

    def test_harvest_html_line_breaks(self):
        """
        test that a br in a code block is a line break and that a heading's
        anchor link adds nothing to the name
        """
        query_set = harvest_source(SOURCE, DOCUSAURUS)
        self.assertEqual(1, len(query_set))
        query = query_set.queries[0]
        self.assertEqual("List Software.", query.name)
        expected = "SELECT ?software\nWHERE {\n\n  ?software a <https://schema.org/SoftwareSourceCode> .\n}"
        self.assertEqual(expected, query.sparql)
        self.assertEqual("https://example.org/doc#list-software", query.url)

    def test_pinned_sources(self):
        """
        test that the committed query sets of the pinned sources are complete
        """
        expected = {"D31": 29, "LADDER": 13, "MONITOR": 1, "KGR28-INVENTORY": 81, "KGR77": 10}
        for source in load_sources():
            if source.get("format") != "pinned":
                continue
            path = f"query-sets/{source['namespace']}@{source['domain']}.yaml"
            with open(path, encoding="utf-8") as yaml_file:
                query_set = yaml.safe_load(yaml_file)
            self.assertEqual(expected[source["id"]], len(query_set["queries"]), path)
