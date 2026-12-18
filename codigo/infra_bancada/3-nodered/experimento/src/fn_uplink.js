

if (!/\/event\/up$/.test(msg.topic)) return null;
const p = msg.payload;
if (!p || typeof p !== 'object' || !p.deviceInfo) return null;

const target = flow.get('ex_target') || {};
const devEui = String(p.deviceInfo.devEui || '').toLowerCase();
const now = Date.now();
const rx = (p.rxInfo && p.rxInfo[0]) || {};
const tx = p.txInfo || {};
const lora = (tx.modulation && tx.modulation.lora) || {};

let bytes;
try { bytes = Buffer.from(p.data || '', 'base64'); } catch (e) { bytes = Buffer.alloc(0); }
let s = {};
if (bytes.length >= 20) {
    s = {
        nodeId: bytes.readUInt8(1),
        seq: bytes.readUInt32LE(2),
        payloadType: bytes.readUInt8(6),
        temp: bytes.readInt16LE(8) / 100,
        hum: bytes.readUInt16LE(10) / 100,
        batteryMv: bytes.readUInt16LE(14),
        uptimeS: bytes.readUInt32LE(16)
    };
}

const CMD = { 0: 'BOOT (device reiniciou)', 1: 'SET_INTERVAL', 2: 'SET_TXPOWER', 3: 'SET_DATARATE', 4: 'SET_ADR', 5: 'SET_CONFIRMED', 6: 'FORCE_SEND', 7: 'RESET', 8: 'SET_NBTRANS', 9: 'SET_CHANNEL' };
const CH_MHZ = ['868,1', '868,3', '868,5'];
const CH_HZ = [868100000, 868300000, 868500000];
const chanName = (v) => v === 255 ? 'hopping' : (CH_MHZ[v] ? 'fixo ' + CH_MHZ[v] + ' MHz' : 'canal ' + v);
const REPORT_ERR = { 1: 'tamanho inválido', 2: 'valor inválido', 3: 'falha ao aplicar' };
let rep = null;
if (p.fPort === 10 && bytes.length >= 10 && bytes[0] === 0x80) {
    rep = {
        lastCmd: bytes[1], status: bytes[2], interval_s: bytes.readUInt16BE(3), dr: bytes[5], tx_power: bytes.readInt8(6),
        adr: (bytes[7] & 1) !== 0, confirmed: (bytes[7] & 2) !== 0, counter: bytes.readUInt16BE(8),

        nbTrans: bytes.length >= 14 ? bytes[10] : null,
        rxMaxMs: bytes.length >= 14 ? bytes.readUInt16BE(11) : null,
        bootIdx: bytes.length >= 14 ? bytes[13] : null,

        chanMode: bytes.length >= 18 ? bytes[14] : null,
        fixedCh: bytes.length >= 18 ? bytes[15] : null,
        chanMask: bytes.length >= 18 ? bytes.readUInt16BE(16) : null
    };
    rep.channel = rep.chanMode === null ? null : (rep.chanMode === 1 ? rep.fixedCh : 255);
}

const devs = flow.get('ex_dev') || {};
const st = devs[devEui] || {};

const runNow = flow.get('ex_run');
const runReplay = !!(runNow && runNow.replay_period_s > 0 && devEui === target.devEui);

const sameF = typeof st.lastFcnt === 'number' && p.fCnt === st.lastFcnt;
const sinceLast = typeof st.lastRxMs === 'number' ? (now - st.lastRxMs) / 1000 : null;
const replay = runReplay || (sameF && (st.replayLike || st.lastWasRepeat || (sinceLast !== null && sinceLast > 4)));
const isRepeat = sameF && !replay;

const gap = (!rep && !isRepeat && !st.afterReport && typeof st.lastRxMs === 'number') ? (now - st.lastRxMs) / 1000 : null;
let fcntGap = null;
if (!replay && typeof st.lastFcnt === 'number' && typeof p.fCnt === 'number') {
    fcntGap = p.fCnt > st.lastFcnt ? p.fCnt - st.lastFcnt - 1 : 0;
}

