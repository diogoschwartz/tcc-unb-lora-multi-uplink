<template>
  <div class="xc">
    <div class="xc-hint">Device <b>{{ st.devEui || '—' }}</b> · telecomando FPort 10 · downlink confirmado</div>
    <table class="xc-form">
      <thead><tr><th></th><th>Parâmetro</th><th>Novo valor</th><th>Atual no device</th></tr></thead>
      <tbody>
        <tr>
          <td><input type="checkbox" v-model="f.interval_s.send"></td>
          <td>Intervalo entre uplinks (s)<div class="xc-small">5 a 3600</div></td>
          <td><input class="xc-in" type="number" min="5" max="3600" step="1" v-model.number="f.interval_s.value" @input="f.interval_s.send = true"></td>
          <td>{{ show(cfg.interval_s, ' s') }}<div class="xc-src" :class="srcCls('interval_s')">{{ srcTxt('interval_s') }}</div></td>
        </tr>
        <tr>
          <td><input type="checkbox" v-model="f.dr.send"></td>
          <td>Data Rate<div class="xc-small">só com ADR OFF</div></td>
          <td><select class="xc-in" v-model.number="f.dr.value" @change="f.dr.send = true">
            <option v-for="o in drOpts" :key="o.v" :value="o.v">{{ o.l }}</option></select></td>
          <td>{{ cfg.dr != null ? 'DR' + cfg.dr : '—' }}<div class="xc-src" :class="srcCls('dr')">{{ srcTxt('dr') }}</div></td>
        </tr>
        <tr>
          <td><input type="checkbox" v-model="f.tx_power.send"></td>
          <td>TX Power (0 = máx … 7 = mín)</td>
          <td><select class="xc-in" v-model.number="f.tx_power.value" @change="f.tx_power.send = true">
            <option v-for="n in 8" :key="n" :value="n - 1">{{ n - 1 }}</option></select></td>
          <td>{{ show(cfg.tx_power) }}<div class="xc-src" :class="srcCls('tx_power')">{{ srcTxt('tx_power') }}</div></td>
        </tr>
        <tr>
          <td><input type="checkbox" v-model="f.adr.send"></td>
          <td>ADR</td>
          <td><select class="xc-in" v-model="f.adr.value" @change="f.adr.send = true">
            <option :value="false">OFF</option><option :value="true">ON</option></select></td>
          <td>{{ onoff(cfg.adr) }}<div class="xc-src" :class="srcCls('adr')">{{ srcTxt('adr') }}</div></td>
        </tr>
        <tr>
          <td><input type="checkbox" v-model="f.confirmed.send"></td>
          <td>Uplinks confirmados</td>
          <td><select class="xc-in" v-model="f.confirmed.value" @change="f.confirmed.send = true">
            <option :value="false">OFF</option><option :value="true">ON</option></select></td>
          <td>{{ onoff(cfg.confirmed) }}<div class="xc-src" :class="srcCls('confirmed')">{{ srcTxt('confirmed') }}</div></td>
        </tr>
        <tr>
          <td><input type="checkbox" v-model="f.channel.send"></td>
          <td>Canal de uplink (868 MHz)<div class="xc-small">volátil: um reinício volta ao hopping · o E77 precisa ouvir o downlink direto do gateway</div></td>
          <td><select class="xc-in" v-model.number="f.channel.value" @change="f.channel.send = true">
            <option v-for="o in chOpts" :key="o.v" :value="o.v">{{ o.l }}</option></select></td>
          <td>{{ chanTxt }}<div class="xc-src" :class="srcCls('channel')">{{ srcTxt('channel') }}</div></td>
        </tr>
        <tr class="xc-ro">
          <td></td>
          <td>NbTrans<div class="xc-small">repetições do uplink · só leitura (vem do report)</div></td>
          <td class="xc-small">—</td>
          <td>{{ show(cfg.nb_trans) }}<div class="xc-src" :class="srcCls('nb_trans')">{{ srcTxt('nb_trans') }}</div></td>
        </tr>
        <tr class="xc-ro">
          <td></td>
          <td>Janela RX máxima<div class="xc-small">só leitura (vem do report, esperado 100 ms)</div></td>
          <td class="xc-small">—</td>
          <td>{{ show(cfg.rx_max_ms, ' ms') }}<div class="xc-src" :class="srcCls('rx_max_ms')">{{ srcTxt('rx_max_ms') }}</div></td>
        </tr>
      </tbody>
    </table>
    <div class="xc-actions">
      <button class="xc-btn xc-primary" @click="submit" :disabled="nSel === 0">📤 Enviar configuração ({{ nSel }})</button>
      <button class="xc-btn" @click="loadCurrent">↺ Valores atuais</button>
    </div>
    <div class="xc-note" v-if="nSel > 1">Os comandos são enviados um por vez: cada um espera o report do anterior (~1–2 uplinks por comando).</div>
    <div class="xc-err" v-if="st.error">⚠️ {{ st.error }}</div>

    <div v-if="batch.length" class="xc-banner" :class="bannerCls">{{ bannerTxt }}</div>
    <table class="xc-list" v-if="st.cmds && st.cmds.length">
      <thead><tr><th>Hora</th><th>Comando</th><th>Status</th></tr></thead>
      <tbody>
        <tr v-for="c in st.cmds" :key="c.id">
          <td>{{ hhmmss(c.createdAt) }}</td>
          <td>{{ c.desc }}<div class="xc-mono">[{{ c.bytes }}]</div></td>
          <td>
            <span :class="'st-' + c.status">{{ statusTxt(c) }}</span>
            <div v-if="c.verify === 'pending'" class="xc-small">🔎 verificando efeito nos próximos uplinks…</div>
            <div v-else-if="c.verify === 'ok'" class="xc-small st-ACKED">✔ {{ c.verifyNote }}</div>
            <div v-else-if="c.verify === 'fail'" class="xc-small st-NACKED">⚠ {{ c.verifyNote }}</div>
          </td>
        </tr>
      </tbody>
    </table>
    <div class="xc-report" v-if="st.lastReport">
      📨 Último report do device ({{ hhmmss(st.lastReport.t) }}, fCnt {{ st.lastReport.fcnt }}): {{ st.lastReport.cmd }} → <b>{{ st.lastReport.statusTxt }}</b><br>
      Configuração no device: <b>{{ st.lastReport.cfgTxt }}</b> · comandos recebidos: {{ st.lastReport.counter }}
    </div>
    <div class="xc-report" v-if="st.lastBoot">
      🔁 Último reinício do E77: {{ hhmmss(st.lastBoot.t) }} (fCnt {{ st.lastBoot.fcnt }}) — depois de ligar, o device envia o mesmo report de partida 3 vezes seguidas; isso é um reinício só.
    </div>
    <div class="xc-small" v-if="st.lastLog">Último log do ChirpStack ({{ hhmmss(st.lastLog.t) }}): {{ st.lastLog.level }} {{ st.lastLog.code }} {{ st.lastLog.desc }}</div>
  </div>
