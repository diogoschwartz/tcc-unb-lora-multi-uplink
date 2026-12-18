

const ev = msg.topic.split('/').pop();
if (ev !== 'ack' && ev !== 'txack' && ev !== 'log') return null;
const p = msg.payload || {};
const target = flow.get('ex_target') || {};
if (p.deviceInfo && String(p.deviceInfo.devEui).toLowerCase() !== target.devEui) return null;

if (ev === 'log') {
    flow.set('ex_lastLog', { t: Date.now(), level: p.level, code: p.code, desc: p.description });
    return [null, {}, null];
}

const cmds = flow.get('ex_cmds') || [];
const c = cmds.find(x => x.id === p.queueItemId);
if (!c) return null;

const FIELD = { SET_INTERVAL: 'interval_s', SET_DATARATE: 'dr', SET_TXPOWER: 'tx_power', SET_ADR: 'adr', SET_CONFIRMED: 'confirmed', SET_CHANNEL: 'channel' };
const VERIFIABLE = ['SET_INTERVAL', 'SET_DATARATE', 'SET_ADR', 'SET_CONFIRMED', 'SET_CHANNEL'];
const db = [];
let live = null;

if (ev === 'txack') {
    if (c.status === 'QUEUED') c.status = 'SENT';
    c.txAt = Date.now();
    c.fCntDown = p.fCntDown;

    if (VERIFIABLE.includes(c.command) && !c.verify) { c.verify = 'pending'; c.upAfter = 0; }
    db.push({
        query: "UPDATE config_commands SET status = CASE WHEN status = 'QUEUED' THEN 'SENT' ELSE status END, tx_at = now(), f_cnt_down = $2 WHERE cmd_id = $1",
        params: [c.id, p.fCntDown ?? null]
    });
} else {
    c.ackAt = Date.now();
    if (c.status === 'REJECTED' || c.status === 'REPORTED' || c.status === 'MISMATCH') {

    } else if (p.acknowledged) {
        c.status = 'ACKED';
        if (!VERIFIABLE.includes(c.command)) c.verify = 'na';
        else if (!c.verify) { c.verify = 'pending'; c.upAfter = 0; }
        const cfg = flow.get('ex_cfg') || {};
        const f = FIELD[c.command];
        if (f) cfg[f] = (c.command === 'SET_ADR' || c.command === 'SET_CONFIRMED') ? c.value === 'true' : Number(c.value);
        flow.set('ex_cfg', cfg);
        const srcA = flow.get('ex_cfg_src') || {}, curA = srcA[f];
        if (f && !(curA && curA.src === 'report' && curA.t >= (c.createdAt || 0))) { srcA[f] = { src: 'ack', t: Date.now() }; flow.set('ex_cfg_src', srcA); }
        live = {};
    } else if (c.status !== 'APPLIED') {

        c.status = c.verify === 'ok' ? 'APPLIED' : 'NACKED';
        if (c.status === 'APPLIED') {
            const cfg = flow.get('ex_cfg') || {};
            cfg[FIELD[c.command]] = (c.command === 'SET_ADR' || c.command === 'SET_CONFIRMED') ? c.value === 'true' : Number(c.value);
            flow.set('ex_cfg', cfg);
            const srcN = flow.get('ex_cfg_src') || {}, fN = FIELD[c.command], curN = srcN[fN];
            if (fN && !(curN && curN.src === 'report' && curN.t >= (c.createdAt || 0))) { srcN[fN] = { src: 'pacotes', t: Date.now() }; flow.set('ex_cfg_src', srcN); }
            live = {};
        }
    }
    db.push({ query: 'UPDATE config_commands SET status = $2, ack_at = now() WHERE cmd_id = $1', params: [c.id, c.status] });
    if (p.acknowledged) c.lorawanAck = true;
}
flow.set('ex_cmds', cmds);
return [db, {}, live];
