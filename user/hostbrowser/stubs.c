/* The host stand-in's machine side: the hw_* symbols the kernel code refers
 * to, answered here so a program rides the browser without the kernel, and
 * one door of its own, host_http: a GET over the host's sockets.
 *
 * Run from the repository root: the font and brotli blobs are read from
 * vendor/ the first time they are asked for, as the library's host build
 * reads vendor/fonts/sans-regular.ttf. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <errno.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <netdb.h>
#include <arpa/inet.h>
#include <sys/mman.h>

/* The machine's screen stands at 0xb8000 on the machine; the host has no
 * VGA, so a stand-in page stands there at load: the page's console lines
 * ride the screen's serial mirror, and the cells they write are scratch. */
__attribute__((constructor)) static void map_screen_page(void) {
    mmap((void *)0xB8000, 4096, PROT_READ | PROT_WRITE,
         MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0);
}

static void no_device(void) {
    fprintf(stderr, "browser(host): a device access reached the stand-in\n");
    abort();
}
/* ---- the blobs: read from vendor/ once, kept for the run ---- */

static unsigned char *blob_of(const char *path, size_t *len) {
    FILE *f = fopen(path, "rb");
    if (!f) { fprintf(stderr, "browser(host): cannot open %s\n", path); abort(); }
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    unsigned char *b = (unsigned char *)malloc((size_t)n);
    if (!b || fread(b, 1, (size_t)n, f) != (size_t)n) { fprintf(stderr, "browser(host): cannot read %s\n", path); abort(); }
    fclose(f);
    *len = (size_t)n;
    return b;
}

static unsigned char *g_fonts; static size_t g_fonts_n;
static unsigned char *g_bdict; static size_t g_bdict_n;
static unsigned char *g_btrans; static size_t g_btrans_n;
static unsigned char *g_prelude; static size_t g_prelude_n;

static void load_fonts(void) { if (!g_fonts) g_fonts = blob_of("vendor/fonts/bloodos-fonts.bin", &g_fonts_n); }
static void load_bdict(void) { if (!g_bdict) g_bdict = blob_of("vendor/brotli/brotli-dict.bin", &g_bdict_n); }
static void load_btrans(void) { if (!g_btrans) g_btrans = blob_of("vendor/brotli/brotli-trans.bin", &g_btrans_n); }
static void load_prelude(void) { if (!g_prelude) g_prelude = blob_of("kernel/web/prelude.js", &g_prelude_n); }

uint64_t hw_font_blob(void) { load_fonts(); return (uint64_t)(uintptr_t)g_fonts; }
uint64_t hw_font_blob_end(void) { load_fonts(); return (uint64_t)(uintptr_t)g_fonts + g_fonts_n; }
uint64_t hw_br_dict(void) { load_bdict(); return (uint64_t)(uintptr_t)g_bdict; }
uint64_t hw_br_dict_end(void) { load_bdict(); return (uint64_t)(uintptr_t)g_bdict + g_bdict_n; }
uint64_t hw_br_trans(void) { load_btrans(); return (uint64_t)(uintptr_t)g_btrans; }
uint64_t hw_br_trans_end(void) { load_btrans(); return (uint64_t)(uintptr_t)g_btrans + g_btrans_n; }

/* the web prelude: the same file the kernel incbins, read once like the fonts */
uint64_t hw_web_prelude(void) { load_prelude(); return (uint64_t)(uintptr_t)g_prelude; }
uint64_t hw_web_prelude_end(void) { load_prelude(); return (uint64_t)(uintptr_t)g_prelude + g_prelude_n; }

/* ---- the clock, the heap and the rest ---- */

