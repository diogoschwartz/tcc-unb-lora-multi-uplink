#!/usr/bin/env python3
"""Gera a aba "Experimento Doppler" do Node-RED (dashboard /dashboard/experimento)
a partir de src/*.js e src/*.vue e faz o deploy pela Admin API (só os nós ex_*)."""
import json, pathlib, sys, urllib.request

SRC = pathlib.Path(__file__).parent / 'src'
NR = 'http://127.0.0.1:1880'
Z = 'ex_tab'
src = lambda f: (SRC / f).read_text()

nodes = []
def add(**n):
    n.setdefault('z', Z)
    nodes.append(n)
    return n

def fn(id, name, file, outputs, wires, x, y, libs=None):
    return add(id=id, type='function', name=name, func=src(file), outputs=outputs, timeout=0, noerr=0,
               initialize='', finalize='', libs=libs or [], x=x, y=y, wires=wires)

FS = [{'var': 'fs', 'module': 'fs'}]

def pg(id, name, x, y, wires):
    return add(id=id, type='postgresql', name=name, query='', postgreSQLConfig='ex_pg', split=False,
               rowsPerMsg=1, outputs=1, x=x, y=y, wires=wires)

add(id='ex_broker', type='mqtt-broker', z=None, name='Mosquitto (Experimento)', broker='localhost', port='1883',
    clientid='', autoConnect=True, usetls=False, protocolVersion='4', keepalive='60', cleansession=True,
    autoUnsubscribe=True, birthTopic='', closeTopic='', willTopic='')

def mqtt_in(id, name, topic, x, y, wires):
    return add(id=id, type='mqtt in', name=name, topic=topic, qos='1', datatype='json', broker='ex_broker',
               nl=False, rap=True, rh=0, inputs=0, x=x, y=y, wires=wires)

def tpl(id, name, group, file, width, x, y, wires):
    return add(id=id, type='ui-template', group=group, page='', ui='', name=name, order=1, width=str(width),
               height='0', head='', format=src(file), storeOutMessages=False, passthru=False,
               resendOnRefresh=True, templateScope='local', className='', x=x, y=y, wires=wires)

add(id=Z, type='tab', label='Experimento Doppler', disabled=False, z=None,
    info='Painel simplificado /dashboard/experimento: telecomandos FPort 10, contador entre pacotes, '
         'testes rotulados (ex.: "Teste Doppler 3.4") gravados no banco PostgreSQL doppler_study.\n'
         'Fonte: ~/experimento (build_flow.py + src/).')
add(id='ex_pg', type='postgreSQLConfig', z=None, name='doppler_study (Postgres)', host='127.0.0.1', hostFieldType='str',
    port=5432, portFieldType='num', database='doppler_study', databaseFieldType='str', ssl=False, sslFieldType='bool',
    applicationName='node-red-experimento', applicationNameType='str', max=10, maxFieldType='num', idle=1000,
    idleFieldType='num', connectionTimeout=10000, connectionTimeoutFieldType='num', userFieldType='env',
    passwordFieldType='env', userEnv='POSTGRES_USER', passwordEnv='POSTGRES_PASSWORD')
add(id='ex_page', type='ui-page', z=None, name='Experimento', ui='cs_uibase1', path='/experimento', icon='radio-tower',
    layout='grid', theme='cs_uitheme1',
    breakpoints=[{'name': 'Default', 'px': '0', 'cols': '3'}, {'name': 'Tablet', 'px': '576', 'cols': '6'},
                 {'name': 'Small Desktop', 'px': '768', 'cols': '9'}, {'name': 'Desktop', 'px': '1024', 'cols': '12'}],
    order=3, className='', visible=True, disabled=False)
