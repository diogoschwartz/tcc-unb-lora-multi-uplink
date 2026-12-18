const size = (f) => { try { return fs.statSync(f).size; } catch (e) { return null; } };
let backups = [];
try {
    const d = '/opt/tcc/experimento/backups';
    backups = fs.readdirSync(d).filter(f => f.endsWith('.dump')).sort().reverse()
        .map(f => ({ name: f, size: size(d + '/' + f) }));
} catch (e) { }
return {
    payload: {
        stats: flow.get('ex_maint_stats') || null,
        csvSize: size('/opt/tcc/.node-red/chirpstack_data.csv'),
        backups: backups.slice(0, 5),
        nBackups: backups.length,
        running: !!flow.get('ex_run'),
        msg: flow.get('ex_maint_msg') || null,
        t: Date.now()
    }
};
