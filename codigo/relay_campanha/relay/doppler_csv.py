#!/usr/bin/env python3
"""CSV Doppler controller for macOS/Linux; only Python's standard library."""
import argparse
import bisect
import csv
import io
import json
import math
import pathlib
import statistics
import sys
import time
from datetime import datetime, timezone

import relay_ctl

LIGHT_SPEED = 299792458.0
MAX_PAYLOAD = 60000
MAX_DATAGRAM = 8500
MAX_DECIMATION_STRIDE = 8


def finite(value, name):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name}: valor numérico obrigatório") from None
    if not math.isfinite(number):
        raise ValueError(f"{name}: valor deve ser finito")
    return number


def optional_finite(row, key, line):
    value = row.get(key)
    if value in (None, ""):
        return None
    return finite(value, f"linha {line}: {key}")


class Pass:
    def __init__(self, text, name="passagem.csv", carrier_hz=None):
        reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
        if not {"elapsed_s", "doppler_hz"}.issubset(reader.fieldnames or []):
            raise ValueError("CSV precisa das colunas elapsed_s e doppler_hz")
        self.name = pathlib.Path(name).name
        self.rows = []
        carrier = None if carrier_hz in (None, "") else finite(carrier_hz, "portadora Hz")
        if carrier is not None and carrier <= 0:
            raise ValueError("portadora Hz deve ser positiva")
        previous = -math.inf
        for line, row in enumerate(reader, 2):
            t = finite(row.get("elapsed_s"), f"linha {line}: elapsed_s")
            f = finite(row.get("doppler_hz"), f"linha {line}: doppler_hz")
            if t < 0 or t <= previous:
                raise ValueError(f"linha {line}: elapsed_s deve ser crescente e não negativo")
            previous = t
            rate = row.get("range_rate_m_s")
            rate = None if rate in (None, "") else finite(rate, f"linha {line}: range_rate_m_s")
            fspl = optional_finite(row, "fspl_db", line)
            relative_loss = optional_finite(row, "relative_path_loss_db", line)
            amplitude = optional_finite(row, "amplitude_scale", line)
            range_km = optional_finite(row, "range_km", line)
            elevation_deg = optional_finite(row, "elevation_deg", line)
            if amplitude is None and relative_loss is not None:
                amplitude = 10 ** (-relative_loss / 20)
            if relative_loss is None and amplitude not in (None, 0):
                relative_loss = -20 * math.log10(amplitude)
            if carrier is not None:
                if rate is None:
                    raise ValueError("recalcular portadora exige range_rate_m_s")
                applied = -carrier * rate / LIGHT_SPEED
            else:
                applied = f
            self.rows.append({"t": t, "f": applied, "source_f": f, "range_rate": rate,
                              "utc": row.get("utc", ""), "fspl": fspl,
                              "relative_loss": relative_loss, "amplitude": amplitude,
                              "range_km": range_km, "elevation_deg": elevation_deg})
        if len(self.rows) < 2:
            raise ValueError("CSV precisa de pelo menos dois pontos")
        origin = self.rows[0]["t"]
        for row in self.rows:
            row["t"] -= origin
        self.times = [row["t"] for row in self.rows]
        self.duration = self.times[-1]
        self.carrier = carrier

    def sample(self, seconds):
        t = finite(seconds, "instante s")
        if not 0 <= t <= self.duration:
            raise ValueError(f"instante deve estar entre 0 e {self.duration:g} s")
        hi = bisect.bisect_left(self.times, t)
        if hi == 0 or self.times[hi] == t:
            return self.rows[hi]["f"]
        a, b = self.rows[hi - 1], self.rows[hi]
        fraction = (t - a["t"]) / (b["t"] - a["t"])
        return a["f"] + fraction * (b["f"] - a["f"])

    def sample_power(self, seconds):
        t = finite(seconds, "instante s")
        if not 0 <= t <= self.duration:
            raise ValueError(f"instante deve estar entre 0 e {self.duration:g} s")
        hi = bisect.bisect_left(self.times, t)
        if hi == 0 or self.times[hi] == t:
            row = self.rows[hi]
        else:
            a, b = self.rows[hi - 1], self.rows[hi]
            fraction = (t - a["t"]) / (b["t"] - a["t"])
            row = {}
            for key in ("relative_loss", "amplitude", "fspl", "range_km", "elevation_deg"):
                av, bv = a.get(key), b.get(key)
                row[key] = None if av is None or bv is None else av + fraction * (bv - av)
        amp = row.get("amplitude")
        loss = row.get("relative_loss")
        if amp is None and loss is not None:
            amp = 10 ** (-loss / 20)
        if loss is None and amp not in (None, 0):
            loss = -20 * math.log10(amp)
        return {"amplitude": 1.0 if amp is None else amp,
                "relative_loss": 0.0 if loss is None else loss,
                "fspl": 0.0 if row.get("fspl") is None else row["fspl"],
                "range_km": row.get("range_km"),
                "elevation_deg": row.get("elevation_deg")}

    @property
    def has_power_profile(self):
        return any(r.get("amplitude") is not None or r.get("relative_loss") is not None for r in self.rows)

    def points(self, start=0, stop=None, speedup=1, direction="both", power_mode="off"):
        start = finite(start, "início s")
        stop = self.duration if stop in (None, "") else finite(stop, "fim s")
        speedup = finite(speedup, "velocidade")
        if speedup <= 0 or not 0 <= start < stop <= self.duration:
            raise ValueError("use velocidade positiva e 0 ≤ início < fim ≤ duração")
        use_power = power_mode not in (None, "", "off")
        if use_power and not self.has_power_profile:
            raise ValueError("CSV não tem relative_path_loss_db nem amplitude_scale para emular potência")
        times = [start] + [t for t in self.times if start < t < stop] + [stop]
        points = []
        for t in times:
            base = ((t - start) / speedup, *directions(self.sample(t), direction))
            if use_power:
                p = self.sample_power(t)
                base += (p["amplitude"], p["relative_loss"], p["fspl"])
            points.append(base)
        return points

    def summary(self):
        inferred = [-r["source_f"] * LIGHT_SPEED / r["range_rate"] for r in self.rows
                    if r["range_rate"] is not None and abs(r["range_rate"]) > 1]
        slopes = [(b["f"] - a["f"]) / (b["t"] - a["t"])
                  for a, b in zip(self.rows, self.rows[1:])]
        summary = {"name": self.name, "points": len(self.rows), "duration_s": self.duration,
                   "min_hz": min(r["f"] for r in self.rows), "max_hz": max(r["f"] for r in self.rows),
                   "max_rate_hz_s": max(abs(s) for s in slopes), "carrier_hz": self.carrier,
                   "inferred_carrier_hz": statistics.median(inferred) if inferred else None,
                   "source_utc_start": self.rows[0]["utc"], "source_utc_end": self.rows[-1]["utc"],
                   "curve": [[r["t"], r["f"]] for r in self.rows],
                   "has_power_profile": self.has_power_profile}
        power_rows = [r for r in self.rows if r.get("amplitude") is not None or r.get("relative_loss") is not None]
        if power_rows:
            amps = [self.sample_power(r["t"])["amplitude"] for r in self.rows]
            losses = [self.sample_power(r["t"])["relative_loss"] for r in self.rows]
            fspls = [r["fspl"] for r in self.rows if r.get("fspl") is not None]
            summary.update(min_amplitude_scale=min(amps), max_amplitude_scale=max(amps),
                           min_relative_path_loss_db=min(losses), max_relative_path_loss_db=max(losses),
                           min_fspl_db=min(fspls) if fspls else None, max_fspl_db=max(fspls) if fspls else None,
                           power_curve=[[r["t"], self.sample_power(r["t"])["relative_loss"],
                                         self.sample_power(r["t"])["amplitude"], r.get("fspl"),
                                         r.get("range_km"), r.get("elevation_deg")] for r in self.rows])
        return summary