let replayGaps = replay ? (st.replayGaps || []).slice() : [];
let loopPeriod = null;
if (replay) {
    if (runReplay) loopPeriod = runNow.replay_period_s;
    else if (replayGaps.length >= 3) loopPeriod = replayGaps.slice().sort((a, b) => a - b)[Math.floor(replayGaps.length / 2)];
    if (gap !== null) {
        if (loopPeriod) fcntGap = Math.max(0, Math.round(gap / loopPeriod) - 1);
        if (!loopPeriod || fcntGap === 0) { replayGaps.push(gap); if (replayGaps.length > 15) replayGaps.shift(); }
        if (!loopPeriod && replayGaps.length >= 3) loopPeriod = replayGaps.slice().sort((a, b) => a - b)[Math.floor(replayGaps.length / 2)];
    }
}
devs[devEui] = {
    lastRxMs: isRepeat ? st.lastRxMs : now, lastFcnt: p.fCnt, devAddr: p.devAddr || st.devAddr || null,
    afterReport: !!rep || (isRepeat && !!st.afterReport),
    lastWasRepeat: isRepeat, replayLike: replay, replayGaps: replayGaps, loopPeriod: replay ? loopPeriod : null
};
flow.set('ex_dev', devs);

const isTarget = devEui === target.devEui;
const cfg = flow.get('ex_cfg') || {};
const run = isTarget ? flow.get('ex_run') : null;

const row = {
    run_id: run ? run.run_id : null,
    received_at: new Date(now).toISOString(),
    cs_time: p.time || null,
    gw_time: rx.gwTime || null,
    dev_eui: devEui,
    device_name: p.deviceInfo.deviceName || null,
    dev_addr: p.devAddr || null,
    f_cnt: p.fCnt ?? null,
    f_port: p.fPort ?? null,
    confirmed: typeof p.confirmed === 'boolean' ? p.confirmed : null,
    adr: typeof p.adr === 'boolean' ? p.adr : null,
    dr: p.dr ?? null,
    sf: lora.spreadingFactor ?? null,
    bandwidth_hz: lora.bandwidth ?? null,
    code_rate: lora.codeRate || null,
    frequency_hz: tx.frequency ?? null,
    rssi_dbm: rx.rssi ?? null,
    snr_db: rx.snr ?? null,
    gateway_id: rx.gatewayId || null,
    uplink_id: rx.uplinkId ?? null,
    channel: rx.channel ?? null,
    rf_chain: rx.rfChain ?? null,
    is_repeat: isRepeat,
    gap_s: gap,
    fcnt_gap: fcntGap,
    cfg_interval_s: isTarget ? (cfg.interval_s ?? null) : null,
    payload_hex: bytes.toString('hex'),
    node_id: s.nodeId ?? null,
    source_seq: s.seq ?? null,
    payload_type: s.payloadType ?? null,
    temp_c: s.temp ?? null,
    humidity_pct: s.hum ?? null,
    battery_mv: s.batteryMv ?? null,
    uptime_s: s.uptimeS ?? null,
    raw: JSON.stringify(p)
};
const keys = Object.keys(row);
const dbMsg = {
    query: 'INSERT INTO uplinks (' + keys.join(',') + ') VALUES (' + keys.map((_, i) => '$' + (i + 1)).join(',') + ')',
    params: keys.map(k => row[k])
};
if (!isTarget) return [dbMsg, null, null];

