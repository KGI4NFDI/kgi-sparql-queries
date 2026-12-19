import json
import unittest
from unittest import mock

import yaml
from snapquery.snapquery_core import NamedQuerySet

from kgi_example_queries.harvest import harvest, harvest_source, harvest_wikitext, json_value, load_sources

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
        expected = {"d3.1": 29, "checklist-ladder": 13, "interop-monitor": 1, "sparql-inventory": 81}
        for source in load_sources():
            if source.get("format") != "pinned":
                continue
            path = f"query-sets/{source['namespace']}@{source['domain']}.yaml"
            with open(path, encoding="utf-8") as yaml_file:
                query_set = yaml.safe_load(yaml_file)
            self.assertEqual(expected[source["namespace"]], len(query_set["queries"]), path)
