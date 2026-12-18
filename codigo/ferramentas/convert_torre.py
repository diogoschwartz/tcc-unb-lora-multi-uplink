#!/usr/bin/env python3
"""Converte TOB1/TOA5 do CR1000X em CSV alinhado por TIMESTAMP.

Uso: python3 convert_torre.py --in raw --recursive --out consolidado.csv
Use --merge consolidado.csv para acrescentar um lote.

O tempo vem do registro (epoca 1990-01-01, hora local do logger).
Fluxo e arredondado ao minuto apenas na chave; o instante original e preservado.
Nao ha interpolacao: celulas vazias indicam ausencia de registro daquela tabela.
A deduplicacao usa (TIMESTAMP, RECORD). Colisoes no minuto preservam o instante
original da segunda leitura."""
import argparse
import datetime
import glob
import os
import struct
import sys

import pandas as pd

EPOCH = datetime.datetime(1990, 1, 1)
TYPESZ = {"ULONG": ("I", 4), "LONG": ("i", 4), "UINT4": ("I", 4),
          "IEEE4": ("f", 4), "IEEE4B": ("f", 4), "IEEE8": ("d", 8),
          "UINT2": ("H", 2), "INT2": ("h", 2), "BOOL": ("B", 1),
          "BOOL4": ("I", 4), "FP2": ("FP2", 2)}

ORDEM_TABELAS = {"Meteo": 0, "Fluxo": 1, "solo": 2}

CADENCIA_MIN = {"Meteo": 30, "Fluxo": 30, "solo": 10}

def decode_fp2(b0, b1):
    """Decodifica FP2 Campbell; valide contra TOA5/CardConvert antes de usar."""
    word = (b0 << 8) | b1
    mant = word & 0x1FFF
    exp = (word >> 13) & 0x03
    sign = -1.0 if (word & 0x8000) else 1.0
    if mant == 0x1FFF:
        return float("nan")
    return sign * mant / (10.0 ** exp)

def _split_headers(raw, nlines):
    idx = 0
    H = []
    for _ in range(nlines):
        nl = raw.index(b"\r\n", idx)
        H.append(raw[idx:nl].decode("latin1"))
        idx = nl + 2
    return H, idx

def parse_tob1(path, order="<"):
    """TOB1: 5 linhas de cabecalho terminadas em \\r\\n, depois registros de
    largura fixa. Little-endian e o padrao do CR1000X/CR1000Xe."""
    raw = open(path, "rb").read()
    H, off = _split_headers(raw, 5)
    meta = [c.strip('"') for c in H[0].split(",")]
    names = [c.strip('"') for c in H[1].split(",")]
    types = [c.strip('"') for c in H[4].split(",")]
    binf = raw[off:]
    rec = sum(TYPESZ[t][1] for t in types)
    if rec == 0 or len(binf) < rec:
        return None
    n = len(binf) // rec
    offs, o = [], 0
    for t in types:
        offs.append(o)
        o += TYPESZ[t][1]
    rows = []
    for i in range(n):
        base = i * rec
        vals = []
        for t, fo in zip(types, offs):
            chunk = binf[base + fo: base + fo + TYPESZ[t][1]]
            if t == "FP2":
                vals.append(decode_fp2(chunk[0], chunk[1]))
            else:
                vals.append(struct.unpack(order + TYPESZ[t][0], chunk)[0])
        rows.append(vals)
    df = pd.DataFrame(rows, columns=names)
    if "SECONDS" in df and "NANOSECONDS" in df:
        df.insert(0, "TIMESTAMP",
                  [EPOCH + datetime.timedelta(seconds=int(s),
                                              microseconds=int(ns) / 1000)
                   for s, ns in zip(df["SECONDS"], df["NANOSECONDS"])])
    return meta[-1], df

