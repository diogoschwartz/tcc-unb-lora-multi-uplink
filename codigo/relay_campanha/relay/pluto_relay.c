#define _GNU_SOURCE
#include <errno.h>
#include <math.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <time.h>
#include <unistd.h>
#ifndef NO_IIO
#include <iio.h>
#endif

#ifdef NO_IIO
#pragma GCC diagnostic ignored "-Wunused-function"
#pragma GCC diagnostic ignored "-Wunused-variable"
#endif

#define TBL 4096
#define FS_ADC 2048.0
#define EV_RING 512

typedef struct {
    char uri[128];
    double center_hz, fs, rf_bw;
    int sf, bw_hz, cr, payload_len, join_len, dl_len, preamble;
    double rx1_delay_s, join_delay_s, margin_ms, hang_ms, lat_ms;
    int up_rx, up_tx, dn_rx, dn_tx;
    double rx_gain_up, rx_gain_dn, tx_gain_up, tx_gain_dn;
    double thr_up, thr_dn, scale_up, scale_dn;
    int block, udp_port;
    double status_s;
    int rx_only;
    int event_log;
    double holdoff_ms;
    int dl_blind;
    double win_extra_ms;
} cfg_t;

static void cfg_defaults(cfg_t *c)
{
    memset(c, 0, sizeof *c);
    strcpy(c->uri, "local:");
    c->center_hz = 868.3e6; c->fs = 1e6; c->rf_bw = 1e6;
    c->sf = 7; c->bw_hz = 125000; c->cr = 1;
    c->payload_len = 51; c->join_len = 23; c->dl_len = 20; c->preamble = 8;
    c->rx1_delay_s = 1.0; c->join_delay_s = 5.0;
    c->margin_ms = 50; c->hang_ms = 5; c->lat_ms = 5;
    c->up_rx = 0; c->up_tx = 1; c->dn_rx = 1; c->dn_tx = 0;
    c->rx_gain_up = 10; c->rx_gain_dn = 40;
    c->tx_gain_up = -30; c->tx_gain_dn = -60;
    c->thr_up = -40; c->thr_dn = -50; c->scale_up = 1; c->scale_dn = 1;
    c->block = 512; c->udp_port = 5005; c->status_s = 5; c->rx_only = 0; c->event_log = 1;
    c->holdoff_ms = 150; c->dl_blind = 1;
}

typedef struct { const char *name; char type; size_t off; } kv_t;
#define K(n, t) { #n, t, offsetof(cfg_t, n) }
static const kv_t KV[] = {
    K(uri, 's'), K(center_hz, 'd'), K(fs, 'd'), K(rf_bw, 'd'),
    K(sf, 'i'), K(bw_hz, 'i'), K(cr, 'i'), K(payload_len, 'i'), K(join_len, 'i'),
    K(dl_len, 'i'), K(preamble, 'i'),
    K(rx1_delay_s, 'd'), K(join_delay_s, 'd'), K(margin_ms, 'd'), K(hang_ms, 'd'),
    K(lat_ms, 'd'),
    K(up_rx, 'i'), K(up_tx, 'i'), K(dn_rx, 'i'), K(dn_tx, 'i'),
    K(rx_gain_up, 'd'), K(rx_gain_dn, 'd'), K(tx_gain_up, 'd'), K(tx_gain_dn, 'd'),
    K(thr_up, 'd'), K(thr_dn, 'd'), K(scale_up, 'd'), K(scale_dn, 'd'),
    K(block, 'i'), K(udp_port, 'i'), K(status_s, 'd'), K(rx_only, 'i'), K(event_log, 'i'), K(holdoff_ms, 'd'), K(dl_blind, 'i'), K(win_extra_ms, 'd'),
};

static int cfg_set(cfg_t *c, const char *k, const char *v)
{
    for (size_t i = 0; i < sizeof KV / sizeof *KV; i++) {
        if (strcmp(KV[i].name, k)) continue;
        char *p = (char *)c + KV[i].off;
        if (KV[i].type == 's') snprintf(p, 128, "%s", v);
        else if (KV[i].type == 'd') *(double *)p = atof(v);
        else *(int *)p = atoi(v);
        return 0;
    }
    return -1;
}

static char *trim(char *s)
{
    while (*s == ' ' || *s == '\t') s++;
    char *e = s + strlen(s);
    while (e > s && (e[-1] == ' ' || e[-1] == '\t' || e[-1] == '\n' || e[-1] == '\r')) *--e = 0;
    return s;
}

static int cfg_load(cfg_t *c, const char *path)
{
    FILE *f = fopen(path, "r");
    if (!f) { perror(path); return -1; }
    char line[256];
    while (fgets(line, sizeof line, f)) {
        char *h = strpbrk(line, ";#");
        if (h) *h = 0;
        char *eq = strchr(line, '=');
        if (!eq) continue;
        *eq = 0;
        char *k = trim(line), *v = trim(eq + 1);
        if (cfg_set(c, k, v)) fprintf(stderr, "config: chave desconhecida '%s'\n", k);
    }
    fclose(f);
    return 0;
}

static int cfg_check(const cfg_t *c)
{
    if (c->up_rx == c->dn_rx || c->up_tx == c->dn_tx ||
        c->up_rx < 0 || c->up_rx > 1 || c->dn_rx < 0 || c->dn_rx > 1 ||
        c->up_tx < 0 || c->up_tx > 1 || c->dn_tx < 0 || c->dn_tx > 1) {
        fprintf(stderr, "config: up/dn_rx e up/dn_tx devem ser 0 e 1 distintos\n");
        return -1;
    }
    if (c->block < 64 || c->fs <= 0) { fprintf(stderr, "config: block/fs invalidos\n"); return -1; }
    return 0;
}

static double lora_toa(int sf, int bw, int cr, int pl, int npre, int crc)
{
    double tsym = (double)(1 << sf) / bw;
    int de = tsym > 0.016;
    double num = 8.0 * pl - 4.0 * sf + 28 + 16 * crc;
    double np = 8 + fmax(ceil(num / (4.0 * (sf - 2 * de))) * (cr + 4), 0);
    return (npre + 4.25 + np) * tsym;
}

typedef struct {
    int n, power_enabled, power_warn;
    double *t, *fu, *fd, *amp, *loss, *fspl;
} prof_t;

static void prof_free(prof_t *p)
{
    if (!p) return;
    free(p->t); free(p->fu); free(p->fd); free(p->amp); free(p->loss); free(p->fspl); free(p);
}

static int prof_add(prof_t *p, double t, double fu, double fd,
                    double amp, double loss, double fspl, int power_enabled)
{
    if (!isfinite(t) || !isfinite(fu) || !isfinite(fd) || t < 0) return -1;
    if (p->n && t <= p->t[p->n - 1]) return -1;
    if (p->n >= 200000) return -1;
    if (!power_enabled) {
        amp = 1.0; loss = 0.0; fspl = 0.0;
    } else if (!isfinite(amp) || amp < 0 || amp > 1.001 || !isfinite(loss) || !isfinite(fspl)) {
        amp = 1.0; loss = 0.0; fspl = 0.0; p->power_warn = 1;
    } else if (amp > 1.0) {
        amp = 1.0; p->power_warn = 1;
    }
    double *a = realloc(p->t, (p->n + 1) * sizeof(double));
    if (!a) return -1;
    p->t = a;
    double *b = realloc(p->fu, (p->n + 1) * sizeof(double));
    if (!b) return -1;
    p->fu = b;
    double *c = realloc(p->fd, (p->n + 1) * sizeof(double));
    if (!c) return -1;
    p->fd = c;
    double *d = realloc(p->amp, (p->n + 1) * sizeof(double));
    if (!d) return -1;
    p->amp = d;
    double *e = realloc(p->loss, (p->n + 1) * sizeof(double));
    if (!e) return -1;
    p->loss = e;
    double *f = realloc(p->fspl, (p->n + 1) * sizeof(double));
    if (!f) return -1;
    p->fspl = f;
    p->t[p->n] = t; p->fu[p->n] = fu; p->fd[p->n] = fd;
    p->amp[p->n] = amp; p->loss[p->n] = loss; p->fspl[p->n] = fspl;
    p->power_enabled |= power_enabled;
    p->n++;
    return 0;
}

