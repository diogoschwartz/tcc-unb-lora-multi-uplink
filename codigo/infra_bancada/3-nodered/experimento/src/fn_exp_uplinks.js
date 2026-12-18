
const q = msg.req.query || {};
const where = [], params = [];
if (q.from) { params.push(q.from); where.push('received_at >= $' + params.length); }
if (q.to) { params.push(q.to); where.push('received_at < $' + params.length); }
msg.query = 'SELECT * FROM uplinks_full' + (where.length ? ' WHERE ' + where.join(' AND ') : '') + ' ORDER BY id';
msg.params = params;
msg.filename = 'doppler_uplinks.csv';
return msg;
