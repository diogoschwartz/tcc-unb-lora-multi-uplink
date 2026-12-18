<template>
  <div class="xl">
    <div class="xl-counter" :class="cls">{{ elapsedTxt }}</div>
    <div class="xl-sub">
      segundos desde o último pacote · {{ st.replay ? 'loop do replay' : 'configurado' }}: <b>{{ st.cfgInterval != null ? st.cfgInterval + ' s' : (st.replay ? 'estimando…' : '—') }}</b>
      <span v-if="st.pendingInterval != null"> (pendente: {{ st.pendingInterval }} s)</span>
    </div>
    <div class="xl-bar" v-if="st.cfgInterval"><div :class="cls" :style="{ width: pct + '%' }"></div></div>
    <div class="xl-run" v-if="st.run">🔴 Gravando no teste #{{ st.run.id }}: {{ st.run.label }}</div>

    <div class="xl-kpis">
      <div><span>Último intervalo</span><b>{{ fx(last.gap, 2) }} s</b>
        <em v-if="last.gap != null && st.cfgInterval">Δ {{ sign(last.gap - st.cfgInterval, 2) }} s ({{ sign(100 * (last.gap - st.cfgInterval) / st.cfgInterval, 1) }} %)</em></div>
      <div><span>Média ({{ gaps.length }})</span><b>{{ fx(mean, 2) }} s</b><em>σ {{ fx(std, 2) }} s</em></div>
      <div><span>RSSI / SNR</span><b>{{ fx(last.rssi, 0) }} dBm</b><em>{{ fx(last.snr, 1) }} dB</em></div>
      <div><span>Último reinício do E77</span><b>{{ bootTxt }}</b><em>{{ st.lastBoot ? (st.lastBoot.idx ? 'último report de partida visto: ' + st.lastBoot.idx + '/3' : 'report de partida') : 'nenhum registrado' }}</em></div>
      <div><span>Tipo do último uplink</span><b :class="confCls(last.conf)">{{ confTxt(last.conf) }}</b><em>{{ confSummary }}</em></div>
      <div><span>Desvio de freq. (foff)</span><b>{{ last.foff != null ? last.foff + ' Hz' : '—' }}</b><em>{{ last.sf ? 'SF' + last.sf : '' }} {{ last.dr != null ? '· DR' + last.dr : '' }}</em></div>
    </div>

    <div class="xl-arr"><b>Intervalos recebidos (s):</b> [{{ gaps.map(g => g.toFixed(2)).join(', ') }}]</div>

    <div class="xl-scroll">
      <table class="xl-list">
        <thead><tr><th>Hora</th><th>fCnt</th><th>Δt (s)</th><th>{{ st.replay ? 'Δ vs loop' : 'Δ vs cfg' }}</th><th>Perd.</th><th>RSSI</th><th>SNR</th><th>Tipo</th><th>SF</th><th>Freq (MHz)</th><th>foff (Hz)</th><th>Teste</th></tr></thead>
        <tbody>
          <template v-for="r in rows" :key="r.t + '-' + r.fcnt + '-' + (r.kind || '')">
          <tr :class="{ 'xl-reprow': r.kind === 'report' }">
            <td>{{ hhmmss(r.t) }}</td>
            <td>{{ r.fcnt }}<span v-if="r.rep" class="xl-rep" title="repetição do mesmo quadro (NbTrans)"> rep</span></td>
            <td>{{ r.kind === 'report' ? 'report' : fx(r.gap, 2) }}</td>
            <td :class="dcls(r)">{{ r.gap != null && r.cfgInt ? sign(r.gap - r.cfgInt, 2) : '' }}</td>
            <td :class="{ bad: r.lost > 0 }">{{ r.kind === 'report' ? '' : (r.lost || 0) }}</td>
            <td>{{ r.rssi }}</td>
            <td>{{ fx(r.snr, 1) }}</td>
            <td :class="confCls(r.conf)" :title="confTitle(r.conf)">{{ r.conf === true ? '✓ conf.' : (r.conf === false ? '✗ não conf.' : '—') }}</td>
            <td>{{ r.sf }}</td>
            <td>{{ r.freq ? (r.freq / 1e6).toFixed(1) : '' }}</td>
            <td>{{ r.foff != null ? r.foff : '' }}</td>
            <td>{{ r.run ? '#' + r.run : '' }}</td>
          </tr>
          <tr v-if="r.kind === 'report'" class="xl-repdet">
            <td colspan="12" :class="r.repOk ? '' : 'bad'">📨 {{ r.repTxt }}</td>
          </tr>
          </template>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script>
