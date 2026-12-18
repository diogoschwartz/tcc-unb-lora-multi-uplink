#!/usr/bin/env python3
"""Painel web do pluto_relay: liga/desliga, niveis de recepcao, pacotes, Doppler.

  ./relay_panel.py                       # abre http://127.0.0.1:8080 (Pluto por USB, no Mac)
  ./relay_panel.py --host 0.0.0.0        # acessivel por celular/outro PC na mesma rede (sem senha!)
  ./relay_panel.py --cmd "ssh root@192.168.2.1 /root/pluto_relay -c /root/relay.conf" --udp-host 192.168.2.1
                                         # relay rodando no ARM do Pluto

So biblioteca padrao. O painel inicia o pluto_relay como subprocesso, le o log
(linhas EVT) e conversa com ele por UDP (status, Doppler, ajustes ao vivo).
"""
import argparse
import collections
import json
import os
import re
import shlex
import signal
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import relay_ctl
import doppler_csv

HERE = os.path.dirname(os.path.abspath(__file__))
IIO_INFO = os.environ.get("IIO_INFO", "iio_info")
LIVE_KEYS = ("thr_up", "thr_dn", "scale_up", "scale_dn")
START_KEYS = ("tx_gain_up", "tx_gain_dn", "rx_gain_up", "rx_gain_dn", "scale_up", "scale_dn",
              "thr_up", "thr_dn", "sf", "payload_len")
POWER_KEYS = ("power_mode", "ptx_node_dbm", "gtx_ground_dbi", "grx_satellite_dbi",
              "misc_losses_db", "extra_loss_db", "reference_lab_rssi_dbm")
POWER_DEFAULTS = {"power_mode": "off", "ptx_node_dbm": 22.0, "gtx_ground_dbi": 3.5,
                  "grx_satellite_dbi": 8.0, "misc_losses_db": 6.0, "extra_loss_db": 0.0,
                  "reference_lab_rssi_dbm": ""}

def read_conf(path):
    d = {}
    try:
        with open(path, encoding="utf-8") as source:
            for line in source:
                line = re.split(r"[;#]", line)[0]
                if "=" in line:
                    k, v = line.split("=", 1)
                    d[k.strip()] = v.strip()
    except OSError:
        pass
    return d

def find_usb_uri():
    try:
        out = subprocess.run([IIO_INFO, "-s"], capture_output=True, text=True, timeout=10)
        m = re.search(r"usb:[\d.]+", out.stdout + out.stderr)
        return m.group(0) if m else None
    except (OSError, subprocess.TimeoutExpired):
        return None

