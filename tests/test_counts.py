import unittest

from kgi_example_queries.counts import counts_line


class TestCounts(unittest.TestCase):
    """
    Test the counts line of the README, offline
    """

    def test_readme_counts_match_query_sets(self):
        """
        test that the README shows the current counts of query-sets/;
        if not, run python -m kgi_example_queries.counts --write
        """
        with open("README.md", encoding="utf-8") as readme_file:
            readme = readme_file.read()
        self.assertIn(f"<!-- counts -->{counts_line()}<!-- /counts -->", readme)
