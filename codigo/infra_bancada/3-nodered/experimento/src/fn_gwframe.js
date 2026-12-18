
const p = msg.payload;
if (!p || !p.rxInfo) return null;
const rx = Array.isArray(p.rxInfo) ? p.rxInfo[0] : p.rxInfo;
if (!rx || rx.uplinkId == null || !p.phyPayload) return null;

const m = flow.get('ex_uid2phy') || {};
m['u' + rx.uplinkId] = p.phyPayload;
const k = Object.keys(m);
for (let i = 0; i < k.length - 300; i++) delete m[k[i]];
flow.set('ex_uid2phy', m);

return [{
    query: 'INSERT INTO gw_frames (uplink_id, gateway_id, phy_payload, frequency_hz, rssi_dbm, snr_db) VALUES ($1,$2,$3,$4,$5,$6) ON CONFLICT (uplink_id) DO NOTHING',
    params: [rx.uplinkId, rx.gatewayId || null, p.phyPayload, (p.txInfo && p.txInfo.frequency) || null, rx.rssi ?? null, rx.snr ?? null]
}, {}];