static void prof_eval_full(const prof_t *p, double t, double *fu, double *fd,
                           double *amp, double *loss, double *fspl)
{
    if (!p || !p->n) { *fu = *fd = 0; *amp = 1.0; *loss = *fspl = 0.0; return; }
    int n = p->n;
    if (t <= p->t[0]) {
        *fu = p->fu[0]; *fd = p->fd[0]; *amp = p->amp[0]; *loss = p->loss[0]; *fspl = p->fspl[0]; return;
    }
    if (t >= p->t[n - 1]) {
        *fu = p->fu[n - 1]; *fd = p->fd[n - 1]; *amp = p->amp[n - 1]; *loss = p->loss[n - 1]; *fspl = p->fspl[n - 1]; return;
    }
    int lo = 0, hi = n - 1;
    while (hi - lo > 1) {
        int m = (lo + hi) / 2;
        if (p->t[m] <= t) lo = m; else hi = m;
    }
    double a = (t - p->t[lo]) / (p->t[hi] - p->t[lo]);
    *fu = p->fu[lo] + a * (p->fu[hi] - p->fu[lo]);
    *fd = p->fd[lo] + a * (p->fd[hi] - p->fd[lo]);
    *amp = p->amp[lo] + a * (p->amp[hi] - p->amp[lo]);
    *loss = p->loss[lo] + a * (p->loss[hi] - p->loss[lo]);
    *fspl = p->fspl[lo] + a * (p->fspl[hi] - p->fspl[lo]);
}

static int16_t SINT[TBL];

static void nco_init(void)
{
    for (int i = 0; i < TBL; i++) SINT[i] = (int16_t)lrint(32767.0 * sin(2 * M_PI * i / TBL));
}

static void doppler_block(uint32_t *phase, double f0, double f1, double fs, int N,
                          const int16_t *in, int ich, int16_t *out, int och,
                          double gain, double amp0, double amp1)
{
    const double k = 4294967296.0 / fs * 65536.0;
    int64_t inc = (int64_t)llround(f0 * k);
    int64_t dinc = (int64_t)llround((f1 - f0) * k / N);
    if (!isfinite(amp0) || amp0 < 0 || amp0 > 1.001) amp0 = 1.0;
    if (!isfinite(amp1) || amp1 < 0 || amp1 > 1.001) amp1 = 1.0;
    if (amp0 > 1.0) amp0 = 1.0;
    if (amp1 > 1.0) amp1 = 1.0;
    int64_t gq = (int64_t)llround(gain * amp0 * 256.0 * 65536.0);
    int64_t dgq = (int64_t)llround(gain * (amp1 - amp0) * 256.0 * 65536.0 / N);
    uint32_t ph = *phase;
    for (int i = 0; i < N; i++) {
        uint32_t idx = ph >> 20;
        int32_t s = SINT[idx], c = SINT[(idx + TBL / 4) & (TBL - 1)];
        int32_t xr = in[4 * i + 2 * ich], xi = in[4 * i + 2 * ich + 1];
        int32_t yr = (xr * c - xi * s + 16384) >> 15, yi = (xr * s + xi * c + 16384) >> 15;
        int32_t gi = (int32_t)(gq >> 16);
        yr = (yr * gi + 128) >> 8; yi = (yi * gi + 128) >> 8;
        out[4 * i + 2 * och] = (int16_t)(yr > 32767 ? 32767 : yr < -32768 ? -32768 : yr);
        out[4 * i + 2 * och + 1] = (int16_t)(yi > 32767 ? 32767 : yi < -32768 ? -32768 : yi);
        ph += (uint32_t)(inc >> 16);
        inc += dinc;
        gq += dgq;
    }
    *phase = ph;
}

static double block_db(const int16_t *x, int N, int ch)
{
    int64_t s = 0;
    for (int i = 0; i < N; i++) {
        int32_t a = x[4 * i + 2 * ch], b = x[4 * i + 2 * ch + 1];
        s += a * a + b * b;
    }
    return 10.0 * log10((double)s / N / (FS_ADC * FS_ADC) + 1e-12);
}

enum { S_IDLE, S_UL, S_WAIT, S_DL };
static const char *SN[] = { "IDLE", "UPLINK", "ESPERA_RX1", "DOWNLINK" };
enum { P_START = 1, P_PAUSE, P_RESUME };
static const char *PN[] = { "empty", "ready", "running", "paused", "done", "static" };

typedef struct {
    unsigned id;
    double realtime_s, t_start_s, duration_ms;
    int is_join;
    double rx_peak_dbfs, rx2_during_ul_dbfs;
    double doppler_start_hz, doppler_mid_hz, doppler_end_hz;
    double profile_time_s, path_loss_start_db, path_loss_mid_db, path_loss_end_db;
    double amplitude_start, amplitude_mid, amplitude_end, effective_scale_mid, fspl_mid_db;
    unsigned tx_blocks_attempted, tx_blocks_ok;
    unsigned rx_errors_delta, tx_errors_delta, late_delta, slow_delta;
} relay_event_t;

typedef struct {
    cfg_t c;
    pthread_mutex_t mx;
    pthread_mutex_t ev_mx;
    prof_t *prof, *pend_prof;
    int pend_restart, pend_n, pend_auto_start, pend_end_zero;
    int prof_paused, prof_started, prof_end_zero;
    double prof_pause_t;
    volatile int prof_state, prof_points;
    volatile double prof_pos, prof_duration;
    char pend_k[8][16], pend_v[8][32];
    volatile int stop;

    int st, is_join, dl_latched;
    double t_ul, t_last, win_open, win_close, dl_last, dl_start;
    double prof_t0;
    uint32_t ph_up, ph_dn;
    double toa_data, toa_join, toa_dl, max_ul, dl_nominal, ul_pd_peak, ul_pu_peak, dl_peak, hold_until, win_pd_peak;
    double ul_realtime_s;
    unsigned ul_rx_errors0, ul_tx_errors0, ul_late0, ul_slow0;
    unsigned ul_tx_blocks_attempted, ul_tx_blocks_ok;
    volatile int ul_tx_pending;

    volatile unsigned n_ul, n_join, n_dl, n_dl_timeout, n_slow, n_blocks;
    volatile unsigned n_rx_errors, n_tx_errors, n_late;
    volatile double rx_ms_max, tx_ms_max, cycle_ms_max, jitter_ms_max;
    int rx2_active;
    double rx2_start, rx2_last, rx2_peak;
    volatile unsigned n_rx2;
    volatile double cur_pu, cur_pd, cur_fu, cur_fd, cur_amp_up, cur_loss_up, cur_fspl_up, cur_scale_up;
    volatile double last_ul_ms, proc_ms_max, t_now;
    double acc_pu, acc_pd, acc_t; int acc_n;
    relay_event_t events[EV_RING];
    unsigned event_next, event_count, next_event_id, events_overwritten;
} relay_t;

static void logt(double t, const char *fmt, ...)
{
    va_list ap;
    printf("[%9.3f] ", t);
    va_start(ap, fmt);
    vprintf(fmt, ap);
    va_end(ap);
    printf("\n");
    fflush(stdout);
}

static void relay_init(relay_t *r, const cfg_t *c)
{
    memset(r, 0, sizeof *r);
    r->c = *c;
    pthread_mutex_init(&r->mx, NULL);
    pthread_mutex_init(&r->ev_mx, NULL);
    r->toa_data = lora_toa(c->sf, c->bw_hz, c->cr, c->payload_len, c->preamble, 1);
    r->toa_join = lora_toa(c->sf, c->bw_hz, c->cr, c->join_len, c->preamble, 1);
    r->toa_dl = lora_toa(c->sf, c->bw_hz, c->cr, c->dl_len, c->preamble, 0);
    r->max_ul = 1.5 * fmax(r->toa_data, r->toa_join) + 0.05;
    r->prof = calloc(1, sizeof(prof_t));
}

