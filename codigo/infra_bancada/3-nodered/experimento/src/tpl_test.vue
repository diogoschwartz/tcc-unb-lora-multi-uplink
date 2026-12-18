<template>
  <div class="xt">
    <label class="xt-lbl">Nome do teste</label>
    <input class="xt-in" v-model="label" placeholder="Teste Doppler 3.4" :disabled="!!run" @input="autoDoppler">
    <div class="xt-row">
      <div><label class="xt-lbl">Doppler aplicado</label>
        <input class="xt-in" v-model="doppler" placeholder="3.4" :disabled="!!run" @input="dopplerTouched = true"></div>
      <div><label class="xt-lbl">Unidade</label>
        <select class="xt-in" v-model="unit" :disabled="!!run"><option>Hz</option><option>kHz</option><option>ppm</option><option>Hz/s</option></select></div>
    </div>
    <label class="xt-lbl">Período do loop do replay (s) <span class="xt-small">só para replay com PlutoSDR; vazio = transmissor real</span></label>
    <input class="xt-in" v-model="replay" placeholder="ex.: 4.2" :disabled="!!run">
    <label class="xt-lbl">Observações</label>
    <input class="xt-in" v-model="notes" placeholder="ex.: atenuador 30 dB, antena X" :disabled="!!run">

    <div class="xt-cfg">
      <label class="xt-chk"><input type="checkbox" v-model="applyCfg" :disabled="!!run || !!replay || busy">
        Configurar o transmissor antes de iniciar</label>
      <div v-if="replay" class="xt-small">Modo replay: nenhuma configuração é enviada (E77 desligado).</div>
      <div v-else-if="applyCfg" class="xt-grid4">
        <div><label class="xt-lbl">Intervalo (s)</label><input class="xt-in" type="number" min="5" max="3600" v-model.number="cfgForm.interval_s" :disabled="!!run || busy"></div>
        <div><label class="xt-lbl">Data Rate</label><select class="xt-in" v-model.number="cfgForm.dr" :disabled="!!run || busy">
          <option v-for="d in 7" :key="d" :value="d - 1">DR{{ d - 1 }} · SF{{ d - 1 === 6 ? '7/250k' : 12 - (d - 1) }}</option></select></div>
        <div><label class="xt-lbl">TX Power</label><select class="xt-in" v-model.number="cfgForm.tx_power" :disabled="!!run || busy">
          <option v-for="n in 8" :key="n" :value="n - 1">{{ n - 1 }}</option></select></div>
        <div><label class="xt-lbl">Confirmados</label><select class="xt-in" v-model="cfgForm.confirmed" :disabled="!!run || busy">
          <option :value="false">OFF</option><option :value="true">ON</option></select></div>
      </div>
      <div v-if="applyCfg && !replay" class="xt-small">Só os valores diferentes do atual do device são enviados; o teste começa depois de todos confirmados.</div>
    </div>

    <div class="xt-actions">
      <button class="xt-btn xt-primary" v-if="!run && !busy" @click="start">▶ {{ applyCfg && !replay ? 'Configurar e iniciar teste' : 'Iniciar teste' }}</button>
      <button class="xt-btn xt-stop" v-else-if="busy" @click="send({ topic: 'cancel_start', payload: {} })">✕ Cancelar início</button>
      <button class="xt-btn xt-stop" v-else @click="stop">■ Finalizar teste</button>
    </div>
    <div v-if="st.prep" class="xt-card prep">
      <div class="xt-title">⏳ Preparando "{{ st.prep.label }}"</div>
      <div v-if="st.prep.total" class="xt-small">Aplicando configuração: {{ st.prep.done }}/{{ st.prep.total }} confirmados · limite {{ left }}</div>
      <div v-else class="xt-small">Iniciando…</div>
      <div v-for="i in st.prep.items" :key="i.desc" class="xt-small">{{ icon(i.status) }} {{ i.desc }}</div>
    </div>
    <div class="xt-err" v-if="st.error">⚠️ {{ st.error }}</div>

    <div v-if="run" class="xt-card live">
      <div class="xt-title">🔴 #{{ run.run_id }} · {{ run.label }}</div>
      <div class="xt-small">Doppler {{ run.doppler_value ?? '—' }} {{ run.doppler_unit }} · iniciado {{ hhmmss(run.started_at) }} · {{ dur }}<span v-if="run.replay_period_s"> · replay, loop {{ run.replay_period_s }} s</span></div>
      <div class="xt-sg" v-if="st.summary"><div v-for="g in grid(st.summary)" :key="g.k"><span>{{ g.k }}</span><b>{{ g.v }}</b><em v-if="g.e">{{ g.e }}</em></div></div>
      <div v-else class="xt-small">Aguardando pacotes…</div>
    </div>
    <div v-else-if="st.lastFinished" class="xt-card">
      <div class="xt-title">Último teste: #{{ st.lastFinished.run_id }} · {{ st.lastFinished.label }}</div>
      <div class="xt-sg"><div v-for="g in grid(st.lastFinished)" :key="g.k"><span>{{ g.k }}</span><b>{{ g.v }}</b><em v-if="g.e">{{ g.e }}</em></div></div>
      <a class="xt-link" :href="'/experimento/export/run/' + st.lastFinished.run_id" download>📥 Baixar CSV deste teste</a>
    </div>
  </div>
