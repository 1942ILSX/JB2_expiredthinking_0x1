#!/usr/bin/env python3
"""CLI MCP client, uses real stdio protocol (not direct Python calls)."""
import asyncio
import json
import os
import sys
from pathlib import Path
from mcp import Client, StdioServerParameters
ROOT = Path(__file__).resolve().parents[1]
DEMO_TOOLS = {"get_context", "list_variants", "inspect_snv", "summarize_coverage", "show_region"}


async def check_connection(client):
    tools = await client.list_tools()
    if {tool.name for tool in tools.tools} != DEMO_TOOLS:
        sys.exit("MCP check failed: unexpected tool inventory.")
    result = await client.call_tool("get_context", {}, read_timeout_seconds=10)
    if result.is_error:
        sys.exit(f"MCP get_context failed: {result.content}")
    context = result.structured_content
    if context is None:
        context = json.loads(result.content[0].text)
    if "catalog" not in context or "view" not in context:
        sys.exit(f"MCP get_context failed: {context.get('error', context)}")
    samples = ", ".join(sample["id"] for sample in context["catalog"]["samples"])
    print(f"MCP ready. Five tools available. Registered samples: {samples}.")
    view = context["view"]
    if view["connected"]:
        observed = view["observed"]
        tracks = ", ".join(f"{t['id']} ({t['status']})" for t in observed["tracks"])
        print(f"JBrowse Desktop connected. Region: {observed['region']}. Tracks: {tracks}.")
    else:
        dataset = os.environ.get("JBROWSE_DATASET")
        session = Path(dataset) / "session.jbrowse" if dataset else "the matching .jbrowse session"
        print(f"JBrowse Desktop disconnected. To enable live navigation, open {session} in the app.")

async def main():
    env = {"JBROWSE_DEMO_URL": os.environ["JBROWSE_DEMO_URL"]} if "JBROWSE_DEMO_URL" in os.environ else None
    params=StdioServerParameters(command=str(ROOT/'.venv/bin/python'), args=['-m','jbrowse_demo.mcp_server'], cwd=str(ROOT), env=env)
    async with Client(params) as client:
        if sys.argv[1:] == ["--check"]:
            await check_connection(client)
        elif len(sys.argv)<2 or sys.argv[1]=='--list':
            result=await client.list_tools()
            print(result.model_dump_json(indent=2))
        else:
            args=json.loads(sys.argv[2]) if len(sys.argv)>2 else {}
            result=await client.call_tool(sys.argv[1],args)
            if result.structured_content is not None:
                print(json.dumps(result.structured_content, indent=2))
            else:
                texts=[x.text for x in result.content if getattr(x,'type',None)=='text']
                print('\n'.join(texts))
if __name__=='__main__': asyncio.run(main())