static double realtime_s(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_REALTIME, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

static void relay_profile_value(relay_t *r, double sample_t, double *profile_t, double *fu, double *fd,
                                double *amp, double *loss, double *fspl)
{
    double tp = r->prof_paused ? r->prof_pause_t : sample_t - r->prof_t0;
    prof_eval_full(r->prof, tp, fu, fd, amp, loss, fspl);
    if (!r->prof_started || (r->prof_end_zero && tp >= r->prof_duration)) {
        *fu = *fd = 0; *amp = 1.0; *loss = *fspl = 0.0;
    }
    if (profile_t) *profile_t = fmin(fmax(0, tp), r->prof_duration);
}

static void relay_event_push(relay_t *r, double t_start, double t_end, double dur_s)
{
    relay_event_t e;
    double dummy, fd;
    if (!r->c.event_log) return;
    memset(&e, 0, sizeof e);
    e.id = ++r->next_event_id;
    e.realtime_s = r->ul_realtime_s;
    e.t_start_s = t_start;
    e.duration_ms = dur_s * 1e3;
    e.is_join = r->is_join;
    e.rx_peak_dbfs = r->ul_pu_peak;
    e.rx2_during_ul_dbfs = r->ul_pd_peak;
    relay_profile_value(r, t_start, &dummy, &e.doppler_start_hz, &fd,
                        &e.amplitude_start, &e.path_loss_start_db, &dummy);
    relay_profile_value(r, 0.5 * (t_start + t_end), &e.profile_time_s, &e.doppler_mid_hz, &fd,
                        &e.amplitude_mid, &e.path_loss_mid_db, &e.fspl_mid_db);
    relay_profile_value(r, t_end, &dummy, &e.doppler_end_hz, &fd,
                        &e.amplitude_end, &e.path_loss_end_db, &dummy);
    e.effective_scale_mid = r->c.scale_up * e.amplitude_mid;
    e.tx_blocks_attempted = r->ul_tx_blocks_attempted;
    e.tx_blocks_ok = r->ul_tx_blocks_ok;
    e.rx_errors_delta = r->n_rx_errors - r->ul_rx_errors0;
    e.tx_errors_delta = r->n_tx_errors - r->ul_tx_errors0;
    e.late_delta = r->n_late - r->ul_late0;
    e.slow_delta = r->n_slow - r->ul_slow0;

    pthread_mutex_lock(&r->ev_mx);
    if (r->event_count == EV_RING) r->events_overwritten++;
    else r->event_count++;
    r->events[r->event_next] = e;
    r->event_next = (r->event_next + 1) % EV_RING;
    pthread_mutex_unlock(&r->ev_mx);
}

static void events_since(relay_t *r, unsigned since, unsigned limit, char *rep, size_t rn)
{
    relay_event_t list[64];
    unsigned n = 0, more = 0, newest, overwritten;
    if (limit < 1) limit = 24;
    if (limit > 64) limit = 64;

    pthread_mutex_lock(&r->ev_mx);
    newest = r->next_event_id;
    overwritten = r->events_overwritten;
    unsigned start = (r->event_next + EV_RING - r->event_count) % EV_RING;
    for (unsigned i = 0; i < r->event_count; i++) {
        relay_event_t e = r->events[(start + i) % EV_RING];
        if (e.id <= since) continue;
        if (n >= limit) { more = 1; break; }
        list[n++] = e;
    }
    pthread_mutex_unlock(&r->ev_mx);

    size_t used = snprintf(rep, rn, "events newest=%u overwritten=%u more=%u\n", newest, overwritten, more);
    for (unsigned i = 0; i < n && used < rn; i++) {
        relay_event_t *e = &list[i];
        int wrote = snprintf(rep + used, rn - used,
                             "event id=%u ts=%.3f t=%.6f dur=%.3f cls=%s peak=%.2f rx2=%.2f "
                             "dop0=%.3f dopm=%.3f dop1=%.3f pt=%.3f "
                             "loss0=%.3f lossm=%.3f loss1=%.3f amp0=%.6f ampm=%.6f amp1=%.6f effs=%.6f fsplm=%.3f "
                             "txa=%u txok=%u rxerr=%u txerr=%u late=%u slow=%u\n",
                             e->id, e->realtime_s, e->t_start_s, e->duration_ms,
                             e->is_join ? "join" : "data", e->rx_peak_dbfs, e->rx2_during_ul_dbfs,
                             e->doppler_start_hz, e->doppler_mid_hz, e->doppler_end_hz, e->profile_time_s,
                             e->path_loss_start_db, e->path_loss_mid_db, e->path_loss_end_db,
                             e->amplitude_start, e->amplitude_mid, e->amplitude_end,
                             e->effective_scale_mid, e->fspl_mid_db,
                             e->tx_blocks_attempted, e->tx_blocks_ok,
                             e->rx_errors_delta, e->tx_errors_delta, e->late_delta, e->slow_delta);
        if (wrote < 0 || (size_t)wrote >= rn - used) break;
        used += (size_t)wrote;
    }
}

static void apply_pending(relay_t *r, double t0)
{
    if (pthread_mutex_trylock(&r->mx)) return;
    if (r->pend_prof) {
        prof_free(r->prof);
        r->prof = r->pend_prof;
        r->pend_prof = NULL;
        r->prof_t0 = t0; r->prof_pause_t = 0;
        r->prof_paused = !r->pend_auto_start;
        r->prof_started = r->pend_auto_start;
        r->prof_end_zero = r->pend_end_zero;
        r->prof_points = r->prof->n;
        r->prof_duration = r->prof->t[r->prof->n - 1];
        r->prof_pos = 0;
        if (r->prof->power_warn)
            logt(t0, "AVISO perfil de potencia: amplitude/perda invalida substituida por A=1");
    }
    if (r->pend_restart == P_START) {
        r->prof_t0 = t0; r->prof_paused = 0; r->prof_started = 1;
        logt(t0, "perfil Doppler (re)iniciado");
    } else if (r->pend_restart == P_PAUSE && !r->prof_paused) {
        r->prof_pause_t = fmin(fmax(0, t0 - r->prof_t0), r->prof_duration);
        r->prof_paused = 1;
    } else if (r->pend_restart == P_RESUME && r->prof_paused) {
        r->prof_t0 = t0 - r->prof_pause_t; r->prof_paused = 0; r->prof_started = 1;
    }
    r->pend_restart = 0;
    for (int i = 0; i < r->pend_n; i++) cfg_set(&r->c, r->pend_k[i], r->pend_v[i]);
    r->pend_n = 0;
    pthread_mutex_unlock(&r->mx);
}

static void relay_step(relay_t *r, const int16_t *rx, int16_t *tx, uint64_t k)
{
    cfg_t *c = &r->c;
    int N = c->block;
    double Tb = N / c->fs, t0 = k * Tb, t1 = t0 + Tb;
    double hang = c->hang_ms * 1e-3;
    apply_pending(r, t0);
    r->ul_tx_pending = 0;

    double pu = block_db(rx, N, c->up_rx), pd = block_db(rx, N, c->dn_rx);
    int gu = 0, gd = 0;
    r->cur_pu = pu; r->cur_pd = pd; r->t_now = t0;

    if (c->rx_only) {
        if (pd > c->thr_dn) {
            if (!r->rx2_active) {
                r->rx2_active = 1; r->rx2_start = t0; r->rx2_peak = pd;
                logt(t0, "RX2 sinal detectado: %.1f dBFS", pd);
            }
            r->rx2_last = t1;
            if (pd > r->rx2_peak) r->rx2_peak = pd;
        } else if (r->rx2_active && t0 - r->rx2_last >= hang) {
            r->rx2_active = 0; r->n_rx2++;
            printf("EVT RX2 t=%.3f dur=%.1f peak=%.1f\n", r->rx2_start,
                   (r->rx2_last - r->rx2_start) * 1e3, r->rx2_peak);
            fflush(stdout);
        }
    }

    if (r->st == S_IDLE || r->st == S_WAIT) {
        if (pu > c->thr_up && t0 >= r->hold_until) {
            r->st = S_UL; r->t_ul = t0; r->t_last = t1; r->ul_pd_peak = -200; r->ul_pu_peak = pu;
            r->ul_realtime_s = realtime_s();
            r->ul_rx_errors0 = r->n_rx_errors; r->ul_tx_errors0 = r->n_tx_errors;
            r->ul_late0 = r->n_late; r->ul_slow0 = r->n_slow;
            r->ul_tx_blocks_attempted = r->ul_tx_blocks_ok = 0;
            logt(t0, "UL inicio  pwr=%.1f dBFS", pu);
        } else if (r->st == S_WAIT && t0 >= r->win_open) {
            r->st = S_DL; r->dl_latched = 0; r->win_pd_peak = -200;
            logt(t0, "RX1 janela aberta (ate %.3f s)", r->win_close);
        }
    }

    if (r->st == S_UL) {
        if (pu > c->thr_up) r->t_last = t1;
        if (pd > r->ul_pd_peak) r->ul_pd_peak = pd;
        if (pu > r->ul_pu_peak) r->ul_pu_peak = pu;
        int capped = t0 - r->t_ul > r->max_ul;
        if (t0 - r->t_last >= hang || capped) {
            double dur = r->t_last - r->t_ul;
            r->hold_until = t0 + c->holdoff_ms * 1e-3;
            if (capped) {
                r->hold_until = t0 + 1.0;
                logt(t0, "AVISO: uplink acima do tempo maximo - provavel REALIMENTACAO TX2->RX1 (reduza ganho RX1/escala_up ou aumente o isolamento)");
                printf("EVT FB t=%.3f\n", t0);
                fflush(stdout);
            }
            if (dur < 0.5 * fmin(r->toa_join, r->toa_data)) {
                logt(t0, "pulso curto de %.1f ms ignorado (nao e LoRa completo)", dur * 1e3);
                r->st = S_IDLE;
                goto ul_done;
            }
            r->is_join = fabs(dur - r->toa_join) < fabs(dur - r->toa_data);
            double delay = r->is_join ? c->join_delay_s : c->rx1_delay_s;
            r->win_open = r->t_last + delay - c->margin_ms * 1e-3;
            r->win_close = r->t_last + delay + c->margin_ms * 1e-3 + 2 * c->lat_ms * 1e-3 + r->toa_dl + c->win_extra_ms * 1e-3;
            r->last_ul_ms = dur * 1e3;
            r->dl_nominal = r->t_last + delay;
            r->n_ul++; if (r->is_join) r->n_join++;
            relay_event_push(r, r->t_ul, r->t_last, dur);
            logt(t0, "UL fim     dur=%.1f ms (ToA dados %.1f / join %.1f) -> %s, janela RX1 em %.3f s, RX2 durante UL=%.1f dBFS",
                 dur * 1e3, r->toa_data * 1e3, r->toa_join * 1e3,
                 r->is_join ? "JOIN" : "DADOS", r->win_open, r->ul_pd_peak);
            printf("EVT UL t=%.3f dur=%.1f cls=%s peak=%.1f rx2=%.1f\n", r->t_ul, dur * 1e3,
                   r->is_join ? "join" : "data", r->ul_pu_peak, r->ul_pd_peak);
            fflush(stdout);
            r->st = S_WAIT;
        } else {
            gu = 1;
        }
    }

ul_done:
    if (r->st == S_DL) {
        if (pd > r->win_pd_peak) r->win_pd_peak = pd;
        if (pd > c->thr_dn) {
            if (!r->dl_latched) { r->dl_latched = 1; r->dl_start = t0; r->dl_peak = pd; logt(t0, "DL inicio  pwr=%.1f dBFS  (%+.1f ms vs 1 s apos o fim do UL%s)", pd,
                                  (t0 - r->dl_nominal) * 1e3,
                                  t0 - r->dl_nominal < -c->block / c->fs ? " -> ACK chegou cedo: gateway ouviu o E77 direto?" : ""); }
            r->dl_last = t1;
            if (pd > r->dl_peak) r->dl_peak = pd;
        }
        if (r->dl_latched) {
            if ((t0 - r->dl_last >= hang && (!c->dl_blind || t0 >= r->win_close)) || t0 - r->dl_start > 3.0) {
                r->n_dl++;
                logt(t0, "DL fim     dur=%.1f ms", (r->dl_last - r->dl_start) * 1e3);
                printf("EVT DL t=%.3f dur=%.1f peak=%.1f delay=%.1f\n", r->dl_start, (r->dl_last - r->dl_start) * 1e3,
                       r->dl_peak, (r->dl_start - r->dl_nominal) * 1e3);
                fflush(stdout);
                r->hold_until = t0 + c->holdoff_ms * 1e-3;
                r->st = S_IDLE;
            } else {
                gd = 1;
            }
        } else if (t0 >= r->win_close) {
            r->n_dl_timeout++;
            logt(t0, "RX1 janela fechada (RX2 max %.1f dBFS, sem energia acima do limiar)", r->win_pd_peak);
            printf("EVT DLTO t=%.3f peak=%.1f\n", t0, r->win_pd_peak);
            fflush(stdout);
            r->st = S_IDLE;
        }
        if (c->dl_blind && r->st == S_DL) gd = 1;
    }

    if (c->rx_only) gu = gd = 0;
    memset(tx, 0, (size_t)N * 4 * sizeof(int16_t));
    double tp = r->prof_paused ? r->prof_pause_t : t0 - r->prof_t0;
    double tq = r->prof_paused ? tp : t1 - r->prof_t0;
    double fu0, fd0, fu1, fd1, au0, au1, loss0, loss1, fspl0, fspl1;
    prof_eval_full(r->prof, tp, &fu0, &fd0, &au0, &loss0, &fspl0);
    prof_eval_full(r->prof, tq, &fu1, &fd1, &au1, &loss1, &fspl1);
    r->prof_pos = fmin(fmax(0, tp), r->prof_duration);
    r->prof_state = !r->prof_points ? 0 : !r->prof_started ? 1 :
                    r->prof_points == 1 ? 5 : tp >= r->prof_duration ? 4 : r->prof_paused ? 3 : 2;
    if (!r->prof_started || (r->prof_end_zero && tp >= r->prof_duration)) {
        fu0 = fd0 = 0; au0 = 1.0; loss0 = fspl0 = 0.0;
    }
    if (!r->prof_started || (r->prof_end_zero && tq >= r->prof_duration)) {
        fu1 = fd1 = 0; au1 = 1.0; loss1 = fspl1 = 0.0;
    }
    r->cur_fu = fu0; r->cur_fd = fd0;
    r->cur_amp_up = au0; r->cur_loss_up = loss0; r->cur_fspl_up = fspl0; r->cur_scale_up = c->scale_up * au0;
    if (gu) {
        r->ul_tx_blocks_attempted++;
        r->ul_tx_pending = 1;
        doppler_block(&r->ph_up, fu0, fu1, c->fs, N, rx, c->up_rx, tx, c->up_tx,
                      16.0 * c->scale_up, au0, au1);
    }
    if (gd) doppler_block(&r->ph_dn, fd0, fd1, c->fs, N, rx, c->dn_rx, tx, c->dn_tx,
                          16.0 * c->scale_dn, 1.0, 1.0);

    r->n_blocks++;
    if (c->status_s > 0) {
        r->acc_pu += pu; r->acc_pd += pd; r->acc_n++;
        if (t1 - r->acc_t >= c->status_s) {
            logt(t1, "%s  RX_up=%.1f dBFS RX_dn=%.1f dBFS  fu=%.0f fd=%.0f Hz  UL=%u DL=%u",
                 SN[r->st], r->acc_pu / r->acc_n, r->acc_pd / r->acc_n, fu0, fd0, r->n_ul, r->n_dl);
            r->acc_pu = r->acc_pd = 0; r->acc_n = 0; r->acc_t = t1;
        }
    }
}

static void ctl_exec(relay_t *r, char *text, char *rep, size_t rn)
{
    char *sv, cmd[32] = "";
    char *line = strtok_r(text, "\r\n", &sv);
    if (!line || sscanf(line, "%31s", cmd) < 1) { snprintf(rep, rn, "ERR vazio\n"); return; }

    if (!strcmp(cmd, "profile") || !strcmp(cmd, "profile_hold")) {
        int hold = !strcmp(cmd, "profile_hold"), end_zero = 0;
        char end[16] = "hold";
        sscanf(line, "%*s %15s", end);
        if (strcmp(end, "hold") && strcmp(end, "zero")) {
            snprintf(rep, rn, "ERR fim deve ser hold ou zero\n"); return;
        }
        end_zero = !strcmp(end, "zero");
        prof_t *p = calloc(1, sizeof *p);
        if (!p) { snprintf(rep, rn, "ERR memoria\n"); return; }
        while ((line = strtok_r(NULL, "\r\n", &sv))) {
            double t, fu, fd, amp = 1.0, loss = 0.0, fspl = 0.0;
            char extra;
            int n = sscanf(line, "%lf %lf %lf %lf %lf %lf %c", &t, &fu, &fd, &amp, &loss, &fspl, &extra);
            if ((n != 3 && n != 6) || !isfinite(fu) || !isfinite(fd) ||
                fabs(fu) >= r->c.fs / 2 || fabs(fd) >= r->c.fs / 2 ||
                prof_add(p, t, fu, fd, amp, loss, fspl, n == 6)) {
                prof_free(p); snprintf(rep, rn, "ERR ponto invalido ou t nao crescente\n"); return;
            }
        }
        if (!p->n) { prof_free(p); snprintf(rep, rn, "ERR sem pontos\n"); return; }
        pthread_mutex_lock(&r->mx);
        prof_free(r->pend_prof);
        r->pend_prof = p;
        r->pend_auto_start = !hold; r->pend_end_zero = end_zero; r->pend_restart = 0;
        pthread_mutex_unlock(&r->mx);
        snprintf(rep, rn, "OK %d pontos\n", p->n);
    } else if (!strcmp(cmd, "static")) {
        double fu, fd;
        if (sscanf(line, "%*s %lf %lf", &fu, &fd) != 2 || !isfinite(fu) || !isfinite(fd) ||
            fabs(fu) >= r->c.fs / 2 || fabs(fd) >= r->c.fs / 2) {
            snprintf(rep, rn, "ERR uso: static fu fd (finitos, abaixo de fs/2)\n"); return;
        }
        prof_t *p = calloc(1, sizeof *p);
        if (!p || prof_add(p, 0, fu, fd, 1.0, 0.0, 0.0, 0)) {
            prof_free(p); snprintf(rep, rn, "ERR memoria\n"); return;
        }
        pthread_mutex_lock(&r->mx);
        prof_free(r->pend_prof);
        r->pend_prof = p;
        r->pend_auto_start = 1; r->pend_end_zero = 0; r->pend_restart = 0;
        pthread_mutex_unlock(&r->mx);
        snprintf(rep, rn, "OK fu=%.1f fd=%.1f\n", fu, fd);
    } else if (!strcmp(cmd, "start") || !strcmp(cmd, "pause") || !strcmp(cmd, "resume")) {
        pthread_mutex_lock(&r->mx);
        if (!r->prof_points && !r->pend_prof) {
            pthread_mutex_unlock(&r->mx); snprintf(rep, rn, "ERR sem perfil\n"); return;
        }
        r->pend_restart = !strcmp(cmd, "start") ? P_START : !strcmp(cmd, "pause") ? P_PAUSE : P_RESUME;
        pthread_mutex_unlock(&r->mx);
        snprintf(rep, rn, "OK\n");
    } else if (!strcmp(cmd, "events_since")) {
        unsigned since = 0, limit = 24;
        sscanf(line, "%*s %u %u", &since, &limit);
        events_since(r, since, limit, rep, rn);
    } else if (!strcmp(cmd, "set")) {
        char k[16], v[32];
        if (sscanf(line, "%*s %15s %31s", k, v) != 2 ||
            (strcmp(k, "thr_up") && strcmp(k, "thr_dn") && strcmp(k, "scale_up") && strcmp(k, "scale_dn"))) {
            snprintf(rep, rn, "ERR uso: set thr_up|thr_dn|scale_up|scale_dn valor\n");
            return;
        }
        pthread_mutex_lock(&r->mx);
        if (r->pend_n < 8) { strcpy(r->pend_k[r->pend_n], k); strcpy(r->pend_v[r->pend_n], v); r->pend_n++; }
        pthread_mutex_unlock(&r->mx);
        snprintf(rep, rn, "OK\n");
    } else if (!strcmp(cmd, "status")) {
        snprintf(rep, rn,
                 "t=%.1f estado=%s UL=%u JOIN=%u DL=%u DL_timeout=%u lento=%u proc_max=%.2fms "
                 "RX_up=%.1f RX_dn=%.1f dBFS fu=%.0f fd=%.0f Hz ult_UL=%.1fms "
                 "rx_err=%u tx_err=%u atrasos=%u rx_max=%.2fms tx_max=%.2fms ciclo_max=%.2fms jitter_max=%.2fms RX2_sinais=%u "
                 "profile_state=%s profile_t=%.3f profile_dur=%.3f profile_points=%d rx_only=%d "
                 "amp_up=%.6f path_loss_db=%.3f fspl_db=%.3f scale_up_eff=%.6f\n",
                 r->t_now, SN[r->st], r->n_ul, r->n_join, r->n_dl, r->n_dl_timeout, r->n_slow,
                 r->proc_ms_max, r->cur_pu, r->cur_pd, r->cur_fu, r->cur_fd, r->last_ul_ms,
                 r->n_rx_errors, r->n_tx_errors, r->n_late, r->rx_ms_max, r->tx_ms_max,
                 r->cycle_ms_max, r->jitter_ms_max, r->n_rx2,
                 PN[r->prof_state], r->prof_pos, r->prof_duration, r->prof_points, r->c.rx_only,
                 r->cur_amp_up, r->cur_loss_up, r->cur_fspl_up, r->cur_scale_up);
    } else if (!strcmp(cmd, "quit")) {
        r->stop = 1;
        snprintf(rep, rn, "OK\n");
    } else {
        snprintf(rep, rn, "ERR comandos: profile, profile_hold, static, start, pause, resume, events_since, set, status, quit\n");
    }
}

static void *ctl_thread(void *arg)
{
    relay_t *r = arg;
    int s = socket(AF_INET, SOCK_DGRAM, 0), one = 1;
    setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    struct sockaddr_in a = { .sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_ANY),
                             .sin_port = htons(r->c.udp_port) };
    if (bind(s, (struct sockaddr *)&a, sizeof a)) { perror("bind udp"); return NULL; }
    static char buf[1 << 16];
    char rep[8192];
    for (;;) {
        struct sockaddr_in from; socklen_t fl = sizeof from;
        ssize_t n = recvfrom(s, buf, sizeof buf - 1, 0, (struct sockaddr *)&from, &fl);
        if (n <= 0) continue;
        buf[n] = 0;
        ctl_exec(r, buf, rep, sizeof rep);
        sendto(s, rep, strlen(rep), 0, (struct sockaddr *)&from, fl);
    }
    return NULL;
}

