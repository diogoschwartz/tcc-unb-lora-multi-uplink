const ps = flow.get('ex_pending_start');
let prep = null;
if (ps) {
    const mine = ps.batch ? (flow.get('ex_cmds') || []).filter(c => c.batch === ps.batch) : [];
    prep = {
        label: ps.label, since: ps.since, deadline: ps.deadline, total: mine.length,
        done: mine.filter(c => ['ACKED', 'REPORTED', 'APPLIED'].includes(c.status)).length,
        items: mine.map(c => ({ desc: c.desc, status: c.status }))
    };
}
return {
    payload: {
        run: flow.get('ex_run') || null,
        prep: prep,
        summary: flow.get('ex_run_summary') || null,
        lastFinished: flow.get('ex_last_finished') || null,
        error: flow.get('ex_lastError') || null,
        cfg: flow.get('ex_cfg') || {},
        t: Date.now()
    }
};
