
CREATE TABLE IF NOT EXISTS test_runs (
    run_id          serial PRIMARY KEY,
    label           text NOT NULL,
    doppler_value   double precision,
    doppler_unit    text DEFAULT 'kHz',
    notes           text,
    dev_eui         text,
    started_at      timestamptz NOT NULL DEFAULT now(),
    ended_at        timestamptz,
    cfg_interval_s  integer,
    cfg_dr          smallint,
    cfg_tx_power    smallint,
    cfg_adr         boolean,
    cfg_confirmed   boolean,
    replay_period_s double precision,
    dev_addr        text
);

CREATE TABLE IF NOT EXISTS uplinks (
    id              bigserial PRIMARY KEY,
    run_id          integer REFERENCES test_runs(run_id) ON DELETE CASCADE,
    source          text NOT NULL DEFAULT 'nodered',
    received_at     timestamptz NOT NULL DEFAULT now(),
    cs_time         timestamptz,
    gw_time         timestamptz,
    dev_eui         text,
    device_name     text,
    dev_addr        text,
    f_cnt           integer,
    f_port          integer,
    confirmed       boolean,
    adr             boolean,
    dr              smallint,
    sf              smallint,
    bandwidth_hz    integer,
    code_rate       text,
    frequency_hz    bigint,
    rssi_dbm        integer,
    snr_db          double precision,
    gateway_id      text,
    uplink_id       bigint,
    channel         integer,
    rf_chain        integer,
    is_repeat       boolean NOT NULL DEFAULT false,
    gap_s           double precision,
    fcnt_gap        integer,
    cfg_interval_s  integer,
    payload_hex     text,
    node_id         integer,
    source_seq      bigint,
    payload_type    integer,
    temp_c          double precision,
    humidity_pct    double precision,
    battery_mv      integer,
    uptime_s        bigint,
    raw             jsonb
);
CREATE INDEX IF NOT EXISTS uplinks_run_idx  ON uplinks(run_id);
CREATE INDEX IF NOT EXISTS uplinks_time_idx ON uplinks(received_at);
CREATE INDEX IF NOT EXISTS uplinks_uid_idx  ON uplinks(uplink_id);

CREATE TABLE IF NOT EXISTS gw_frames (
    uplink_id       bigint PRIMARY KEY,
    gateway_id      text,
    received_at     timestamptz NOT NULL DEFAULT now(),
    phy_payload     text,
    frequency_hz    bigint,
    rssi_dbm        integer,
    snr_db          double precision
);
CREATE INDEX IF NOT EXISTS gw_frames_phy_idx ON gw_frames(phy_payload);

CREATE TABLE IF NOT EXISTS gw_rxpk (
    id              bigserial PRIMARY KEY,
    logged_at       timestamptz NOT NULL DEFAULT now(),
    phy_payload     text,
    tmst            bigint,
    freq_mhz        double precision,
    chan            integer,
    rfch            integer,
    datr            text,
    codr            text,
    stat            integer,
    rssi_dbm        integer,
    rssis_dbm       integer,
    lsnr_db         double precision,
    foff_hz         integer,
    size            integer
);
CREATE INDEX IF NOT EXISTS gw_rxpk_phy_idx ON gw_rxpk(phy_payload);

CREATE TABLE IF NOT EXISTS config_commands (
    cmd_id          uuid PRIMARY KEY,
    run_id          integer REFERENCES test_runs(run_id) ON DELETE CASCADE,
    dev_eui         text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    command         text NOT NULL,
    value           text,
    bytes_hex       text,
    status          text NOT NULL DEFAULT 'QUEUED',
    tx_at           timestamptz,
    ack_at          timestamptz,
    f_cnt_down      integer,
    error           text
);

CREATE OR REPLACE FUNCTION phy_devaddr(p text) RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN length(decode(p, 'base64')) >= 8 THEN
    encode(substring(decode(p, 'base64') from 5 for 1) || substring(decode(p, 'base64') from 4 for 1) ||
           substring(decode(p, 'base64') from 3 for 1) || substring(decode(p, 'base64') from 2 for 1), 'hex') END
$$;
CREATE OR REPLACE FUNCTION phy_fcnt(p text) RETURNS integer LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN length(decode(p, 'base64')) >= 8 THEN
    get_byte(decode(p, 'base64'), 6) + 256 * get_byte(decode(p, 'base64'), 7) END
$$;

