const recent = flow.get('ex_recent') || [];
const u2p = flow.get('ex_uid2phy') || {};
const p2r = flow.get('ex_phy2rx') || {};

recent.forEach(r => {
    if (r.foffOk || !r.uid) return;
    const phy = u2p['u' + r.uid];
    const list = phy && Array.isArray(p2r[phy]) ? p2r[phy] : [];
    let best = null;
    list.forEach(x => { if (Math.abs(x.t - r.t) <= 2000 && (!best || Math.abs(x.t - r.t) < Math.abs(best.t - r.t))) best = x; });
    if (best) { r.foff = best.foff; r.rssis = best.rssis; r.foffOk = true; }
    else { r.foff = null; }
});
const t = flow.get('ex_target') || {};
const st = (flow.get('ex_dev') || {})[t.devEui] || {};
const cfg = flow.get('ex_cfg') || {};
const pend = (flow.get('ex_cmds') || []).filter(c => c.command === 'SET_INTERVAL' && (c.status === 'QUEUED' || c.status === 'SENT')).pop();
const run = flow.get('ex_run');
return {
    payload: {
        serverNow: Date.now(),
        devEui: t.devEui,
        lastRxMs: st.lastRxMs || null,
        replay: !!st.replayLike,
        cfgInterval: st.replayLike ? (st.loopPeriod ? Math.round(st.loopPeriod * 100) / 100 : null) : (cfg.interval_s ?? null),
        pendingInterval: pend ? Number(pend.value) : null,
        run: run ? { id: run.run_id, label: run.label } : null,
        lastBoot: flow.get('ex_lastBoot') || null,
        recent: recent
    }
};