groups = [('ex_g_cfg', '1 · Configurar transmissor', 6, 1), ('ex_g_live', '2 · Recepção ao vivo', 6, 2),
          ('ex_g_test', '3 · Teste / Doppler', 4, 3), ('ex_g_runs', '4 · Testes gravados e exportação', 8, 4),
          ('ex_g_maint', '5 · Manutenção / limpeza', 12, 5)]
for gid, name, w, order in groups:
    add(id=gid, type='ui-group', z=None, name=name, page='ex_page', width=str(w), height='1', order=order,
        showTitle=True, className='', visible=True, disabled=False, groupType='default')

tpl('ex_tpl_cfg', 'Configurar transmissor', 'ex_g_cfg', 'tpl_cfg.vue', 6, 1180, 100, [['ex_fn_send_cfg']])
tpl('ex_tpl_live', 'Recepção ao vivo', 'ex_g_live', 'tpl_live.vue', 6, 1180, 180, [[]])
tpl('ex_tpl_test', 'Teste / Doppler', 'ex_g_test', 'tpl_test.vue', 4, 1180, 260, [['ex_fn_test_cmd']])
tpl('ex_tpl_runs', 'Testes gravados', 'ex_g_runs', 'tpl_runs.vue', 8, 1180, 340, [['ex_fn_test_cmd', 'ex_fn_maint']])
fn('ex_fn_pub_cfg', 'Estado: configuração', 'fn_pub_cfg.js', 1, [['ex_tpl_cfg']], 960, 100)
fn('ex_fn_pub_live', 'Estado: ao vivo', 'fn_pub_live.js', 1, [['ex_tpl_live']], 960, 180)
fn('ex_fn_pub_test', 'Estado: teste', 'fn_pub_test.js', 1, [['ex_tpl_test']], 960, 260)

pg('ex_pg_write', 'Gravar (doppler_study)', 960, 420, [[]])
pg('ex_pg_read', 'Consultar (doppler_study)', 520, 500, [['ex_fn_on_read']])
fn('ex_fn_on_read', 'Rotear resultado da consulta', 'fn_on_read.js', 5,
   [['ex_fn_pub_cfg'], ['ex_fn_pub_live'], ['ex_fn_pub_test'], ['ex_tpl_runs'], ['ex_pg_read']], 740, 500)
add(id='ex_catch_db', type='catch', name='Erros do banco', scope=['ex_pg_write', 'ex_pg_read'], uncaught=False,
    x=520, y=580, wires=[['ex_fn_dberr']])
fn('ex_fn_dberr', 'Mostrar erro do banco', 'fn_dberr.js', 1, [['ex_fn_pub_test']], 740, 580)

add(id='ex_inj_start', type='inject', name='Ao iniciar', props=[{'p': 'payload'}], repeat='', crontab='', once=True,
    onceDelay='1', topic='', payload='', payloadType='date', x=130, y=500, wires=[['ex_fn_init']])
fn('ex_fn_init', 'Init: alvo + restaurar estado', 'fn_init.js', 1, [['ex_pg_read']], 320, 500)
add(id='ex_inj_tick', type='inject', name='A cada 2 s', props=[{'p': 'payload'}], repeat='2', crontab='', once=True,
    onceDelay='3', topic='', payload='', payloadType='date', x=130, y=540, wires=[['ex_fn_tick', 'ex_fn_prestart']])
fn('ex_fn_tick', 'Resumo do teste / lista', 'fn_tick.js', 2, [['ex_pg_read'], ['ex_fn_maint']], 320, 540)

fn('ex_fn_uplink', 'Uplink → banco + contador', 'fn_uplink.js', 3,
   [['ex_pg_write'], ['ex_fn_pub_live'], ['ex_fn_pub_cfg', 'ex_fn_dispatch']], 400, 100)
mqtt_in('ex_mqtt_evt', 'Eventos do device (up/ack/txack/log)', 'application/+/device/+/event/+', 150, 130, [['ex_fn_uplink', 'ex_fn_devevt']])
fn('ex_fn_devevt', 'txack / ack / log', 'fn_devevt.js', 3,
   [['ex_pg_write'], ['ex_fn_pub_cfg', 'ex_fn_dispatch'], ['ex_fn_pub_live']], 400, 160)
