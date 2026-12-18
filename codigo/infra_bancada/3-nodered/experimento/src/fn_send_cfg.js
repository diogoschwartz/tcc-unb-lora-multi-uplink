

if (msg.topic !== 'send_config') return null;
const t = flow.get('ex_target');
const cfg = flow.get('ex_cfg') || {};
const f = (msg.payload && msg.payload.fields) || {};
const want = (k) => f[k] && f[k].send;
const errs = [];
const list = [];

if (want('interval_s')) {
    const s = Math.round(Number(f.interval_s.value));
    if (!(s >= 5 && s <= 3600)) errs.push('Intervalo deve estar entre 5 e 3600 s (mínimo do firmware)');
    else list.push({ command: 'SET_INTERVAL', value: String(s), bytes: [0x01, (s >> 8) & 0xFF, s & 0xFF], desc: 'Intervalo = ' + s + ' s' });
}
if (want('dr')) {
    const d = Number(f.dr.value);
    if (!(Number.isInteger(d) && d >= 0 && d <= 6)) errs.push('Data Rate deve ser DR0–DR6');
    else list.push({ command: 'SET_DATARATE', value: String(d), bytes: [0x03, d], desc: 'Data Rate = DR' + d });
}
if (want('tx_power')) {
    const pw = Number(f.tx_power.value);
    if (!(Number.isInteger(pw) && pw >= 0 && pw <= 7)) errs.push('TX Power deve ser 0–7');
    else list.push({ command: 'SET_TXPOWER', value: String(pw), bytes: [0x02, pw], desc: 'TX Power = ' + pw });
}
if (want('adr')) {
    const a = f.adr.value === true || f.adr.value === 'true';
    list.push({ command: 'SET_ADR', value: String(a), bytes: [0x04, a ? 1 : 0], desc: 'ADR = ' + (a ? 'ON' : 'OFF') });
}
if (want('confirmed')) {
    const c = f.confirmed.value === true || f.confirmed.value === 'true';
    list.push({ command: 'SET_CONFIRMED', value: String(c), bytes: [0x05, c ? 1 : 0], desc: 'Uplinks confirmados = ' + (c ? 'ON' : 'OFF') });
}
if (want('channel')) {

    const ch = Number(f.channel.value);
    const MHZ = ['868,1', '868,3', '868,5'];
    if (![0, 1, 2, 255].includes(ch)) errs.push('Canal deve ser 868,1 / 868,3 / 868,5 MHz ou hopping');
    else list.push({ command: 'SET_CHANNEL', value: String(ch), bytes: [0x09, ch], desc: ch === 255 ? 'Canal = hopping (868,1 · 868,3 · 868,5 MHz)' : 'Canal fixo = ' + MHZ[ch] + ' MHz' });
}
if (!errs.length && !list.length) errs.push('Nenhum campo marcado para envio');

const adrCmd = list.find(c => c.command === 'SET_ADR');
if (list.some(c => c.command === 'SET_DATARATE')) {
    if (adrCmd && adrCmd.value === 'true') errs.push('Data Rate fixo não funciona com ADR ON: escolha ADR = OFF');
    else if (!adrCmd && cfg.adr === true) errs.push('O device está com ADR ON: marque também ADR = OFF para mudar o Data Rate');
}
if (errs.length) {
    flow.set('ex_cfg_error', errs.join(' · '));
    return [null, null, {}];
}
flow.set('ex_cfg_error', null);

const iv = list.findIndex(c => c.command === 'SET_INTERVAL');
if (iv >= 0) {
    const [c] = list.splice(iv, 1);
    if (cfg.interval_s == null || Number(c.value) < cfg.interval_s) list.unshift(c); else list.push(c);
}

function uuid() {
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, ch => {
        const r = Math.random() * 16 | 0;
        return (ch === 'x' ? r : (r & 0x3 | 0x8)).toString(16);
    });
}

const ia = list.findIndex(c => c.command === 'SET_ADR');
if (ia > 0) list.unshift(list.splice(ia, 1)[0]);

const batch = msg.batch || uuid().slice(0, 8);
const cmds = flow.get('ex_cmds') || [];
const now = Date.now();
list.forEach(c => {
    c.id = uuid();
    c.batch = batch;
    c.status = 'WAITING';
    c.createdAt = now;
    c.bytes = Buffer.from(c.bytes).toString('hex');
    cmds.push(c);
});
while (cmds.length > 30) cmds.shift();
flow.set('ex_cmds', cmds);
return [null, null, {}];