if (rep) {
    const cmds = flow.get('ex_cmds') || [];
    const name = CMD[rep.lastCmd] || ('0x' + rep.lastCmd.toString(16));
    const c = cmds.find(x => x.command === name && !x.reported && ['QUEUED', 'SENT', 'ACKED', 'NACKED', 'APPLIED'].includes(x.status));
    const cfgTxt = rep.interval_s + ' s · DR' + rep.dr + ' · P' + rep.tx_power + ' · ADR ' + (rep.adr ? 'ON' : 'OFF') + ' · conf. ' + (rep.confirmed ? 'ON' : 'OFF') +
        (rep.nbTrans != null ? ' · NbTrans ' + rep.nbTrans + ' · janela RX ' + rep.rxMaxMs + ' ms' : '') +
        (rep.chanMode != null ? ' · canal ' + chanName(rep.channel) + ' (máscara 0x' + rep.chanMask.toString(16).padStart(4, '0') + ')' : '');
    const db = [dbMsg];

    Object.assign(cfg, { interval_s: rep.interval_s, dr: rep.dr, tx_power: rep.tx_power, adr: rep.adr, confirmed: rep.confirmed });
    if (rep.nbTrans != null) Object.assign(cfg, { nb_trans: rep.nbTrans, rx_max_ms: rep.rxMaxMs });
    if (rep.chanMode != null) Object.assign(cfg, { channel: rep.channel, chan_mask: rep.chanMask });
    flow.set('ex_cfg', cfg);
    const srcR = flow.get('ex_cfg_src') || {};
    ['interval_s', 'dr', 'tx_power', 'adr', 'confirmed'].concat(rep.nbTrans != null ? ['nb_trans', 'rx_max_ms'] : []).concat(rep.chanMode != null ? ['channel', 'chan_mask'] : []).forEach(k => { srcR[k] = { src: 'report', t: now }; });
    flow.set('ex_cfg_src', srcR);

    const isBootRep = rep.lastCmd === 0;
    if (isBootRep) {
        const lb = flow.get('ex_lastBoot');
        const sameBoot = lb && (now - lb.t) < 30000 && rep.bootIdx !== 1;
        if (sameBoot) { if (rep.bootIdx) lb.idx = rep.bootIdx; flow.set('ex_lastBoot', lb); }
        else flow.set('ex_lastBoot', { t: now, fcnt: p.fCnt, idx: rep.bootIdx });
    }
    const onoff = (v) => v === true ? 'ON' : (v === false ? 'OFF' : v);
    if (c) {
        c.reported = true;

        const gotV = ({ SET_INTERVAL: rep.interval_s, SET_DATARATE: rep.dr, SET_TXPOWER: rep.tx_power, SET_ADR: rep.adr, SET_CONFIRMED: rep.confirmed, SET_CHANNEL: rep.channel })[c.command];
        const fmtV = (v) => c.command === 'SET_CHANNEL' ? chanName(v) : onoff(v);
        const wantV = (c.command === 'SET_ADR' || c.command === 'SET_CONFIRMED') ? c.value === 'true' : Number(c.value);
        if (rep.status === 0 && gotV !== undefined && gotV !== null && gotV !== wantV) {
            c.status = 'MISMATCH';
            c.verify = 'fail';
            c.verifyNote = 'device respondeu OK, mas o report mostra ' + fmtV(gotV) + ' e o pedido era ' + fmtV(wantV);
        } else if (rep.status === 0) {
            if (c.status !== 'ACKED') c.status = 'REPORTED';
            c.verify = 'ok';
            c.verifyNote = 'report do device confirma ' + c.desc + ' · ' + cfgTxt;
        } else {
            c.status = 'REJECTED';
            c.verify = 'fail';
            c.verifyNote = 'device rejeitou: ' + (REPORT_ERR[rep.status] || 'status ' + rep.status);
        }
        db.push({ query: 'UPDATE config_commands SET status = $2, error = $3 WHERE cmd_id = $1', params: [c.id, c.status, c.verifyNote] });
        flow.set('ex_cmds', cmds);
    }
    const statusTxt = rep.status === 0 ? 'ok' : (REPORT_ERR[rep.status] || rep.status);
    flow.set('ex_lastReport', { t: now, fcnt: p.fCnt, cmd: name, status: rep.status, statusTxt: statusTxt, cfgTxt: cfgTxt, counter: rep.counter, bootIdx: rep.bootIdx });
    db.push({
        query: 'INSERT INTO config_reports (dev_eui, f_cnt, last_cmd, status, interval_s, dr, tx_power, adr, confirmed, cmd_counter, cmd_id, payload_hex, nb_trans, rx_max_ms, boot_index, channel_mode, fixed_channel, chan_mask) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18)',
        params: [devEui, p.fCnt, rep.lastCmd, rep.status, rep.interval_s, rep.dr, rep.tx_power, rep.adr, rep.confirmed, rep.counter, c ? c.id : null, bytes.toString('hex'), rep.nbTrans, rep.rxMaxMs, rep.bootIdx, rep.chanMode, rep.fixedCh, rep.chanMask]
    });

    const recentR = flow.get('ex_recent') || [];
    recentR.push({
        t: now, kind: 'report', fcnt: p.fCnt, gap: null, rep: isRepeat, lost: null, rssi: rx.rssi, snr: rx.snr, dr: p.dr,
        sf: lora.spreadingFactor, freq: tx.frequency, foff: null, rssis: null,
        uid: rx.uplinkId != null ? String(rx.uplinkId) : null, cfgInt: null, seq: null, run: run ? run.run_id : null,
        conf: typeof p.confirmed === 'boolean' ? p.confirmed : null,
        repTxt: (isBootRep ? (rep.bootIdx > 1 ? '↻ repetição ' + rep.bootIdx + '/3 do report de partida (mesmo reinício)' : '🔁 REINÍCIO DETECTADO · report de partida' + (rep.bootIdx ? ' 1/3' : '')) : name + (rep.bootIdx ? ' · índice de partida ' + rep.bootIdx : '')) + ' → ' + statusTxt + ' · ' + cfgTxt,
        repOk: rep.status === 0, boot: isBootRep && !(rep.bootIdx > 1)
    });
    while (recentR.length > 30) recentR.shift();
    flow.set('ex_recent', recentR);
    return [db, {}, {}];
}