def directions(frequency, direction):
    if direction == "both":
        return frequency, frequency
    if direction == "uplink":
        return frequency, 0.0
    if direction == "downlink":
        return 0.0, frequency
    if direction == "invert":
        return frequency, -frequency
    raise ValueError("sentido deve ser both, uplink, downlink ou invert")


def _fmt_time(value):
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return text or "0"


def _fmt_freq(value):
    if abs(value) < 0.005:
        return "0"
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text or "0"


def _fmt_gain(value):
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return text or "0"


def _fmt_db(value):
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text or "0"


def _thin(points, stride):
    if stride <= 1:
        return points
    selected = points[::stride]
    if selected[-1][0] != points[-1][0]:
        selected.append(points[-1])
    return selected


def build_profile(points, end="zero", max_payload=MAX_DATAGRAM):
    if end not in ("zero", "hold"):
        raise ValueError("fim deve ser zero ou hold")
    raw_points = [tuple(finite(v, "ponto do perfil") for v in point) for point in points]
    if len(raw_points) < 2:
        raise ValueError("perfil dinâmico precisa de pelo menos dois pontos")
    if any(len(point) not in (3, 6) for point in raw_points):
        raise ValueError("pontos do perfil devem ter t/fu/fd ou t/fu/fd/amp/loss/fspl")
    if any(len(point) != len(raw_points[0]) for point in raw_points):
        raise ValueError("todos os pontos do perfil devem ter o mesmo formato")
    for stride in range(1, MAX_DECIMATION_STRIDE + 1):
        used_points = _thin(raw_points, stride)
        lines, previous = [f"profile_hold {end}"], -math.inf
        for point in used_points:
            t, fu, fd = point[:3]
            stamp = _fmt_time(t)
            serialized_t = float(stamp)
            if serialized_t <= previous or t < 0:
                raise ValueError("tempos do perfil não crescentes após conversão")
            previous = serialized_t
            if len(point) == 3:
                lines.append(f"{stamp} {_fmt_freq(fu)} {_fmt_freq(fd)}")
            else:
                amp, loss, fspl = point[3:]
                lines.append(f"{stamp} {_fmt_freq(fu)} {_fmt_freq(fd)} {_fmt_gain(amp)} {_fmt_db(loss)} {_fmt_db(fspl)}")
        message = "\n".join(lines)
        if len(message.encode("utf-8")) <= max_payload:
            return message, used_points
    raise ValueError("perfil excede o datagrama UDP; selecione um trecho menor do CSV")


