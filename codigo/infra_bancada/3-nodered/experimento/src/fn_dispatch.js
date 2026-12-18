

const cmds = flow.get('ex_cmds') || [];

const busy = cmds.some(c => (c.status === 'QUEUED' || c.status === 'SENT') && Date.now() - (c.createdAt || 0) < 10 * 60 * 1000);
if (busy) return null;
const c = cmds.find(x => x.status === 'WAITING');
if (!c) return null;

const t = flow.get('ex_target');
const run = flow.get('ex_run');
const bytes = Buffer.from(c.bytes, 'hex');
c.status = 'QUEUED';
c.createdAt = Date.now();
flow.set('ex_cmds', cmds);
return [
    {
        topic: 'application/' + t.appId + '/device/' + t.devEui + '/command/down',
        payload: JSON.stringify({ id: c.id, devEui: t.devEui, confirmed: true, fPort: 10, data: bytes.toString('base64') })
    },
    {
        query: 'INSERT INTO config_commands (cmd_id, run_id, dev_eui, command, value, bytes_hex) VALUES ($1,$2,$3,$4,$5,$6)',
        params: [c.id, run ? run.run_id : null, t.devEui, c.command, c.value, c.bytes]
    },
    {}
];
