"""
Command line entry point
"""

import argparse
import sys
from typing import List, Optional

from kgi_example_queries.harvest import harvest
from kgi_example_queries.live import live


def main(argv: Optional[List[str]] = None) -> int:
    """
    command line entry point

    Args:
        argv: the command line arguments, sys.argv[1:] when None

    Returns:
        the process exit code
    """
    parser = argparse.ArgumentParser(prog="kgi-queries")
    parser.add_argument("command", choices=["harvest", "live"])
    parser.add_argument("--base", default="origin/main", help="live: the git revision to compare with")
    parser.add_argument("--out", default="live-queries.json", help="live: the JSON file for the records")
    args = parser.parse_args(argv)
    if args.command == "live":
        exit_code = live(args.base, args.out)
    else:
        exit_code = harvest()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