typedef struct {
    void *ctx;
    int (*rx)(void *, int16_t *);
    int (*tx)(void *, const int16_t *);
    void (*prime)(void *);
} io_t;

static volatile sig_atomic_t g_stop;
static void on_sig(int s) { (void)s; g_stop = 1; }

static double now_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1e3 + ts.tv_nsec / 1e6;
}

static int relay_run(relay_t *r, io_t *io)
{
    int N = r->c.block;
    int16_t *rx = calloc((size_t)N * 4, sizeof *rx), *tx = calloc((size_t)N * 4, sizeof *tx);
    double Tb_ms = N / r->c.fs * 1e3;
    int failed = 0;
    if (io->prime) io->prime(io->ctx);
    for (uint64_t k = 0; !g_stop && !r->stop; k++) {
        double cycle_start = now_ms();
        if (io->rx(io->ctx, rx) < 0) { r->n_rx_errors++; failed = 1; break; }
        double a = now_ms();
        if (a - cycle_start > r->rx_ms_max) r->rx_ms_max = a - cycle_start;
        relay_step(r, rx, tx, k);
        double d = now_ms() - a;
        if (d > r->proc_ms_max) r->proc_ms_max = d;
        if (d > 0.5 * Tb_ms) r->n_slow++;
        double tx_start = now_ms();
        if (io->tx(io->ctx, tx) < 0) { r->n_tx_errors++; failed = 1; break; }
        if (r->ul_tx_pending) {
            r->ul_tx_blocks_ok++;
            r->ul_tx_pending = 0;
        }
        double end = now_ms(), cycle = end - cycle_start;
        if (end - tx_start > r->tx_ms_max) r->tx_ms_max = end - tx_start;
        if (cycle > r->cycle_ms_max) r->cycle_ms_max = cycle;
        double jitter = fabs(cycle - Tb_ms);
        if (jitter > r->jitter_ms_max) r->jitter_ms_max = jitter;
        if (cycle > 1.5 * Tb_ms) r->n_late++;
    }
    free(rx); free(tx);
    return failed ? -1 : 0;
}