class Manager:
    def __init__(self, a):
        self.a = a
        self.lock = threading.Lock()
        self.proc = None
        self.mode = "parado"
        self.experiment_id = ""
        self.reader_thread = None
        self.t_start = 0
        self.status = {}
        self.rows = []
        self.rx2_rows = []
        self.relay_events = []
        self.relay_event_ids = set()
        self.last_relay_event_id = 0
        self.relay_events_meta = {}
        self.last_event_poll = 0
        self.log = collections.deque(maxlen=200)
        self.hist = collections.deque(maxlen=240)
        self.conf = read_conf(a.conf)
        self.effective_conf = dict(self.conf)
        self.last_start_mode = None
        self.port = int(self.conf.get("udp_port", 5005))
        self.msg = ""
        self.csv_text = ""
        self.csv_name = ""
        self.csv_info = None
        self.power_conf = dict(POWER_DEFAULTS)
        if getattr(a, "csv", None):
            with open(a.csv, encoding="utf-8-sig") as source:
                self.csv_pass({"text": source.read(), "name": os.path.basename(a.csv)})
        threading.Thread(target=self.poll, daemon=True).start()

    def start(self, mode, ov):
        with self.lock:
            if self.proc and self.proc.poll() is None:
                return "ja esta rodando"
            if self.a.cmd:
                cmd = shlex.split(self.a.cmd)
            else:
                cmd = [os.path.join(HERE, "pluto_relay"), "-c", self.a.conf]
                if self.conf.get("uri", "").startswith("usb:") and "uri" not in ov:
                    uri = find_usb_uri()
                    if not uri:
                        return "Pluto nao encontrado por USB (iio_info -s)"
                    cmd += ["-s", "uri=" + uri]
            if mode == "rx":
                cmd.append("--rx-only")
            for k, v in ov.items():
                if k in START_KEYS and str(v) != "":
                    cmd += ["-s", f"{k}={v}"]
            self.log.append("$ " + " ".join(cmd))
            try:
                self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                             text=True, bufsize=1, cwd=HERE)
            except OSError as e:
                return f"falhou ao iniciar: {e}"
            self.effective_conf = dict(self.conf)
            self.effective_conf.update({k: str(v) for k, v in ov.items() if k in START_KEYS and str(v) != ""})
            self.last_start_mode = mode
            self.mode, self.t_start, self.status = mode, time.time(), {}
            self.last_relay_event_id = 0
            self.relay_event_ids.clear()
            self.last_event_poll = 0
            self.reader_thread = threading.Thread(target=self.reader, args=(self.proc,), daemon=True)
            self.reader_thread.start()
        return ""

    def stop(self):
        with self.lock:
            p = self.proc
        if not p or p.poll() is not None:
            return
        if self.a.cmd:
            self.udp("quit")
            try:
                p.wait(6)
                return
            except subprocess.TimeoutExpired:
                pass
        p.send_signal(signal.SIGINT)
        try:
            p.wait(6)
        except subprocess.TimeoutExpired:
            p.kill()

    def new_experiment(self, name):
        name = str(name).strip()
        if not name:
            raise ValueError("informe o nome do ensaio")
        with self.lock:
            running = bool(self.proc and self.proc.poll() is None)
            mode = self.mode
            overrides = {k: v for k, v in self.effective_conf.items() if k in START_KEYS}
        self.stop()
        if self.reader_thread:
            self.reader_thread.join(timeout=3)
        with self.lock:
            if self.proc and self.proc.poll() is None:
                raise ValueError("não foi possível parar o relay; dados preservados")
            self.t_start = 0
            self.experiment_id = name
            self.rows.clear()
            self.rx2_rows.clear()
            self.relay_events.clear()
            self.relay_event_ids.clear()
            self.relay_events_meta.clear()
            self.last_relay_event_id = 0
            self.last_event_poll = 0
            self.hist.clear()
            self.log.clear()
            self.status = {}
            self.msg = ""
        return self.start(mode, overrides) if running else ""

    def reader(self, p):
        for line in p.stdout:
            line = line.rstrip()
            if line.startswith("EVT "):
                self.event(line)
            self.log.append(line)
        p.wait()
        self.log.append(f"[processo terminou, codigo {p.returncode}]")
        with self.lock:
            if self.proc is p:
                self.mode = "parado"

    def event(self, line):
        kv = dict(re.findall(r"(\w+)=(\S+)", line))
        kind = line.split()[1]
        now = time.strftime("%H:%M:%S")
        with self.lock:
            if kind == "RX2":
                self.rx2_rows.append({"hora": now, "dur": float(kv["dur"]), "peak": float(kv["peak"])})
                del self.rx2_rows[:-500]
            elif kind == "UL":
                self.rows.append({"hora": now, "cls": kv.get("cls"), "dur": float(kv["dur"]),
                                  "peak": float(kv["peak"]), "rx2": float(kv["rx2"]), "dl": None})
                del self.rows[:-500]
            elif self.rows and kind == "DL":
                self.rows[-1]["dl"] = {"ok": True, "peak": float(kv["peak"]), "dur": float(kv["dur"]),
                                       "delay": float(kv["delay"])}
            elif self.rows and kind == "DLTO":
                self.rows[-1]["dl"] = {"ok": False}

    def udp(self, msg, timeout=0.4):
        return relay_ctl.send(self.a.udp_host, self.port, msg, timeout)

    def poll(self):
        while True:
            time.sleep(0.5)
            if not (self.proc and self.proc.poll() is None):
                continue
            session = self.t_start
            try:
                r = self.udp("status")
            except OSError as error:
                self.msg = str(error)
                continue
            kv = dict(re.findall(r"(\w+)=(\S+)", r))
            if "estado" not in kv:
                continue
            s = {k: v for k, v in kv.items()}
            for k in ("RX_up", "RX_dn", "fu", "fd", "UL", "JOIN", "DL", "DL_timeout", "lento",
                      "profile_t", "profile_dur", "profile_points", "rx_only",
                      "amp_up", "path_loss_db", "fspl_db", "scale_up_eff"):
                try:
                    s[k] = float(s[k])
                except (KeyError, ValueError):
                    pass
            s["proc_max"] = float(kv.get("proc_max", "0").replace("ms", "") or 0)
            with self.lock:
                if session != self.t_start:
                    continue
                self.status = s
                self.hist.append((round(time.time() - self.t_start, 1), s.get("RX_up"), s.get("RX_dn")))
            if time.time() - self.last_event_poll >= 5:
                self.last_event_poll = time.time()
                self.poll_relay_events()

    def poll_relay_events(self):
        session = self.t_start
        since = self.last_relay_event_id
        panel_ts = time.time()
        for _ in range(5):
            try:
                reply = self.udp(f"events_since {since} 24", 1.0)
            except OSError:
                return
            if not reply.startswith("events "):
                return
            lines = reply.splitlines()
            meta = dict(re.findall(r"(\w+)=(\S+)", lines[0]))
            events = []
            for line in lines[1:]:
                if not line.startswith("event "):
                    continue
                kv = dict(re.findall(r"(\w+)=(\S+)", line))
                try:
                    ev = {
                        "event_id": int(kv["id"]),
                        "session_started_at": session,
                        "timestamp_realtime": float(kv["ts"]),
                        "timestamp_panel_received": panel_ts,
                        "t_start_monotonic": float(kv["t"]),
                        "timestamp_mac_event": session + float(kv["t"]),
                        "duration_ms": float(kv["dur"]),
                        "packet_class": "join" if kv.get("cls") == "join" else "data",
                        "rx_peak_dbfs": float(kv["peak"]),
                        "rx2_during_ul_dbfs": float(kv["rx2"]),
                        "doppler_start_hz": float(kv["dop0"]),
                        "doppler_mid_hz": float(kv["dopm"]),
                        "doppler_end_hz": float(kv["dop1"]),
                        "profile_time_s": float(kv.get("pt", kv["t"])),
                        "path_loss_start_db": float(kv.get("loss0", 0)),
                        "path_loss_mid_db": float(kv.get("lossm", 0)),
                        "path_loss_end_db": float(kv.get("loss1", 0)),
                        "amplitude_start": float(kv.get("amp0", 1)),
                        "amplitude_mid": float(kv.get("ampm", 1)),
                        "amplitude_end": float(kv.get("amp1", 1)),
                        "effective_scale_mid": float(kv.get("effs", self.effective_conf.get("scale_up", 1))),
                        "fspl_mid_db": float(kv.get("fsplm", 0)),
                        "tx_blocks_attempted": int(kv["txa"]),
                        "tx_blocks_ok": int(kv["txok"]),
                        "rx_errors_delta": int(kv["rxerr"]),
                        "tx_errors_delta": int(kv["txerr"]),
                        "late_delta": int(kv["late"]),
                        "slow_delta": int(kv["slow"]),
                    }
                except (KeyError, ValueError):
                    continue
                events.append(ev)
                since = max(since, ev["event_id"])
            with self.lock:
                if session != self.t_start:
                    return
                for ev in events:
                    event_key = (ev["session_started_at"], ev["event_id"])
                    if event_key in self.relay_event_ids:
                        continue
                    self.relay_event_ids.add(event_key)
                    self.relay_events.append(ev)
                del self.relay_events[:-5000]
                self.relay_event_ids = {(ev.get("session_started_at"), ev["event_id"]) for ev in self.relay_events}
                self.last_relay_event_id = max(self.last_relay_event_id, since)
                self.relay_events_meta = meta
            if meta.get("more") != "1":
                return

    def doppler(self, d):
        k = d.get("kind")
        if k == "zero":
            return self.udp("static 0 0")
        if k == "static":
            return self.udp(f"static {float(d['fu'])} {float(d['fd'])}")
        if k == "ramp":
            f0, f1, dur, step = float(d["f0"]), float(d["f1"]), float(d["dur"]), 0.5
            n = max(2, int(dur / step) + 1)
            pts = [(i * step, f0 + (f1 - f0) * i / (n - 1)) for i in range(n)]
        elif k == "leo":
            pts = relay_ctl.leo_profile(float(d["alt"]), float(self.conf.get("center_hz", 868.3e6)),
                                        float(d["min_el"]), 0.5 * max(1.0, float(d["speedup"]) / 4),
                                        float(d["speedup"]))
        else:
            return "tipo desconhecido"
        sg = -1 if d.get("invert_dn") else 1
        if len(pts) > 2500:
            return "perfil grande demais"
        msg = "profile\n" + "\n".join(f"{t:.3f} {f:.2f} {sg * f:.2f}" for t, f in pts)
        r = self.udp(msg, 2.0)
        return f"{r} ({pts[-1][0]:.0f} s, {min(f for _, f in pts):+.0f}..{max(f for _, f in pts):+.0f} Hz)"

    def csv_pass(self, d):
        with self.lock:
            text = d.get("text", self.csv_text)
            name = d.get("name", self.csv_name)
        if not text:
            raise ValueError("selecione e carregue um CSV")
        power_mode = d.get("power_mode", "off") or "off"
        if power_mode not in ("off", "relative", "absolute"):
            raise ValueError("modo de potência inválido")
        passage = doppler_csv.Pass(text, name, d.get("carrier_hz"))
        points = passage.points(d.get("from_s", 0), d.get("to_s"), d.get("speedup", 1),
                                d.get("direction", "both"), power_mode=power_mode)
        message, sent_points = doppler_csv.build_profile(points, d.get("end", "zero"))
        summary = passage.summary()
        power_conf = self.power_options(d)
        summary.update(play_duration_s=points[-1][0], payload_bytes=len(message.encode()),
                       selected_from_s=float(d.get("from_s", 0)), speedup=float(d.get("speedup", 1)),
                       sent_points=len(sent_points), power_mode=power_mode, power=power_conf,
                       power_applied=(power_mode != "off" and passage.has_power_profile))
        if summary.get("power_curve") and power_mode == "absolute":
            prx = [self.predicted_prx(point[3], point[1], power_conf) for point in summary["power_curve"]]
            summary.update(min_predicted_prx_dbm=min(prx), max_predicted_prx_dbm=max(prx))
        action = d.get("action", "preview")
        if action == "static":
            fu, fd = doppler_csv.directions(passage.sample(d.get("at", 0)), d.get("direction", "both"))
            reply = self.udp(f"static {fu:.12g} {fd:.12g}", 3)
        elif action in ("load", "dynamic"):
            reply = self.udp(message, 3)
            if reply == f"OK {len(sent_points)} pontos" and action == "dynamic":
                reply = self.udp("start", 3)
        elif action == "preview":
            reply = "CSV validado; nenhum comando enviado ao Pluto"
        else:
            raise ValueError("ação CSV inválida")
        with self.lock:
            self.csv_text, self.csv_name, self.csv_info = text, name, summary
            self.power_conf = power_conf
        if action != "preview":
            self.log.append(f"CSV {passage.name}: {action} → {reply}")
        return {"msg": reply, "csv": summary}

    def profile_control(self, action):
        commands = {"start": "start", "pause": "pause", "resume": "resume", "zero": "static 0 0"}
        if action not in commands:
            raise ValueError("controle de perfil inválido")
        reply = self.udp(commands[action], 3)
        self.log.append(f"perfil {action} → {reply}")
        return reply

    def export_snapshot(self):
        with self.lock:
            return {"configuration_file": dict(self.conf),
                    "applied_configuration": dict(self.effective_conf),
                    "power_configuration": dict(self.power_conf),
                    "last_start_mode": self.last_start_mode,
                    "started_at_unix": self.t_start or None,
                    "udp_host": self.a.udp_host, "udp_port": self.port,
                    "status": dict(self.status), "doppler_csv": self.csv_info,
                    "packets": list(self.rows), "received_rx2": list(self.rx2_rows),
                    "relay_events": list(self.relay_events), "rx_history": list(self.hist),
                    "retention_limits": {"packets": 500, "received_rx2": 500, "relay_events": 5000, "rx_history": 240},
                    "power_note": "tx_gain_up e tx_gain_dn são ganhos/atenuações em dB; potência RF absoluta em dBm não foi medida."}

    def state(self):
        running = bool(self.proc and self.proc.poll() is None)
        with self.lock:
            return {"experiment_id": self.experiment_id, "running": running, "mode": self.mode if running else "parado",
                    "uptime": round(time.time() - self.t_start, 1) if running else 0,
                    "status": self.status, "rows": self.rows[-40:], "rx2_rows": self.rx2_rows[-40:], "log": list(self.log)[-40:],
                    "hist": list(self.hist), "csv": self.csv_info,
                    "relay_events": list(self.relay_events), "relay_events_meta": dict(self.relay_events_meta),
                    "conf": {k: self.conf.get(k, "") for k in START_KEYS},
                    "power": dict(self.power_conf)}

    @staticmethod
    def _float_option(d, key):
        value = d.get(key, POWER_DEFAULTS[key])
        if value in (None, ""):
            return ""
        return float(value)

    def power_options(self, d):
        conf = dict(POWER_DEFAULTS)
        conf["power_mode"] = d.get("power_mode", "off") or "off"
        for key in POWER_KEYS:
            if key == "power_mode":
                continue
            conf[key] = self._float_option(d, key)
        return conf

    @staticmethod
    def predicted_prx(fspl_db, relative_loss_db, conf):
        ref = conf.get("reference_lab_rssi_dbm", "")
        if ref != "":
            return float(ref) - float(relative_loss_db or 0)
        return (float(conf["ptx_node_dbm"]) + float(conf["gtx_ground_dbi"]) +
                float(conf["grx_satellite_dbi"]) - float(fspl_db or 0) -
                float(conf["misc_losses_db"]) - float(conf["extra_loss_db"]))

