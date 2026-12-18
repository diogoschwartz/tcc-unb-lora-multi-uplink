"""Obtém dados públicos de catálogo e GP autenticado sem gravar credenciais."""
import json
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.request import Request, build_opener, HTTPCookieProcessor, urlopen
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError

OUT=Path(__file__).resolve().parents[1]
CAT={46492:'LacunaSat-3',47948:'LacunaSat-2B',56214:'LS2f'}
BASE='https://www.space-track.org'


def login_inputs():
    path=OUT.parents[2]/'.env'
    values={}
    if not path.is_file():
        return values
    for line in path.read_text().splitlines():
        key,sep,value=line.strip().removeprefix('export ').partition('=')
        if sep and key in ('SPACETRACK_USERNAME','SPACETRACK_PASSWORD'):
            value=value.strip()
            if len(value)>=2 and value[0]==value[-1] and value[0] in "'\"":
                value=value[1:-1]
            values[key]=value
    return values


def main():
    report={}
    for n,expected in CAT.items():
        try:
            url=f'https://celestrak.org/satcat/records.php?CATNR={n}&FORMAT=JSON'
            with urlopen(url,timeout=15) as response:
                record=json.load(response)
            report[n]={'referencia':expected,'catalogo':record[0] if record else None}
        except (URLError,ValueError,TypeError,IndexError) as error:
            report[n]={'referencia':expected,'catalogo':None,'consulta':type(error).__name__}
    env=login_inputs()
    try:
        if not all(env.get(k) for k in ('SPACETRACK_USERNAME','SPACETRACK_PASSWORD')):
            raise RuntimeError('credenciais locais indisponíveis')
        session=build_opener(HTTPCookieProcessor(CookieJar()))
        body=urlencode(dict(identity=env['SPACETRACK_USERNAME'],password=env['SPACETRACK_PASSWORD'])).encode()
        with session.open(Request(BASE+'/ajaxauth/login',data=body),timeout=25) as response:
            login=json.load(response)
        if isinstance(login,dict) and login.get('error'):
            raise RuntimeError('login recusado')
        tags=','.join(map(str,CAT))
        q=f'/basicspacedata/query/class/gp_history/NORAD_CAT_ID/{tags}/EPOCH/2023-05-29--2023-06-19/orderby/EPOCH%20asc/format/json'
        with session.open(BASE+q,timeout=30) as response:
            rows=json.load(response)
        if not isinstance(rows,list):
            raise ValueError('formato da consulta')
        for n in CAT:
            group=[{k:o[k] for k in ('NORAD_CAT_ID','OBJECT_NAME','EPOCH','TLE_LINE1','TLE_LINE2')}
                   for o in rows if str(o.get('NORAD_CAT_ID'))==str(n)]
            report[n]['tles']=len(group)
            report[n]['nomes_GP']=sorted({g['OBJECT_NAME'] for g in group})
            if group:
                (OUT/'dados'/f'gp-{n}.json').write_text(json.dumps(group,indent=2)+'\n')
    except (HTTPError,URLError,ValueError,RuntimeError,TimeoutError) as error:
        msg=f'HTTP {error.code}' if isinstance(error,HTTPError) else type(error).__name__
        for r in report.values():
            r['gp_pendente']=msg
    (OUT/'dados'/'consulta-comercial.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    for n,row in report.items():
        cat=row.get('catalogo') or {}
        print(n,cat.get('OBJECT_NAME'),row.get('nomes_GP'),row.get('tles',0),flush=True)


if __name__=='__main__':
    main()
