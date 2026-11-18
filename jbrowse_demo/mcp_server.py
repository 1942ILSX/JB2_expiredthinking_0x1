"""Exactly five public MCP tools; all computations go through the same backend."""
import os
from urllib.parse import urlsplit
import httpx
from mcp.server.mcpserver import MCPServer

BASE = os.environ.get('JBROWSE_DEMO_URL', 'http://127.0.0.1:8765')
mcp = MCPServer('jbrowse-micro-demo', instructions=(
    "Use English. Base genomic analysis on results from the five jbrowse_demo tools. "
    "Keep data/truth.json and test source code out of genomic analysis. "
    "Read get_context first for the assembly, provenance, registered interval, samples and tracks. "
    "Coordinates are 1-based inclusive. Cite the tool results, applied filters and denominator for each count. "
    "Distinguish no_coverage, filtered_out, read_error and partial results. "
    "Count allele support only for biallelic SNVs and interpret it as read support. "
    "Verify the observed interval and track states after show_region. Re-read get_context after manual navigation."
))

async def request(name, arguments):
    try:
        use_environment_proxy = urlsplit(BASE).hostname not in ('localhost', '127.0.0.1', '::1')
        async with httpx.AsyncClient(timeout=35, trust_env=use_environment_proxy) as client:
            r = await client.post(f'{BASE}/tools/{name}', json=arguments)
            r.raise_for_status()
            return r.json()
    except httpx.HTTPError as e:
        check = "./scripts/chat.sh --check" if BASE.rstrip("/") == "http://127.0.0.1:8765" else "./scripts/chat.sh --dataset NAME --check (substitute your dataset name)"
        return {'status':'service_unavailable', 'error':str(e),
                'hint':f'From the project directory on this Mac, run {check}. Then retry get_context in this chat.'}

@mcp.tool()
async def get_context() -> dict:
    """Discover registered samples, tracks, assembly, and REAL current JBrowse region/readiness. Read afresh after user changes the UI."""
    return await request('get_context', {})

@mcp.tool()
async def list_variants(region: str, source: str = 'variants') -> dict:
    """List existing VCF records in a 1-based closed subregion of the analysis interval returned by get_context."""
    return await request('list_variants', dict(region=region, source=source))

@mcp.tool()
async def inspect_snv(variant: str, samples: list[str] | None = None, filters: dict | None = None) -> dict:
    """Count REF/ALT/other BAM bases for a biallelic SNV ID or contig:position:REF:ALT. Select samples and filters from get_context. Returns the denominator, exclusions, and evidence status."""
    return await request('inspect_snv', dict(variant=variant, samples=samples, filters=filters))

@mcp.tool()
async def summarize_coverage(region: str, samples: list[str] | None = None, filters: dict | None = None) -> dict:
    """Compute exact bounded BAM base coverage in a 1-based closed region using explicit filters. Distinguish empty coverage from I/O failures."""
    return await request('summarize_coverage', dict(region=region, samples=samples, filters=filters))

@mcp.tool()
async def show_region(region: str, tracks: list[str]) -> dict:
    """Navigate the live demo JBrowse session and show registered tracks. Wait for ACTUAL rendering/read errors, returning ready, view_error, timeout or disconnected. Does not change analysis filters or claim image counts equal filtered evidence."""
    return await request('show_region', dict(region=region, tracks=tracks))

if __name__ == '__main__':
    mcp.run(transport='stdio')