#ifndef NO_IIO
typedef struct {
    struct iio_context *ctx;
    struct iio_device *phy, *rxd, *txd;
    struct iio_buffer *rxb, *txb;
    struct iio_channel *rxc[4], *txc[4];
    int N;
} hw_t;

static int wr(struct iio_channel *ch, const char *attr, const char *fmt, double v)
{
    char s[64];
    snprintf(s, sizeof s, fmt, v);
    ssize_t n = iio_channel_attr_write(ch, attr, s);
    if (n < 0) fprintf(stderr, "iio: escrever %s=%s falhou (%zd)\n", attr, s, n);
    return n < 0 ? -1 : 0;
}

static const int FIR_DEC4[128] = {
    -15, -27, -23, -6, 17, 33, 31, 9, -23, -47, -45, -13, 34, 69, 67, 21,
    -49, -102, -99, -32, 69, 146, 143, 48, -96, -204, -200, -69, 129, 278, 275, 97,
    -170, -372, -371, -135, 222, 494, 497, 187, -288, -654, -665, -258, 376, 875, 902, 363,
    -500, -1201, -1265, -530, 699, 1748, 1906, 845, -1089, -2922, -3424, -1697, 2326, 7714, 12821, 15921,
    15921, 12821, 7714, 2326, -1697, -3424, -2922, -1089, 845, 1906, 1748, 699, -530, -1265, -1201, -500,
    363, 902, 875, 376, -258, -665, -654, -288, 187, 497, 494, 222, -135, -371, -372, -170,
    97, 275, 278, 129, -69, -200, -204, -96, 48, 143, 146, 69, -32, -99, -102, -49,
    21, 67, 69, 34, -13, -45, -47, -23, 9, 31, 33, 17, -6, -23, -27, -15
};