M = None

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path == "/api/export":
            return self.send_json(M.export_snapshot())
        if self.path.startswith("/api/state"):
            return self.send_json(M.state())
        b = PAGE.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            if not 0 <= n <= 2_000_000:
                return self.send_json({"msg": "arquivo/requisição excede 2 MB"}, 413)
            d = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(d, dict):
                raise ValueError("requisição precisa ser um objeto JSON")
            if self.path == "/api/new-experiment":
                return self.send_json({"msg": M.new_experiment(d.get("name", "")), "experiment_id": M.experiment_id})
            if self.path == "/api/start":
                return self.send_json({"msg": M.start(d.get("mode", "relay"), d.get("overrides", {}))})
            if self.path == "/api/stop":
                M.stop()
                return self.send_json({"msg": ""})
            if self.path == "/api/doppler":
                return self.send_json({"msg": M.doppler(d)})
            if self.path == "/api/csv":
                return self.send_json(M.csv_pass(d))
            if self.path == "/api/profile":
                return self.send_json({"msg": M.profile_control(d.get("action"))})
            if self.path == "/api/set":
                if d.get("key") not in LIVE_KEYS:
                    return self.send_json({"msg": "chave invalida"}, 400)
                value = float(d["value"])
                reply = M.udp(f"set {d['key']} {value}")
                if reply.startswith("OK"):
                    with M.lock:
                        M.effective_conf[d["key"]] = str(value)
                return self.send_json({"msg": reply})
            if self.path == "/api/clear":
                with M.lock:
                    M.rows.clear()
                    M.rx2_rows.clear()
                    M.relay_events.clear()
                    M.relay_event_ids.clear()
                    M.last_relay_event_id = 0
                    M.relay_events_meta.clear()
                return self.send_json({"msg": ""})
        except (ValueError, KeyError, OSError) as e:
            return self.send_json({"msg": f"entrada invalida: {e}"}, 400)
        self.send_json({"msg": "?"}, 404)