</template>

<script>
export default {
  data() {
    return {
      st: { cfg: {}, cmds: [] },
      loaded: false,
      f: {
        interval_s: { send: false, value: 60 },
        dr: { send: false, value: 5 },
        tx_power: { send: false, value: 0 },
        adr: { send: false, value: false },
        confirmed: { send: false, value: false },
        channel: { send: false, value: 255 }
      },
      chOpts: [
        { v: 255, l: 'Hopping · 868,1 / 868,3 / 868,5' }, { v: 0, l: 'Fixo · 868,1 MHz' },
        { v: 1, l: 'Fixo · 868,3 MHz' }, { v: 2, l: 'Fixo · 868,5 MHz' }
      ],
      drOpts: [
        { v: 0, l: 'DR0 · SF12/125k' }, { v: 1, l: 'DR1 · SF11/125k' }, { v: 2, l: 'DR2 · SF10/125k' },
        { v: 3, l: 'DR3 · SF9/125k' }, { v: 4, l: 'DR4 · SF8/125k' }, { v: 5, l: 'DR5 · SF7/125k' },
        { v: 6, l: 'DR6 · SF7/250k' }
      ]
    }
  },
  computed: {
    cfg() { return this.st.cfg || {} },
    chanTxt() {
      const c = this.cfg
      if (c.channel == null) return '—'
      return (c.channel === 255 ? 'hopping' : 'fixo ' + (['868,1', '868,3', '868,5'][c.channel] || '?') + ' MHz') +
        (c.chan_mask != null ? ' · máscara 0x' + Number(c.chan_mask).toString(16).padStart(4, '0') : '')
    },
    nSel() { return Object.values(this.f).filter(x => x.send).length },
    batch() {
      const c = this.st.cmds || []
      if (!c.length) return []
      return c.filter(x => x.batch && x.batch === c[0].batch)
    },
    bannerCls() {
      const b = this.batch
      if (b.every(x => this.done(x))) return 'ok'
      if (b.some(x => x.status === 'REJECTED' || x.status === 'MISMATCH' || (x.status === 'NACKED' && x.verify !== 'pending') || x.verify === 'fail')) return 'bad'
      return 'wait'
    },
    bannerTxt() {
      const b = this.batch
      const acked = b.filter(x => this.done(x)).length
      if (this.bannerCls === 'bad') return '❌ Parte da configuração não foi confirmada: veja abaixo e reenvie'
      if (acked === b.length) {
        const pend = b.some(x => x.verify === 'pending')
        const viaPk = b.filter(x => x.status === 'APPLIED').length
        const viaRep = b.filter(x => x.status === 'REPORTED' || x.reported).length
        return '✅ Configuração implementada: ' + acked + '/' + b.length + ' comandos' + (viaRep ? ' · ' + viaRep + ' confirmado(s) pelo report do device' : '') + (viaPk ? ' · ' + viaPk + ' pelos pacotes (sem ACK LoRaWAN)' : '') + (pend ? ' · verificando efeito…' : '')
      }
      return '⏳ Aguardando device: ' + acked + '/' + b.length + ' confirmados'
    }
  },
  watch: {
    msg(m) { this.apply(m) }
  },
  mounted() { this.apply(this.msg) },
  methods: {
    apply(m) {
      if (!m || !m.payload || !m.payload.cfg) return
      this.st = m.payload
      if (!this.loaded) { this.loadCurrent(); this.loaded = true }
    },
    loadCurrent() {
      const c = this.cfg
      if (c.interval_s != null) this.f.interval_s.value = c.interval_s
      if (c.dr != null) this.f.dr.value = c.dr
      if (c.tx_power != null) this.f.tx_power.value = c.tx_power
      if (c.adr != null) this.f.adr.value = c.adr
      if (c.confirmed != null) this.f.confirmed.value = c.confirmed
      if (c.channel != null) this.f.channel.value = c.channel
      Object.values(this.f).forEach(x => { x.send = false })
    },
    submit() {
      this.send({ topic: 'send_config', payload: { fields: JSON.parse(JSON.stringify(this.f)) } })
      Object.values(this.f).forEach(x => { x.send = false })
    },
    done(x) { return ['ACKED', 'APPLIED', 'REPORTED'].includes(x.status) },
    srcTxt(k) {
      const s = (this.st.cfgSrc || {})[k]
      if (!s) return this.cfg[k] == null ? '' : '≈ origem desconhecida'
      return { report: '✓ confirmado pelo report · ' + this.hhmmss(s.t), ack: '≈ só pelo ACK, sem report ainda', pacotes: '≈ visto nos pacotes, sem report ainda', restaurado: '≈ do histórico, sem report ainda' }[s.src] || ''
    },
    srcCls(k) { const s = (this.st.cfgSrc || {})[k]; return s && s.src === 'report' ? 'xc-src-ok' : 'xc-src-warn' },
    show(v, u) { return v == null ? '—' : v + (u || '') },
    onoff(v) { return v == null ? '—' : (v ? 'ON' : 'OFF') },
    hhmmss(t) { return t ? new Date(t).toLocaleTimeString('pt-BR') : '' },
    statusTxt(c) {
      return {
        WAITING: '⏸ aguardando o comando anterior (envio um por vez)',
        QUEUED: '⏳ na fila (aguarda próximo uplink)',
        SENT: '📡 transmitido pelo gateway, aguardando ACK',
        ACKED: '✅ confirmado pelo device',
        APPLIED: '✅ aplicado: efeito visto nos pacotes (ACK LoRaWAN não chegou)',
        REPORTED: '✅ confirmado pelo report do device',
        REJECTED: '❌ device rejeitou o comando',
        MISMATCH: '⚠️ device respondeu OK, mas o valor reportado não bate com o pedido',
        NACKED: c.verify === 'pending' ? '⚠️ sem ACK LoRaWAN, conferindo pelos pacotes…' : (c.command === 'SET_TXPOWER' ? '❓ sem ACK: TX Power não dá para conferir pelos pacotes' : '❌ sem ACK e sem efeito visível: reenviar'),
        ERROR: '❌ erro'
      }[c.status] || c.status
    }
  }
}
</script>

