const id = String(msg.req.params.id || '').replace(/\.csv$/, '');
if (id === 'all') {
    msg.query = 'SELECT * FROM uplinks_full WHERE run_id IS NOT NULL ORDER BY run_id, id';
    msg.filename = 'doppler_todos_testes_uplinks.csv';
} else if (/^\d+$/.test(id)) {
    msg.query = 'SELECT * FROM uplinks_full WHERE run_id = $1 ORDER BY id';
    msg.params = [Number(id)];
    msg.filename = 'doppler_teste_' + id + '.csv';
} else {
    msg.statusCode = 400;
    msg.payload = 'Use /experimento/export/run/<run_id> ou /experimento/export/run/all';
    return [null, msg];
}
return [msg, null];
