#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "constants.h"

static const double EXP_C[] = {EXP_C2, EXP_C3, EXP_C4, EXP_C5};
static const double SIN_S[] = {SIN_S1, SIN_S2, SIN_S3, SIN_S4, SIN_S5, SIN_S6};
static const double COS_C[] = {COS_C1, COS_C2, COS_C3, COS_C4, COS_C5, COS_C6};
static const double ATAN_SMALL[] = {ATAN_S1, ATAN_S2, ATAN_S3, ATAN_S4, ATAN_S5, ATAN_S6, ATAN_S7, 0.0};
static const double ATAN_D[] = {ATAN_D1, ATAN_D2, ATAN_D3};
static const double LOG_C[] = {LOG_C2, LOG_C3, LOG_C4, LOG_C5, LOG_C6};
static const double LOG_LN2HI = LOG_LN2_HI, LOG_LN2LO = LOG_LN2_LO;
static const uint64_t LOG_OFF = 0x3fe5f00000000000ULL;
#define LOG_T LOG_TABLE

static inline uint64_t bits(double x) { uint64_t u; memcpy(&u, &x, 8); return u; }
static inline double from_bits(uint64_t u) { double x; memcpy(&x, &u, 8); return x; }
static const double SHIFT = 0x1.8p52;



#define TABLE_EXP(NAME, N, LOG2N, C, T, INV, HI, LO) \
__attribute__((noinline)) double NAME(double x) { \
    uint64_t top = (bits(x) >> 52) & 0x7ff; \
    if (top - 0x3c9 >= 0x408 - 0x3c9) return exp(x); \
    double kd = x * INV + SHIFT; \
    uint64_t ki = bits(kd); \
    kd -= SHIFT; \
    double r = (x - kd * HI) - kd * LO; \
    uint64_t j = ki & (N - 1); \
    int64_t m = ((int64_t)(ki << 12)) >> (12 + LOG2N); \
    double r2 = r * r; \
    double p = r + r2 * ((C[0] + r * C[1]) + r2 * (C[2] + r * C[3])); \
    double th = T[2 * j], tl = T[2 * j + 1]; \
    double y = th + (tl + th * p); \
    return y * from_bits((uint64_t)(m + 1023) << 52); \
}
TABLE_EXP(exp_t, 128, 7, EXP_C, EXP_TABLE, EXP_INV, EXP_L_HI, EXP_L_LO)

__attribute__((noinline)) double log_t(double x) {
    uint64_t ix = bits(x);
    if (ix - 0x0010000000000000ULL >= 0x7ff0000000000000ULL - 0x0010000000000000ULL) return log(x);
    uint64_t tmp = ix - LOG_OFF;
    uint64_t i = (tmp >> 45) & 127;
    int64_t k = (int64_t)tmp >> 52;
    uint64_t iz = ix - (tmp & (0xfffULL << 52));
    double z = from_bits(iz);
    double zhi = from_bits((iz + 0x80000ULL) & ~0xfffffULL);
    double zlo = z - zhi;
    const double *t = LOG_T + 3 * i;
    double invc = t[0], lchi = t[1], lclo = t[2];
    double rhi = zhi * invc - 1.0;
    double rlo = zlo * invc;
    double r = rhi + rlo;
    double kd = (double)k;
    double w = kd * LOG_LN2HI + lchi;
    double hi = w + rhi;
    double e = (w - hi) + rhi;
    double r2 = r * r;
    const double *c = LOG_C;
    double q = (c[0] + r * c[1]) + r2 * ((c[2] + r * c[3]) + r2 * c[4]);
    double p = r2 * (-0.5 + r * q);
    double s = hi + rlo;
    double e2 = (hi - s) + rlo;
    double lo = (((e + e2) + kd * LOG_LN2LO) + lclo) + p;
    return s + lo;
}


typedef unsigned __int128 u128;

typedef struct { double hi, lo; int q; } Reduced;

static void split(double a, double *h, double *l) {
    double hh = from_bits(bits(a) & ~0x7ffffffULL);
    *h = hh;
    *l = a - hh;
}

static void two_product(double a, double b, double *p, double *e) {
    double ah, al, bh, bl;
    *p = a * b;
    split(a, &ah, &al);
    split(b, &bh, &bl);
    *e = ((ah * bh - *p) + ah * bl + al * bh) + al * bl;
}