CREATE OR REPLACE VIEW uplinks_full AS
SELECT u.*,
       r.label       AS run_label,
       r.doppler_value AS run_doppler_value, r.doppler_unit AS run_doppler_unit,
       x.foff_hz,
       x.rssis_dbm,
       x.lsnr_db     AS pf_lsnr_db,
       x.tmst        AS pf_tmst,
       CASE WHEN u.gap_s IS NOT NULL AND u.cfg_interval_s IS NOT NULL
            THEN u.gap_s - u.cfg_interval_s END AS gap_error_s
FROM uplinks u
LEFT JOIN test_runs r ON r.run_id = u.run_id
LEFT JOIN gw_frames g ON g.uplink_id = u.uplink_id
LEFT JOIN LATERAL (
    SELECT * FROM gw_rxpk p
    WHERE p.phy_payload = g.phy_payload
      AND p.logged_at BETWEEN u.received_at - interval '10 s' AND u.received_at + interval '10 s'
    ORDER BY abs(EXTRACT(EPOCH FROM (p.logged_at - u.received_at))) LIMIT 1
) x ON true;

CREATE OR REPLACE VIEW run_summary AS
SELECT r.run_id, r.label, r.doppler_value, r.doppler_unit, r.notes, r.dev_eui,
       r.started_at, r.ended_at,
       EXTRACT(EPOCH FROM (COALESCE(r.ended_at, now()) - r.started_at)) AS duration_s,
       r.cfg_interval_s, r.cfg_dr, r.cfg_tx_power, r.cfg_adr, r.cfg_confirmed,
       count(DISTINCT u.f_cnt)                              AS packets_received,
       count(u.id)                                          AS uplink_rows,
       count(u.id) FILTER (WHERE u.is_repeat)               AS repeats_received,
       min(u.f_cnt)                                         AS fcnt_first,
       max(u.f_cnt)                                         AS fcnt_last,
       CASE WHEN count(u.id) > 0 THEN max(u.f_cnt) - min(u.f_cnt) + 1 END AS packets_expected_fcnt,
       CASE WHEN count(u.id) > 0 THEN (max(u.f_cnt) - min(u.f_cnt) + 1) - count(DISTINCT u.f_cnt) END AS packets_lost,
       CASE WHEN count(u.id) > 0 AND max(u.f_cnt) >= min(u.f_cnt)
            THEN round((100.0 * count(DISTINCT u.f_cnt) / (max(u.f_cnt) - min(u.f_cnt) + 1))::numeric, 2) END AS pdr_pct,
       CASE WHEN r.cfg_interval_s > 0
            THEN floor(EXTRACT(EPOCH FROM (COALESCE(r.ended_at, now()) - r.started_at)) / r.cfg_interval_s) END AS packets_expected_time,
       round(avg(u.rssi_dbm)::numeric, 2)         AS rssi_mean_dbm,
       round(stddev_samp(u.rssi_dbm)::numeric, 2) AS rssi_std_dbm,
       min(u.rssi_dbm) AS rssi_min_dbm, max(u.rssi_dbm) AS rssi_max_dbm,
       round(avg(u.snr_db)::numeric, 2)           AS snr_mean_db,
       round(stddev_samp(u.snr_db)::numeric, 2)   AS snr_std_db,
       min(u.snr_db) AS snr_min_db, max(u.snr_db) AS snr_max_db,
       round(avg(u.foff_hz)::numeric, 1)          AS foff_mean_hz,
       round(stddev_samp(u.foff_hz)::numeric, 1)  AS foff_std_hz,
       min(u.foff_hz) AS foff_min_hz, max(u.foff_hz) AS foff_max_hz,
       round(avg(u.gap_s)::numeric, 3)            AS gap_mean_s,
       round(stddev_samp(u.gap_s)::numeric, 3)    AS gap_std_s,
       round(avg(u.gap_error_s)::numeric, 3)      AS gap_error_mean_s,
       string_agg(DISTINCT u.dr::text, ',')       AS dr_seen,
       r.replay_period_s,
       CASE WHEN r.replay_period_s > 0
            THEN floor(EXTRACT(EPOCH FROM (COALESCE(r.ended_at, now()) - r.started_at)) / r.replay_period_s) END AS replay_expected,
       CASE WHEN r.replay_period_s > 0 AND EXTRACT(EPOCH FROM (COALESCE(r.ended_at, now()) - r.started_at)) >= r.replay_period_s
            THEN round((100.0 * count(u.id) / floor(EXTRACT(EPOCH FROM (COALESCE(r.ended_at, now()) - r.started_at)) / r.replay_period_s))::numeric, 2) END AS replay_pdr_pct,
       max(ph.phy_ok)            AS phy_ok,
       max(ph.phy_crc_err)       AS phy_crc_err,
       max(ph.phy_foff_mean_hz)  AS phy_foff_mean_hz,
       max(ph.phy_foff_std_hz)   AS phy_foff_std_hz,
       max(ph.phy_rssis_mean_dbm) AS phy_rssis_mean_dbm,
       max(ph.phy_lsnr_mean_db)  AS phy_lsnr_mean_db,
       max(ph.phy_lsnr_min_db)   AS phy_lsnr_min_db,
       count(u.id) FILTER (WHERE u.confirmed IS TRUE)  AS uplinks_confirmed,
       count(u.id) FILTER (WHERE u.confirmed IS FALSE) AS uplinks_unconfirmed,
       (SELECT count(*) FROM config_reports cr WHERE cr.dev_eui = r.dev_eui AND cr.last_cmd = 0
         AND cr.received_at >= r.started_at AND cr.received_at < COALESCE(r.ended_at, now())
         AND NOT EXISTS (SELECT 1 FROM config_reports p WHERE p.dev_eui = cr.dev_eui AND p.last_cmd = 0 AND p.id < cr.id
                         AND p.received_at > cr.received_at - interval '30 seconds')) AS device_boots