export default {
  data() { return { st: { recent: [] }, offset: 0, nowMs: Date.now(), timer: null } },
  computed: {
    rows() { return (this.st.recent || []).slice(-15).reverse() },
    last() { const r = (this.st.recent || []).filter(x => x.kind !== 'report'); return r.length ? r[r.length - 1] : {} },
    gaps() { return (this.st.recent || []).filter(r => !r.rep).map(r => r.gap).filter(g => typeof g === 'number').slice(-20) },
    mean() { const g = this.gaps; return g.length ? g.reduce((a, b) => a + b, 0) / g.length : null },
    std() {
      const g = this.gaps; if (g.length < 2) return null
      const m = this.mean; return Math.sqrt(g.reduce((a, b) => a + (b - m) ** 2, 0) / (g.length - 1))
    },
    confSummary() {
      const r = (this.st.recent || []).filter(x => !x.rep && x.kind !== 'report' && typeof x.conf === 'boolean')
      const c = r.filter(x => x.conf).length
      return r.length ? c + ' conf. / ' + (r.length - c) + ' não conf. (últimos ' + r.length + ')' : ''
    },
    bootTxt() {
      if (!this.st.lastBoot) return '—'
      const s = Math.max(0, Math.floor((this.nowMs + this.offset - this.st.lastBoot.t) / 1000))
      return 'há ' + (s >= 3600 ? Math.floor(s / 3600) + 'h ' : '') + (s >= 60 ? Math.floor(s / 60) % 60 + 'min ' : '') + s % 60 + 's'
    },
    elapsed() { return this.st.lastRxMs ? Math.max(0, (this.nowMs + this.offset - this.st.lastRxMs) / 1000) : null },
    elapsedTxt() { return this.elapsed == null ? '—' : this.elapsed.toFixed(1) },
    pct() { return this.st.cfgInterval ? Math.min(100, 100 * this.elapsed / this.st.cfgInterval) : 0 },
    cls() {
      const i = this.st.cfgInterval, e = this.elapsed
      if (!i || e == null) return ''
      if (e <= i * 1.1 + 0.5) return 'ok'
      if (e <= i * 2) return 'warn'
      return 'late'
    }
  },
  watch: { msg(m) { this.apply(m) } },
  mounted() {
    this.apply(this.msg)
    this.timer = setInterval(() => { this.nowMs = Date.now() }, 100)
  },
  unmounted() { clearInterval(this.timer) },
  methods: {
    apply(m) {
      if (!m || !m.payload || !('recent' in m.payload)) return
      this.st = m.payload
      this.offset = m.payload.serverNow - Date.now()
    },
    confTxt(c) { return c === true ? '✓ Confirmado' : (c === false ? '✗ Não confirmado' : '—') },
    confCls(c) { return c === true ? 'conf-yes' : (c === false ? 'conf-no' : '') },
    confTitle(c) { return c === true ? 'Uplink confirmado: o servidor responde com ACK' : (c === false ? 'Uplink não confirmado: sem ACK do servidor' : '') },
    fx(v, d) { return typeof v === 'number' ? v.toFixed(d) : '—' },
    sign(v, d) { return (v >= 0 ? '+' : '') + v.toFixed(d) },
    hhmmss(t) { return new Date(t).toLocaleTimeString('pt-BR') },
    dcls(r) {
      if (r.gap == null || !r.cfgInt) return ''
      const e = Math.abs(r.gap - r.cfgInt)
      return e <= Math.max(1, 0.1 * r.cfgInt) ? 'good' : 'bad'
    }
  }
}
</script>

<style>
.xl { font-size: 14px; width: 100%; }
.xl-counter { font-size: 56px; font-weight: 700; font-variant-numeric: tabular-nums; text-align: center; line-height: 1.1; }
.xl-counter.ok { color: #2e7d32; } .xl-counter.warn { color: #b45309; } .xl-counter.late { color: #c62828; }
.xl-sub { text-align: center; font-size: 13px; opacity: .8; }
.xl-bar { height: 6px; background: rgba(128,128,128,.2); border-radius: 3px; margin: 8px 0; overflow: hidden; }
.xl-bar div { height: 100%; transition: width .1s linear; background: #2e7d32; }
.xl-bar div.warn { background: #b45309; } .xl-bar div.late { background: #c62828; }
.xl-run { text-align: center; font-weight: 600; color: #c62828; margin: 4px 0; }
.xl-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 8px; margin: 10px 0; }
.xl-kpis div { border: 1px solid rgba(128,128,128,.25); border-radius: 6px; padding: 6px 8px; display: flex; flex-direction: column; }
.xl-kpis span { font-size: 11px; opacity: .7; } .xl-kpis b { font-size: 18px; font-variant-numeric: tabular-nums; } .xl-kpis em { font-size: 12px; font-style: normal; opacity: .75; }
.xl-arr { font-family: monospace; font-size: 12px; word-break: break-all; margin: 6px 0; }
.xl-scroll { overflow-x: auto; }
.xl-list { width: 100%; border-collapse: collapse; font-size: 12px; font-variant-numeric: tabular-nums; }
.xl-list th { text-align: left; opacity: .7; font-weight: 600; padding: 3px 4px; border-bottom: 1px solid rgba(128,128,128,.3); white-space: nowrap; }
.xl-list td { padding: 3px 4px; border-bottom: 1px solid rgba(128,128,128,.12); white-space: nowrap; }
.xl-rep { font-size: 10px; opacity: .6; }
.xl-reprow { background: rgba(21,101,192,.07); } .xl-repdet td { font-size: 12px; padding-left: 14px; background: rgba(21,101,192,.07); white-space: normal; }
.conf-yes { color: #2e7d32; font-weight: 600; } .conf-no { color: #b45309; font-weight: 600; }
.good { color: #2e7d32; } .bad { color: #c62828; font-weight: 600; }
</style>
