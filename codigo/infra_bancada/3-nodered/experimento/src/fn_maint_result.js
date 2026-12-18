

const out = [null, {}, null, null, null, null];
const say = (txt, ok) => flow.set('ex_maint_msg', { t: Date.now(), txt: txt, ok: ok !== false });
const again = () => ({ topic: 'stats', query: flow.get('ex_q_stats') });

if (msg.maint) {

    const code = msg.payload && typeof msg.payload === 'object' ? msg.payload.code : msg.payload;
    const name = msg.file.split('/').pop();
    if (code !== 0) {
        say('Backup falhou (código ' + code + '). Nada foi apagado.', false);
        return out;
    }
    if (msg.maint === 'backup') {
        say('Backup salvo: ' + name);
        return out;
    }
    say('Backup salvo (' + name + '). Zerando o banco…');
    out[0] = {
        topic: 'wiped',
        query: 'TRUNCATE test_runs, uplinks, gw_frames, gw_rxpk, config_commands, config_reports RESTART IDENTITY CASCADE',
        file: name
    };
    return out;
}

switch (msg.topic) {
    case 'stats':
        flow.set('ex_maint_stats', (msg.payload && msg.payload[0]) || null);
        break;
    case 'deleted':
        say(msg.label);
        flow.set('ex_last_finished', null);
        out[0] = again();
        out[4] = {};
        out[5] = { topic: 'refresh_runs' };
        break;
    case 'wiped':
        flow.set('ex_cmds', []);
        flow.set('ex_recent', []);
        flow.set('ex_lastReport', null);
        flow.set('ex_run_summary', null);
        flow.set('ex_last_finished', null);
        flow.set('ex_lastError', null);
        say('Banco zerado. Backup em ~/experimento/backups/' + msg.file);
        out[0] = again();
        out[2] = {}; out[3] = {}; out[4] = {};
        out[5] = { topic: 'refresh_runs' };
        break;
}
return out;