</template>

<script>
export default {
  data() {
    return { st: {}, label: '', doppler: '', unit: 'kHz', notes: '', replay: '', applyCfg: true, cfgLoaded: false,
      cfgForm: { interval_s: 10, dr: 5, tx_power: 2, confirmed: false }, dopplerTouched: false, nowMs: Date.now(), timer: null }
  },
  computed: {
    run() { return this.st.run },
    busy() { return !!this.st.prep },
    left() {
      if (!this.st.prep) return ''
      const s = Math.max(0, Math.round((this.st.prep.deadline - this.nowMs) / 1000))
      return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0')
    },
    dur() {
      if (!this.run) return ''
      const s = Math.max(0, Math.floor((this.nowMs - new Date(this.run.started_at).getTime()) / 1000))
      return [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60].map(x => String(x).padStart(2, '0')).join(':')
    }
  },
  watch: { msg(m) { this.apply(m) } },
  mounted() { this.apply(this.msg); this.timer = setInterval(() => { this.nowMs = Date.now() }, 1000) },
  unmounted() { clearInterval(this.timer) },
  methods: {
    apply(m) {
      if (!(m && m.payload && 'run' in m.payload)) return
      this.st = m.payload
      const c = m.payload.cfg || {}
      if (!this.cfgLoaded && Object.keys(c).length) {
        ['interval_s', 'dr', 'tx_power', 'confirmed'].forEach(k => { if (c[k] != null) this.cfgForm[k] = c[k] })
        this.cfgLoaded = true
      }
    },
    icon(s) { return { WAITING: '⏸', QUEUED: '⏳', SENT: '📡', ACKED: '✅', REPORTED: '✅', APPLIED: '✅', NACKED: '❌', REJECTED: '❌', CANCELED: '—' }[s] || s },
    autoDoppler() {
      if (this.dopplerTouched) return
      const x = this.label.match(/-?\d+(?:[.,]\d+)?(?!.*\d)/)
      this.doppler = x ? x[0].replace(',', '.') : ''
    },
    start() {
      this.send({ topic: 'start_run', payload: { label: this.label, doppler_value: this.doppler, doppler_unit: this.unit, notes: this.notes, replay_period_s: this.replay,
        apply_cfg: this.applyCfg && !this.replay, cfg: JSON.parse(JSON.stringify(this.cfgForm)) } })
    },
    stop() {
      if (confirm('Finalizar o teste #' + this.run.run_id + '?')) {
        this.send({ topic: 'stop_run', payload: {} })
        this.dopplerTouched = false
      }
    },
    hhmmss(t) { return t ? new Date(t).toLocaleTimeString('pt-BR') : '' },
    grid(s) {
      const n = (v, d) => v == null ? '—' : Number(v).toFixed(d)
      if (s.replay_period_s) {
        return [
          { k: 'Recebidos (ChirpStack)', v: s.uplink_rows, e: 'esperados ' + (s.replay_expected ?? '—') },
          { k: 'PDR replay', v: n(s.replay_pdr_pct, 1) + ' %' },
          { k: 'Gateway: CRC ok', v: s.phy_ok ?? '—', e: 'CRC com erro: ' + (s.phy_crc_err ?? '—') },
          { k: 'RSSI médio', v: n(s.rssi_mean_dbm, 1), e: 'σ ' + n(s.rssi_std_dbm, 1) + ' dBm' },
          { k: 'SNR médio', v: n(s.snr_mean_db, 1), e: 'mín ' + n(s.snr_min_db, 1) + ' dB' },
          { k: 'foff médio', v: n(s.phy_foff_mean_hz ?? s.foff_mean_hz, 0), e: 'σ ' + n(s.phy_foff_std_hz ?? s.foff_std_hz, 0) + ' Hz' }
        ]
      }
      return [
        { k: 'Recebidos', v: s.packets_received },
        { k: 'Perdidos (fCnt)', v: s.packets_lost ?? '—' },
        { k: 'PDR', v: n(s.pdr_pct, 1) + ' %' },
        { k: 'RSSI médio', v: n(s.rssi_mean_dbm, 1), e: 'σ ' + n(s.rssi_std_dbm, 1) + ' dBm' },
        { k: 'SNR médio', v: n(s.snr_mean_db, 1), e: 'σ ' + n(s.snr_std_db, 1) + ' dB' },
        { k: 'foff médio', v: n(s.foff_mean_hz, 0), e: 'σ ' + n(s.foff_std_hz, 0) + ' Hz' },
        { k: 'Intervalo médio', v: n(s.gap_mean_s, 2) + ' s', e: 'cfg ' + (s.cfg_interval_s ?? '—') + ' s' }
      ]
    }
  }
}
</script>