mqtt_in('ex_mqtt_gw', 'Gateway Bridge (bruto)', 'eu868/gateway/+/event/up', 150, 220, [['ex_fn_gwframe']])
fn('ex_fn_gwframe', 'uplinkId ↔ PHYPayload', 'fn_gwframe.js', 2, [['ex_pg_write'], ['ex_fn_pub_live']], 400, 220)

add(id='ex_inj_journal', type='inject', name='Iniciar leitura', props=[{'p': 'payload'}], repeat='', crontab='',
    once=True, onceDelay='2', topic='', payload='', payloadType='date', x=130, y=300, wires=[['ex_exec_journal']])
add(id='ex_exec_journal', type='exec', name='journal wm1302-pkt-fwd',
    command='journalctl -u wm1302-pkt-fwd -f -n 0 -o cat', addpay='', append='', useSpawn='true', timer='',
    winHide=False, oldrc=False, x=360, y=300, wires=[['ex_fn_rxpk'], [], ['ex_delay_restart']])
fn('ex_fn_rxpk', 'rxpk → foff', 'fn_rxpk.js', 2, [['ex_pg_write'], ['ex_fn_pub_live']], 600, 300)
add(id='ex_delay_restart', type='delay', name='Reiniciar em 10 s', pauseType='delay', timeout='10', timeoutUnits='seconds',
    rate='1', nbRateUnits='1', rateUnits='second', randomFirst='1', randomLast='5', randomUnits='seconds',
    drop=False, allowrate=False, outputs=1, x=600, y=340, wires=[['ex_exec_journal']])

add(id='ex_mqtt_out', type='mqtt out', name='Downlink → ChirpStack', topic='', qos='', retain='', respTopic='',
    contentType='', userProps='', correl='', expiry='', broker='ex_broker', x=960, y=40, wires=[])
fn('ex_fn_send_cfg', 'Montar telecomandos', 'fn_send_cfg.js', 3,
   [[], [], ['ex_fn_pub_cfg', 'ex_fn_dispatch']], 520, 40)
fn('ex_fn_dispatch', 'Despachar 1 por vez', 'fn_dispatch.js', 3,
   [['ex_mqtt_out'], ['ex_pg_write'], ['ex_fn_pub_cfg']], 740, 40)
fn('ex_fn_test_cmd', 'Iniciar / finalizar teste', 'fn_test_cmd.js', 4,
   [['ex_pg_read'], ['ex_fn_pub_test'], ['ex_fn_send_cfg'], ['ex_fn_pub_cfg', 'ex_fn_pub_live']], 320, 440)
fn('ex_fn_prestart', 'Aguardar config → criar teste', 'fn_prestart.js', 3,
   [['ex_pg_read'], ['ex_fn_pub_test'], ['ex_fn_pub_cfg']], 520, 580)

tpl('ex_tpl_maint', 'Manutenção', 'ex_g_maint', 'tpl_maint.vue', 12, 1180, 900, [['ex_fn_maint']])
fn('ex_fn_maint', 'Ações de limpeza', 'fn_maint.js', 7,
   [['ex_pg_maint'], ['ex_exec_backup'], ['ex_fn_pub_maint'], ['ex_fn_pub_cfg'], ['ex_fn_pub_live'], ['ex_fn_pub_test'],
    ['ex_fn_test_cmd']], 400, 900, libs=FS)
add(id='ex_exec_backup', type='exec', name='pg_dump (backup)', command='', addpay='payload', append='', useSpawn='false',
    timer='120', winHide=False, oldrc=False, x=640, y=960, wires=[[], [], ['ex_fn_maint_result']])