PAGE = r"""<!doctype html><html lang="pt-br"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Relay LoRa Doppler</title>
<style>
:root{--bg:#f4f5f7;--card:#fff;--fg:#1c2330;--mut:#6b7585;--line:#e1e5ec;--acc:#2563eb;--ok:#15803d;--bad:#b91c1c;--warn:#b45309;--bar:#e8ebf1}
@media(prefers-color-scheme:dark){:root{--bg:#0f1319;--card:#171c25;--fg:#e6e9ef;--mut:#8b95a7;--line:#262d3a;--acc:#5b8def;--ok:#4ade80;--bad:#f87171;--warn:#fbbf24;--bar:#222a37}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.4 system-ui,sans-serif}
header{display:flex;flex-wrap:wrap;gap:10px;align-items:center;padding:12px 16px;background:var(--card);border-bottom:1px solid var(--line);position:sticky;top:0;z-index:5}
h1{font-size:16px;margin:0 8px 0 0}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:12px;padding:12px 16px;max-width:1300px;margin:auto}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}.card h2{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--mut);margin:0 0 10px}
.wide{grid-column:1/-1}button{font:inherit;padding:6px 12px;border-radius:7px;border:1px solid var(--line);background:var(--card);color:var(--fg);cursor:pointer}
button.p{background:var(--acc);border-color:var(--acc);color:#fff}button.d{background:var(--bad);border-color:var(--bad);color:#fff}button:disabled{opacity:.4;cursor:default}
input,select{font:inherit;padding:5px 7px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg);width:84px}
label{display:inline-flex;flex-direction:column;font-size:11px;color:var(--mut);margin:0 8px 8px 0;gap:2px}
.pill{padding:3px 10px;border-radius:99px;font-weight:600;font-size:12px;background:var(--bar)}.pill.on{background:var(--ok);color:#fff}.pill.rx{background:var(--acc);color:#fff}
.meter{margin-bottom:12px}.meter .top{display:flex;justify-content:space-between;align-items:baseline}.big{font-size:26px;font-weight:650;font-variant-numeric:tabular-nums}
.bar{position:relative;height:14px;background:var(--bar);border-radius:7px;overflow:hidden}.fill{position:absolute;left:0;top:0;bottom:0;background:var(--acc);transition:width .25s}
.mark{position:absolute;top:-2px;bottom:-2px;width:2px;background:var(--warn)}.peak{position:absolute;top:0;bottom:0;width:3px;background:var(--fg)}
.kpi{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.kpi div{background:var(--bg);border-radius:8px;padding:8px}.kpi b{display:block;font-size:22px;font-variant-numeric:tabular-nums}.kpi span{font-size:11px;color:var(--mut)}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{text-align:right;padding:4px 6px;border-bottom:1px solid var(--line);white-space:nowrap}th{color:var(--mut);font-weight:500;font-size:11px}th:first-child,td:first-child{text-align:left}
.ok{color:var(--ok)}.bad{color:var(--bad)}.mut{color:var(--mut)}canvas{width:100%;height:90px;display:block}pre{margin:0;max-height:200px;overflow:auto;font-size:11.5px;color:var(--mut)}
.row{display:flex;flex-wrap:wrap;align-items:flex-end}#msg{color:var(--warn);font-size:12px;min-height:16px;margin-top:4px}details summary{cursor:pointer;color:var(--mut);margin-bottom:8px}
</style></head><body>
<header><h1>Relay LoRa Doppler</h1><span id="pill" class="pill">parado</span><span id="up" class="mut"></span>
<span style="flex:1"></span>
<button class="p" id="bRelay">▶ Iniciar relay (TX ligado)</button><button id="bRx">◉ Monitor RX (sem TX)</button><button class="d" id="bStop">■ Parar</button></header>
<main>
<section class="card"><h2>Nível de recepção</h2>
 <div class="meter"><div class="top"><span>RX1 · E77</span><span class="big" id="l1">—</span></div><div class="bar" id="b1"><div class="fill"></div><div class="mark"></div><div class="peak"></div></div><div class="mut" id="s1"></div></div>
 <div class="meter"><div class="top"><span>RX2 · antena (downlink)</span><span class="big" id="l2">—</span></div><div class="bar" id="b2"><div class="fill"></div><div class="mark"></div><div class="peak"></div></div><div class="mut" id="s2"></div></div>
 <canvas id="cv" width="600" height="90"></canvas>
 <div class="row" style="margin-top:8px"><label>offset RX1 (dB)<input id="o1" type="number" step="0.1" value="0"></label><label>offset RX2 (dB)<input id="o2" type="number" step="0.1" value="0"></label><span class="mut" style="font-size:11px;max-width:200px">dBm = dBFS + offset. Sem calibração, deixe 0 e leia só dBFS.</span></div>
</section>
<section class="card"><h2>Contadores</h2><div class="kpi">
 <div><b id="kUL">0</b><span>uplinks</span></div><div><b id="kJ">0</b><span>joins</span></div><div><b id="kDL">0</b><span>downlinks (ACK) ok</span></div>
 <div><b id="kTO">0</b><span>janelas sem downlink</span></div><div><b id="kR">—</b><span>taxa de DL</span></div><div><b id="kE" style="font-size:15px">—</b><span>estado</span></div></div>
 <div class="mut" id="kS" style="margin-top:8px"></div><div class="row" style="margin-top:8px"><button id="bClr">Limpar tabela</button></div>
</section>
<section class="card"><h2>Doppler</h2>
 <div class="row"><label>tipo<select id="dk" style="width:130px"><option value="zero">Zero</option><option value="static">Fixo</option><option value="ramp">Rampa</option><option value="leo">Passagem LEO</option></select></label></div>
 <div class="row" id="dp"></div><div class="row"><button class="p" id="bDop">Aplicar</button></div>
 <div class="mut" style="margin-top:8px">Agora: <b id="fu">0</b> Hz (UP) · <b id="fd">0</b> Hz (DN)</div><div id="msgD" class="mut"></div>
</section>
<section class="card"><h2>Ajustes ao vivo</h2><div class="row" id="live"></div><div id="msg"></div>
 <details open><summary>Parâmetros de partida (valem ao iniciar)</summary><div class="row" id="start"></div></details>
</section>
<section class="card wide"><h2>Passagem de Doppler · CSV</h2>
 <div class="row"><label>Arquivo<input id="csvFile" type="file" accept=".csv,text/csv" style="width:270px"></label>
 <label>Portadora Hz (opcional)<input id="csvCarrier" type="number" placeholder="usar CSV" style="width:140px"></label>
 <label>Aplicar em<select id="csvDirection" style="width:150px"><option value="uplink">Só uplink</option><option value="both">Uplink e downlink</option><option value="downlink">Só downlink</option><option value="invert">UP / DN invertido</option></select></label></div>
 <div class="row"><label>Início no CSV, s<input id="csvFrom" type="number" value="0" min="0" step="any"></label>
 <label>Fim no CSV, s<input id="csvTo" type="number" placeholder="até fim" step="any"></label>
 <label>Velocidade ×<input id="csvSpeed" type="number" value="1" min="0.001" step="any"></label>
 <label>Ao terminar<select id="csvEnd" style="width:130px"><option value="zero">Zerar Doppler</option><option value="hold">Manter último</option></select></label>
 <button id="csvPreview">Verificar / prévia</button></div>
 <div id="csvSummary" class="mut">Carregue um CSV com elapsed_s e doppler_hz.</div>
 <canvas id="csvCurve" width="1000" height="170" style="height:170px;cursor:crosshair"></canvas>
 <details open><summary>Emulação de potência / perda de percurso</summary>
  <div class="row"><label>Modo<select id="powerMode" style="width:190px"><option value="off">Desligado</option><option value="relative">Perda relativa CSV</option><option value="absolute">Link budget absoluto</option></select></label>
  <label>Ptx nó dBm<input id="ptx_node_dbm" type="number" value="22" step="0.1"></label>
  <label>G ant. terra dBi<input id="gtx_ground_dbi" type="number" value="3.5" step="0.1"></label>
  <label>G ant. sat. dBi<input id="grx_satellite_dbi" type="number" value="8" step="0.1"></label>
  <label>Perdas dB<input id="misc_losses_db" type="number" value="6" step="0.1"></label>
  <label>Margem dB<input id="extra_loss_db" type="number" value="0" step="0.1"></label>
  <label>RSSI lab dBm<input id="reference_lab_rssi_dbm" type="number" placeholder="opcional" step="0.1"></label></div>
  <canvas id="powerCurve" width="1000" height="120" style="height:120px"></canvas>
  <div id="powerSummary" class="mut">Modo desligado: amplitude digital A(t)=1.</div>
 </details>
 <div class="row" style="margin-top:8px"><label>Instante estático, s<input id="csvAt" type="number" value="0" min="0" step="any"></label>
 <button id="csvStatic">Aplicar estático</button><button id="csvLoad">Carregar no Pluto</button>
 <button class="p" id="csvPlay">Reproduzir passagem</button><button id="csvPause">Pausar</button>
 <button id="csvResume">Retomar</button><button id="csvRestart">Reiniciar</button><button id="csvZero">Zerar Doppler</button></div>
 <div id="csvProgress" class="mut" style="margin-top:8px"></div><div id="csvMsg" class="mut"></div>
 <div class="mut" style="margin-top:8px">Clique na curva para escolher um instante estático. Pausar congela a frequência atual.
 A passagem usa tempo relativo; as datas UTC do arquivo são referência. Azimute, elevação e distância não alteram o canal neste modo.</div>
</section>
<section class="card wide"><h2>Pacotes</h2><table><thead><tr><th>hora</th><th>tipo</th><th>duração ms</th><th>pico RX1</th><th>RX2 durante UL</th><th>downlink</th><th>pico DL</th><th>atraso ms</th></tr></thead><tbody id="tb"></tbody></table></section>
<section class="card wide"><h2>LOG DO RELAY</h2>
 <div class="row"><label>Nome/ID do ensaio<input id="expId" value="SF9_PASS005_TX7_RUN01" style="width:220px"></label>
 <button class="p" id="newExperiment">Novo ensaio / zerar dados</button>
 <button id="exportRelay">Exportar eventos do relay (.csv)</button>
 <button id="exportPackets">Baixar pacotes (.csv)</button>
 <button id="exportRxHistory">Baixar histórico RX (.csv)</button>
 <button id="exportReceived">Baixar dados recebidos RX2 (.csv)</button>
 <button id="exportConfig">Baixar configurações (.json)</button>
 <span class="mut" id="relayLogInfo"></span></div>
 <div class="mut">Novo ensaio apaga as tabelas, eventos, gráfico e contadores. Se a coleta estiver ativa, reinicia no mesmo modo com os ganhos e limiares atuais; Doppler volta a zero.</div>
 <div class="mut">CSV de metadados de recepção, sem conteúdo decodificado dos pacotes. Até 500 pacotes e 500 sinais RX2 por sessão.</div>
 <table><thead><tr><th>ID</th><th>hora Mac</th><th>tipo</th><th>duração</th><th>RX pico</th><th>Doppler início</th><th>Doppler fim</th><th>Δf pacote</th><th>taxa</th><th>TX relay</th></tr></thead><tbody id="relayEventTb"></tbody></table>
</section>
<section class="card wide"><h2>Sinais RX2 · escuta contínua</h2><div class="mut">Monitor RX: energia detectada na antena, inclusive fora da janela RX1. A detecção não confirma a decodificação LoRa.</div><table><thead><tr><th>hora</th><th>duração ms</th><th>pico RX2 dBFS</th></tr></thead><tbody id="rx2tb"></tbody></table></section>
<section class="card wide"><h2>Log</h2><pre id="log"></pre></section>
</main>
<script>
const $=id=>document.getElementById(id);let S={},pk=[-90,-90],pkT=[0,0];
const cal=()=>[+$('o1').value||0,+$('o2').value||0];
['o1','o2'].forEach((k,i)=>{try{const v=localStorage.getItem(k);if(v!==null)$(k).value=v}catch(e){}$(k).onchange=()=>{try{localStorage.setItem(k,$(k).value)}catch(e){}}});
try{const v=localStorage.getItem('experiment_id');if(v)$('expId').value=v}catch(e){}
$('expId').onchange=()=>{try{localStorage.setItem('experiment_id',$('expId').value)}catch(e){}};
$('newExperiment').onclick=async()=>{const name=$('expId').value.trim();if(!name){alert('Informe o nome do ensaio.');return}
 if(!confirm('Começar o ensaio "'+name+'"? Os dados atuais serão apagados. Baixe os relatórios antes de continuar.'))return;
 const button=$('newExperiment');button.disabled=true;
 try{const r=await post('/api/new-experiment',{name});if(r.msg){alert(r.msg);return}
 $('expId').value=r.experiment_id;try{localStorage.setItem('experiment_id',r.experiment_id)}catch(e){}
 pk=[-90,-90];pkT=[0,0];render(await (await fetch('/api/state')).json());
 }catch(e){alert(e.message)}finally{button.disabled=false}};

function post(u,b){return fetch(u,{method:'POST',body:JSON.stringify(b||{})}).then(r=>r.json())}
let csvSource=null;
function csvOptions(action){const d={action,direction:$('csvDirection').value,from_s:$('csvFrom').value,
 to_s:$('csvTo').value||null,speedup:$('csvSpeed').value,end:$('csvEnd').value,at:$('csvAt').value,
 carrier_hz:$('csvCarrier').value||null,power_mode:$('powerMode').value,
 ptx_node_dbm:$('ptx_node_dbm').value,gtx_ground_dbi:$('gtx_ground_dbi').value,grx_satellite_dbi:$('grx_satellite_dbi').value,
 misc_losses_db:$('misc_losses_db').value,extra_loss_db:$('extra_loss_db').value,reference_lab_rssi_dbm:$('reference_lab_rssi_dbm').value};if(csvSource)Object.assign(d,csvSource);return d}
async function csvAction(action){try{const r=await post('/api/csv',csvOptions(action));$('csvMsg').textContent=r.msg;
 if(r.csv){S.csv=r.csv;drawCSV(r.csv,S.status||{});drawPower(r.csv,S.status||{})}}catch(e){$('csvMsg').textContent=e.message}}
$('csvFile').onchange=async()=>{const f=$('csvFile').files[0];if(f){csvSource={text:await f.text(),name:f.name};csvAction('preview')}};
[['csvPreview','preview'],['csvStatic','static'],['csvLoad','load'],['csvPlay','dynamic']].forEach(([id,a])=>$(id).onclick=()=>csvAction(a));
[['csvPause','pause'],['csvResume','resume'],['csvRestart','start'],['csvZero','zero']].forEach(([id,a])=>$(id).onclick=async()=>{
 try{const r=await post('/api/profile',{action:a});$('csvMsg').textContent=r.msg}catch(e){$('csvMsg').textContent=e.message}});
function drawCSV(info,st){if(!info)return;const cv=$('csvCurve'),ctx=cv.getContext('2d'),w=cv.width,h=cv.height;
 const pad=40,limit=Math.max(Math.abs(info.min_hz),Math.abs(info.max_hz),1)*1.1;
 const X=t=>pad+t/info.duration_s*(w-2*pad),Y=f=>h/2-f/limit*(h/2-pad);
 ctx.clearRect(0,0,w,h);ctx.strokeStyle='#888';ctx.fillStyle='#888';ctx.font='12px sans-serif';
 ctx.beginPath();ctx.moveTo(pad,Y(0));ctx.lineTo(w-pad,Y(0));ctx.stroke();
 ctx.fillText('+'+(limit/1000).toFixed(1)+' kHz',4,20);ctx.fillText('-'+(limit/1000).toFixed(1)+' kHz',4,h-20);
 [0,.25,.5,.75,1].forEach(a=>ctx.fillText((a*info.duration_s).toFixed(0)+' s',X(a*info.duration_s)-10,h-4));
 ctx.strokeStyle='#2563eb';ctx.lineWidth=2;ctx.beginPath();info.curve.forEach(([t,f],i)=>i?ctx.lineTo(X(t),Y(f)):ctx.moveTo(X(t),Y(f)));ctx.stroke();
 const cursor=st.profile_state==='static'?+$('csvAt').value:info.selected_from_s+(+st.profile_t||0)*info.speedup;
 ctx.strokeStyle='#d97706';ctx.beginPath();ctx.moveTo(X(cursor),20);ctx.lineTo(X(cursor),h-20);ctx.stroke();
 const carrier=info.carrier_hz||info.inferred_carrier_hz;
 $('csvSummary').textContent=`${info.name} · ${info.points} pontos · ${info.duration_s.toFixed(1)} s · ${(info.min_hz/1000).toFixed(2)} a ${(info.max_hz/1000).toFixed(2)} kHz · reprodução ${info.play_duration_s.toFixed(1)} s`+
 (carrier?` · portadora ${ (carrier/1e6).toFixed(3)} MHz${info.carrier_hz?'':' (inferida)'}`:'')+` · taxa até ${(info.max_rate_hz_s*info.speedup).toFixed(1)} Hz/s`;
 const state={empty:'sem perfil',ready:'carregado',running:'reproduzindo',paused:'pausado',done:'concluído',static:'estático'}[st.profile_state];
 $('csvProgress').textContent=state?`${state} · ${(+st.profile_t||0).toFixed(1)} / ${(+st.profile_dur||0).toFixed(1)} s`+(st.rx_only===1?' · somente recepção; sem efeito no TX':''):'O progresso exige a versão do relay com suporte CSV.'}
function powerPrx(fspl,loss){const c=csvOptions('preview'),ref=c.reference_lab_rssi_dbm;if(ref!=='')return +ref-(+loss||0);
 return (+c.ptx_node_dbm||0)+(+c.gtx_ground_dbi||0)+(+c.grx_satellite_dbi||0)-(+fspl||0)-(+c.misc_losses_db||0)-(+c.extra_loss_db||0)}
function drawPower(info,st){const cv=$('powerCurve'),ctx=cv.getContext('2d'),w=cv.width,h=cv.height,mode=$('powerMode').value;
 ctx.clearRect(0,0,w,h);if(!info||mode==='off'){$('powerSummary').textContent='Modo desligado: amplitude digital A(t)=1.';return}
 if(!info.power_curve){$('powerSummary').textContent='CSV sem relative_path_loss_db/amplitude_scale; potência dinâmica não disponível.';return}
 const pad=42,curve=info.power_curve,losses=curve.map(p=>p[1]),amps=curve.map(p=>p[2]),fspls=curve.map(p=>p[3]).filter(v=>v!=null);
 const lo=Math.min(...losses),hi=Math.max(...losses),span=Math.max(1,hi-lo),X=t=>pad+t/info.duration_s*(w-2*pad),Y=v=>h-pad-(v-lo)/span*(h-2*pad);
 ctx.strokeStyle='#888';ctx.fillStyle='#888';ctx.font='12px sans-serif';ctx.fillText(hi.toFixed(1)+' dB',4,16);ctx.fillText(lo.toFixed(1)+' dB',4,h-8);
 ctx.strokeStyle='#d97706';ctx.lineWidth=2;ctx.beginPath();curve.forEach((p,i)=>i?ctx.lineTo(X(p[0]),Y(p[1])):ctx.moveTo(X(p[0]),Y(p[1])));ctx.stroke();
 const t=info.selected_from_s+(+st.profile_t||0)*info.speedup,p=curve.reduce((a,b)=>Math.abs(b[0]-t)<Math.abs(a[0]-t)?b:a,curve[0]);
 const prx=mode==='absolute'?powerPrx(p[3],p[1]):null;ctx.strokeStyle='#2563eb';ctx.beginPath();ctx.moveTo(X(p[0]),14);ctx.lineTo(X(p[0]),h-14);ctx.stroke();
 $('powerSummary').textContent=`perda ${lo.toFixed(1)}..${hi.toFixed(1)} dB · amplitude ${Math.min(...amps).toFixed(4)}..${Math.max(...amps).toFixed(4)} · escala efetiva agora ${(+(st.scale_up_eff||0)||(+($('S_scale_up').value||8))*p[2]).toFixed(4)}`+
 (fspls.length?` · FSPL ${Math.min(...fspls).toFixed(1)}..${Math.max(...fspls).toFixed(1)} dB`:'')+
 (prx!=null?` · Prx previsto agora ${prx.toFixed(1)} dBm`:'')}
$('csvCurve').onclick=e=>{if(!S.csv)return;const cv=$('csvCurve'),r=cv.getBoundingClientRect(),x=(e.clientX-r.left)/r.width*cv.width;
 $('csvAt').value=Math.max(0,Math.min(S.csv.duration_s,(x-40)/(cv.width-80)*S.csv.duration_s)).toFixed(3)};
const LIVE=[['thr_up','limiar UL (dBFS)'],['thr_dn','limiar DL (dBFS)'],['scale_up','escala UP'],['scale_dn','escala DN']];
$('live').innerHTML=LIVE.map(([k,t])=>`<label>${t}<input id="L_${k}" type="number" step="any"><button onclick="setLive('${k}')">ok</button></label>`).join('');
const START=[['tx_gain_up','TX2→antena (dB)'],['tx_gain_dn','TX1→E77 (dB)'],['rx_gain_up','RX1 (dB)'],['rx_gain_dn','RX2 (dB)'],['scale_up','Scale UP base'],['scale_dn','Scale DN'],['sf','LoRa SF'],['payload_len','PHY bytes']];
function startControl(k){if(k==='sf')return `<select id="S_${k}" style="width:90px">${[7,8,9,10,11,12].map(v=>`<option value="${v}">SF${v}</option>`).join('')}</select>`;
 return `<input id="S_${k}" type="number" step="any">`}
$('start').innerHTML=START.map(([k,t])=>`<label>${t}${startControl(k)}</label>`).join('');
function setLive(k){post('/api/set',{key:k,value:$('L_'+k).value}).then(r=>$('msg').textContent=r.msg)}
const DP={zero:'',static:'<label>UP Hz<input id="d_fu" value="1500"></label><label>DN Hz<input id="d_fd" value="1500"></label>',
ramp:'<label>de Hz<input id="d_f0" value="-5000"></label><label>até Hz<input id="d_f1" value="5000"></label><label>duração s<input id="d_dur" value="60"></label><label>DN invertido<select id="d_inv"><option value="">não</option><option value="1">sim</option></select></label>',
leo:'<label>altitude km<input id="d_alt" value="550"></label><label>elev. mín °<input id="d_min_el" value="10"></label><label>acelerar ×<input id="d_speedup" value="10"></label><label>DN invertido<select id="d_inv"><option value="">não</option><option value="1">sim</option></select></label>'};
function dkChange(){$('dp').innerHTML=DP[$('dk').value]}$('dk').onchange=dkChange;dkChange();
$('bDop').onclick=()=>{const k=$('dk').value,b={kind:k};document.querySelectorAll('#dp input,#dp select').forEach(e=>b[e.id.slice(2)]=e.value);b.invert_dn=!!b.inv;
 post('/api/doppler',b).then(r=>$('msgD').textContent=r.msg)};
function ov(){const o={};START.forEach(([k])=>{const v=$('S_'+k).value;if(v!=='')o[k]=v});return o}
$('bRelay').onclick=()=>{if(confirm('Iniciar o relay habilita TX1 e TX2.\nAtenuadores e antenas conectados?'))post('/api/start',{mode:'relay',overrides:ov()}).then(r=>alert(r.msg||'iniciado'))};
$('bRx').onclick=()=>post('/api/start',{mode:'rx',overrides:ov()}).then(r=>r.msg&&alert(r.msg));
$('bStop').onclick=()=>post('/api/stop');$('bClr').onclick=()=>post('/api/clear');
const pos=db=>Math.max(0,Math.min(100,(db+90)/90*100));
function meter(i,val,thr){const c=cal()[i-1],b=$('b'+i);if(val==null||isNaN(val)){return}
 b.querySelector('.fill').style.width=pos(val)+'%';b.querySelector('.mark').style.left=pos(thr)+'%';
 const now=Date.now();if(val>=pk[i-1]||now-pkT[i-1]>8000){pk[i-1]=val;pkT[i-1]=now}b.querySelector('.peak').style.left=pos(pk[i-1])+'%';
 $('l'+i).textContent=val.toFixed(1)+' dBFS';$('s'+i).textContent=(val+c).toFixed(1)+' dBm (offset '+c+')  ·  pico 8 s: '+pk[i-1].toFixed(1)+' dBFS · limiar '+thr+' dBFS'}
function draw(h){const cv=$('cv'),x=cv.getContext('2d'),w=cv.width,hh=cv.height;x.clearRect(0,0,w,hh);const st=getComputedStyle(document.body);
 x.strokeStyle=st.getPropertyValue('--line');x.lineWidth=1;for(const d of[-80,-60,-40,-20]){const y=hh-(d+90)/90*hh;x.beginPath();x.moveTo(0,y);x.lineTo(w,y);x.stroke()}
 [[1,'#2563eb'],[2,'#d97706']].forEach(([j,c])=>{x.strokeStyle=c;x.lineWidth=1.5;x.beginPath();let f=1;h.forEach((p,n)=>{if(p[j]==null)return;const X=n/Math.max(1,239)*w,Y=hh-(p[j]+90)/90*hh;f?x.moveTo(X,Y):x.lineTo(X,Y);f=0});x.stroke()})}
const fmt=v=>v==null?'—':v.toFixed(1);
const kHz=v=>(v/1000).toFixed(3)+' kHz';
function tsLocal(epoch){if(!epoch)return '—';const d=new Date(epoch*1000);return d.toLocaleTimeString([], {hour12:false, hour:'2-digit', minute:'2-digit', second:'2-digit'})+'.'+String(d.getMilliseconds()).padStart(3,'0')}
function tsDateLocal(epoch){if(!epoch)return '';const d=new Date(epoch*1000),p=n=>String(n).padStart(2,'0'),ms=String(d.getMilliseconds()).padStart(3,'0');return `${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}.${ms}`}
function eventMacTs(e){return e.timestamp_mac_event || (e.session_started_at&&e.t_start_monotonic!=null?e.session_started_at+e.t_start_monotonic:e.timestamp_panel_received)}
function csvCell(v){if(v==null)return '';const s=String(v);return /[",\n]/.test(s)?'"'+s.replaceAll('"','""')+'"':s}
function exportRelayEvents(){const rows=S.relay_events||[],exp=$('expId').value||'ensaio';
 const head=['experiment_id','event_id','timestamp_mac_event','mac_time_local','timestamp_mac_received','timestamp_pluto_realtime','t_start_monotonic','profile_time_s','duration_ms','packet_class','rx_peak_dbfs','rx2_during_ul_dbfs','doppler_start_hz','doppler_mid_hz','doppler_end_hz','doppler_delta_packet_hz','doppler_rate_hz_s','path_loss_start_db','path_loss_mid_db','path_loss_end_db','amplitude_start','amplitude_mid','amplitude_end','effective_scale_mid','fspl_mid_db','predicted_prx_mid_dbm','tx_blocks_attempted','tx_blocks_ok','relay_tx_ok','rx_errors_delta','tx_errors_delta','late_delta','slow_delta'];
 const lines=[head.join(',')];rows.forEach(e=>{const delta=e.doppler_end_hz-e.doppler_start_hz,rate=delta/(e.duration_ms/1000),ok=e.tx_blocks_attempted>0&&e.tx_blocks_attempted===e.tx_blocks_ok&&e.tx_errors_delta===0;
  const macTs=eventMacTs(e),prx=powerPrx(e.fspl_mid_db,e.path_loss_mid_db),vals=[exp,e.event_id,macTs,tsDateLocal(macTs),e.timestamp_panel_received,e.timestamp_realtime,e.t_start_monotonic,e.profile_time_s,e.duration_ms,e.packet_class,e.rx_peak_dbfs,e.rx2_during_ul_dbfs,e.doppler_start_hz,e.doppler_mid_hz,e.doppler_end_hz,delta,rate,e.path_loss_start_db,e.path_loss_mid_db,e.path_loss_end_db,e.amplitude_start,e.amplitude_mid,e.amplitude_end,e.effective_scale_mid,e.fspl_mid_db,prx,e.tx_blocks_attempted,e.tx_blocks_ok,ok?1:0,e.rx_errors_delta,e.tx_errors_delta,e.late_delta,e.slow_delta];
  lines.push(vals.map(csvCell).join(','))});
 const blob=new Blob([lines.join('\n')+'\n'],{type:'text/csv'}),a=document.createElement('a'),name=(exp||'relay')+'_pluto.csv';
 a.href=URL.createObjectURL(blob);a.download=name;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}
$('exportRelay').onclick=exportRelayEvents;
function downloadReport(content,suffix,type){const a=document.createElement('a'),url=URL.createObjectURL(new Blob([content],{type}));
 a.href=url;a.download=($('expId').value||'ensaio')+suffix;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)}
function downloadCSV(head,rows,suffix){downloadReport([head,...rows].map(r=>r.map(csvCell).join(',')).join('\n')+'\n',suffix,'text/csv;charset=utf-8')}
async function exportReport(kind){try{const r=await fetch('/api/export');if(!r.ok)throw new Error('Falha ao obter relatório');const data=await r.json(),exp=$('expId').value||'ensaio',c=cal();
 if(kind==='packets'){const head=['experiment_id','hora','packet_class','duration_ms','rx1_peak_dbfs','rx1_peak_dbm_calibrated','rx2_during_ul_dbfs','downlink_state','downlink_duration_ms','downlink_peak_dbfs','downlink_delay_ms'];
 downloadCSV(head,data.packets.map(p=>[exp,p.hora,p.cls,p.dur,p.peak,p.peak+c[0],p.rx2,p.dl?(p.dl.ok?'received':'timeout'):'pending',p.dl?.dur,p.dl?.peak,p.dl?.delay]),'_pacotes.csv')}
 else if(kind==='rxhistory'){const started=data.started_at_unix||0,head=['experiment_id','time_s','timestamp_mac','mac_time_local','rx1_dbfs','rx2_dbfs','rx1_dbm_calibrated','rx2_dbm_calibrated'];
 downloadCSV(head,(data.rx_history||[]).map(p=>[exp,p[0],started?started+p[0]:'',started?tsDateLocal(started+p[0]):'',p[1],p[2],p[1]!=null?p[1]+c[0]:'',p[2]!=null?p[2]+c[1]:'']),'_historico_rx.csv')}
 else if(kind==='received'){downloadCSV(['experiment_id','hora','duration_ms','rx2_peak_dbfs','rx2_peak_dbm_calibrated'],data.received_rx2.map(p=>[exp,p.hora,p.dur,p.peak,p.peak+c[1]]),'_recebidos_rx2.csv')}
 else {const csv=csvOptions('preview');delete csv.text;delete csv.action;
 const dp={kind:$('dk').value};document.querySelectorAll('#dp input,#dp select').forEach(e=>dp[e.id.slice(2)]=e.value);
 downloadReport(JSON.stringify({experiment_id:exp,
 relay:{...data.applied_configuration,rx_only:data.last_start_mode==='rx'?1:0},
 connection:{udp_host:data.udp_host,udp_port:data.udp_port},
 rx_calibration_offset_db:{rx1:c[0],rx2:c[1]},doppler:dp,csv,power:data.power_configuration},null,2)+'\n','_configuracoes.json','application/json')}
 }catch(e){alert(e.message)}}
$('exportPackets').onclick=()=>exportReport('packets');$('exportRxHistory').onclick=()=>exportReport('rxhistory');$('exportReceived').onclick=()=>exportReport('received');$('exportConfig').onclick=()=>exportReport('config');
function render(s){S=s;const st=s.status||{},run=s.running;
 if(s.power&&!$('powerMode').dataset.loaded){Object.keys(s.power).forEach(k=>{if($(k))$(k).value=s.power[k]});$('powerMode').dataset.loaded='1'}
 if(s.csv){drawCSV(s.csv,st);drawPower(s.csv,st)}
 $('pill').textContent=!run?'parado':s.mode==='rx'?'monitor RX':'relay ativo (TX)';$('pill').className='pill '+(!run?'':s.mode==='rx'?'rx':'on');
 $('up').textContent=run?Math.round(s.uptime)+' s':'';$('bRelay').disabled=run;$('bRx').disabled=run;$('bStop').disabled=!run;
 const thr1=+(document.activeElement.id==='L_thr_up'?$('L_thr_up').value:$('L_thr_up').value||-40),thr2=+($('L_thr_dn').value||-50);
 meter(1,st.RX_up,thr1);meter(2,st.RX_dn,thr2);draw(s.hist);
 if(!$('L_thr_up').value&&s.conf){LIVE.forEach(([k])=>{if(document.activeElement.id!=='L_'+k&&!$('L_'+k).value)$('L_'+k).value=s.conf[k]||''});START.forEach(([k])=>{if(!$('S_'+k).value&&document.activeElement.id!=='S_'+k)$('S_'+k).value=s.conf[k]||''})}
 $('kUL').textContent=st.UL??0;$('kJ').textContent=st.JOIN??0;$('kDL').textContent=st.DL??0;$('kTO').textContent=st.DL_timeout??0;
 const tot=(st.DL||0)+(st.DL_timeout||0);$('kR').textContent=tot?Math.round(100*st.DL/tot)+'%':'—';$('kE').textContent=st.estado||'—';
 $('kS').textContent=st.proc_max!=null?`proc. máx ${st.proc_max.toFixed(2)} ms · blocos lentos ${st.lento}`:'';
 $('fu').textContent=Math.round(st.fu||0);$('fd').textContent=Math.round(st.fd||0);
 const c1=cal()[0];$('tb').innerHTML=s.rows.slice().reverse().slice(0,25).map(r=>{const d=r.dl;
  return `<tr><td>${r.hora}</td><td>${r.cls==='join'?'JOIN':'dados'}</td><td>${r.dur.toFixed(0)}</td><td>${r.peak.toFixed(1)} dBFS <span class="mut">(${(r.peak+c1).toFixed(1)} dBm)</span></td><td>${r.rx2.toFixed(1)}</td>
  <td class="${d?(d.ok?'ok':'bad'):'mut'}">${d?(d.ok?'recebido':'não veio'):'aguardando'}</td><td>${d&&d.ok?d.peak.toFixed(1)+' dBFS':''}</td><td>${d&&d.ok?d.delay.toFixed(1):''}</td></tr>`}).join('');
 const ev=s.relay_events||[],meta=s.relay_events_meta||{};$('relayLogInfo').textContent=`${ev.length} eventos`+(meta.overwritten&&+meta.overwritten?` · sobrescritos no Pluto: ${meta.overwritten}`:'');
 $('relayEventTb').innerHTML=ev.slice().reverse().slice(0,60).map(e=>{const df=e.doppler_end_hz-e.doppler_start_hz,rate=df/(e.duration_ms/1000),ok=e.tx_blocks_attempted>0&&e.tx_blocks_attempted===e.tx_blocks_ok&&e.tx_errors_delta===0;
  return `<tr><td>${e.event_id}</td><td>${tsLocal(eventMacTs(e))}</td><td>${e.packet_class==='join'?'JOIN':'dados'}</td><td>${e.duration_ms.toFixed(1)} ms</td><td>${e.rx_peak_dbfs.toFixed(1)} dBFS</td><td>${kHz(e.doppler_start_hz)}</td><td>${kHz(e.doppler_end_hz)}</td><td>${df.toFixed(1)} Hz</td><td>${rate.toFixed(1)} Hz/s</td><td class="${ok?'ok':'bad'}">${ok?'OK':(e.tx_blocks_attempted?'falha':'sem TX')}</td></tr>`}).join('');
 $('rx2tb').innerHTML=(s.rx2_rows||[]).slice().reverse().map(r=>`<tr><td>${r.hora}</td><td>${r.dur.toFixed(1)}</td><td>${r.peak.toFixed(1)}</td></tr>`).join('');
 const lg=$('log'),atEnd=lg.scrollTop+lg.clientHeight>=lg.scrollHeight-20;lg.textContent=s.log.join('\n');if(atEnd)lg.scrollTop=lg.scrollHeight}
async function tick(){try{render(await (await fetch('/api/state')).json())}catch(e){}setTimeout(tick,500)}tick();
</script></body></html>"""

def main(argv=None):
    global M
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1", help="interface HTTP (0.0.0.0 = rede inteira, sem senha)")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--conf", default=os.path.join(HERE, "relay_usb.conf"))
    ap.add_argument("--cmd", help="comando completo para iniciar o relay (ex.: via ssh no Pluto)")
    ap.add_argument("--udp-host", default="127.0.0.1", help="IP onde o relay escuta UDP")
    ap.add_argument("--csv", help="CSV pré-carregado no painel (não envia ao Pluto)")
    ap.add_argument("--open", action="store_true", help="abre o navegador")
    a = ap.parse_args(argv)
    M = Manager(a)
    srv = ThreadingHTTPServer((a.host, a.port), H)
    print(f"painel em http://{a.host}:{a.port}  (conf: {a.conf})")
    if a.open:
        threading.Timer(0.5, webbrowser.open, args=(f"http://127.0.0.1:{a.port}",)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    M.stop()

if __name__ == "__main__":
    main()
