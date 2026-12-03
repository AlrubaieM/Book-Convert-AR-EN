# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=2.3,<3"]
# ///
"""Used by steps/9-check-search.py --mcp: start vault_mcp.py over stdio as an MCP client would, list
its tools and call each read-only tool once. Exit code 1 if a call fails. Not a step itself."""

import asyncio
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

CALLS = [
    ("vault_list_books", {}),
    ("vault_book_info", {"book": "1"}),
    ("vault_toc", {"book": "1", "depth": 1}),
    ("vault_search", {"query": "التعويض", "limit": 2}),
    ("vault_read", {"book": "1", "lines": "1-3"}),
    ("vault_cite", {"book": "1", "lines": "1"}),
    ("vault_articles", {"limit": 3}),
    ("vault_topics", {"query": "التعويض", "limit": 2}),
    ("vault_sql", {"query": "SELECT count(*) AS books FROM books"}),
    ("vault_instructions", {}),
]


async def main(server: str) -> int:
    from pathlib import Path
    if (Path(server).parent / "vectors.db").is_file():  # meaning search is set up: call it too
        CALLS.append(("vault_semantic_search", {"question": "Is moral damage compensated?", "k": 3}))
    params = StdioServerParameters(command="uv", args=["run", "--script", server])
    failures = 0
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            tools = (await session.list_tools()).tools
            print(f"  server {init.server_info.name}: {len(tools)} tools, all read-only: "
                  f"{all(t.annotations and t.annotations.read_only_hint for t in tools)}")
            for name, arguments in CALLS:
                result = await session.call_tool(name, arguments)
                ok = not result.is_error
                failures += not ok
                text = result.content[0].text if result.content else ""
                print(f"  {'OK  ' if ok else 'FAIL'} {name}" + ("" if ok else f": {text[:200]}"))
            refused = await session.call_tool("vault_sql", {"query": "DELETE FROM books"})
            print(f"  {'OK  ' if refused.is_error else 'FAIL'} vault_sql refuses to write")
            failures += not refused.is_error
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1])))
