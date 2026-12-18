
const id = String(msg.req.params.id || '');
if (!/^\d+$/.test(id)) {
    msg.statusCode = 400;
    msg.payload = 'Use /experimento/export/phy/<run_id>';
    return [null, msg];
}
msg.query = 'SELECT * FROM run_phy_frames WHERE run_id = $1 ORDER BY id';
msg.params = [Number(id)];
msg.filename = 'doppler_teste_' + id + '_phy.csv';
return [msg, null];
