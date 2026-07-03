"""CLI entry point: describe a trip, get a markdown itinerary."""

from __future__ import annotations

import sys

from dotenv import load_dotenv

from trip_graph.graph import build_graph


def main() -> None:
    load_dotenv()  # read .env into the environment before any client is built

    # Trip text can come as CLI args, else we prompt for it.
    if len(sys.argv) > 1:
        request = " ".join(sys.argv[1:])
    else:
        request = input("Describe your trip: ").strip()

    if not request:
        print("No trip description given.", file=sys.stderr)
        raise SystemExit(1)

    graph = build_graph()
    result = graph.invoke({"raw_request": request})
    print(result["final_markdown"])


if __name__ == "__main__":
    main()
