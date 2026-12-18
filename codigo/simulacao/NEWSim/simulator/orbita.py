"""SGP4 e geometria topocêntrica compartilhada pela campanha."""
from datetime import datetime, timezone
from functools import cached_property
from collections import defaultdict

import numpy as np
from scipy.interpolate import CubicHermiteSpline, CubicSpline
from scipy.optimize import brentq
from sgp4.api import Satrec, WGS72
from skyfield.api import load, wgs84
from skyfield.sgp4lib import theta_GMST1982

DAY = 86400
C = 299792.458
START = datetime(2027, 1, 1, tzinfo=timezone.utc).timestamp()
DAYS = 30
MASKS = (5, 10, 20, 30)
TS = load.timescale(builtin=True)


def utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="milliseconds")


class TimeGrid:
    def __init__(self, start, days, step=10):
        self.start = start
        self.days = days
        self.step = step
        self.times = np.arange(0, days*DAY+1, step, dtype=float)

    @cached_property
    def frames(self):
        t0 = TS.from_datetime(datetime.fromtimestamp(self.start, timezone.utc))
        t = TS.tt_jd(t0.whole, t0.tt_fraction + self.times/DAY)
        jd = t.whole
        fraction = t.tai_fraction - t._leap_seconds()/DAY
        theta, speed = theta_GMST1982(jd, t.ut1_fraction)
        return jd, fraction, np.cos(theta), np.sin(theta), speed/DAY

    def ground(self, models, site):
        jd, fraction, cos, sin, spin = self.frames
        jd_utc = jd + fraction
        epochs = [model.jdsatepoch + model.jdsatepochF for model in models]
        boundaries = (np.array(epochs[:-1]) + epochs[1:])/2
        cuts = np.r_[0, np.searchsorted(jd_utc, boundaries), len(jd)]
        station = wgs84.latlon(*site).itrs_xyz.km
        lat, lon = np.deg2rad(site[:2])
        up = np.array([np.cos(lat)*np.cos(lon), np.cos(lat)*np.sin(lon), np.sin(lat)])
        ranges, velocity, el = (np.empty(len(jd)) for _ in range(3))
        for model, first, last in zip(models, cuts[:-1], cuts[1:]):
            if first == last:
                continue
            sl = slice(first,last)
            error, r, v = model.sgp4_array(jd[sl], fraction[sl])
            if error.any():
                raise ValueError(f"SGP4 retornou {np.unique(error)}")
            x,y,z = r.T
            vx,vy,vz = v.T
            a,b,w = cos[sl],sin[sl],spin[sl]
            px,py = a*x+b*y,-b*x+a*y
            rot_vx,rot_vy = a*vx+b*vy+w*py,-b*vx+a*vy-w*px
            dx,dy,dz = px-station[0],py-station[1],z-station[2]
            distance = np.sqrt(dx*dx+dy*dy+dz*dz)
            ranges[sl] = distance
            velocity[sl] = (dx*rot_vx+dy*rot_vy+dz*vz)/distance
            el[sl] = np.rad2deg(np.arcsin(np.clip((dx*up[0]+dy*up[1]+dz*up[2])/distance,-1,1)))
        return ranges, velocity, el

    def satellite(self, alt, inc, raan, mean, bstar=0):
        jd, frac, *_ = self.frames
        sat = Satrec()
        motion = np.sqrt(398600.8/(6378.135+alt)**3)*60
        sat.sgp4init(WGS72, "i", 1, jd[0]-2433281.5+frac[0], bstar, 0, 0, 0,
                     0, np.deg2rad(inc), np.deg2rad(mean), motion, np.deg2rad(raan))
        return sat

    def contacts(self, ground, masks=MASKS):
        distance, speed, el = ground
        base = min(masks)
        edges = np.flatnonzero(np.diff(np.r_[False,el>=base,False]))
        output = defaultdict(list)
        for lo, hi in zip(edges[::2],edges[1::2]):
            sl=slice(max(0,lo-2),min(len(el),hi+2))
            t=self.times[sl]
            elevation=CubicSpline(t,el[sl])
            range_func=CubicHermiteSpline(t,distance[sl],speed[sl])
            radial=CubicSpline(t,speed[sl])
            for mask in masks:
                above=np.flatnonzero(el[lo:hi]>=mask)+lo
                if len(above)==0:
                    continue
                left,right=above[0],above[-1]
                a=0 if left==0 else brentq(lambda x:elevation(x)-mask,self.times[left-1],self.times[left],xtol=.08)
                b=self.times[-1] if right+1==len(el) else brentq(lambda x:elevation(x)-mask,self.times[right],self.times[right+1],xtol=.08)
                if b<=a:
                    continue
                samples=np.r_[a,np.arange(np.ceil(a),b),b]
                maximum=np.max(elevation(samples))
                d=range_func(samples)
                v=radial(samples)
                acc=np.abs(radial(samples,1))
                peak=np.abs(v).max()
                rate=acc*868.1e6/C
                row=(a,b,maximum,d.min(),peak,acc.max())+tuple(
                    np.trapezoid((rate>=threshold).astype(float),samples) for threshold in (250,275,300))
                output[mask].append(row)
            if not output[base]:
                continue
        return output


def union(rows):
    intervals=[]
    for a,b,*_ in sorted(rows,key=lambda row: row[:2]):
        if intervals and a<=intervals[-1][1]:
            intervals[-1][1]=max(intervals[-1][1],b)
        else:
            intervals.append([a,b])
    return np.asarray(intervals).reshape(-1,2)


def stats(episodes, days=DAYS):
    a,b=episodes.T
    duration=b-a
    downtime=a[1:]-b[:-1]
    gap=np.r_[a[0],downtime,days*DAY-b[-1]] if len(a) else np.array([days*DAY])
    return dict(contatos=len(a), contatos_dia=len(a)/days,
                contato_medio_s=duration.mean() if len(a) else None,
                contato_mediano_s=np.median(duration) if len(a) else None,
                aos_aos_medio_h=np.diff(a).mean()/3600 if len(a)>1 else None,
                los_aos_medio_h=downtime.mean()/3600 if len(a)>1 else None,
                aos_aos_max_h=np.diff(a).max()/3600 if len(a)>1 else None,
                maior_hiato_h=gap.max()/3600,
                p95_hiato_interno_h=np.quantile(downtime,.95)/3600 if len(downtime) else None,
                tempo_contato_s=duration.sum())