static int hw_set_rate(hw_t *h, struct iio_channel *v0, double fs)
{
    struct iio_channel *out = iio_device_find_channel(h->phy, "out", false);
    long long cur = 0, fen = 0;
    if (!out) { fprintf(stderr, "iio: canal 'out' (FIR) ausente\n"); return -1; }
    if (fs > 20e6 || fs < 521e3) { fprintf(stderr, "iio: fs fora de 0.521-20 MSPS\n"); return -1; }
    iio_channel_attr_read_longlong(v0, "sampling_frequency", &cur);
    iio_channel_attr_read_longlong(out, "voltage_filter_fir_en", &fen);
    if (fen) {
        if (cur <= 25000000 / 12) wr(v0, "sampling_frequency", "%.0f", 3e6);
        iio_channel_attr_write(out, "voltage_filter_fir_en", "0");
    }
    static char cfg[4096];
    int n = snprintf(cfg, sizeof cfg, "RX 3 GAIN -6 DEC 4\nTX 3 GAIN 0 INT 4\n");
    for (int i = 0; i < 128; i++) n += snprintf(cfg + n, sizeof cfg - n, "%d,%d\n", FIR_DEC4[i], FIR_DEC4[i]);
    snprintf(cfg + n, sizeof cfg - n, "\n");
    if (iio_device_attr_write(h->phy, "filter_fir_config", cfg) < 0) { fprintf(stderr, "iio: filter_fir_config falhou\n"); return -1; }
    if (fs <= 25e6 / 12) {
        char rates[256] = "";
        iio_device_attr_read(h->phy, "tx_path_rates", rates, sizeof rates);
        long dac = 0, txs = 0;
        char *p = strstr(rates, "DAC:"), *q = strstr(rates, "TXSAMP:");
        if (p) dac = atol(p + 4);
        if (q) txs = atol(q + 7);
        if (!txs || (dac / txs) * 16 < 128) wr(v0, "sampling_frequency", "%.0f", 3e6);
        iio_channel_attr_write(out, "voltage_filter_fir_en", "1");
        return wr(v0, "sampling_frequency", "%.0f", fs);
    }
    if (wr(v0, "sampling_frequency", "%.0f", fs)) return -1;
    iio_channel_attr_write(out, "voltage_filter_fir_en", "1");
    return 0;
}

static int hw_open(hw_t *h, const cfg_t *c)
{
    memset(h, 0, sizeof *h);
    h->N = c->block;
    h->ctx = iio_create_context_from_uri(c->uri);
    if (!h->ctx) { fprintf(stderr, "iio: nao abriu contexto '%s'\n", c->uri); return -1; }
    iio_context_set_timeout(h->ctx, 5000);
    h->phy = iio_context_find_device(h->ctx, "ad9361-phy");
    h->rxd = iio_context_find_device(h->ctx, "cf-ad9361-lpc");
    h->txd = iio_context_find_device(h->ctx, "cf-ad9361-dds-core-lpc");
    if (!h->phy || !h->rxd || !h->txd) { fprintf(stderr, "iio: dispositivos AD9361 nao encontrados\n"); return -1; }

    struct iio_channel *lorx = iio_device_find_channel(h->phy, "altvoltage0", true);
    struct iio_channel *lotx = iio_device_find_channel(h->phy, "altvoltage1", true);
    if (!lorx || !lotx) { fprintf(stderr, "iio: canais LO nao encontrados\n"); return -1; }

    for (int i = 0; i < 2; i++) {
        char nm[16];
        snprintf(nm, sizeof nm, "voltage%d", i);
        struct iio_channel *ri = iio_device_find_channel(h->phy, nm, false);
        struct iio_channel *to = iio_device_find_channel(h->phy, nm, true);
        if (!ri || !to) {
            fprintf(stderr, "iio: %s ausente - o Pluto+ precisa estar em modo 2r2t\n", nm);
            return -1;
        }
        if (i == 0) {
            if (hw_set_rate(h, ri, c->fs)) return -1;
            wr(ri, "rf_bandwidth", "%.0f", c->rf_bw);
            wr(to, "rf_bandwidth", "%.0f", c->rf_bw);
        }
        iio_channel_attr_write(ri, "gain_control_mode", "manual");
        wr(ri, "hardwaregain", "%.2f", i == c->up_rx ? c->rx_gain_up : c->rx_gain_dn);
        wr(to, "hardwaregain", "%.2f", c->rx_only ? -89.75 : (i == c->up_tx ? c->tx_gain_up : c->tx_gain_dn));
    }
    if (wr(lorx, "frequency", "%.0f", c->center_hz) || wr(lotx, "frequency", "%.0f", c->center_hz)) return -1;

    for (int i = 0; i < 4; i++) {
        char nm[16];
        snprintf(nm, sizeof nm, "voltage%d", i);
        h->rxc[i] = iio_device_find_channel(h->rxd, nm, false);
        h->txc[i] = iio_device_find_channel(h->txd, nm, true);
        if (!h->rxc[i] || !h->txc[i]) { fprintf(stderr, "iio: canal de dados %s ausente\n", nm); return -1; }
        iio_channel_enable(h->rxc[i]);
        iio_channel_enable(h->txc[i]);
    }
    const struct iio_data_format *f = iio_channel_get_data_format(h->rxc[0]);
    if (f->length != 16 || f->shift != 0 || f->bits != 12)
        fprintf(stderr, "aviso: formato RX inesperado (bits=%u length=%u shift=%u)\n", f->bits, f->length, f->shift);
    iio_device_set_kernel_buffers_count(h->rxd, 4);
    iio_device_set_kernel_buffers_count(h->txd, 4);
    h->rxb = iio_device_create_buffer(h->rxd, h->N, false);
    if (!c->rx_only) h->txb = iio_device_create_buffer(h->txd, h->N, false);
    if (!h->rxb || (!h->txb && !c->rx_only)) { fprintf(stderr, "iio: nao criou buffers\n"); return -1; }
    return 0;
}

static int hw_rx(void *p, int16_t *out)
{
    hw_t *h = p;
    ssize_t bytes = iio_buffer_refill(h->rxb);
    if (bytes < 0) { fprintf(stderr, "iio: RX refill: %s\n", strerror((int)-bytes)); return -1; }
    ptrdiff_t step = iio_buffer_step(h->rxb);
    if (step <= 0 || bytes < (ssize_t)(h->N * step)) {
        fprintf(stderr, "iio: bloco RX incompleto (%zd bytes, passo %td)\n", bytes, step);
        return -1;
    }
    for (int c = 0; c < 4; c++) {
        char *src = iio_buffer_first(h->rxb, h->rxc[c]);
        for (int i = 0; i < h->N; i++) out[4 * i + c] = *(int16_t *)(src + i * step);
    }
    return 0;
}

static int hw_tx(void *p, const int16_t *in)
{
    hw_t *h = p;
    if (!h->txb) return 0;
    ptrdiff_t step = iio_buffer_step(h->txb);
    for (int c = 0; c < 4; c++) {
        char *dst = iio_buffer_first(h->txb, h->txc[c]);
        for (int i = 0; i < h->N; i++) *(int16_t *)(dst + i * step) = in[4 * i + c];
    }
    ssize_t bytes = iio_buffer_push(h->txb);
    if (bytes < 0) { fprintf(stderr, "iio: TX push: %s\n", strerror((int)-bytes)); return -1; }
    if (bytes < (ssize_t)(h->N * step)) {
        fprintf(stderr, "iio: bloco TX incompleto (%zd bytes)\n", bytes);
        return -1;
    }
    return 0;
}

