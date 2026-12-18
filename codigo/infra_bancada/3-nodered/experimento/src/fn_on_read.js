

const rows = Array.isArray(msg.payload) ? msg.payload : [];
const out = [null, null, null, null, null];
const FIELD = { SET_INTERVAL: 'interval_s', SET_DATARATE: 'dr', SET_TXPOWER: 'tx_power', SET_ADR: 'adr', SET_CONFIRMED: 'confirmed', SET_CHANNEL: 'channel' };
const ms = (d) => d ? new Date(d).getTime() : null;
const num = (v) => (v === null || v === undefined) ? null : Number(v);

const CMDN = { 0: 'BOOT', 1: 'SET_INTERVAL', 2: 'SET_TXPOWER', 3: 'SET_DATARATE', 4: 'SET_ADR', 5: 'SET_CONFIRMED', 6: 'FORCE_SEND', 7: 'RESET', 8: 'SET_NBTRANS', 9: 'SET_CHANNEL' };
const reportRow = (r) => {
    if (r.f_port !== 10 || !r.payload_hex || r.payload_hex.length < 20 || r.payload_hex.slice(0, 2) !== '80') return {};
    const b = Buffer.from(r.payload_hex, 'hex');
    const st = b[2], boot = b[1] === 0, idx = b.length >= 14 ? b[13] : null;
    const txt = (boot ? (idx > 1 ? '↻ repetição ' + idx + '/3 do report de partida (mesmo reinício)' : '🔁 REINÍCIO DETECTADO · report de partida' + (idx ? ' 1/3' : '')) : (CMDN[b[1]] || '0x' + b[1].toString(16)) + (idx ? ' · índice de partida ' + idx : '')) +
        ' → ' + (st === 0 ? 'ok' : 'erro ' + st) + ' · ' + b.readUInt16BE(3) + ' s · DR' + b[5] + ' · P' + b.readInt8(6) + ' · ADR ' + ((b[7] & 1) ? 'ON' : 'OFF') +
        ' · conf. ' + ((b[7] & 2) ? 'ON' : 'OFF') + (b.length >= 14 ? ' · NbTrans ' + b[10] + ' · janela RX ' + b.readUInt16BE(11) + ' ms' : '') +
        (b.length >= 18 ? ' · canal ' + (b[14] === 1 ? 'fixo ' + (['868,1', '868,3', '868,5'][b[15]] || '?') + ' MHz' : 'hopping') + ' (máscara 0x' + b.readUInt16BE(16).toString(16).padStart(4, '0') + ')' : '');
    return { kind: 'report', repTxt: txt, repOk: st === 0, boot: boot && !(idx > 1), gap: null, lost: null };
};
const parseVal = (cmd, v) => (cmd === 'SET_ADR' || cmd === 'SET_CONFIRMED') ? v === 'true' : Number(v);

