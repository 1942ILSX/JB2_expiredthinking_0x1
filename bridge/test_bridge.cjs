// Isolated bridge unit tests; live Desktop acceptance is run separately.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const code = fs.readFileSync(__dirname + '/AgentDemo.umd.js', 'utf8');
async function test() {
  let command = null;
  const posts = [], timers = [];
  function track(id, error = null, filled = true) {
    return { configuration: {trackId:id}, displays: [{blockState: new Map([['one', {filled,error}]])}] };
  }
  const view = {
    id:'agent-demo-view', type:'LinearGenomeView', initialized:true,
    visibleRegions:[{refName:'chrDemo',start:799,end:2200,assemblyName:'demo'}],
    tracks:[track('A'),track('B')],
    async navToLocString(region) { const [,a,b] = /:(\d+)-(\d+)/.exec(region); this.visibleRegions[0].start=Number(a)-1; this.visibleRegions[0].end=Number(b); },
    showTrack(id) { if (!this.tracks.some(t=>t.configuration.trackId===id)) this.tracks.push(track(id, id==='broken' ? new Error('HTTP 404') : null)); },
    hideTrack(id) { this.tracks=this.tracks.filter(t=>t.configuration.trackId!==id); },
  };
  const context = {
    document:{currentScript:{src:'http://127.0.0.1:8765/bridge/AgentDemo.umd.js'}},
    URL, window:{addEventListener(){}}, console,
    setTimeout:fn=>timers.push(fn),
    fetch:async (url,options)=>{
      if (url.endsWith('/command')) return {ok:true,json:async()=>command};
      posts.push(JSON.parse(options.body)); return {ok:true};
    },
  };
  vm.runInNewContext(code, context);
  new context.JBrowsePluginAgentDemo.default().configure({rootModel:{session:{id:'demo',views:[view]}}});
  await timers.shift()();
  assert.equal(posts.at(-1).region,'chrDemo:800-2200');
  assert.equal(posts.at(-1).tracks[0].status,'ready');
  command={id:'1',region:'chrDemo:1900-2100',tracks:['A','broken']};
  await timers.shift()();
  assert.equal(posts.at(-1).region,'chrDemo:1900-2100');
  assert.equal(posts.at(-1).tracks.find(t=>t.id==='broken').status,'error');
  assert.match(posts.at(-1).tracks.find(t=>t.id==='broken').errors[0], /404/);
  command=null;
  view.visibleRegions[0].start=6900; view.visibleRegions[0].end=7100;
  await timers.shift()();
  assert.equal(posts.at(-1).region,'chrDemo:6901-7100');
  view.tracks=[track('A',null,false)];
  await timers.shift()();
  assert.equal(posts.at(-1).tracks[0].status,'loading');
  command={id:'2',region:'chrDemo:1-10',tracks:['unknown']};
  await timers.shift()();
  assert.equal(posts.at(-1).command_error,'Unknown demo track');
  assert.equal(posts.at(-1).region,'chrDemo:6901-7100');
  view.id='another-session-view';
  const count=posts.length;
  await timers.shift()();
  assert.equal(posts.length,count);
  console.log('6 bridge checks passed: observed state, command application, real errors, user pan, loading, isolated view/validation.');
}
test().catch(e=>{console.error(e);process.exitCode=1});
