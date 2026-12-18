

const a = msg.payload || {};
const t = flow.get('ex_target') || {};
const cfg = flow.get('ex_cfg') || {};
const fail = (e) => { flow.set('ex_lastError', e); return [null, {}]; };

switch (msg.topic) {
    case 'start_run': {
        if (flow.get('ex_run')) return fail('Já existe um teste em andamento. Finalize-o antes de iniciar outro.');
        if (flow.get('ex_pending_start')) return fail('Já há um teste sendo preparado.');
        const label = String(a.label || '').trim();
        if (!label) return fail('Informe o nome do teste (ex.: Teste Doppler 3.4).');
        let dv = (a.doppler_value === '' || a.doppler_value == null) ? null : Number(String(a.doppler_value).replace(',', '.'));
        if (dv == null) {
            const m = label.match(/-?\d+(?:[.,]\d+)?(?!.*\d)/);
            if (m) dv = Number(m[0].replace(',', '.'));
        }
        if (dv != null && isNaN(dv)) dv = null;
        const rp = (a.replay_period_s === '' || a.replay_period_s == null) ? null : Number(String(a.replay_period_s).replace(',', '.'));
        if (rp != null && !(rp > 0)) return fail('Período do loop do replay deve ser um número em segundos (ou vazio se não for replay).');

        const cmds = flow.get('ex_cmds') || [];
        const inflight = cmds.filter(c => ['WAITING', 'QUEUED', 'SENT'].includes(c.status) && Date.now() - (c.createdAt || 0) < 600000);
        if (rp && inflight.length) {
            return fail('Há telecomandos pendentes na fila. No replay o ChirpStack os enviaria logo após um pacote reproduzido, ' +
                        'e o gateway fica surdo enquanto transmite. Espere eles terminarem ou use "Limpar tela".');
        }

        flow.set('ex_cmds', cmds.filter(c => ['QUEUED', 'SENT'].includes(c.status) || c.verify === 'pending'));
        flow.set('ex_recent', []);
        flow.set('ex_lastReport', null);
        flow.set('ex_lastLog', null);
        flow.set('ex_cfg_error', null);
        flow.set('ex_last_finished', null);
        flow.set('ex_run_summary', null);
        flow.set('ex_lastError', null);

        let fields = null;
        const want = a.cfg || {};
        if (!rp && a.apply_cfg) {
            fields = {};
            const differs = (k, v) => v !== null && v !== undefined && v !== '' && cfg[k] !== v;
            const iv = want.interval_s === '' || want.interval_s == null ? null : Number(want.interval_s);
            if (differs('interval_s', iv)) fields.interval_s = { send: true, value: iv };
            if (differs('dr', want.dr == null ? null : Number(want.dr))) fields.dr = { send: true, value: Number(want.dr) };
            if (differs('tx_power', want.tx_power == null ? null : Number(want.tx_power))) fields.tx_power = { send: true, value: Number(want.tx_power) };
            if (typeof want.confirmed === 'boolean' && cfg.confirmed !== want.confirmed) fields.confirmed = { send: true, value: want.confirmed };
            if (fields.dr && cfg.adr !== false) fields.adr = { send: true, value: false };
        }
        const n = fields ? Object.keys(fields).length : 0;
        const batch = n ? 'st' + Date.now().toString(36) : null;

        const slot = Math.max(cfg.interval_s || 60, (fields && fields.interval_s && fields.interval_s.value) || 0) + 6;
        flow.set('ex_pending_start', {
            label: label, dv: dv, unit: a.doppler_unit || 'kHz', notes: a.notes || null, rp: rp,
            batch: batch, n: n, since: Date.now(), deadline: Date.now() + (n * 2 * slot + 60) * 1000
        });
        return [null, {}, n ? { topic: 'send_config', batch: batch, payload: { fields: fields } } : null, {}];
    }
    case 'cancel_start': {
        const ps = flow.get('ex_pending_start');
        if (ps) { ps.cancel = true; flow.set('ex_pending_start', ps); }
        return [null, {}];
    }
    case 'stop_run': {
        const r = flow.get('ex_run');
        if (!r) return fail('Nenhum teste em andamento.');
        flow.set('ex_lastError', null);
        return [{ topic: 'run_stopped', query: 'UPDATE test_runs SET ended_at = now() WHERE run_id = $1 RETURNING run_id', params: [r.run_id] }, null];
    }
    case 'refresh_runs':
        return [{ topic: 'runs_list', query: flow.get('ex_q_runs') }, null];
}
return null;