def profile_message(points, end="zero"):
    return build_profile(points, end, MAX_PAYLOAD)[0]


def command(host, port, message):
    reply = relay_ctl.send(host, port, message, 3.0)
    if not reply.startswith("OK"):
        raise RuntimeError(reply)
    return reply


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("-H", "--host", default="192.168.2.1")
    ap.add_argument("-p", "--port", type=int, default=5005)
    ap.add_argument("--log", help="registro JSONL de comandos com horário UTC")
    subs = ap.add_subparsers(dest="mode", required=True)
    for mode in ("info", "static", "dynamic"):
        sp = subs.add_parser(mode)
        sp.add_argument("file", type=pathlib.Path)
        sp.add_argument("--carrier-hz", type=float, help="recalcula por range_rate; padrão usa doppler_hz")
        if mode != "info":
            sp.add_argument("--direction", choices=("both", "uplink", "downlink", "invert"), default="both")
            sp.add_argument("--dry", action="store_true", help="valida/imprime sem enviar")
        if mode == "static":
            sp.add_argument("--at", type=float, default=0, help="instante do CSV para congelar Doppler")
        if mode == "dynamic":
            sp.add_argument("--from-s", type=float, default=0)
            sp.add_argument("--to-s", type=float)
            sp.add_argument("--speedup", type=float, default=1)
            sp.add_argument("--end", choices=("zero", "hold"), default="zero")
            sp.add_argument("--load-only", action="store_true", help="carrega; start inicia depois")
            sp.add_argument("--wait", action="store_true", help="acompanha progresso; Ctrl+C zera Doppler")
    for mode in ("status", "start", "pause", "resume", "zero"):
        subs.add_parser(mode)
    a = ap.parse_args()
    try:
        metadata = {}
        if a.mode in ("info", "static", "dynamic"):
            passage = Pass(a.file.read_text(encoding="utf-8-sig"), a.file.name, a.carrier_hz)
            metadata = passage.summary()
            metadata.pop("curve")
            print(json.dumps(metadata, ensure_ascii=False, indent=2))
            if a.mode == "info":
                return
            if a.mode == "static":
                fu, fd = directions(passage.sample(a.at), a.direction)
                message = f"static {fu:.12g} {fd:.12g}"
            else:
                pts = passage.points(a.from_s, a.to_s, a.speedup, a.direction)
                message, pts = build_profile(pts, a.end)
                print(f"reprodução: {pts[-1][0]:g} s; {len(pts)} pontos; {len(message.encode())} bytes")
            if a.dry:
                print(message)
                return
        else:
            message = "static 0 0" if a.mode == "zero" else a.mode
        if a.mode == "status":
            print(relay_ctl.send(a.host, a.port, message))
            return
        reply = command(a.host, a.port, message)
        print(reply)
        if a.mode == "dynamic" and not a.load_only:
            print(command(a.host, a.port, "start"))
        if a.log:
            with open(a.log, "a", encoding="utf-8") as log:
                log.write(json.dumps({"utc": datetime.now(timezone.utc).isoformat(), "mode": a.mode,
                                      "host": a.host, "reply": reply, "csv": metadata,
                                      "options": {k: str(v) if isinstance(v, pathlib.Path) else v
                                                  for k, v in vars(a).items()}}) + "\n")
        if a.mode == "dynamic" and a.wait and not a.load_only:
            while True:
                reply = relay_ctl.send(a.host, a.port, "status")
                print(reply, flush=True)
                if "profile_state=done" in reply:
                    break
                if "profile_state=" not in reply:
                    raise RuntimeError("sem progresso: verifique conexão e versão do relay")
                time.sleep(1)
    except KeyboardInterrupt:
        print(command(a.host, a.port, "static 0 0"))
    except (ValueError, OSError, RuntimeError) as error:
        ap.exit(1, f"erro: {error}\n")


if __name__ == "__main__":
    main()
