import sys
import unittest

sys.path.insert(0, "scripts")

from extract_mardi_inventory import adjusted_queries, query_name  # noqa: E402

# the forms of MaRDI's module and template inventory files: a page heading,
# a numbered and an unnumbered query, the original before the adjusted version
MODULES = """== Module:One ==

=== SPARQL (source line 72) ===

==== Query as sent to Blazegraph ====

```sparql
SELECT ?a WHERE { ?a wdt:P31 ?b }
```

==== Adjusted SPARQL (runs on Blazegraph and QLever) ====

Changes:

- declared missing prefixes `wdt` (QLever has no built-in prefixes)

```sparql
PREFIX wdt: <https://portal.mardi4nfdi.de/prop/direct/>
SELECT ?a WHERE { ?a wdt:P31 ?b }
```

== Module:Two ==

=== SPARQL #2 (source line 141) ===

==== Adjusted SPARQL (runs on Blazegraph and QLever) ====

Changes:

- no change needed — already portable

```sparql
ASK { ?a ?b ?c }
```
"""

# the form of live_sparql_inventory.md: no page heading, and a result heading
# between the query's heading and its adjusted version
LIVE = """## The one that matters: `MediaWiki:Common.js`

=== The query, as `buildQuery()` assembles it ===

```sparql
SELECT ?item WHERE { ?item ?p ?o }
```

=== Result: the query as it stands today ===

=== Adjusted query (runs on Blazegraph and QLever) ===

Changes:

- removed `SERVICE wikibase:label`
- declared missing prefixes `rdfs`

```sparql
SELECT ?item
WHERE { ?item ?p ?o }
```

```js
function buildQuery() {}
```
"""


class TestExtractMardiInventory(unittest.TestCase):
    """
    Test the parser of MaRDI's inventory files, offline
    """

    def test_modules(self):
        """
        test that only the adjusted version of each query is read, with its page, heading and changes
        """
        queries = list(adjusted_queries(MODULES))
        self.assertEqual(2, len(queries))
        page, heading, changes, sparql = queries[0]
        self.assertEqual(("Module:One", "SPARQL (source line 72)"), (page, heading))
        self.assertEqual(["declared missing prefixes `wdt` (QLever has no built-in prefixes)"], changes)
        self.assertEqual(
            "PREFIX wdt: <https://portal.mardi4nfdi.de/prop/direct/>\nSELECT ?a WHERE { ?a wdt:P31 ?b }", sparql
        )
        self.assertEqual("Module:One", query_name(page, heading))
        page, heading, changes, sparql = queries[1]
        self.assertEqual("Module:Two#2", query_name(page, heading))
        self.assertEqual("ASK { ?a ?b ?c }", sparql)

    def test_live(self):
        """
        test that the query of MediaWiki:Common.js is named by its own heading, not by a result heading
        """
        queries = list(adjusted_queries(LIVE))
        self.assertEqual(1, len(queries))
        page, heading, changes, sparql = queries[0]
        self.assertEqual("MediaWiki:Common.js", query_name(page, heading))
        self.assertEqual("The query, as `buildQuery()` assembles it", heading)
        self.assertEqual(["removed `SERVICE wikibase:label`", "declared missing prefixes `rdfs`"], changes)
        self.assertEqual("SELECT ?item\nWHERE { ?item ?p ?o }", sparql)