def parse_toa5(path):
    with open(path, "r", encoding="latin1") as f:
        line1 = f.readline()
    table = [c.strip('"') for c in line1.split(",")][-1].strip()
    df = pd.read_csv(path, skiprows=[0, 2, 3], header=0,
                     na_values=["NAN", "INF", "-INF"], quotechar='"')
    if "TIMESTAMP" in df:
        df["TIMESTAMP"] = pd.to_datetime(df["TIMESTAMP"], errors="coerce")
    return table, df

def parse_file(path):
    with open(path, "rb") as f:
        head = f.read(8)
    if head.startswith(b'"TOB1"'):
        return parse_tob1(path)
    if head.startswith(b'"TOA5"'):
        return parse_toa5(path)
    if head.startswith(b'"TOB2"') or head.startswith(b'"TOB3"'):
        raise ValueError("TOB2/TOB3 nao suportado (use CardConvert p/ TOA5 antes)")
    raise ValueError("formato desconhecido (primeira linha nao e' TOA5/TOB1)")

def bloco_largo(tabela, partes):
    """Uma tabela -> um bloco de colunas prefixadas, indexado pela chave de
    alinhamento. Devolve (bloco, brutos, deduplicados)."""
    full = pd.concat(partes, ignore_index=True)
    brutos = len(full)
    chaves = [k for k in ("TIMESTAMP", "RECORD") if k in full]
    full = full.drop_duplicates(subset=chaves).sort_values("TIMESTAMP")

    chave = full["TIMESTAMP"].dt.round("1min")
    colisao = chave.duplicated(keep="first")
    chave = chave.where(~colisao, full["TIMESTAMP"])

    bloco = full.drop(columns=["SECONDS", "NANOSECONDS", "__arquivo"],
                      errors="ignore").copy()
    if tabela == "Fluxo":

        bloco.insert(1, "TIMESTAMP_original", full["TIMESTAMP"].values)
    if "RECORD" in bloco:
        bloco["RECORD"] = bloco["RECORD"].astype("Int64")
    bloco = bloco.drop(columns=["TIMESTAMP"])
    bloco.columns = [f"{tabela}_{c}" for c in bloco.columns]
    bloco.insert(0, "TIMESTAMP", chave.values)
    bloco = bloco.set_index("TIMESTAMP")
    return bloco, brutos, len(full)

def ordena_colunas(cols):
    """Ordem canonica: blocos de tabela em ORDEM_TABELAS, e dentro de cada
    bloco a ordem de aparicao preservada."""
    vistos, saida = set(), []
    for t in sorted({c.split("_", 1)[0] for c in cols},
                    key=lambda t: (ORDEM_TABELAS.get(t, 99), t)):
        for c in cols:
            if c.split("_", 1)[0] == t and c not in vistos:
                vistos.add(c)
                saida.append(c)
    return saida

def funde(novo, caminho_antigo):
    """Funde o lote novo num consolidado ja existente, celula a celula. O dado
    novo prevalece onde existir; o antigo preenche o resto. Nenhuma linha do
    historico e perdida."""
    velho = pd.read_csv(caminho_antigo, parse_dates=["TIMESTAMP"])
    if "Fluxo_TIMESTAMP_original" in velho:
        velho["Fluxo_TIMESTAMP_original"] = pd.to_datetime(
            velho["Fluxo_TIMESTAMP_original"], errors="coerce")
    velho = velho.set_index("TIMESTAMP")
    fundido = novo.combine_first(velho)

    for c in fundido.columns:
        if c.endswith("_RECORD"):
            fundido[c] = fundido[c].round().astype("Int64")

    todas = list(novo.columns) + [c for c in velho.columns if c not in novo.columns]
    return fundido[ordena_colunas(todas)].sort_index(), len(velho)

