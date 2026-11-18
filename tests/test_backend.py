import asyncio
import time
import pytest
from fastapi.testclient import TestClient
from jbrowse_demo import dataset
from jbrowse_demo.fixtures import generate


@pytest.fixture(scope="module")
def backend(tmp_path_factory):
    root = tmp_path_factory.mktemp("synthetic-backend")
    generate(root / "data")
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("JBROWSE_DATASET", raising=False)
        patch.setattr(dataset, "ROOT", root)
        # The service selects its dataset and mounts its files during import.
        from jbrowse_demo import backend as service
        yield service


def test_service_origin_and_data_range(backend):
    with TestClient(backend.app) as c:
        assert c.get('/health').status_code == 200
        assert c.post('/bridge/state', json={}).status_code == 400
        assert c.post('/tools/get_context', json={}, headers={'Origin':'https://unrelated.example'}).status_code == 403
        r=c.get('/data/A.bam', headers={'Range':'bytes=0-9'})
        assert r.status_code == 206 and len(r.content) == 10
        assert c.get('/data/missing.bam.bai').status_code == 404
        assert c.get('/data/../requirements.lock.txt').status_code == 404

def test_invalid_region_and_disconnected(backend):
    async def run():
        b=backend.Bridge()
        assert (await b.show('chrDemo:100-200',['A']))['status']=='disconnected'
        with pytest.raises(ValueError): await b.show('chrDemo:0-200',['A'])
        with pytest.raises(ValueError): await b.show('chrDemo:100-200',['invented'])
    asyncio.run(run())

def test_show_requires_live_matching_region_and_two_observations(backend):
    async def run():
        b=backend.Bridge()
        b.seen=time.monotonic()
        b.state={'observed_at':'initial'}
        task=asyncio.create_task(b.show('chrDemo:100-200',['A']))
        await asyncio.sleep(.01)
        b.state={'command_id':b.command['id'],'tracks':[{'id':'A','status':'ready'}], 'regions':[{'refName':'chrDemo','start':1000,'end':1100}], 'observed_at':'wrong'}
        await asyncio.sleep(.2)
        assert not task.done()
        b.state['regions']=[{'refName':'chrDemo','start':99,'end':200}]
        b.state['observed_at']='first'
        await asyncio.sleep(.35)
        assert not task.done()
        b.state['observed_at']='second'
        result=await asyncio.wait_for(task, 1)
        assert result['status']=='ready'
        assert b.command is None
    asyncio.run(run())

def test_real_track_error_is_not_success(backend):
    async def run():
        b=backend.Bridge(); b.seen=time.monotonic(); b.state={}
        task=asyncio.create_task(b.show('chrDemo:100-200',['broken']))
        await asyncio.sleep(.01)
        b.state={'command_id':b.command['id'],'tracks':[{'id':'broken','status':'error','errors':['HTTP404']}], 'observed_at':'error'}
        assert (await task)['status']=='view_error'
    asyncio.run(run())
