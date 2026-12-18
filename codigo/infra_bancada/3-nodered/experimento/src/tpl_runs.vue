<template>
  <div class="xr">
    <div class="xr-links">
      <a :href="'/experimento/export/runs.csv'" download>📥 Resumo de todos os testes</a>
      <a :href="'/experimento/export/run/all'" download>📥 Pacotes de todos os testes</a>
      <a :href="'/experimento/export/uplinks.csv'" download>📥 Todos os pacotes (com e sem teste)</a>
      <button class="xr-btn" @click="send({ topic: 'refresh_runs' })">↻ Atualizar</button>
    </div>
    <div class="xr-scroll">
      <table class="xr-list">
        <thead><tr>
          <th>#</th><th>Teste</th><th>Doppler</th><th>Início</th><th>Duração</th><th>Cfg</th><th title="uplinks confirmados / não confirmados">Conf.</th><th title="reinícios do E77 durante o teste (cada reinício envia o report de partida 3 vezes, mas conta uma vez só)">Reinic.</th>
          <th>Receb.</th><th>Perd.</th><th>PDR %</th><th>CRC err</th><th>RSSI</th><th>SNR</th><th>foff (Hz)</th><th>Δt médio</th><th></th>
        </tr></thead>
        <tbody>
          <tr v-for="r in rows" :key="r.run_id" :class="{ running: !r.ended_at }">
            <td>{{ r.run_id }}</td>
            <td :title="r.notes || ''">{{ r.label }}<span v-if="!r.ended_at"> 🔴</span></td>
            <td>{{ r.doppler_value ?? '—' }} {{ r.doppler_value != null ? r.doppler_unit : '' }}</td>
            <td>{{ dt(r.started_at) }}</td>
            <td>{{ dur(r.duration_s) }}</td>
            <td>{{ cfgTxt(r) }}</td>
            <td :title="confTitle(r)">{{ confTxt(r) }}</td>
            <td :class="{ 'xr-bad': r.device_boots > 0 }">{{ r.device_boots ?? '—' }}</td>
            <td>{{ r.replay_period_s ? r.uplink_rows + '/' + (r.replay_expected ?? '—') : r.packets_received }}</td>
            <td>{{ r.replay_period_s ? '' : (r.packets_lost ?? '—') }}</td>
            <td :title="r.replay_period_s ? 'recebidos ÷ esperados pelo período do loop' : 'pelo fCnt'">{{ n(r.replay_period_s ? r.replay_pdr_pct : r.pdr_pct, 1) }}<span v-if="r.replay_period_s" class="xr-tag"> rep</span></td>
            <td>{{ r.phy_crc_err ?? '—' }}</td>
            <td>{{ n(r.rssi_mean_dbm, 1) }}</td>
            <td>{{ n(r.snr_mean_db, 1) }}</td>
            <td>{{ n(r.phy_foff_mean_hz ?? r.foff_mean_hz, 0) }}</td>
            <td>{{ n(r.gap_mean_s, 2) }}</td>
            <td><a :href="'/experimento/export/run/' + r.run_id" download>CSV</a>
              · <a :href="'/experimento/export/phy/' + r.run_id" download title="quadros físicos do gateway (inclui CRC com erro)">PHY</a>
              <button class="xr-del" v-if="r.ended_at" title="Apagar este teste e seus pacotes" @click="del(r)">🗑</button></td>
          </tr>
          <tr v-if="!rows.length"><td colspan="17" class="xr-empty">Nenhum teste ainda. Dê um nome e clique em "Iniciar teste".</td></tr>
        </tbody>
      </table>
    </div>
    <div class="xr-small">
      Banco PostgreSQL <b>doppler_study</b> (127.0.0.1:5432, usuário chirpstack). Tabelas: test_runs, uplinks, gw_rxpk, gw_frames, config_commands.
      Views: <b>run_summary</b> (1 linha por teste) e <b>uplinks_full</b> (pacotes + foff + nome do teste).
    </div>
  </div>
</template>

<script>
export default {
  data() { return { rows: [] } },
  watch: { msg(m) { this.apply(m) } },
  mounted() { this.apply(this.msg) },
  methods: {
    del(r) {
      if (confirm('Apagar o teste #' + r.run_id + ' "' + r.label + '" e todos os seus pacotes? Baixe o CSV antes se precisar.')) {
        this.send({ topic: 'delete_run', payload: { run_id: r.run_id } })
      }
    },
    apply(m) { if (m && m.payload && Array.isArray(m.payload.rows)) this.rows = m.payload.rows },
    cfgTxt(r) {
      const p = []
      if (r.cfg_interval_s != null) p.push(r.cfg_interval_s + ' s')
      if (r.cfg_dr != null) p.push('DR' + r.cfg_dr)
      if (r.cfg_tx_power != null) p.push('P' + r.cfg_tx_power)
      return p.length ? p.join(' · ') : '—'
    },
    confTxt(r) {
      const c = Number(r.uplinks_confirmed || 0), u = Number(r.uplinks_unconfirmed || 0)
      if (!c && !u) return '—'
      if (!u) return '✓ todos (' + c + ')'
      if (!c) return '✗ nenhum (' + u + ')'
      return c + ' / ' + u
    },
    confTitle(r) { return (r.uplinks_confirmed || 0) + ' confirmados · ' + (r.uplinks_unconfirmed || 0) + ' não confirmados' },
    n(v, d) { return v == null ? '—' : Number(v).toFixed(d) },
    dt(t) { return t ? new Date(t).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '' },
    dur(s) {
      if (s == null) return ''
      s = Math.floor(Number(s))
      return (s >= 3600 ? Math.floor(s / 3600) + 'h ' : '') + Math.floor(s / 60) % 60 + 'min ' + s % 60 + 's'
    }
  }
}
</script>

<style>
.xr { font-size: 14px; width: 100%; }
.xr-links { display: flex; flex-wrap: wrap; gap: 14px; align-items: center; margin-bottom: 8px; }
.xr-links a { font-weight: 600; color: rgb(var(--v-theme-primary)); text-decoration: none; }
.xr-btn { padding: 4px 10px; border-radius: 6px; border: 1px solid rgba(128,128,128,.5); background: transparent; color: inherit; cursor: pointer; }
.xr-scroll { overflow-x: auto; }
.xr-list { width: 100%; border-collapse: collapse; font-size: 12px; font-variant-numeric: tabular-nums; }
.xr-list th { text-align: left; opacity: .7; font-weight: 600; padding: 4px; border-bottom: 1px solid rgba(128,128,128,.3); white-space: nowrap; }
.xr-list td { padding: 4px; border-bottom: 1px solid rgba(128,128,128,.12); white-space: nowrap; }
.xr-list a { color: rgb(var(--v-theme-primary)); font-weight: 600; }
.xr-del { margin-left: 6px; border: none; background: transparent; cursor: pointer; }
.xr-bad { color: #c62828; font-weight: 700; }
.xr-tag { font-size: 10px; opacity: .6; }
.running { background: rgba(198,40,40,.06); }
.xr-empty { text-align: center; opacity: .6; padding: 16px; }
.xr-small { font-size: 12px; opacity: .7; margin-top: 8px; }
</style>
