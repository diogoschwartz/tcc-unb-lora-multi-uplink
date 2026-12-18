
let buf = (context.get('buf') || '') + String(msg.payload);
const lines = buf.split('\n');
context.set('buf', lines.pop());

const db = [];
const m = flow.get('ex_phy2rx') || {};
for (const line of lines) {
    const i = line.indexOf('JSON up: ');
    if (i < 0 || line.indexOf('"rxpk"') < 0) continue;
    let j;
    try { j = JSON.parse(line.slice(i + 9)); } catch (e) { continue; }
    for (const r of (j.rxpk || [])) {
        db.push({
            query: 'INSERT INTO gw_rxpk (phy_payload, tmst, freq_mhz, chan, rfch, datr, codr, stat, rssi_dbm, rssis_dbm, lsnr_db, foff_hz, size) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)',
            params: [r.data ?? null, r.tmst ?? null, r.freq ?? null, r.chan ?? null, r.rfch ?? null,
                     r.datr != null ? String(r.datr) : null, r.codr ?? null, r.stat ?? null,
                     r.rssi ?? null, r.rssis ?? null, r.lsnr ?? null, r.foff ?? null, r.size ?? null]
        });

        if (r.data) {
            const list = Array.isArray(m[r.data]) ? m[r.data] : [];
            list.push({ t: Date.now(), foff: r.foff, rssis: r.rssis });
            m[r.data] = list.slice(-5);
        }
    }
}
if (!db.length) return null;
const k = Object.keys(m);
for (let i = 0; i < k.length - 300; i++) delete m[k[i]];
flow.set('ex_phy2rx', m);
return [db, {}];