FROM test_runs r
LEFT JOIN uplinks_full u ON u.run_id = r.run_id
LEFT JOIN LATERAL (
    SELECT count(*) FILTER (WHERE x.stat = 1 AND phy_devaddr(x.phy_payload) = r.dev_addr) AS phy_ok,
           count(*) FILTER (WHERE x.stat = -1)                                         AS phy_crc_err,
           round(avg(x.foff_hz) FILTER (WHERE x.stat = 1 AND phy_devaddr(x.phy_payload) = r.dev_addr)::numeric, 1) AS phy_foff_mean_hz,
           round(stddev_samp(x.foff_hz) FILTER (WHERE x.stat = 1 AND phy_devaddr(x.phy_payload) = r.dev_addr)::numeric, 1) AS phy_foff_std_hz,
           round(avg(x.rssis_dbm) FILTER (WHERE x.stat = 1 AND phy_devaddr(x.phy_payload) = r.dev_addr)::numeric, 1) AS phy_rssis_mean_dbm,
           round(avg(x.lsnr_db) FILTER (WHERE x.stat = 1 AND phy_devaddr(x.phy_payload) = r.dev_addr)::numeric, 2) AS phy_lsnr_mean_db,
           min(x.lsnr_db) FILTER (WHERE x.stat = 1 AND phy_devaddr(x.phy_payload) = r.dev_addr)              AS phy_lsnr_min_db
    FROM gw_rxpk x
    WHERE x.logged_at >= r.started_at AND x.logged_at < COALESCE(r.ended_at, now())
) ph ON true
GROUP BY r.run_id;

CREATE TABLE IF NOT EXISTS config_reports (
    id              bigserial PRIMARY KEY,
    received_at     timestamptz NOT NULL DEFAULT now(),
    dev_eui         text,
    f_cnt           integer,
    last_cmd        smallint,
    status          smallint,
    interval_s      integer,
    dr              smallint,
    tx_power        smallint,
    adr             boolean,
    confirmed       boolean,
    cmd_counter     integer,
    cmd_id          uuid,
    payload_hex     text
);
ALTER TABLE config_reports ADD COLUMN IF NOT EXISTS nb_trans    smallint;
ALTER TABLE config_reports ADD COLUMN IF NOT EXISTS rx_max_ms   integer;
ALTER TABLE config_reports ADD COLUMN IF NOT EXISTS boot_index  smallint;
ALTER TABLE config_reports ADD COLUMN IF NOT EXISTS channel_mode  smallint;
ALTER TABLE config_reports ADD COLUMN IF NOT EXISTS fixed_channel smallint;
ALTER TABLE config_reports ADD COLUMN IF NOT EXISTS chan_mask     integer;

CREATE OR REPLACE VIEW run_phy_frames AS
SELECT r.run_id, x.*, phy_devaddr(x.phy_payload) AS phy_dev_addr, phy_fcnt(x.phy_payload) AS phy_f_cnt,
       (x.stat = 1 AND phy_devaddr(x.phy_payload) = r.dev_addr) AS from_device
FROM test_runs r
JOIN gw_rxpk x ON x.logged_at >= r.started_at AND x.logged_at < COALESCE(r.ended_at, now());