static uint64_t window_word(int bit) {
    int w = bit / 64, s = bit % 64;
    uint64_t a = w < 20 ? TWO_OVER_PI_WORDS[w] : 0;
    uint64_t b = w + 1 < 20 ? TWO_OVER_PI_WORDS[w + 1] : 0;
    return s == 0 ? a : (a << s) | (b >> (64 - s));
}

__attribute__((noinline)) static Reduced payne_hanek(double x) {
    uint64_t ix = bits(x) & ~(1ULL << 63);
    int ex = (int)(ix >> 52);
    uint64_t m = (ix & ((1ULL << 52) - 1)) | (1ULL << 52);
    int e = ex - 1075;
    int s = e - 3 > 0 ? e - 3 : 0;
    uint64_t b2 = window_word(s), b1 = window_word(s + 64), b0 = window_word(s + 128);
    u128 p0 = (u128)m * b0, p1 = (u128)m * b1, p2 = (u128)m * b2;
    uint64_t w0 = (uint64_t)p0;
    u128 t = (p0 >> 64) + (uint64_t)p1;
    uint64_t w1 = (uint64_t)t;
    t = (t >> 64) + (p1 >> 64) + (uint64_t)p2;
    uint64_t w2 = (uint64_t)t;
    uint64_t w3 = (uint64_t)((t >> 64) + (p2 >> 64));
    int pos = 192 - (e - s);
    u128 hi = ((u128)w3 << 64) | w2, lo = ((u128)w1 << 64) | w0;
    int sh = pos - 128;
    u128 frac = sh == 0 ? lo : (lo >> sh) | (hi << (128 - sh));
    int q = (int)((hi >> sh) & 3);
    int negative = 0;
    if (frac >> 127) { frac = ~frac + 1; negative = 1; q += 1; }
    Reduced r;
    if (frac == 0) { r.hi = 0; r.lo = 0; r.q = q & 3; return r; }
    int lz = 0;
    while (!(frac >> 127)) { frac <<= 1; lz++; }
    double d1 = ldexp((double)(uint64_t)(frac >> 75), 75 - 128 - lz);
    double d2 = ldexp((double)(uint64_t)((frac & (((u128)1 << 75) - 1)) >> 11), 11 - 128 - lz);
    double ph, pe;
    two_product(d1, PIO2_HI, &ph, &pe);
    pe += d1 * PIO2_LO + d2 * PIO2_HI;
    double rh = ph + pe;
    double rl = (ph - rh) + pe;
    if (negative) { rh = -rh; rl = -rl; }
    if (x < 0) { rh = -rh; rl = -rl; q = -q; }
    r.hi = rh; r.lo = rl; r.q = q & 3;
    return r;
}

static inline double sin_kernel(double rh, double rl) {
    const double *s = SIN_S;
    double z = rh * rh, z2 = z * z;
    double p = (s[0] + z * s[1]) + z2 * ((s[2] + z * s[3]) + z2 * (s[4] + z * s[5]));
    double v = rh * z;
    return rh + (v * p + rl * (1.0 - 0.5 * z));
}

static inline double cos_kernel(double rh, double rl) {
    const double *c = COS_C;
    double z = rh * rh, z2 = z * z;
    double p = (c[0] + z * c[1]) + z2 * ((c[2] + z * c[3]) + z2 * (c[4] + z * c[5]));
    double hz = 0.5 * z;
    double w = 1.0 - hz;
    double corr = (1.0 - w) - hz;
    return w + (corr + (z2 * p - rh * rl));
}


__attribute__((noinline)) static double sin_slow(double x, int cosine) {
    uint64_t ax = bits(x) & ~(1ULL << 63);
    if (ax >= 0x7ff0000000000000ULL) return x - x;
    Reduced r = payne_hanek(x);
    int q = r.q + cosine;
    double v = (q & 1) ? cos_kernel(r.hi, r.lo) : sin_kernel(r.hi, r.lo);
    return (q & 2) ? -v : v;
}

static inline double trig_fast(double x, int cosine) {
    uint64_t ax = bits(x) & ~(1ULL << 63);
    if (ax < 0x3e40000000000000ULL) return cosine ? 1.0 : x;
    if (ax >= 0x4120000000000000ULL) return sin_slow(x, cosine);
    double kd = x * TRIG_INV + SHIFT;
    uint64_t ki = bits(kd);
    kd -= SHIFT;
    double t = x - kd * TRIG_P1;
    double c = kd * TRIG_P2;
    double rh = t - c;
    double rl = (t - rh) - c;
    if (fabs(rh) < fabs(kd) * 0x1p-26) return sin_slow(x, cosine);
    int q = (int)ki + cosine;
    double v = (q & 1) ? cos_kernel(rh, rl) : sin_kernel(rh, rl);
    return (q & 2) ? -v : v;
}

