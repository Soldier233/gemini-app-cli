#!/usr/bin/env python3
"""Print the accessibility tree of the Gemini app.

Handy while developing: `python3 tools/axdump.py --depth 6`.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from geminicli import ax
from geminicli.gemini import GeminiApp


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--depth", type=int, default=12)
    parser.add_argument("--role", help="only show elements with this role")
    parser.add_argument("--identifier", help="only show elements matching this id")
    args = parser.parse_args()

    if not ax.is_trusted():
        print("Accessibility permission missing. Run: gcli doctor", file=sys.stderr)
        return 2

    app = GeminiApp()
    root = app.window()
    for depth, el in ax.walk(root, 0, args.depth):
        if args.role and el.role != args.role:
            continue
        if args.identifier and args.identifier not in (el.identifier or ""):
            continue
        bits = [f"{'  ' * depth}{el.role}"]
        if el.identifier:
            bits.append(f"id={el.identifier}")
        if el.description:
            bits.append(f"desc={el.description[:50]!r}")
        if el.title:
            bits.append(f"title={el.title[:50]!r}")
        value = el.value
        if value:
            bits.append(f"value={value[:60]!r}")
        if el.action_names():
            bits.append(f"actions={el.action_names()}")
        print(" ".join(bits))
    return 0


if __name__ == "__main__":
    sys.exit(main())
