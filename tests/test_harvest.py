import unittest

import yaml

from kgi_example_queries.harvest import harvest_source, harvest_wikitext, load_sources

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
        expected = {"d3.1": 29, "checklist-ladder": 13, "interop-monitor": 1}
        for source in load_sources():
            if source.get("format") != "pinned":
                continue
            path = f"query-sets/{source['namespace']}@{source['domain']}.yaml"
            with open(path, encoding="utf-8") as yaml_file:
                query_set = yaml.safe_load(yaml_file)
            self.assertEqual(expected[source["namespace"]], len(query_set["queries"]), path)
