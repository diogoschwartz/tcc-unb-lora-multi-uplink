

const ps = flow.get('ex_pending_start');
if (!ps) return null;
const cmds = flow.get('ex_cmds') || [];
const DONE = ['ACKED', 'REPORTED', 'APPLIED'];

const abort = (m) => {
    flow.set('ex_pending_start', null);
    flow.set('ex_lastError', m);
    cmds.forEach(c => { if (ps.batch && c.batch === ps.batch && c.status === 'WAITING') c.status = 'CANCELED'; });
    flow.set('ex_cmds', cmds);
    return [null, {}, {}];
};

if (ps.cancel) return abort('Início do teste cancelado.');

if (ps.batch) {
    const mine = cmds.filter(c => c.batch === ps.batch);
    if (!mine.length) {
        if (Date.now() - ps.since > 4000) return abort('Configuração não enviada: ' + (flow.get('ex_cfg_error') || 'erro desconhecido'));
        return [null, {}, null];
    }
    const bad = mine.find(c => c.status === 'REJECTED' || c.verify === 'fail' || (c.status === 'NACKED' && c.verify !== 'pending'));
    if (bad) return abort('Teste não iniciado: "' + bad.desc + '" não foi confirmado pelo device (' + (bad.verifyNote || bad.status) + ').');
    if (!mine.every(c => DONE.includes(c.status))) {
        if (Date.now() > ps.deadline) return abort('Teste não iniciado: tempo esgotado aplicando a configuração. O device está transmitindo?');
        return [null, {}, null];
    }
}

const t = flow.get('ex_target') || {};
const cfg = flow.get('ex_cfg') || {};
const st = (flow.get('ex_dev') || {})[t.devEui] || {};
flow.set('ex_pending_start', null);
flow.set('ex_lastError', null);
return [{
    topic: 'run_started',
    query: 'INSERT INTO test_runs (label, doppler_value, doppler_unit, notes, dev_eui, cfg_interval_s, cfg_dr, cfg_tx_power, cfg_adr, cfg_confirmed, replay_period_s, dev_addr) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12) RETURNING *',
    params: [ps.label, ps.dv, ps.unit, ps.notes, t.devEui,
             cfg.interval_s ?? null, cfg.dr ?? null, cfg.tx_power ?? null, cfg.adr ?? null, cfg.confirmed ?? null,
             ps.rp, st.devAddr || null]
}, {}, null];