static void hw_prime(void *p)
{
    hw_t *h = p;
    int16_t *z = calloc((size_t)h->N * 4, sizeof *z);
    hw_tx(h, z); hw_tx(h, z);
    free(z);
}

static void hw_close(hw_t *h)
{
    if (h->txb) {
        int16_t *z = calloc((size_t)h->N * 4, sizeof *z);
        hw_tx(h, z); hw_tx(h, z);
        free(z);
        iio_buffer_destroy(h->txb);
    }
    if (h->rxb) iio_buffer_destroy(h->rxb);
    if (h->ctx) iio_context_destroy(h->ctx);
}
#endif

#define SIM_BLOCKS_MAX 20000

typedef struct {
    cfg_t *c;
    uint64_t k, kmax;
    uint32_t rng;
    double ul_t[2], ul_end[2], dl_t[2], dl_end[2];
    double f_ul, f_dl, a_ul, a_dl;
    double en[2][SIM_BLOCKS_MAX], acr[2][SIM_BLOCKS_MAX], aci[2][SIM_BLOCKS_MAX];
} sim_t;

static int noise(sim_t *s)
{
    s->rng ^= s->rng << 13; s->rng ^= s->rng >> 17; s->rng ^= s->rng << 5;
    return (int)((s->rng >> 8) % 3) - 1;
}

static int sim_rx(void *p, int16_t *out)
{
    sim_t *s = p;
    if (s->k >= s->kmax) return -1;
    int N = s->c->block;
    for (int i = 0; i < N; i++) {
        double t = (double)(s->k * N + i) / s->c->fs;
        double ur = noise(s), ui = noise(s), dr = noise(s), di = noise(s);
        for (int j = 0; j < 2; j++) {
            if (t >= s->ul_t[j] && t < s->ul_end[j]) {
                ur += s->a_ul * cos(2 * M_PI * s->f_ul * t); ui += s->a_ul * sin(2 * M_PI * s->f_ul * t);
            }
            if (t >= s->dl_t[j] && t < s->dl_end[j]) {
                dr += s->a_dl * cos(2 * M_PI * s->f_dl * t); di += s->a_dl * sin(2 * M_PI * s->f_dl * t);
            }
        }
        if (t >= 0.5 && t < 0.55) { dr += 100 * cos(2 * M_PI * 30e3 * t); di += 100 * sin(2 * M_PI * 30e3 * t); }
        memset(&out[4 * i], 0, 4 * sizeof(int16_t));
        out[4 * i + 2 * s->c->up_rx] = (int16_t)lrint(ur); out[4 * i + 2 * s->c->up_rx + 1] = (int16_t)lrint(ui);
        out[4 * i + 2 * s->c->dn_rx] = (int16_t)lrint(dr); out[4 * i + 2 * s->c->dn_rx + 1] = (int16_t)lrint(di);
    }
    return 0;
}

static int sim_tx(void *p, const int16_t *in)
{
    sim_t *s = p;
    int N = s->c->block, chs[2] = { s->c->up_tx, s->c->dn_tx };
    for (int w = 0; w < 2; w++) {
        double e = 0, cr = 0, ci = 0;
        for (int i = 0; i < N; i++) {
            double a = in[4 * i + 2 * chs[w]], b = in[4 * i + 2 * chs[w] + 1];
            e += a * a + b * b;
            if (i) {
                double pa = in[4 * (i - 1) + 2 * chs[w]], pb = in[4 * (i - 1) + 2 * chs[w] + 1];
                cr += a * pa + b * pb; ci += b * pa - a * pb;
            }
        }
        s->en[w][s->k] = e; s->acr[w][s->k] = cr; s->aci[w][s->k] = ci;
    }
    s->k++;
    return 0;
}

static int fails;
static void chk(int ok, const char *fmt, ...)
{
    va_list ap;
    printf("  [%s] ", ok ? "OK" : "FALHA");
    va_start(ap, fmt); vprintf(fmt, ap); va_end(ap);
    printf("\n");
    if (!ok) fails++;
}

static int find_segs(const double *en, int nb, int (*sg)[2], int max)
{
    int n = 0, in = 0;
    for (int b = 0; b < nb; b++) {
        if (en[b] > 0 && !in) { if (n < max) sg[n][0] = b; in = 1; }
        if (en[b] == 0 && in) { if (n < max) sg[n][1] = b; n++; in = 0; }
    }
    return n;
}

static double seg_freq(sim_t *s, int w, int b0, int b1)
{
    double cr = 0, ci = 0;
    for (int b = b0; b < b1; b++) { cr += s->acr[w][b]; ci += s->aci[w][b]; }
    return atan2(ci, cr) * s->c->fs / (2 * M_PI);
}