const recent = flow.get('ex_recent') || [];
recent.push({
    t: now, fcnt: p.fCnt, gap: gap, rep: isRepeat, lost: fcntGap, rssi: rx.rssi, snr: rx.snr, dr: p.dr,
    sf: lora.spreadingFactor, freq: tx.frequency, foff: null, rssis: null,
    uid: rx.uplinkId != null ? String(rx.uplinkId) : null, cfgInt: replay ? (loopPeriod ? Math.round(loopPeriod * 100) / 100 : null) : (cfg.interval_s ?? null),
    seq: s.seq ?? null, run: run ? run.run_id : null,
    conf: typeof p.confirmed === 'boolean' ? p.confirmed : null
});
while (recent.length > 30) recent.shift();
flow.set('ex_recent', recent);

let cfgPanel = null;
const db = [dbMsg];
const FIELD = { SET_INTERVAL: 'interval_s', SET_DATARATE: 'dr', SET_ADR: 'adr', SET_CONFIRMED: 'confirmed', SET_CHANNEL: 'channel' };
const cmds = flow.get('ex_cmds') || [];
cmds.forEach(c => {
    if (c.verify !== 'pending' || !['SENT', 'ACKED', 'NACKED'].includes(c.status)) return;
    c.upAfter = (c.upAfter || 0) + 1;
    const v = c.value;
    const ok = (note) => {
        c.verify = 'ok'; c.verifyNote = note;
        if (c.status !== 'ACKED') {
            c.status = 'APPLIED';
            db.push({ query: "UPDATE config_commands SET status = 'APPLIED', error = $2 WHERE cmd_id = $1", params: [c.id, 'sem ACK LoRaWAN; efeito observado: ' + note] });
        }
        if (FIELD[c.command]) cfg[FIELD[c.command]] = (c.command === 'SET_ADR' || c.command === 'SET_CONFIRMED') ? v === 'true' : Number(v);
        flow.set('ex_cfg', cfg);
        const srcP = flow.get('ex_cfg_src') || {}, fk = FIELD[c.command], curS = srcP[fk];
        if (fk && !(curS && curS.src === 'report' && curS.t >= (c.createdAt || 0))) { srcP[fk] = { src: 'pacotes', t: Date.now() }; flow.set('ex_cfg_src', srcP); }
    };
    const fail = (note) => { c.verify = 'fail'; c.verifyNote = note; };
    if (c.command === 'SET_DATARATE') {
        if (p.dr === Number(v)) ok('DR observado = ' + p.dr);
        else if (c.upAfter >= 4) fail('DR observado ' + p.dr + ' ≠ ' + v);
    } else if (c.command === 'SET_INTERVAL') {

        if (c.upAfter >= 2 && gap !== null) {
            const n = Number(v);
            if (gap >= n - 1 && gap <= n + Math.max(6, 0.2 * n)) ok('intervalo medido ' + gap.toFixed(2) + ' s');
            else if (c.upAfter >= 6) fail('intervalo medido ' + gap.toFixed(2) + ' s ≠ ' + v + ' s');
        }
    } else if (c.command === 'SET_CONFIRMED') {
        if (!!p.confirmed === (v === 'true')) ok('uplinks ' + (p.confirmed ? 'confirmados' : 'não confirmados') + ' observados');
        else if (c.upAfter >= 4) fail('uplinks ainda ' + (p.confirmed ? 'confirmados' : 'não confirmados'));
    } else if (c.command === 'SET_CHANNEL') {

        const want = Number(v);
        c.freqs = c.freqs || [];
        if (tx.frequency && !c.freqs.includes(tx.frequency)) c.freqs.push(tx.frequency);
        if (want === 255) {
            if (c.freqs.length >= 2) ok('hopping: uplinks vistos em ' + c.freqs.length + ' canais');
            else if (c.upAfter >= 8) fail('uplinks ainda em um único canal');
        } else if (tx.frequency === CH_HZ[want]) ok('uplink em ' + CH_MHZ[want] + ' MHz');
        else if (c.upAfter >= 4) fail('uplink em ' + (tx.frequency / 1e6).toFixed(1) + ' MHz, esperado ' + CH_MHZ[want] + ' MHz');
    } else if (c.command === 'SET_ADR') {
        if (p.adr === (v === 'true')) ok('bit ADR = ' + (p.adr ? 'ON' : 'OFF') + ' no uplink');
        else if (c.upAfter >= 4) fail('bit ADR no uplink = ' + (p.adr ? 'ON' : 'OFF'));
    }
    cfgPanel = {};
});
flow.set('ex_cmds', cmds);

return [db, {}, cfgPanel];