<style>
.xt-sg { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 6px; margin: 8px 0; }
.xt-sg div { border: 1px solid rgba(128,128,128,.25); border-radius: 6px; padding: 4px 8px; display: flex; flex-direction: column; }
.xt-sg span { font-size: 11px; opacity: .7; } .xt-sg b { font-size: 17px; font-variant-numeric: tabular-nums; } .xt-sg em { font-size: 11px; font-style: normal; opacity: .7; }
</style>
<style>
.xt { font-size: 14px; width: 100%; }
.xt-lbl { display: block; font-size: 12px; opacity: .75; margin-top: 8px; }
.xt-in { width: 100%; padding: 6px 8px; border: 1px solid rgba(128,128,128,.5); border-radius: 4px; background: rgb(var(--v-theme-surface)); color: rgb(var(--v-theme-on-surface)); }
.xt-row { display: grid; grid-template-columns: 2fr 1fr; gap: 8px; }
.xt-actions { margin-top: 12px; }
.xt-btn { width: 100%; padding: 10px 14px; border-radius: 6px; border: none; cursor: pointer; font-weight: 700; font-size: 15px; color: #fff; }
.xt-primary { background: rgb(var(--v-theme-primary)); } .xt-stop { background: #c62828; }
.xt-err { margin-top: 8px; color: #c62828; font-weight: 600; }
.xt-card { margin-top: 12px; padding: 8px 10px; border-radius: 6px; border: 1px solid rgba(128,128,128,.3); }
.xt-card.live { border-color: #c62828; }
.xt-card.prep { border-color: #b45309; }
.xt-cfg { margin-top: 10px; padding: 8px; border: 1px dashed rgba(128,128,128,.4); border-radius: 6px; }
.xt-chk { font-size: 13px; font-weight: 600; display: flex; gap: 6px; align-items: center; }
.xt-grid4 { display: grid; grid-template-columns: repeat(2, 1fr); gap: 0 8px; }
.xt-title { font-weight: 700; }
.xt-small { font-size: 12px; opacity: .75; }
.xt-link { font-weight: 600; color: rgb(var(--v-theme-primary)); }
</style>