static int selftest(void)
{
    cfg_t c;
    cfg_defaults(&c);
    c.status_s = 0;
    c.dl_blind = 0;
    relay_t *r = malloc(sizeof *r);
    relay_init(r, &c);
    static sim_t S;
    sim_t *s = &S;
    s->c = &r->c; s->rng = 2463534242u;
    s->f_ul = 100e3; s->f_dl = -80e3; s->a_ul = 200; s->a_dl = 60;
    int ulpl[2] = { c.payload_len, c.join_len }, dlpl[2] = { 33, 17 };
    double ult[2] = { 0.2, 3.0 }, delay[2] = { c.rx1_delay_s, c.join_delay_s };
    for (int j = 0; j < 2; j++) {
        s->ul_t[j] = ult[j];
        s->ul_end[j] = ult[j] + lora_toa(c.sf, c.bw_hz, c.cr, ulpl[j], c.preamble, 1);
        s->dl_t[j] = s->ul_end[j] + delay[j] + 0.004;
        s->dl_end[j] = s->dl_t[j] + lora_toa(c.sf, c.bw_hz, c.cr, dlpl[j], c.preamble, 0);
    }
    s->kmax = (uint64_t)(9.2 * c.fs / c.block);
    if (s->kmax > SIM_BLOCKS_MAX) s->kmax = SIM_BLOCKS_MAX;

    char cmd[] = "profile\n0 1000 -500\n20 21000 -20500\n", rep[1024];
    ctl_exec(r, cmd, rep, sizeof rep);
    printf("selftest: %s", rep);

    io_t io = { s, sim_rx, sim_tx, NULL };
    relay_run(r, &io);

    double Tb = c.block / c.fs;
    printf("\nverificacoes:\n");
    chk(r->n_ul == 2 && r->n_join == 1, "2 uplinks detectados, 1 classificado como JOIN (ul=%u join=%u)", r->n_ul, r->n_join);
    chk(r->n_dl == 2 && r->n_dl_timeout == 0, "2 downlinks encaminhados, 0 timeouts (dl=%u timeout=%u)", r->n_dl, r->n_dl_timeout);
    chk(r->n_slow == 0, "processamento < 50%% do tempo de bloco (max %.3f ms de %.3f ms)", r->proc_ms_max, Tb * 1e3);
    char evq[] = "events_since 0 8";
    ctl_exec(r, evq, rep, sizeof rep);
    chk(strstr(rep, "event id=1") && strstr(rep, "event id=2") && strstr(rep, "dop0="),
        "log compacto de eventos UL disponivel via UDP");

    int sg[2][8][2], n[2];
    for (int w = 0; w < 2; w++) n[w] = find_segs(s->en[w], (int)s->k, sg[w], 8);
    chk(n[0] == 2, "TX uplink (antena): 2 segmentos ativos (%d)", n[0]);
    chk(n[1] == 2, "TX downlink (cabo): 2 segmentos ativos, vizinho fora da janela ignorado (%d)", n[1]);
    for (int j = 0; j < 2 && n[0] == 2 && n[1] == 2; j++) {
        for (int w = 0; w < 2; w++) {
            double st = w ? s->dl_t[j] : s->ul_t[j], en = w ? s->dl_end[j] : s->ul_end[j];
            double a = sg[w][j][0] * Tb, b = sg[w][j][1] * Tb;
            chk(a <= st && st - a <= 1.1 * Tb, "%s %d: abre no inicio do pacote (%.4f s, pacote em %.4f s)", w ? "DL" : "UL", j, a, st);
            chk(b >= en && b - en <= c.hang_ms * 1e-3 + 3 * Tb, "%s %d: fecha logo apos o fim (%.4f s, pacote termina %.4f s)", w ? "DL" : "UL", j, b, en);
            int sb = (int)ceil(st / Tb) + 1, eb = (int)floor(en / Tb) - 1, mid = (sb + eb) / 2;
            double f_in = w ? s->f_dl : s->f_ul, sl = w ? -1000 : 1000, f0 = w ? -500 : 1000;
            double t1 = 0.5 * (sb + mid) * Tb, t2 = 0.5 * (mid + eb) * Tb;
            double m1 = seg_freq(s, w, sb, mid), m2 = seg_freq(s, w, mid, eb);
            double e1 = f_in + f0 + sl * t1, e2 = f_in + f0 + sl * t2;
            chk(fabs(m1 - e1) < 5 && fabs(m2 - e2) < 5,
                "%s %d: frequencia %.1f -> %.1f Hz (esperado %.1f -> %.1f, Doppler %+.0f -> %+.0f Hz)",
                w ? "DL" : "UL", j, m1, m2, e1, e2, e1 - f_in, e2 - f_in);
        }
    }
    relay_t control;
    cfg_t monitor = c; monitor.rx_only = 1;
    relay_init(&control, &monitor);
    int16_t *silent = calloc((size_t)c.block * 4, sizeof *silent);
    int16_t *output = calloc((size_t)c.block * 4, sizeof *output);
    char load[] = "profile_hold zero\n0 100 200\n0.512 300 400\n";
    ctl_exec(&control, load, rep, sizeof rep);
    relay_step(&control, silent, output, 0);
    chk(control.prof_state == 1 && control.cur_fu == 0, "CSV carregado sem iniciar e com Doppler zero");
    char start[] = "start";
    ctl_exec(&control, start, rep, sizeof rep);
    relay_step(&control, silent, output, 1000);
    relay_step(&control, silent, output, 1500);
    chk(fabs(control.cur_fu - 200) < 1e-6 && fabs(control.prof_pos - 0.256) < 1e-6,
        "CSV interpolado no clock de amostras (meio da passagem)");
    char pause[] = "pause";
    ctl_exec(&control, pause, rep, sizeof rep);
    relay_step(&control, silent, output, 1500);
    relay_step(&control, silent, output, 3000);
    chk(control.prof_state == 3 && fabs(control.cur_fu - 200) < 1e-6,
        "pausa congela o instante e a frequencia");
    char resume[] = "resume";
    ctl_exec(&control, resume, rep, sizeof rep);
    relay_step(&control, silent, output, 4000);
    relay_step(&control, silent, output, 4501);
    chk(control.prof_state == 4 && control.cur_fu == 0 && control.cur_fd == 0,
        "retoma do instante pausado e zera ao terminar");
    char restart[] = "start";
    ctl_exec(&control, restart, rep, sizeof rep);
    relay_step(&control, silent, output, 6000);
    chk(control.prof_state == 2 && control.cur_fu == 100, "reinicia a passagem carregada");
    char load_power[] = "profile_hold zero\n0 100 200 1 0 120\n0.512 300 400 0.5 6 126\n";
    ctl_exec(&control, load_power, rep, sizeof rep);
    ctl_exec(&control, start, rep, sizeof rep);
    relay_step(&control, silent, output, 7000);
    relay_step(&control, silent, output, 7500);
    chk(fabs(control.cur_amp_up - 0.75) < 1e-6 &&
        fabs(control.cur_scale_up - control.c.scale_up * control.cur_amp_up) < 1e-6,
        "perfil de potencia interpola amplitude sem alterar Doppler");
    char invalid[] = "static nan 100";
    ctl_exec(&control, invalid, rep, sizeof rep);
    chk(!strncmp(rep, "ERR", 3) && control.pend_prof == NULL, "rejeita frequencia nao finita sem alterar perfil");
    char broken[] = "profile_hold zero\n0 100 100\nlinha invalida\n";
    ctl_exec(&control, broken, rep, sizeof rep);
    chk(!strncmp(rep, "ERR", 3) && control.pend_prof == NULL, "rejeita perfil malformado por inteiro");
    int quiet = 1;
    for (int i = 0; i < c.block * 4; i++) if (output[i]) quiet = 0;
    chk(quiet, "controles de CSV em monitor RX mantem TX zerado");
    free(silent); free(output); prof_free(control.prof); pthread_mutex_destroy(&control.mx);
    printf("\n%s (%d falha%s)\n", fails ? "SELFTEST FALHOU" : "SELFTEST OK", fails, fails == 1 ? "" : "s");
    return fails ? 1 : 0;
}

int main(int argc, char **argv)
{
    const char *conf __attribute__((unused)) = "relay.conf";
    int cli_rx_only = 0, ncli = 0;
    char *cli_kv[32];
    nco_init();
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--selftest")) return selftest();
        if (!strcmp(argv[i], "-c") && i + 1 < argc) conf = argv[++i];
        else if (!strcmp(argv[i], "--rx-only")) cli_rx_only = 1;
        else if (!strcmp(argv[i], "-s") && i + 1 < argc) { if (ncli < 32) cli_kv[ncli++] = argv[++i]; }
        else { fprintf(stderr, "uso: %s [-c relay.conf] | --selftest\n", argv[0]); return 2; }
    }
#ifdef NO_IIO
    (void)cli_rx_only; (void)cli_kv;
    fprintf(stderr, "compilado sem libiio (NO_IIO): so --selftest esta disponivel\n");
    return 2;
#else
    cfg_t c;
    cfg_defaults(&c);
    if (cfg_load(&c, conf)) return 1;
    for (int i = 0; i < ncli; i++) {
        char *eq = strchr(cli_kv[i], '=');
        if (!eq) continue;
        *eq = 0;
        if (cfg_set(&c, cli_kv[i], eq + 1)) fprintf(stderr, "-s: chave desconhecida '%s'\n", cli_kv[i]);
    }
    if (cli_rx_only) c.rx_only = 1;
    if (cfg_check(&c)) return 1;

    double toa = lora_toa(c.sf, c.bw_hz, c.cr, c.payload_len, c.preamble, 1);
    printf("pluto_relay: %s  %.3f MHz  fs=%.0f  SF%d/%d kHz  ToA(dados %d B)=%.1f ms  bloco=%.3f ms\n",
           c.uri, c.center_hz / 1e6, c.fs, c.sf, c.bw_hz / 1000, c.payload_len, toa * 1e3, c.block / c.fs * 1e3);
    if (c.rx_only) printf("MODO SO RECEPCAO: nenhum TX habilitado\n");
    printf("RX%d->TX%d uplink (antena) | RX%d->TX%d downlink (cabo E77)\n",
           c.up_rx + 1, c.up_tx + 1, c.dn_rx + 1, c.dn_tx + 1);

    signal(SIGINT, on_sig); signal(SIGTERM, on_sig);
    hw_t h;
    if (hw_open(&h, &c)) { hw_close(&h); return 1; }

    relay_t *r = malloc(sizeof *r);
    relay_init(r, &c);
    pthread_t th;
    pthread_create(&th, NULL, ctl_thread, r);
#ifdef __linux__
    mlockall(MCL_CURRENT | MCL_FUTURE);
    struct sched_param sp = { .sched_priority = 50 };
    if (sched_setscheduler(0, SCHED_FIFO, &sp)) fprintf(stderr, "aviso: sem SCHED_FIFO (%s)\n", strerror(errno));
#endif

    io_t io = { &h, hw_rx, hw_tx, hw_prime };
    int run_result = relay_run(r, &io);
    printf("encerrando: UL=%u JOIN=%u DL=%u timeouts=%u lentos=%u\n", r->n_ul, r->n_join, r->n_dl, r->n_dl_timeout, r->n_slow);
    printf("IO: rx_err=%u tx_err=%u atrasos=%u rx_max=%.3fms tx_max=%.3fms ciclo_max=%.3fms jitter_max=%.3fms\n",
           r->n_rx_errors, r->n_tx_errors, r->n_late, r->rx_ms_max, r->tx_ms_max, r->cycle_ms_max, r->jitter_ms_max);
    hw_close(&h);
    return run_result ? 1 : 0;
#endif
}