pg('ex_pg_maint', 'Manutenção (doppler_study)', 640, 900, [['ex_fn_maint_result']])
fn('ex_fn_maint_result', 'Resultado da limpeza', 'fn_maint_result.js', 6,
   [['ex_pg_maint'], ['ex_fn_pub_maint'], ['ex_fn_pub_cfg'], ['ex_fn_pub_live'], ['ex_fn_pub_test'], ['ex_fn_test_cmd']], 880, 900)
fn('ex_fn_pub_maint', 'Estado: manutenção', 'fn_pub_maint.js', 1, [['ex_tpl_maint']], 1000, 960, libs=FS)
add(id='ex_catch_maint', type='catch', name='Erro na limpeza', scope=['ex_pg_maint'], uncaught=False,
    x=640, y=1020, wires=[['ex_fn_maint_err']])
fn('ex_fn_maint_err', 'Mostrar erro', 'fn_maint_err.js', 1, [['ex_fn_pub_maint']], 880, 1020)

def http_in(id, url, x, y, wires):
    return add(id=id, type='http in', name='GET ' + url, url=url, method='get', upload=False, swaggerDoc='', x=x, y=y, wires=wires)
http_in('ex_http_runs', '/experimento/export/runs.csv', 170, 680, [['ex_fn_exp_runs']])
http_in('ex_http_run', '/experimento/export/run/:id', 170, 720, [['ex_fn_exp_run']])
http_in('ex_http_up', '/experimento/export/uplinks.csv', 170, 760, [['ex_fn_exp_up']])
http_in('ex_http_phy', '/experimento/export/phy/:id', 170, 800, [['ex_fn_exp_phy']])
fn('ex_fn_exp_phy', 'Query: quadros físicos', 'fn_exp_phy.js', 2, [['ex_pg_export'], ['ex_http_resp']], 420, 800)
fn('ex_fn_exp_runs', 'Query: resumo', 'fn_exp_runs.js', 1, [['ex_pg_export']], 420, 680)
fn('ex_fn_exp_run', 'Query: pacotes do teste', 'fn_exp_run.js', 2, [['ex_pg_export'], ['ex_http_resp']], 420, 720)
fn('ex_fn_exp_up', 'Query: todos os pacotes', 'fn_exp_uplinks.js', 1, [['ex_pg_export']], 420, 760)
pg('ex_pg_export', 'Exportar (doppler_study)', 640, 720, [['ex_fn_csv']])
fn('ex_fn_csv', 'Montar CSV', 'fn_csv.js', 1, [['ex_http_resp']], 840, 720)
add(id='ex_http_resp', type='http response', name='Download', statusCode='', headers={}, x=1020, y=720, wires=[])
add(id='ex_catch_exp', type='catch', name='Erro na exportação', scope=['ex_pg_export'], uncaught=False,
    x=640, y=780, wires=[['ex_fn_exp_err']])
fn('ex_fn_exp_err', 'HTTP 500', 'fn_exp_err.js', 1, [['ex_http_resp']], 840, 780)

for n in nodes:
    if n.get('z') is None:
        n.pop('z')

pathlib.Path(__file__).with_name('experimento_flow.json').write_text(json.dumps(nodes, indent=1, ensure_ascii=False))

if '--deploy' in sys.argv:
    req = urllib.request.Request(NR + '/flows', headers={'Node-RED-API-Version': 'v2'})
    cur = json.load(urllib.request.urlopen(req))
    flows = [n for n in cur['flows'] if not (n['id'].startswith('ex_') or n.get('z') == Z)]
    body = json.dumps({'rev': cur['rev'], 'flows': flows + nodes}).encode()
    req = urllib.request.Request(NR + '/flows', data=body, method='POST', headers={
        'Content-Type': 'application/json', 'Node-RED-API-Version': 'v2', 'Node-RED-Deployment-Type': 'nodes'})
    print(urllib.request.urlopen(req).read().decode())
print(len(nodes), 'nós')
