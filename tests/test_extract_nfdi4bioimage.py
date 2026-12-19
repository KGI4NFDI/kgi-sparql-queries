import sys
import unittest

sys.path.insert(0, "scripts")

from extract_nfdi4bioimage import extract_queries, to_query_set  # noqa: E402

ORG = """#+property: header-args :noweb yes
* Graphs and queries
#+begin_src sparql :noweb-ref prefixes
  PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
#+end_src
** Example queries
*** Labels
#+begin_src sparql
  <<prefixes>>
  select ?s ?label where {
    ?s rdfs:label ?label .
  }
#+end_src

#+RESULTS:
| s | label |
*** Counts
#+begin_src sparql
  select (count(*) as ?n) where { ?s ?p ?o }
#+end_src
#+begin_src sparql
  ,#+ an escaped line
  ask { ?s ?p ?o }
#+end_src
#+begin_src sparql
  service <https://example.org/sparql> { ?s ?p ?o }
#+end_src
#+begin_src python
  print("select * where { ?s ?p ?o }")
#+end_src
* Updates
#+begin_src sparql :noweb-ref prefixes
  prefix ex: <http://example.org/>
#+end_src
#+begin_src sparql
  select * where { ?s ex:p ?o }
#+end_src
"""


class TestExtractNfdi4bioimage(unittest.TestCase):
    """
    Test the copy of the NFDI4BIOIMAGE example queries from Org mode, offline
    """

    def test_extract_queries(self):
        """
        test that the query blocks of the section are read as Org Babel runs them
        """
        queries = extract_queries(ORG)
        self.assertEqual(["Labels", "Counts", "Counts"], [query["title"] for query in queries])
        self.assertEqual(
            "PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\n"
            "prefix ex: <http://example.org/>\n"
            "select ?s ?label where {\n"
            "  ?s rdfs:label ?label .\n"
            "}",
            queries[0]["sparql"],
        )
        self.assertEqual(8, queries[0]["line"])
        self.assertEqual("#+ an escaped line\nask { ?s ?p ?o }", queries[2]["sparql"])

    def test_to_query_set(self):
        """
        test that shared headings are numbered and the url points to the line
        """
        query_set = to_query_set(extract_queries(ORG))
        self.assertEqual(["Labels", "Counts 1", "Counts 2"], [query.name for query in query_set.queries])
        self.assertEqual("labels--examples@kg.nfdi4bioimage.de", query_set.queries[0].query_id)
        self.assertTrue(query_set.queries[0].url.endswith("/README.org?plain=1#L8"))
