<template>
  <div class="xm">
    <div class="xm-stats" v-if="s">
      <div><span>Testes</span><b>{{ s.runs }}</b></div>
      <div><span>Pacotes</span><b>{{ s.uplinks }}</b><em>{{ s.uplinks_free }} fora de teste</em></div>
      <div><span>Quadros brutos (foff)</span><b>{{ s.rxpk }}</b></div>
      <div><span>Comandos / reports</span><b>{{ s.cmds }} / {{ s.reports }}</b></div>
      <div><span>Tamanho do banco</span><b>{{ s.db_size }}</b></div>
      <div><span>CSV painel ChirpStack</span><b>{{ kb(st.csvSize) }}</b></div>
    </div>

    <div class="xm-actions">
      <button class="xm-btn" @click="act('clear_screen')" title="Limpa listas da tela; não apaga nada do banco">🧹 Limpar tela</button>
      <button class="xm-btn" @click="ask('purge_free', 'Apagar todos os pacotes que NÃO pertencem a nenhum teste (e os dados brutos do gateway sem uso)?')">🗑 Apagar pacotes fora de testes</button>
      <button class="xm-btn" @click="ask('rotate_csv', 'Arquivar o CSV do painel ChirpStack em archive/ e começar um arquivo novo?')">📦 Arquivar CSV do painel ChirpStack</button>
      <button class="xm-btn" @click="act('backup')">💾 Backup agora</button>
    </div>

    <div class="xm-danger">
      <b>Zerar banco do experimento</b>: apaga todos os testes e pacotes. Um backup é salvo antes automaticamente.
      <div class="xm-row">
        <input class="xm-in" v-model="confirmTxt" placeholder="digite APAGAR" :disabled="st.running">
        <button class="xm-btn xm-red" :disabled="confirmTxt.trim().toUpperCase() !== 'APAGAR' || st.running" @click="wipe">⚠ Zerar tudo</button>
      </div>
      <div class="xm-small" v-if="st.running">Há um teste em andamento: finalize-o antes.</div>
    </div>

    <div v-if="st.msg" class="xm-msg" :class="st.msg.ok ? 'ok' : 'bad'">{{ hhmmss(st.msg.t) }} · {{ st.msg.txt }}</div>
    <div class="xm-small" v-if="st.nBackups">
      Backups ({{ st.nBackups }}) em ~/experimento/backups: {{ st.backups.map(b => b.name + ' (' + kb(b.size) + ')').join(', ') }}
    </div>
    <div class="xm-small">Para apagar um teste específico, use o 🗑 na tabela de testes.</div>
  </div>
</template>

<script>
export default {
  data() { return { st: {}, confirmTxt: '' } },
  computed: { s() { return this.st.stats } },
  watch: { msg(m) { this.apply(m) } },
  mounted() { this.apply(this.msg); this.act('maint_stats') },
  methods: {
    apply(m) { if (m && m.payload && 'backups' in m.payload) this.st = m.payload },
    act(topic, payload) { this.send({ topic: topic, payload: payload || {} }) },
    ask(topic, q) { if (confirm(q)) this.act(topic) },
    wipe() {
      if (confirm('Zerar TODO o banco do experimento? (um backup será salvo antes)')) {
        this.act('wipe_all', { confirm: this.confirmTxt })
        this.confirmTxt = ''
      }
    },
    kb(b) { return b == null ? '—' : b > 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.ceil(b / 1024) + ' kB' },
    hhmmss(t) { return new Date(t).toLocaleTimeString('pt-BR') }
  }
}
</script>

<style>
.xm { font-size: 14px; width: 100%; }
.xm-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 6px; margin-bottom: 10px; }
.xm-stats div { border: 1px solid rgba(128,128,128,.25); border-radius: 6px; padding: 4px 8px; display: flex; flex-direction: column; }
.xm-stats span { font-size: 11px; opacity: .7; } .xm-stats b { font-size: 17px; } .xm-stats em { font-size: 11px; font-style: normal; opacity: .7; }
.xm-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.xm-btn { padding: 7px 12px; border-radius: 6px; border: 1px solid rgba(128,128,128,.5); background: transparent; color: inherit; cursor: pointer; font-weight: 600; }
.xm-btn:disabled { opacity: .4; cursor: default; }
.xm-danger { margin-top: 12px; padding: 8px 10px; border: 1px solid rgba(198,40,40,.4); border-radius: 6px; font-size: 13px; }
.xm-row { display: flex; gap: 8px; margin-top: 6px; }
.xm-in { flex: 1; padding: 6px 8px; border: 1px solid rgba(128,128,128,.5); border-radius: 4px; background: rgb(var(--v-theme-surface)); color: rgb(var(--v-theme-on-surface)); }
.xm-red { background: #c62828; color: #fff; border-color: transparent; }
.xm-msg { margin-top: 10px; padding: 6px 8px; border-radius: 6px; font-weight: 600; }
.xm-msg.ok { background: rgba(46,125,50,.12); color: #2e7d32; } .xm-msg.bad { background: rgba(198,40,40,.12); color: #c62828; }
.xm-small { font-size: 12px; opacity: .7; margin-top: 6px; }
</style>