static uint64_t boot_ns(void) {
    static uint64_t base = 0;
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    uint64_t now = (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec;
    if (!base) base = now;
    return now - base;
}

uint64_t hw_tsc(void) { return boot_ns() / 2; }          /* a plausible rate */
uint64_t hw_ticks(void) { return boot_ns() / 10000000ull; } /* 100 Hz, as HZ says */
void hw_wait(void) { struct timespec ts = { 0, 2000000 }; nanosleep(&ts, 0); }
void hw_sleep(uint64_t ms) { struct timespec ts = { (time_t)(ms / 1000), (long)(ms % 1000) * 1000000 }; nanosleep(&ts, 0); }

uint64_t hw_heap_free(void) { return 64ull << 20; }
uint64_t hw_heap_max(void) { return 64ull << 20; }
uint64_t hw_heap_total(void) { return 64ull << 20; }
uint64_t hw_heap_peak(void) { return 8ull << 20; }
uint64_t hw_heap_live(void) { return 8ull << 20; }
uint64_t hw_stack_used(void) { return 0; }
uint64_t hw_stack_peak(void) { return 0; }
void hw_stack_reset(void) {}

int32_t hw_key(void) { return 0; }
int32_t hw_mouse(void) { return 0; }
uint32_t hw_cpuid(uint32_t leaf, uint32_t reg) { (void)leaf; (void)reg; return 0; }
uint32_t hw_rdrand(void) { return 0; }
uint64_t hw_rdrand_out(void) { return 0; }
uint64_t hw_vector(uint32_t n) { (void)n; return 0; }
void hw_idt_load(uint64_t t) { (void)t; }

/* COM1 stands to the host's own output: the page's console lines ride it, and
 * the line status always reads ready. Every other device access aborts. */

#define COM1 0x3F8
#define COM1_LSR 0x3FD

void hw_outb(uint16_t p, uint8_t v) { if (p == COM1) { fputc(v, stdout); return; } if (p == 0x3D4 || p == 0x3D5) return; no_device(); }
uint8_t hw_inb(uint16_t p) { if (p == COM1_LSR) return 0x20; no_device(); return 0; }
void hw_outw(uint16_t p, uint16_t v) { (void)p; (void)v; no_device(); }
uint16_t hw_inw(uint16_t p) { (void)p; no_device(); return 0; }
void hw_outl(uint16_t p, uint32_t v) { (void)p; (void)v; no_device(); }
uint32_t hw_inl(uint16_t p) { (void)p; no_device(); return 0; }
void hw_outsl(uint16_t p, const unsigned char *from, uint64_t dwords) { (void)p; (void)from; (void)dwords; no_device(); }
void hw_insl(uint16_t p, unsigned char *to, uint64_t dwords) { (void)p; (void)to; (void)dwords; no_device(); }
uint32_t hw_load(uint64_t at) {
  /* the prelude stands readable as memory; every other address is a device.
   * The prelude's byte tail reads a word that stands past the blob's last
   * byte: the read gives only the bytes the blob holds */
  if (g_prelude && at >= (uint64_t)(uintptr_t)g_prelude && at < (uint64_t)(uintptr_t)g_prelude + g_prelude_n) {
    uint32_t w = 0;
    unsigned long left = (unsigned long)((uint64_t)(uintptr_t)g_prelude + g_prelude_n - at);
    if (left > 4) left = 4;
    const unsigned char *src = (const unsigned char *)(uintptr_t)at;
    unsigned char *dst = (unsigned char *)&w;
    for (unsigned long i = 0; i < left; i++) dst[i] = src[i];
    return w;
  }
  no_device();
  return 0;
}
void hw_store(uint64_t at, uint32_t v) { (void)at; (void)v; no_device(); }
void hw_copy(uint64_t to, const uint32_t *from) { (void)to; (void)from; no_device(); }

/* ---- host_http: one GET over the host's sockets ----
 *
 * host_http(url, ulen, buf, cap, hdr, hcap) -> int64
 *   status << 48 | body length on success, a negative errno on failure.
 *   The header block, NUL-terminated, goes to hdr; the body to buf.
 *   HTTP only: https is refused here, and redirects are followed by the
 *   program, which has the URL helpers. */

static int read_all(int fd, unsigned char *buf, size_t cap, size_t *got) {
    size_t n = 0;
    for (;;) {
        ssize_t r = recv(fd, buf + n, cap - n, 0);
        if (r == 0) break;
        if (r < 0) { if (errno == EINTR) continue; return -1; }
        n += (size_t)r;
        if (n + 1 >= cap) break;
    }
    *got = n;
    return 0;
}

int64_t host_http(const char *url, size_t ulen, unsigned char *buf, size_t cap,
                  unsigned char *hdr, size_t hcap) {
    /* parse http://host[:port]/path */
    if (ulen < 8 || memcmp(url, "http://", 7) != 0) return -EINVAL;
    const char *p = url + 7;
    const char *end = url + ulen;
    const char *slash = strchr(p, '/');
    const char *host_end = slash ? slash : end;
    char host[256];
    size_t hl = (size_t)(host_end - p);
    if (hl == 0 || hl >= sizeof(host)) return -EINVAL;
    memcpy(host, p, hl);
    host[hl] = 0;
    uint16_t port = 80;
    char *colon = strchr(host, ':');
    if (colon) {
        *colon = 0;
        int v = atoi(colon + 1);
        if (v <= 0 || v > 65535) return -EINVAL;
        port = (uint16_t)v;
    }
    char path[1024];
    if (slash) {
        size_t pl = (size_t)(end - slash);
        if (pl >= sizeof(path)) return -EINVAL;
        memcpy(path, slash, pl);
        path[pl] = 0;
    } else {
        strcpy(path, "/");
    }

    struct sockaddr_in sa;
    memset(&sa, 0, sizeof(sa));
    sa.sin_family = AF_INET;
    sa.sin_port = htons(port);
    if (inet_pton(AF_INET, host, &sa.sin_addr) != 1) {
        struct hostent *he = gethostbyname(host);
        if (!he || he->h_addrtype != AF_INET) return -EHOSTUNREACH;
        memcpy(&sa.sin_addr, he->h_addr_list[0], 4);
    }
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return -errno;
    struct timeval tv = { 10, 0 };
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
    if (connect(fd, (struct sockaddr *)&sa, sizeof(sa)) != 0) { int e = errno; close(fd); return -e; }

    char req[2048];
    int rn = snprintf(req, sizeof(req),
        "GET %s HTTP/1.0\r\nHost: %s\r\nAccept-Encoding: identity\r\nConnection: close\r\nUser-Agent: bloodos-browser-host\r\n\r\n",
        path, host);
    if (rn <= 0 || (size_t)rn >= sizeof(req)) { close(fd); return -EINVAL; }
    size_t sent = 0;
    while (sent < (size_t)rn) {
        ssize_t w = write(fd, req + sent, (size_t)rn - sent);
        if (w <= 0) { int e = errno; close(fd); return -e; }
        sent += (size_t)w;
    }

    /* read the whole answer; HTTP/1.0 with Connection: close ends at EOF */
    unsigned char *raw = (unsigned char *)malloc(cap + 1);
    if (!raw) { close(fd); return -ENOMEM; }
    size_t got = 0;
    if (read_all(fd, raw, cap, &got) != 0) { int e = errno; free(raw); close(fd); return -e; }
    close(fd);
    raw[got] = 0;

    /* split head from body */
    size_t i = 0;
    int head_end = 0;
    while (i + 3 < got) {
        if (raw[i] == '\r' && raw[i + 1] == '\n' && raw[i + 2] == '\r' && raw[i + 3] == '\n') { head_end = 1; break; }
        i++;
    }
    if (!head_end) { free(raw); return -EIO; }
    size_t head_len = i;                 /* up to but not including the blank line */
    size_t body_off = i + 4;

    int status = 0;
    if (sscanf((char *)raw, "HTTP/%*d.%*d %d", &status) != 1) { free(raw); return -EIO; }

    /* chunked, if the server ignored our HTTP/1.0 and chose it anyway */
    int chunked = 0;
    for (size_t k = 0; k + 7 < head_len; k++) {
        if (strncasecmp((char *)raw + k, "Transfer-Encoding:", 18) == 0) {
            for (size_t j = k; j + 7 < head_len; j++)
                if (strncasecmp((char *)raw + j, "chunked", 7) == 0) { chunked = 1; break; }
            break;
        }
    }

    size_t hcopy = head_len < hcap - 1 ? head_len : hcap - 1;
    memcpy(hdr, raw, hcopy);
    hdr[hcopy] = 0;

    size_t blen = got - body_off;
    if (chunked) {
        size_t r = body_off, w = 0;
        while (r < got && w + 1 < cap) {
            /* the hex length line */
            size_t e = r;
            while (e + 1 < got && !(raw[e] == '\r' && raw[e + 1] == '\n')) e++;
            char lenbuf[32];
            size_t ll = e - r;
            if (ll >= sizeof(lenbuf)) break;
            memcpy(lenbuf, raw + r, ll);
            lenbuf[ll] = 0;
            long clen = strtol(lenbuf, 0, 16);
            r = e + 2;
            if (clen <= 0) break;
            if ((size_t)clen > cap - w - 1) clen = (long)(cap - w - 1);
            if (r + (size_t)clen > got) break;
            memcpy(buf + w, raw + r, (size_t)clen);
            w += (size_t)clen;
            r += (size_t)clen + 2; /* skip CRLF */
        }
        blen = w;
    } else {
        if (blen > cap - 1) blen = cap - 1;
        memmove(buf, raw + body_off, blen);
    }
    buf[blen] = 0;
    free(raw);
    return ((int64_t)status << 48) | (int64_t)blen;
}