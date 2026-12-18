#!/usr/bin/env python3
"""Varredura de Doppler fixo no uplink: aplica cada degrau por --dwell s e registra horario e
quantos uplinks o relay encaminhou. Compare com RSSI/SNR/CRC/quantidade no ChirpStack.

  ./doppler_sweep.py                          # 0, +/-2..30 kHz, 33 s por degrau
  ./doppler_sweep.py --steps 0,5000,10000 --dwell 40
Saida: tela + sweep_log.csv (hora local, igual ao ChirpStack).
"""
import argparse
import csv
import re
import time

import relay_ctl


def status(host, port):
    kv = dict(re.findall(r"(\w+)=(\S+)", relay_ctl.send(host, port, "status", 1.0)))
    return int(float(kv.get("UL", 0))), kv.get("estado", "?")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-H", "--host", default="127.0.0.1")
    ap.add_argument("-p", "--port", type=int, default=5005)
    ap.add_argument("--steps", default="0,2000,5000,10000,15000,20000,25000,30000,-5000,-10000,-15000,-20000,-25000,-30000")
    ap.add_argument("--dwell", type=float, default=33)
    a = ap.parse_args()
    steps = [float(x) for x in a.steps.split(",")]
    rows = []
    print(f"{len(steps)} degraus x {a.dwell:.0f} s = {len(steps) * a.dwell / 60:.1f} min")
    for f in steps:
        r = relay_ctl.send(a.host, a.port, f"static {f} {f}", 1.5)
        t0, (ul0, _) = time.strftime("%H:%M:%S"), status(a.host, a.port)
        time.sleep(a.dwell)
        t1, (ul1, st) = time.strftime("%H:%M:%S"), status(a.host, a.port)
        rows.append([f"{f:+.0f}", t0, t1, ul1 - ul0])
        print(f"{f:+8.0f} Hz   {t0} -> {t1}   uplinks encaminhados: {ul1 - ul0}   ({r})", flush=True)
    relay_ctl.send(a.host, a.port, "static 0 0", 1.5)
    with open("sweep_log.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["doppler_hz", "inicio", "fim", "uplinks_relay"])
        w.writerows(rows)
    print("fim; Doppler voltou a 0. Log em sweep_log.csv")


if __name__ == "__main__":
    main()