<style>
.xc { font-size: 14px; width: 100%; }
.xc-hint, .xc-small, .xc-note { opacity: .75; font-size: 12px; }
.xc-note { margin-top: 6px; }
.xc-form, .xc-list { width: 100%; border-collapse: collapse; margin-top: 8px; }
.xc-form th, .xc-list th { text-align: left; font-size: 12px; opacity: .7; font-weight: 600; padding: 4px; border-bottom: 1px solid rgba(128,128,128,.3); }
.xc-form td, .xc-list td { padding: 4px; border-bottom: 1px solid rgba(128,128,128,.15); vertical-align: top; }
.xc-in { width: 100%; padding: 4px 6px; border: 1px solid rgba(128,128,128,.5); border-radius: 4px; background: rgb(var(--v-theme-surface)); color: rgb(var(--v-theme-on-surface)); }
.xc-actions { display: flex; gap: 8px; margin-top: 10px; flex-wrap: wrap; }
.xc-btn { padding: 8px 14px; border-radius: 6px; border: 1px solid rgba(128,128,128,.5); cursor: pointer; font-weight: 600; background: transparent; color: inherit; }
.xc-btn:disabled { opacity: .4; cursor: default; }
.xc-primary { background: rgb(var(--v-theme-primary)); color: #fff; border-color: transparent; }
.xc-err { margin-top: 8px; color: #c62828; font-weight: 600; }
.xc-banner { margin-top: 12px; padding: 8px 10px; border-radius: 6px; font-weight: 600; }
.xc-banner.ok { background: rgba(46,125,50,.12); color: #2e7d32; }
.xc-banner.wait { background: rgba(237,108,2,.12); color: #b45309; }
.xc-banner.bad { background: rgba(198,40,40,.12); color: #c62828; }
.xc-mono { font-family: monospace; font-size: 11px; opacity: .6; }
.xc-report { margin-top: 10px; padding: 6px 8px; border-left: 3px solid rgb(var(--v-theme-primary)); font-size: 12px; }
.xc-ro td { opacity: .85; }
.xc-src { font-size: 11px; margin-top: 2px; } .xc-src-ok { color: #2e7d32; } .xc-src-warn { color: #b45309; }
.st-ACKED, .st-APPLIED, .st-REPORTED { color: #2e7d32; } .st-NACKED, .st-ERROR, .st-REJECTED, .st-MISMATCH { color: #c62828; } .st-SENT { color: #1565c0; } .st-WAITING { opacity: .7; } .st-QUEUED { color: #b45309; }
</style>
