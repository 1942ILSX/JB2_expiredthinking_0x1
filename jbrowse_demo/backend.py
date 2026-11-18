"""Shared evidence service and a live JBrowse Desktop bridge. Bind only loopback."""
import asyncio
import json
import os
import time
import uuid
from pathlib import Path
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles
from .evidence import EvidenceEngine
from .dataset import active_dataset

ROOT = Path(__file__).resolve().parents[1]
dataset = active_dataset()
engine = EvidenceEngine(dataset.data_dir, dataset)
allowed_origins = ['null', dataset.base_url, f'http://localhost:{dataset.port}']
app = FastAPI(title='JBrowse micro demo', version='0.1.0')
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost', 'testserver'])
app.add_middleware(CORSMiddleware, allow_origins=allowed_origins, allow_methods=['GET','POST'], allow_headers=['Content-Type'])

class Bridge:
    def __init__(self):
        self.state = None
        self.seen = 0.0
        self.command = None
        self.command_deadline = 0.0
        self.lock = asyncio.Lock()

    def context(self):
        age = time.monotonic() - self.seen
        return {'connected': self.state is not None and age < 5, 'age_seconds': round(age, 2) if self.state else None, 'observed': self.state, 'source': 'JBrowse Desktop live plugin'}

    async def show(self, region, tracks):
        # Validate the canonical region and registered track ids before enqueuing.
        contig, start, end = engine.parse_region(region)
        region = f'{contig}:{start+1}-{end}'
        if not tracks or not set(tracks) <= set(dataset.tracks):
            raise ValueError(f'tracks must be nonempty registered track IDs: {", ".join(dataset.tracks)}')
        async with self.lock:
            if not self.context()['connected']:
                return {'status': 'disconnected', 'message': f'Open {dataset.session_file} in JBrowse Desktop first.', 'view': self.context()}
            command_id = uuid.uuid4().hex
            self.command = {'id': command_id, 'region': region, 'tracks': tracks}
            self.command_deadline = time.monotonic() + 25
            ready_seen_at = None
            try:
                while time.monotonic() < self.command_deadline:
                    state = self.state or {}
                    if not self.context()['connected']:
                        return {'status':'disconnected', 'view':self.context()}
                    if state.get('command_id') == command_id:
                        actual = {t['id']: t for t in state.get('tracks', [])}
                        errors = state.get('errors', [])
                        if state.get('command_error') or errors or any(t.get('status') == 'error' for t in actual.values()):
                            return {'status': 'view_error', 'requested': self.command, 'view': self.context()}
                        covers_target = any(r.get('refName') == contig and r.get('start', dataset.length + 1) <= start+1 and r.get('end', -1) >= end-1 for r in state.get('regions', []))
                        all_ready = all(actual.get(t, {}).get('status') == 'ready' for t in tracks)
                        if covers_target and all_ready:
                            # Require two distinct live observations, not repeated reads of one cached state.
                            if ready_seen_at and ready_seen_at != state.get('observed_at'):
                                return {'status': 'ready', 'requested': self.command, 'view': self.context()}
                            ready_seen_at = state.get('observed_at')
                        else:
                            ready_seen_at = None
                    await asyncio.sleep(.15)
                return {'status':'timeout', 'requested':self.command, 'view':self.context()}
            finally:
                self.command = None

bridge = Bridge()

@app.middleware('http')
async def local_origin(request: Request, call_next):
    if request.method == 'POST' and request.headers.get('origin') not in (None, *allowed_origins):
        return JSONResponse({'error':'Only local demo clients may mutate this service'}, status_code=403)
    return await call_next(request)

@app.get('/health')
def health():
    return {'status':'ok', 'service':'jbrowse-micro-demo', 'pid':os.getpid(), 'bridge':bridge.context()['connected'],
            'dataset_path': str(dataset.directory) if dataset.directory else None}

@app.get('/bridge/catalog')
def bridge_catalog():
    return {'viewId': dataset.view_id, 'assembly': dataset.assembly, 'contig': dataset.contig,
            'length': dataset.length, 'tracks': dataset.tracks}

@app.get('/bridge/command')
def command():
    if time.monotonic() > bridge.command_deadline:
        return None
    return bridge.command

@app.post('/bridge/state')
async def state(payload: dict):
    if payload.get('demo_id') != 'jbrowse-agent-micro-demo' or payload.get('view_id') != dataset.view_id:
        raise HTTPException(400, 'Wrong demo or view')
    if not dataset.synthetic and payload.get('assembly') != dataset.assembly:
        raise HTTPException(400, 'Wrong assembly')
    bridge.state = payload
    bridge.seen = time.monotonic()
    return {'ok':True}

@app.post('/tools/{name}')
async def call_tool(name: str, arguments: dict):
    start = time.monotonic()
    try:
        if name == 'get_context':
            result = {'catalog':engine.get_catalog(), 'view':bridge.context()}
        elif name == 'show_region':
            result = await bridge.show(**arguments)
        elif name in ('list_variants', 'inspect_snv', 'summarize_coverage'):
            result = await asyncio.to_thread(getattr(engine, name), **arguments)
        else:
            raise HTTPException(404, 'Unknown tool')
    except (ValueError, TypeError) as e:
        result = {'status':'invalid_input', 'error':str(e)}
    except (OSError, RuntimeError) as e:
        result = {'status':'read_error', 'error':str(e)}
    work = (dataset.directory or ROOT) / 'work'
    work.mkdir(exist_ok=True)
    with (work / 'tool_calls.jsonl').open('a') as f:
        f.write(json.dumps({'at':datetime.now(timezone.utc).isoformat(), 'tool':name, 'arguments':arguments, 'result':result, 'elapsed_seconds':round(time.monotonic()-start,3)})+'\n')
    return result

@app.get('/config.json')
@app.get('/demo.jbrowse')
def config():
    return FileResponse(ROOT/'config.json' if dataset.synthetic else dataset.session_file, media_type='application/json')

app.mount('/data', StaticFiles(directory=dataset.data_dir), name='data')
app.mount('/bridge', StaticFiles(directory=ROOT/'bridge'), name='bridge-assets')

if __name__ == '__main__':
    import uvicorn
    # Polling the desktop bridge is frequent. Tool calls have their own evidence log.
    uvicorn.run(app, host='127.0.0.1', port=dataset.port, access_log=False)