def main():
    ap = argparse.ArgumentParser(
        description="Converte .dat Campbell (TOB1/TOA5) da Torre do Cerrado "
                    "num unico CSV largo alinhado por TIMESTAMP")
    ap.add_argument("--in", dest="src", default=".", help="pasta de entrada")
    ap.add_argument("--out", dest="out", default="Torre_Cerrado_consolidado.csv",
                    help="CSV de saida")
    ap.add_argument("--glob", default="*.dat", help="padrao dos arquivos")
    ap.add_argument("--recursive", action="store_true", help="varrer subpastas")
    ap.add_argument("--merge", default=None, metavar="CSV",
                    help="funde o resultado neste consolidado ja existente")
    a = ap.parse_args()

    pat = (os.path.join(a.src, "**", a.glob) if a.recursive
           else os.path.join(a.src, a.glob))
    arquivos = sorted(glob.glob(pat, recursive=a.recursive))
    if not arquivos:
        print("Nenhum arquivo encontrado em", pat)
        return 2

    partes, erros = {}, []
    for fp in arquivos:
        try:
            res = parse_file(fp)
            if res is None:
                continue
            tabela, df = res
            df["__arquivo"] = os.path.basename(fp)
            partes.setdefault(tabela, []).append(df)
        except Exception as e:
            erros.append((os.path.basename(fp), str(e)))

    if not partes:
        print("Nenhuma tabela decodificada.")
        return 2

    tabelas = sorted(partes, key=lambda t: (ORDEM_TABELAS.get(t, 99), t))
    largos, resumo = [], []
    for tabela in tabelas:
        bloco, brutos, dedup = bloco_largo(tabela, partes[tabela])
        largos.append(bloco)
        resumo.append((tabela, len(partes[tabela]), brutos, dedup,
                       bloco.index.min(), bloco.index.max()))

    wide = pd.concat(largos, axis=1, sort=True).sort_index()
    wide.index.name = "TIMESTAMP"

    linhas_antigas = 0
    if a.merge and os.path.exists(a.merge):
        wide, linhas_antigas = funde(wide, a.merge)

    wide.to_csv(a.out, float_format="%.6f")

    print(f"arquivos lidos: {len(arquivos)} | tabelas: {tabelas} | "
          f"erros: {len(erros)}")
    for t, nf, brutos, dedup, ini, fim in resumo:
        print(f"  [{t}] {nf} arquivos, {dedup} registros (de {brutos} brutos, "
              f"{brutos - dedup} duplicados)  {ini} -> {fim}")
    if linhas_antigas:
        print(f"  fundido com {a.merge}: {linhas_antigas} linhas preexistentes")

    print(f"\nCSV: {a.out}  |  {len(wide)} linhas x {len(wide.columns) + 1} colunas "
          f"(incl. TIMESTAMP)")
    print(f"periodo: {wide.index.min()} -> {wide.index.max()}")

    dups = int(wide.index.duplicated().sum())
    print(f"\nverificacao")
    print(f"  TIMESTAMP unico: {'sim' if dups == 0 else f'NAO ({dups} repetidos)'}")
    for t in tabelas:
        cols = [c for c in wide.columns if c.startswith(f"{t}_")]
        n = int(wide[cols].notna().any(axis=1).sum())
        print(f"  linhas com dado de {t}: {n}")

    for t in tabelas:
        cols = [c for c in wide.columns if c.startswith(f"{t}_")]
        idx = wide.index[wide[cols].notna().any(axis=1)]
        if len(idx) < 2:
            continue
        d = pd.Series(idx).diff().dropna()
        nom = pd.Timedelta(minutes=CADENCIA_MIN.get(t, 30))
        fora = d[d > nom * 1.5]
        if len(fora):
            maior = d.max()
            print(f"  lacunas em {t}: {len(fora)} acima de "
                  f"{CADENCIA_MIN.get(t, 30)} min; maior = {maior}")
    for nome, err in erros:
        print("  ERRO:", nome, "->", err)

    return 1 if (erros or dups) else 0

if __name__ == "__main__":
    sys.exit(main())