__attribute__((noinline)) double sin_t(double x) { return trig_fast(x, 0); }
__attribute__((noinline)) double cos_t(double x) { return trig_fast(x, 1); }


static inline double high_half(double a) { return from_bits(bits(a) & ~0x7ffffffULL); }

static const double OCT_K_HI[4] = {0.0, 0x1.921fb54442d18p0, 0x1.921fb54442d18p1, 0x1.921fb54442d18p0};
static const double OCT_K_LO[4] = {0.0, 0x1.1a62633145c07p-54, 0x1.1a62633145c07p-53, 0x1.1a62633145c07p-54};
static const double OCT_SIGN[4] = {1.0, -1.0, -1.0, 1.0};

__attribute__((noinline)) double atan2_t(double y, double x) {
    uint64_t iy = bits(y), ix = bits(x);
    uint64_t ay = iy & ~(1ULL << 63), ax = ix & ~(1ULL << 63);
    if (ay - 0x0010000000000000ULL >= 0x7fe0000000000000ULL - 0x0010000000000000ULL ||
        ax - 0x0010000000000000ULL >= 0x7fe0000000000000ULL - 0x0010000000000000ULL)
        return atan2(y, x);
    int swap = ay > ax;
    double num = from_bits(swap ? ax : ay), den = from_bits(swap ? ay : ax);
    if ((swap ? ay - ax : ax - ay) >= (60ULL << 52)) return atan2(y, x);
    double inv = 1.0 / den;
    double t = num * inv;
    int j = (int)(t * 64.0 + 0.5);
    double a_hi, a_lo;
    if (j < 8) {
        double th = high_half(t), tl = t - th;
        double dh = high_half(den), dl = den - dh;
        double p = t * den;
        double e = ((th * dh - p) + th * dl + tl * dh) + tl * dl;
        double t_lo = ((num - p) - e) * inv;
        double z = t * t, z2 = z * z, z4 = z2 * z2;
        const double *s = ATAN_SMALL;
        double q = ((s[0] + z * s[1]) + z2 * (s[2] + z * s[3])) + z4 * ((s[4] + z * s[5]) + z2 * (s[6] + z * s[7]));
        a_hi = t;
        a_lo = t_lo + t * z * q;
    } else {
        double c = (double)j * (1.0 / 64.0);
        double dh = high_half(den), dl = den - dh;
        double n = (num - c * dh) - c * dl;
        double dd = den + c * num;
        double d = n / dd;
        double z = d * d;
        const double *q = ATAN_D;
        double poly = d * z * (q[0] + z * (q[1] + z * q[2]));
        a_hi = ATAN_TABLE[2 * j];
        a_lo = ATAN_TABLE[2 * j + 1] + (d + poly);
    }
    int octant = (int)(ix >> 63) * 2 + swap;
    double k_hi = OCT_K_HI[octant], sign = OCT_SIGN[octant];
    double s = k_hi + sign * a_hi;
    double e2 = (k_hi - s) + sign * a_hi;
    double r = s + ((e2 + OCT_K_LO[octant]) + sign * a_lo);
    return (iy >> 63) ? -r : r;
}


static long read_number(void) { char line[64]; if (!fgets(line, sizeof line, stdin)) return 0; return strtol(line, NULL, 10); }

int main(void) {
    long n = read_number(), which = read_number();
    double acc = 0.0;
    for (long i = 0; i < n; i++) {
        double x = (double)(i % 10000) * 0.00123 + 0.001;
        switch (which) {
        case 0: acc = acc + exp_t(x); break;
        case 1: acc = acc + sin_t(x); break;
        case 2: acc = acc + cos_t(x); break;
        case 3: acc = acc + log_t(x); break;
        case 4: acc = acc + atan2_t(x, 1.5); break;
        default: acc = acc + exp_t(x) + sin_t(x) + cos_t(x) + log_t(x) + atan2_t(x, 1.5); break;
        }
    }
    printf("%.17g\n", acc);
    return 0;
}