switch (msg.topic) {
    case 'restore_run':
        flow.set('ex_run', rows[0] || null);
        out[1] = {}; out[2] = {};
        break;
    case 'restore_cfg': {
        const cfg = flow.get('ex_cfg') || {};
        const srcH = flow.get('ex_cfg_src') || {};
        rows.forEach(r => { if (FIELD[r.command] && r.command !== 'SET_CHANNEL' && cfg[FIELD[r.command]] === undefined) { cfg[FIELD[r.command]] = parseVal(r.command, r.value); srcH[FIELD[r.command]] = { src: 'restaurado', t: ms(r.created_at) }; } });
        flow.set('ex_cfg_src', srcH);
        flow.set('ex_cfg', cfg);
        out[0] = {}; out[1] = {};
        break;
    }
    case 'restore_cmds':
        if ((flow.get('ex_cmds') || []).length === 0) {
            flow.set('ex_cmds', rows.reverse().map(r => ({
                id: r.cmd_id, command: r.command, value: r.value, bytes: r.bytes_hex,
                status: r.status, createdAt: ms(r.created_at), txAt: ms(r.tx_at), ackAt: ms(r.ack_at),
                verify: ['ACKED', 'APPLIED', 'REPORTED'].includes(r.status) ? 'na' : null, desc: r.command + ' = ' + r.value
            })));
        }
        out[0] = {};
        break;
    case 'restore_report': {

        const r = rows[0];
        if (r) {
            const cfg = flow.get('ex_cfg') || {}, srcs = flow.get('ex_cfg_src') || {}, t = ms(r.received_at);
            const vals = { interval_s: r.interval_s, dr: r.dr, tx_power: r.tx_power, adr: r.adr, confirmed: r.confirmed, nb_trans: r.nb_trans, rx_max_ms: r.rx_max_ms,
                channel: (r.channel_mode === null || r.channel_mode === undefined) ? undefined : (r.channel_mode === 1 ? r.fixed_channel : 255), chan_mask: r.chan_mask };
            Object.keys(vals).forEach(k => {
                if (vals[k] === null || vals[k] === undefined) return;
                const cur = srcs[k];
                if (!cur || cur.t < t) { cfg[k] = vals[k]; srcs[k] = { src: 'report', t: t }; }
            });
            flow.set('ex_cfg', cfg); flow.set('ex_cfg_src', srcs);
        }
        out[0] = {}; out[1] = {};
        break;
    }
    case 'restore_boot':
        if (rows[0] && !flow.get('ex_lastBoot')) flow.set('ex_lastBoot', { t: ms(rows[0].received_at), fcnt: rows[0].f_cnt, idx: rows[0].boot_index });
        out[1] = {}; out[0] = {};
        break;
    case 'restore_recent':
        if ((flow.get('ex_recent') || []).length === 0 && rows.length) {
            rows.reverse();
            flow.set('ex_recent', rows.map(r => ({
                t: ms(r.received_at), fcnt: r.f_cnt, gap: r.gap_s, lost: r.fcnt_gap, rssi: r.rssi_dbm, snr: r.snr_db,
                dr: r.dr, sf: r.sf, freq: num(r.frequency_hz), foff: r.foff_hz, rssis: r.rssis_dbm,
                uid: r.uplink_id != null ? String(r.uplink_id) : null, cfgInt: r.cfg_interval_s,
                seq: num(r.source_seq), run: r.run_id, rep: r.is_repeat, foffOk: r.foff_hz != null,
                conf: typeof r.confirmed === 'boolean' ? r.confirmed : null,
                ...reportRow(r)
            })));
            const last = rows[rows.length - 1];
            const devs = flow.get('ex_dev') || {};
            if (!devs[last.dev_eui]) devs[last.dev_eui] = { lastRxMs: ms(last.received_at), lastFcnt: last.f_cnt, devAddr: last.dev_addr };
            flow.set('ex_dev', devs);
        }
        out[1] = {};
        break;
    case 'run_started':
        flow.set('ex_run', rows[0] || null);
        flow.set('ex_run_summary', null);
        out[1] = {}; out[2] = {};
        out[4] = { topic: 'runs_list', query: flow.get('ex_q_runs') };
        break;
    case 'run_stopped':
        flow.set('ex_run', null);
        flow.set('ex_run_summary', null);
        out[1] = {}; out[2] = {};
        out[4] = [
            { topic: 'final_summary', query: 'SELECT * FROM run_summary WHERE run_id = $1', params: [rows[0] && rows[0].run_id] },
            { topic: 'runs_list', query: flow.get('ex_q_runs') }
        ];
        break;
    case 'run_summary':
        if (flow.get('ex_run')) flow.set('ex_run_summary', rows[0] || null);
        out[2] = {};
        break;
    case 'final_summary':
        flow.set('ex_last_finished', rows[0] || null);
        out[2] = {};
        break;
    case 'runs_list':
        out[3] = { payload: { rows: rows, t: Date.now() } };
        break;
}
return out;
