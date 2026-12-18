"""Fração do tempo de contato com |taxa de Doppler| >= 275 Hz/s nas 44 passagens do AlfaCrux.
Entrada: dados/brutos/campanha_hil_2026-10/alphacrux_channel_results/pass_*_channel.csv (perfis por segundo, 868,1 MHz, estação UnB)
Saída: dados/processados/fracao_alta_taxa.txt. Rodar na raiz do repositório."""
import csv, glob, pathlib
L = 275.0
arqs = sorted(glob.glob('dados/brutos/campanha_hil_2026-10/alphacrux_channel_results/pass_*_channel.csv'))
tot = alto = 0; passagens_alto = []; maxs = []
for a in arqs:
    R = list(csv.DictReader(open(a)))
    col = 'abs_doppler_rate_hz_s' if 'abs_doppler_rate_hz_s' in R[0] else None
    if col is None:
        v = [abs(float(r['doppler_rate_hz_s'])) for r in R]
    else:
        v = [float(r[col]) for r in R]
    n = len(v); k = sum(x >= L for x in v)
    tot += n; alto += k; maxs.append(max(v))
    if k: passagens_alto.append((pathlib.Path(a).stem, k, n, max(v)))
lin = [f'Passagens: {len(arqs)}; amostras de 1 s: {tot}',
       f'Tempo com |taxa| >= {L:.0f} Hz/s: {alto} s ({100*alto/tot:.2f} % do contato total)',
       f'Passagens que atingem a faixa: {len(passagens_alto)} de {len(arqs)}']
for p, k, n, m in passagens_alto:
    lin.append(f'  {p}: {k} s de {n} s ({100*k/n:.1f} %), taxa máx. {m:.1f} Hz/s')
lin.append(f'Mediana da taxa máxima por passagem: {sorted(maxs)[len(maxs)//2]:.1f} Hz/s')
pathlib.Path('dados/processados/fracao_alta_taxa.txt').write_text('\n'.join(lin) + '\n', encoding='utf-8')
print('\n'.join(lin))

from datetime import datetime
S = list(csv.DictReader(open('dados/brutos/campanha_hil_2026-10/alphacrux_channel_results/channel_passes_summary.csv')))
t = sorted((datetime.fromisoformat(r['aos_utc']), datetime.fromisoformat(r['los_utc'])) for r in S)
gap = min((t[i + 1][0] - t[i][1]).total_seconds() / 60 for i in range(len(t) - 1))
with open('dados/processados/fracao_alta_taxa.txt', 'a', encoding='utf-8') as fh:
    fh.write(f'Menor intervalo entre o fim de uma passagem e o início da seguinte: {gap:.1f} min\n')
print(f'Menor intervalo entre passagens: {gap:.1f} min')

L915 = L * 868.1 / 915.0
tot = alto = np_ = 0
for a in arqs:
    v = [abs(float(r['doppler_rate_hz_s'])) for r in csv.DictReader(open(a))]
    k = sum(x >= L915 for x in v); tot += len(v); alto += k; np_ += k > 0
with open('dados/processados/fracao_alta_taxa.txt', 'a', encoding='utf-8') as fh:
    fh.write(f'Em 915 MHz (limiar equivalente de {L915:.1f} Hz/s nos perfis de 868,1 MHz): {alto} s ({100*alto/tot:.2f} % do contato), {np_} passagens\n')
print(f'915 MHz: {alto} s ({100*alto/tot:.2f} %), {np_} passagens')
