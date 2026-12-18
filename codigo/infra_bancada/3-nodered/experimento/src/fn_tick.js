
const n = (context.get('n') || 0) + 1;
context.set('n', n);
const out = [];
const r = flow.get('ex_run');
if (r) out.push({ topic: 'run_summary', query: 'SELECT * FROM run_summary WHERE run_id = $1', params: [r.run_id] });
if (n % 15 === 0) out.push({ topic: 'runs_list', query: flow.get('ex_q_runs') });
const stats = (n % 15 === 1) ? { topic: 'maint_stats' } : null;
return [out.length ? out : null, stats];
