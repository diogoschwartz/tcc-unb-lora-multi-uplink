

const a = msg.payload || {};
const out = [null, null, null, null, null, null, null];
const say = (txt, ok) => { flow.set('ex_maint_msg', { t: Date.now(), txt: txt, ok: ok !== false }); out[2] = {}; };
const STATS = { topic: 'stats', query: flow.get('ex_q_stats') };
const ts = () => new Date().toISOString().replace(/[-:]/g, '').replace('T', '_').slice(0, 15);
const running = flow.get('ex_run');

switch (msg.topic) {
    case 'maint_stats':
        out[0] = STATS;
        break;

    case 'clear_screen': {

        const keep = (flow.get('ex_cmds') || []).filter(c => c.status === 'QUEUED' || c.status === 'SENT' || c.verify === 'pending');
        flow.set('ex_cmds', keep);
        flow.set('ex_recent', []);
        flow.set('ex_lastReport', null);
        flow.set('ex_lastLog', null);
        flow.set('ex_cfg_error', null);
        flow.set('ex_last_finished', null);
        flow.set('ex_lastError', null);
        say('Tela limpa (os dados continuam no banco).');
        out[3] = {}; out[4] = {}; out[5] = {};
        break;
    }

    case 'delete_run': {
        const id = Number(a.run_id);
        if (!Number.isInteger(id)) { say('Teste inválido.', false); break; }
        if (running && running.run_id === id) { say('Finalize o teste #' + id + ' antes de apagá-lo.', false); break; }
        out[0] = { topic: 'deleted', label: 'Teste #' + id + ' apagado (com seus pacotes).', query: 'DELETE FROM test_runs WHERE run_id = $1', params: [id] };
        break;
    }

    case 'purge_free':

        out[0] = {
            topic: 'deleted', label: 'Pacotes fora de teste e dados brutos órfãos apagados.',
            query: "DELETE FROM uplinks WHERE run_id IS NULL; " +
                   "DELETE FROM gw_frames g WHERE received_at < now() - interval '1 minute' AND NOT EXISTS (SELECT 1 FROM uplinks u WHERE u.uplink_id = g.uplink_id); " +
                   "DELETE FROM gw_rxpk x WHERE logged_at < now() - interval '1 minute' AND NOT EXISTS (SELECT 1 FROM gw_frames g WHERE g.phy_payload = x.phy_payload); " +
                   "DELETE FROM config_reports WHERE received_at < now() - interval '1 minute' AND (cmd_id IS NULL OR cmd_id NOT IN (SELECT cmd_id FROM config_commands)); " +
                   "DELETE FROM config_commands WHERE run_id IS NULL AND status NOT IN ('QUEUED', 'SENT');"
        };
        break;

    case 'backup':
    case 'wipe_all': {
        if (msg.topic === 'wipe_all') {
            if (String(a.confirm || '').trim().toUpperCase() !== 'APAGAR') { say('Digite APAGAR para confirmar.', false); break; }
            if (running) { say('Finalize o teste em andamento antes de zerar o banco.', false); break; }
        }
        const file = '/opt/tcc/experimento/backups/doppler_study_' + ts() + '.dump';
        out[1] = {
            maint: msg.topic, file: file,
            payload: 'docker exec chirpstack-docker-postgres-1 pg_dump -U chirpstack -Fc doppler_study > ' + file
        };
        say('Gerando backup ' + file.split('/').pop() + '…');
        break;
    }

    case 'rotate_csv': {
        const src = '/opt/tcc/.node-red/chirpstack_data.csv';
        const dst = '/opt/tcc/.node-red/archive/chirpstack_data_' + ts() + '.csv';
        const header = 'time,deviceName,devEui,dr,fCnt,fPort,rssi,snr,freq,nodeId,sourcePacketSeq,payloadType,sensorDataValid,temp,humidity,soilMoisture,batteryMv,uptimeS,gapSeconds,missedThisMsg,missedTotal\n';
        try {
            fs.mkdirSync('/opt/tcc/.node-red/archive', { recursive: true });
            fs.renameSync(src, dst);
            fs.writeFileSync(src, header);
            say('CSV do painel ChirpStack arquivado em archive/' + dst.split('/').pop() + ' e reiniciado.');
        } catch (e) {
            say('Falha ao arquivar o CSV: ' + e.message, false);
        }
        break;
    }
}
return out;
