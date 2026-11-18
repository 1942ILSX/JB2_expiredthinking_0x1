/* Local-only JBrowse 4.3.0 bridge. No arbitrary JavaScript or file paths accepted. */
(function (scope) {
  'use strict';
  const BASE = typeof document !== 'undefined' && document.currentScript
    ? new URL(document.currentScript.src).origin : 'http://127.0.0.1:8765';
  const VIEW_ID = 'agent-demo-view';
  const demo = { viewId: VIEW_ID, assembly: 'demo', contig: 'chrDemo', length: 10000,
    tracks: ['reference', 'A', 'B', 'variants', 'broken'] };
  const profileView = /^agent-demo-view-([1-9]\d{0,4})$/;
  const errorText = error => error ? String(error.message || error) : null;
  function displayState(display) {
    const errors = [];
    if (display.error) errors.push(errorText(display.error));
    const children = [display.PileupDisplay, display.SNPCoverageDisplay].filter(Boolean);
    if (children.length) {
      const states = children.map(displayState);
      return { ready: states.every(x => x.ready), errors: errors.concat(states.flatMap(x => x.errors)) };
    }
    const blocks = display.blockState ? Array.from(display.blockState.values()) : [];
    for (const block of blocks) if (block.error) errors.push(errorText(block.error));
    let ready = false;
    if (typeof display.fullyDrawn === 'boolean') ready = display.fullyDrawn;
    else if (blocks.length) ready = blocks.every(block => block.filled && !block.error);
    if (display.loading || display.statusMessage) ready = false;
    return { ready: ready && !errors.length, errors };
  }
  function observe(session, view, clientId, commandId, commandError, settling, catalog) {
    const regions = (view.visibleRegions || []).map(r => ({
      refName: r.refName, start: Math.max(0, Math.floor(r.start)),
      end: Math.min(r.refName === catalog.contig ? catalog.length : Infinity, Math.ceil(r.end)), assemblyName: r.assemblyName,
    })).filter(r => r.end > r.start);
    const tracks = view.tracks.map(track => {
      const states = track.displays.map(displayState);
      const errors = states.flatMap(s => s.errors);
      return { id: track.configuration.trackId, status: errors.length ? 'error' :
        !settling && states.length && states.every(s => s.ready) ? 'ready' : 'loading', errors,
        ...(settling ? { reason: 'waiting_for_render_cycle' } : {}) };
    });
    return {
      client_id: clientId, session_id: session.id, demo_id: 'jbrowse-agent-micro-demo',
      command_id: commandId, command_error: commandError,
      assembly: regions[0]?.assemblyName || view.assemblyNames?.[0] || null,
      view_id: view.id, settling,
      region: regions.length ? `${regions[0].refName}:${regions[0].start + 1}-${regions[regions.length-1].end}` : null,
      regions, coordinate_system: 'regions=0-based-half-open; region=1-based-closed',
      tracks, errors: [errorText(view.error)].filter(Boolean),
      observed_at: new Date().toISOString(),
    };
  }
  class AgentDemoPlugin {
    constructor() { this.name = 'AgentDemoPlugin'; }
    install() {}
    configure(pluginManager) {
      if (typeof document === 'undefined') return; // JBrowse installs plugins in workers too.
      const clientId = `desktop-${Math.random().toString(36).slice(2)}`;
      let commandId = null, commandError = null, stopped = false, appliedAt = 0;
      let catalog = demo;
      async function tick() {
        try {
          const session = pluginManager.rootModel && pluginManager.rootModel.session;
          const view = session && session.views.find(v =>
            v.type === 'LinearGenomeView' && (v.id === VIEW_ID || profileView.test(v.id)));
          // Never act on another JBrowse session or a different view.
          if (!view || !view.initialized) return;
          const port = profileView.exec(view.id)?.[1];
          const base = port ? `http://127.0.0.1:${port}` : BASE;
          if (!port) catalog = demo;
          else if (catalog.viewId !== view.id) {
            const response = await fetch(`${base}/bridge/catalog`, { cache: 'no-store' });
            if (!response.ok) throw new Error(`Catalog endpoint HTTP ${response.status}`);
            const next = await response.json();
            if (next.viewId !== view.id) throw new Error('Dataset and view disagree');
            catalog = next;
          }
          const response = await fetch(`${base}/bridge/command`, { cache: 'no-store' });
          if (!response.ok) throw new Error(`Command endpoint HTTP ${response.status}`);
          const body = await response.json();
          const command = body && (body.command === undefined ? body : body.command);
          if (command && command.id !== commandId) {
            commandId = command.id;
            commandError = null;
            try {
              const match = /^([^:\s]+):(\d+)-(\d+)$/.exec(command.region);
              if (!match || match[1] !== catalog.contig || Number(match[2]) < 1 ||
                  Number(match[3]) > catalog.length || Number(match[2]) > Number(match[3])) throw new Error('Invalid demo region');
              if (!Array.isArray(command.tracks) || command.tracks.some(id => !catalog.tracks.includes(id))) throw new Error('Unknown demo track');
              for (const track of Array.from(view.tracks)) {
                const id = track.configuration.trackId;
                if (!command.tracks.includes(id)) view.hideTrack(id);
              }
              await view.navToLocString(command.region, catalog.assembly);
              for (const id of command.tracks) view.showTrack(id);
              appliedAt = Date.now();
            } catch (error) { commandError = errorText(error); }
          }
          // Permit MobX/React to invalidate old blocks after navigation before claiming readiness.
          const state = observe(session, view, clientId, commandId, commandError, Date.now() - appliedAt < 250, catalog);
          await fetch(`${base}/bridge/state`, { method: 'POST',
            headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(state) });
        } catch (error) {
          // A stopped local server is recoverable: retry. Never assert a synthetic successful state.
          console.debug('AgentDemo bridge:', errorText(error));
        } finally { if (!stopped) setTimeout(tick, 500); }
      }
      window.addEventListener('beforeunload', () => { stopped = true; }, { once: true });
      setTimeout(tick, 100);
    }
  }
  scope.JBrowsePluginAgentDemo = { default: AgentDemoPlugin };
})(globalThis);
