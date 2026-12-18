#!/usr/bin/env python3
"""Controle do pluto_relay por UDP (so biblioteca padrao).

  relay_ctl.py -H 192.168.2.1 status
  relay_ctl.py static 1500 1500            # Doppler fixo UP / DN em Hz
  relay_ctl.py ramp --f0 -5000 --f1 5000 --dur 60
  relay_ctl.py leo --alt 550 --min-el 10 --speedup 1
  relay_ctl.py set thr_up -35
  relay_ctl.py events_since 0 24
  relay_ctl.py start                        # reinicia o relogio do perfil

Convencao de sinal: o mesmo Doppler nos dois sentidos (satelite se aproximando
= +Hz tanto no uplink quanto no downlink). Use --invert-dn para inverter o DN.
"""
import argparse
import math
import socket
import sys

C = 299792458.0
RE = 6371e3
GM = 3.986004418e14

def send(host, port, text, timeout=2.0):
    payload = text.encode()
    if len(payload) > 60000:
        raise ValueError("comando UDP excede 60 kB")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(timeout)
        s.connect((host, port))
        s.send(payload)
        try:
            return s.recv(8192).decode().strip()
        except (socket.timeout, ConnectionRefusedError):
            return "sem resposta (relay rodando? porta/host certos?)"

def leo_profile(alt_km, fc, min_el_deg, step, speedup):
    """Passagem zenital: Doppler = -fc * (dR/dt) / c ao longo de elevacao >= min_el."""
    r = RE + alt_km * 1e3
    w = math.sqrt(GM / r ** 3)
    el = math.radians(min_el_deg)
    psi = math.acos(RE * math.cos(el) / r) - el
    t_half = psi / w
    pts, t = [], -t_half
    while t <= t_half:
        th = w * t
        rng = math.sqrt(RE ** 2 + r ** 2 - 2 * RE * r * math.cos(th))
        rdot = RE * r * w * math.sin(th) / rng
        pts.append(((t + t_half) / speedup, -fc * rdot / C))
        t += step * speedup
    return pts

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-H", "--host", default="192.168.2.1")
    ap.add_argument("-p", "--port", type=int, default=5005)
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("status")
    sp.add_parser("start")
    sp.add_parser("quit")
    s = sp.add_parser("events_since"); s.add_argument("last_id", type=int); s.add_argument("limit", type=int, nargs="?", default=24)
    s = sp.add_parser("static"); s.add_argument("fu", type=float); s.add_argument("fd", type=float)
    s = sp.add_parser("set"); s.add_argument("key"); s.add_argument("value")
    s = sp.add_parser("ramp")
    s.add_argument("--f0", type=float, required=True); s.add_argument("--f1", type=float, required=True)
    s.add_argument("--dur", type=float, required=True); s.add_argument("--step", type=float, default=0.5)
    s = sp.add_parser("leo")
    s.add_argument("--alt", type=float, default=550, help="altitude km")
    s.add_argument("--fc", type=float, default=868.3e6)
    s.add_argument("--min-el", type=float, default=10)
    s.add_argument("--step", type=float, default=0.5, help="passo do perfil (s)")
    s.add_argument("--speedup", type=float, default=1, help="comprime o tempo da passagem")
    for x in (sp.choices["ramp"], sp.choices["leo"]):
        x.add_argument("--invert-dn", action="store_true")
        x.add_argument("--dry", action="store_true", help="so imprime o perfil")
    a = ap.parse_args()

    if a.cmd in ("status", "start", "quit"):
        msg = a.cmd
    elif a.cmd == "events_since":
        msg = f"events_since {a.last_id} {a.limit}"
    elif a.cmd == "static":
        msg = f"static {a.fu} {a.fd}"
    elif a.cmd == "set":
        msg = f"set {a.key} {a.value}"
    else:
        if a.cmd == "ramp":
            n = max(2, int(a.dur / a.step) + 1)
            pts = [(i * a.step, a.f0 + (a.f1 - a.f0) * i / (n - 1)) for i in range(n)]
        else:
            pts = leo_profile(a.alt, a.fc, a.min_el, a.step, a.speedup)
        sg = -1 if a.invert_dn else 1
        if len(pts) > 2500:
            sys.exit(f"perfil com {len(pts)} pontos nao cabe em 1 datagrama; aumente --step")
        msg = "profile\n" + "\n".join(f"{t:.3f} {f:.2f} {sg * f:.2f}" for t, f in pts)
        fs = [f for _, f in pts]
        print(f"perfil: {len(pts)} pontos, {pts[-1][0]:.0f} s, Doppler {min(fs):+.0f}..{max(fs):+.0f} Hz")
        if a.dry:
            print(msg)
            return
    print(send(a.host, a.port, msg))

if __name__ == "__main__":
    main()
