const rows = Array.isArray(msg.payload) ? msg.payload : [];
const cols = rows.length ? Object.keys(rows[0]).filter(k => k !== 'raw') : ['sem_dados'];
function cell(v) {
    if (v === null || v === undefined) return '';
    if (typeof v === 'object' && typeof v.toISOString === 'function') v = v.toISOString();
    else if (typeof v === 'object') v = JSON.stringify(v);
    v = String(v);
    return /[",\n;]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v;
}
msg.payload = [cols.join(',')].concat(rows.map(r => cols.map(c => cell(r[c])).join(','))).join('\n') + '\n';
msg.headers = { 'Content-Type': 'text/csv; charset=utf-8', 'Content-Disposition': 'attachment; filename="' + (msg.filename || 'export.csv') + '"' };
return msg;
