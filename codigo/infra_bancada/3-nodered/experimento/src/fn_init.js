
flow.set('ex_target', {
    appId: '00000000-0000-0000-0000-000000000001',
    devEui: '0000000000000001'
});
flow.set('ex_q_runs',
    'SELECT run_id, label, doppler_value, doppler_unit, started_at, ended_at, duration_s, ' +
    'cfg_interval_s, cfg_dr, cfg_tx_power, packets_received, packets_lost, pdr_pct, device_boots, ' +
    'rssi_mean_dbm, snr_mean_db, foff_mean_hz, gap_mean_s, notes, uplink_rows, replay_period_s, replay_expected, ' +
    'replay_pdr_pct, phy_ok, phy_crc_err, phy_foff_mean_hz, uplinks_confirmed, uplinks_unconfirmed ' +
    'FROM run_summary ORDER BY run_id DESC LIMIT 100');
flow.set('ex_q_stats',
    'SELECT (SELECT count(*) FROM test_runs) AS runs, (SELECT count(*) FROM uplinks) AS uplinks, ' +
    '(SELECT count(*) FROM uplinks WHERE run_id IS NULL) AS uplinks_free, (SELECT count(*) FROM gw_rxpk) AS rxpk, ' +
    '(SELECT count(*) FROM gw_frames) AS frames, (SELECT count(*) FROM config_commands) AS cmds, ' +
    '(SELECT count(*) FROM config_reports) AS reports, pg_size_pretty(pg_database_size(current_database())) AS db_size');
if (!flow.get('ex_cfg')) flow.set('ex_cfg', {});
if (!flow.get('ex_cmds')) flow.set('ex_cmds', []);
if (!flow.get('ex_recent')) flow.set('ex_recent', []);
if (!flow.get('ex_dev')) flow.set('ex_dev', {});

const dev = flow.get('ex_target').devEui;

return [[
    { topic: 'restore_run', query: 'SELECT * FROM test_runs WHERE ended_at IS NULL ORDER BY run_id DESC LIMIT 1' },
    { topic: 'restore_cfg', query: "SELECT DISTINCT ON (command) command, value FROM config_commands WHERE status IN ('ACKED', 'APPLIED', 'REPORTED') AND dev_eui = $1 ORDER BY command, created_at DESC", params: [dev] },
    { topic: 'restore_cmds', query: 'SELECT * FROM config_commands WHERE dev_eui = $1 ORDER BY created_at DESC LIMIT 15', params: [dev] },
    { topic: 'restore_recent', query: 'SELECT * FROM uplinks_full WHERE dev_eui = $1 ORDER BY id DESC LIMIT 30', params: [dev] },
    { topic: 'restore_report', query: 'SELECT * FROM config_reports WHERE dev_eui = $1 ORDER BY id DESC LIMIT 1', params: [dev] },
    { topic: 'restore_boot', query: 'SELECT received_at, f_cnt, boot_index FROM config_reports cr WHERE dev_eui = $1 AND last_cmd = 0 AND NOT EXISTS (SELECT 1 FROM config_reports p WHERE p.dev_eui = cr.dev_eui AND p.last_cmd = 0 AND p.id < cr.id AND p.received_at > cr.received_at - interval \'30 seconds\') ORDER BY id DESC LIMIT 1', params: [dev] },
    { topic: 'runs_list', query: flow.get('ex_q_runs') }
]];
