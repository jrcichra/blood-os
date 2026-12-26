// The slice of libc that Blood's native runtime expects, on bare metal.
// Blood's compiler has no kernel target yet, so its Linux library is linked
// against this instead. No Linux code or system calls are involved.
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>

extern char __tdata_start[], __tdata_size[], __tls_size[], __kernel_end[];
extern uint32_t kmain(uint32_t magic, uint64_t info, uint64_t heap_bytes);
extern void hw_outb(uint16_t, uint8_t);
extern uint8_t hw_inb(uint16_t);
extern uint64_t hw_ticks(void);

// ---- memory and strings ------------------------------------------------------
void *memcpy(void *d, const void *s, size_t n) {
  void *r = d; __asm__ volatile("rep movsb" : "+D"(d), "+S"(s), "+c"(n) :: "memory"); return r;
}
void *memset(void *d, int c, size_t n) {
  void *r = d; __asm__ volatile("rep stosb" : "+D"(d), "+c"(n) : "a"(c) : "memory"); return r;
}
void *memmove(void *d, const void *s, size_t n) {
  if ((uintptr_t)d - (uintptr_t)s >= n) return memcpy(d, s, n);
  char *a = d; const char *b = s;
  while (n--) { a[n] = b[n]; __asm__ volatile("" ::: "memory"); }
  return d;
}
int memcmp(const void *x, const void *y, size_t n) {
  const uint8_t *a = x, *b = y;
  for (; n--; a++, b++) if (*a != *b) return *a - *b;
  return 0;
}
int bcmp(const void *a, const void *b, size_t n) { return memcmp(a, b, n); }
size_t strlen(const char *s) { size_t n = 0; while (s[n]) n++; return n; }

// ---- panic output: serial and the top of the VGA screen, no dependencies --------
static uint16_t *vga_at = (uint16_t *)0xB8000;
static void put(char c) {
  for (int i = 0; i < 100000 && !(hw_inb(0x3FD) & 0x20); i++) {}
  hw_outb(0x3F8, c);
  if (c == '\n') vga_at += 80 - (vga_at - (uint16_t *)0xB8000) % 80;
  else *vga_at++ = 0x4F00 | (uint8_t)c;
  if (vga_at >= (uint16_t *)0xB8000 + 80 * 25) vga_at = (uint16_t *)0xB8000;
}
static void halt(void) { for (;;) __asm__ volatile("cli; hlt"); }
static void die(const char *why) {
  for (const char *p = "\nKERNEL PANIC: "; *p; p++) put(*p);
  while (*why) put(*why++);
  put('\n'); halt();
}

// ---- out-of-memory note: the runtime traps on a failed allocation, and the
// message says why before it does. Put on the screen and the serial line, never fatal.
static void putn(size_t v) {
  char t[24]; int i = 0;
  do t[i++] = (char)('0' + v % 10); while (v /= 10);
  while (i) put(t[--i]);
}
static void putx(size_t v) {
  char t[20]; int i = 0;
  if (!v) { put('0'); return; }
  while (v) { int d = v & 15; t[i++] = (char)(d < 10 ? '0' + d : 'a' + d - 10); v >>= 4; }
  while (i) put(t[--i]);
}
static void oom_note(size_t n, void *ra, void *ra1, void *ra2, void *ra3) {
  static int notes;
  if (notes >= 8) return;
  notes++;
  for (const char *p = "\nout of memory: wanted "; *p; p++) put(*p);
  putn(n);
  for (const char *p = " bytes at "; *p; p++) put(*p);
  putx((size_t)(uintptr_t)ra);
  for (const char *p = " caller "; *p; p++) put(*p);
  putx((size_t)(uintptr_t)ra1);
  for (const char *p = " caller2 "; *p; p++) put(*p);
  putx((size_t)(uintptr_t)ra2);
  for (const char *p = " caller3 "; *p; p++) put(*p);
  putx((size_t)(uintptr_t)ra3);
  put('\n');
}

// ---- allocator: one address-ordered free list with coalescing --------------------
// First fit, O(free blocks). Fine at this scale.
typedef struct block { size_t size; struct block *next; } block; // size includes header
static block *freelist;
static size_t heap_total, heap_free;
// What the `mem` command reports: the most bytes ever in use and the blocks
// handed out right now.
static size_t heap_peak, heap_live;
// ---- the frame pool for programs ------------------------------------------
// A stretch of the heap, carved off the front at start and left to Blood's
// frame allocator: programs map their pages out of it and nothing else does.
static void *pool_at; static size_t pool_len;
void hw_pool_init(size_t want) {
  pool_at = 0; pool_len = 0;
  size_t keep = 8 << 20;                       // the heap itself still needs room
  if (heap_free < keep + (16 << 20)) return;   // a small machine gets a small pool
  size_t old = freelist->size;
  block *after = freelist->next;
  size_t take = want;
  if (take > old - keep) take = old - keep;
  take &= ~(size_t)4095;
  if (old - take < 32) take = (old - 48) & ~(size_t)4095;
  if (take == 0) return;
  pool_at = freelist;
  freelist = (block *)((char *)freelist + take);
  freelist->size = old - take;
  // Said here, never left to the memory: it is zero after a cold start only,
  // and after a warm restart the last run's bytes would stand as the next block.
  freelist->next = after;
  heap_free -= take;
  heap_total -= take;
  pool_len = take;
}
uint64_t hw_pool_addr(void) { return (uint64_t)(uintptr_t)pool_at; }
uint64_t hw_pool_size(void) { return pool_len; }
uint64_t hw_heap_free(void) { return heap_free; }
// The largest single free block: a request bigger than this cannot be served
// even when the sum of the free bytes would fit, because the free list is
// first fit and never moves a block.
extern uint64_t entry_tsc;

uint64_t hw_entry_tsc(void) { return entry_tsc; }

uint64_t hw_heap_max(void) {
  size_t best = 0;
  for (block *b = freelist; b; b = b->next) if (b->size > best) best = b->size;
  return best;
}
uint64_t hw_heap_total(void) { return heap_total; }
uint64_t hw_heap_peak(void) { return heap_peak; }
uint64_t hw_heap_live(void) { return heap_live; }

uint64_t hw_free_blocks(void) {
  uint64_t n = 0;
  for (block *b = freelist; b; b = b->next) n++;
  return n;
}
void *malloc(size_t);
void free(void *);
uint64_t hw_alloc_probe(void) {
  unsigned long long t0 = __rdtsc();
  for (int i = 0; i < 1000; i++) { void *p = malloc(64); free(p); }
  unsigned long long t1 = __rdtsc();
  return t1 - t0;
}

static void *take(size_t n, size_t align) {
  if (n > heap_total) { oom_note(n, __builtin_return_address(0), __builtin_return_address(1), __builtin_return_address(2), __builtin_return_address(3)); return 0; }
  size_t need = ((n ? n : 1) + 15) / 16 * 16 + 16;
  for (block **pp = &freelist; *pp; pp = &(*pp)->next) {
    block *b = *pp;
    uintptr_t start = (uintptr_t)b + 16, at = (start + align - 1) & ~(uintptr_t)(align - 1);
    size_t skip = at - start;                       // a multiple of 16
    if (b->size < skip + need) continue;
    if (skip) {                                     // keep the front as a free block
      block *c = (block *)(at - 16);
      c->size = b->size - skip; c->next = b->next;
      b->size = skip; b->next = c; pp = &b->next; b = c;
    }
    if (b->size - need >= 32) {
      block *rest = (block *)((char *)b + need);
      rest->size = b->size - need; rest->next = b->next;
      b->size = need; *pp = rest;
    } else *pp = b->next;
    heap_free -= b->size;
    size_t used = heap_total - heap_free;
    if (used > heap_peak) heap_peak = used;
    heap_live++;
    return (char *)b + 16;
  }
  oom_note(n, __builtin_return_address(0), __builtin_return_address(1), __builtin_return_address(2), __builtin_return_address(3));
  return 0;
}
void free(void *p) {
  if (!p) return;
  block *b = (block *)((char *)p - 16), *prev = 0, *n = freelist;
  heap_free += b->size;
  heap_live--;
  while (n && n < b) { prev = n; n = n->next; }
  if (n && (char *)b + b->size == (char *)n) { b->size += n->size; n = n->next; }
  b->next = n;
  if (prev && (char *)prev + prev->size == (char *)b) { prev->size += b->size; prev->next = b->next; }
  else if (prev) prev->next = b;
  else freelist = b;
}
void *malloc(size_t n) { return take(n, 16); }
void *calloc(size_t a, size_t b) {
  size_t n; if (__builtin_mul_overflow(a, b, &n)) return 0;
  void *p = malloc(n); if (p) memset(p, 0, n); return p;
}
void *realloc(void *p, size_t n) {
  if (!p) return malloc(n);
  size_t old = ((block *)((char *)p - 16))->size - 16;
  if (old >= n) return p;
  void *q = malloc(n); if (q) { memcpy(q, p, old); free(p); } return q;
}
int posix_memalign(void **out, size_t align, size_t n) {
  if (align < 16) align = 16;
  void *p = take(n, align); if (!p) return 12; *out = p; return 0;
}
void *mmap(void *a, size_t n, int prot, int flags, int fd, long off) {
  (void)a; (void)prot; (void)flags; (void)off;
  void *p = fd >= 0 ? 0 : take((n + 4095) & ~4095UL, 4096);
  if (!p) return (void *)-1;
  return memset(p, 0, n);
}
// A caller may trim an over-aligned mapping, so only a whole mapping is returned.
int munmap(void *p, size_t n) {
  block *b = (block *)((char *)p - 16);
  if (b->size == ((n + 4095) & ~4095UL) + 16) free(p);
  return 0;
}
int mprotect(void *p, size_t n, int f) { (void)p; (void)n; (void)f; return 0; }
int madvise(void *p, size_t n, int f) { (void)p; (void)n; (void)f; return 0; }

// ---- output: only the runtime's own trap messages come this way ------------------
long write(int fd, const void *p, size_t n) {
  (void)fd; for (size_t i = 0; i < n; i++) put(((const char *)p)[i]); return n;
}
int putchar(int c) { put(c); return c; }
int fflush(void *f) { (void)f; return 0; }
static int fmt(char *out, size_t cap, const char *f, va_list ap) {
  size_t n = 0;
#define OUT(ch) do { char c_ = (ch); if (n + 1 < cap) out[n] = c_; n++; } while (0)
  for (; *f; f++) {
    if (*f != '%') { OUT(*f); continue; }
    int lng = 0, prec = -1; f++;
    while (*f == '0' || *f == '-' || (*f >= '1' && *f <= '9')) f++;
    if (*f == '.') { f++; if (*f == '*') { prec = va_arg(ap, int); f++; } else { prec = 0; while (*f >= '0' && *f <= '9') prec = prec * 10 + *f++ - '0'; } }
    while (*f == 'l' || *f == 'z' || *f == 'h') { lng |= *f != 'h'; f++; }
    if (*f == 's') { const char *s = va_arg(ap, const char *); if (!s) s = "(null)"; while (*s && prec--) OUT(*s++); }
    else if (*f == 'c') OUT(va_arg(ap, int));
    else if (*f == '%') OUT('%');
    else if (*f) {
      int hex = *f == 'x' || *f == 'p', sg = *f == 'd' || *f == 'i';
      uint64_t v = (lng || *f == 'p') ? va_arg(ap, uint64_t) : sg ? (uint64_t)(int64_t)va_arg(ap, int) : va_arg(ap, unsigned);
      if (sg && (int64_t)v < 0) { OUT('-'); v = -v; }
      char t[24]; int i = 0; do t[i++] = "0123456789abcdef"[v % (hex ? 16 : 10)]; while (v /= hex ? 16 : 10);
      while (i) OUT(t[--i]);
    } else break;
  }
  if (cap) out[n < cap ? n : cap - 1] = 0;
  return n;
}
int snprintf(char *o, size_t c, const char *f, ...) { va_list a; va_start(a, f); int n = fmt(o, c, f, a); va_end(a); return n; }
static int emit(const char *f, va_list a) { char b[512]; int n = fmt(b, sizeof b, f, a); write(2, b, strlen(b)); return n; }
int printf(const char *f, ...) { va_list a; va_start(a, f); int n = emit(f, a); va_end(a); return n; }
int dprintf(int fd, const char *f, ...) { (void)fd; va_list a; va_start(a, f); int n = emit(f, a); va_end(a); return n; }

// ---- one CPU, one thread, no processes, no files ----------------------------------
static int err; char **environ = (char *[]){0};
int *__errno_location(void) { return &err; }
static long nope(void) { err = 38; return -1; } // ENOSYS
int atexit(void (*f)(void)) { (void)f; return 0; }
int close(int fd) { (void)fd; return nope(); }
int open(const char *p, int f, ...) { (void)p; (void)f; return nope(); }
long read(int fd, void *p, size_t n) { (void)fd; (void)p; (void)n; return nope(); }
int fcntl(int fd, int c, ...) { (void)fd; (void)c; return nope(); }
int fstat(int fd, void *s) { (void)fd; (void)s; return nope(); }
long syscall(long n, ...) { (void)n; return nope(); }
void *dlsym(void *h, const char *s) { (void)h; (void)s; return 0; }
unsigned long getauxval(unsigned long t) { return t == 6 ? 4096 : 0; }
int getpagesize(void) { return 4096; }
int getpid(void) { return 1; }
int getppid(void) { return 0; }
int sched_yield(void) { return 0; }
int sigprocmask(int h, const void *s, void *o) { (void)h; (void)s; if (o) memset(o, 0, 128); return 0; }
int raise(int s) { (void)s; die("raise"); return 0; }
void _exit(int c) { (void)c; die("the kernel exited"); __builtin_unreachable(); }
unsigned long pthread_self(void) { return 1; }
int pthread_atfork(void (*a)(void), void (*b)(void), void (*c)(void)) { (void)a; (void)b; (void)c; return 0; }
int pthread_key_create(unsigned *k, void (*d)(void *)) { static unsigned next; (void)d; *k = next++; return 0; }
int pthread_setspecific(unsigned k, const void *v) { (void)k; (void)v; return 0; }
int clock_gettime(int id, long ts[2]) {
  (void)id; uint64_t t = hw_ticks(); ts[0] = t / 1000; ts[1] = t % 1000 * 1000000; return 0;   // a tick is a millisecond
}

// ---- libm bits the engine reaches for --------------------------------------
// The engine's float helpers (js_fmod, pow) call trunc; there is no libm here,
// so the integer part comes out of the exponent and the mantissa: for an
// exponent of e the integer part stands at the top (e - 1023) mantissa bits
// and every bit under it is fraction.
double trunc(double x) {
  union { uint64_t u; double d; } v;
  v.d = x;
  uint64_t sign = v.u >> 63;
  uint64_t e = (v.u >> 52) & 0x7FF;
  if (e >= 1075) { return x; }               // no fraction bits, infinite, or not a number
  if (e < 0x3FF) { v.u = sign << 63; return v.d; }  // |x| under 1: +-0
  uint64_t bits = 1075 - e;                  // fraction bits to clear
  if (bits > 52) { bits = 52; }
  v.u &= (v.u >> bits) << bits;
  return v.d;
}

double floor(double x) {
  double t = trunc(x);
  return (x < 0.0 && t != x) ? t - 1.0 : t;
}

double ceil(double x) {
  double t = trunc(x);
  return (x > 0.0 && t != x) ? t + 1.0 : t;
}

// ---- entry from boot.S --------------------------------------------------------------
void shim_start(uint32_t magic, uint32_t *info) {
  // Multiboot: bit 0 of flags says mem_upper (KiB above 1 MiB) is valid.
  uint64_t top = 0x100000 + (magic == 0x2BADB002 && (info[0] & 1) ? (uint64_t)info[2] * 1024 : 15 << 20);
  uintptr_t tls = (uintptr_t)__kernel_end, size = (uintptr_t)__tls_size, tp = tls + size;
  memset((void *)tls, 0, size + 4096);
  memcpy((void *)tls, __tdata_start, (size_t)__tdata_size);
  *(uintptr_t *)tp = tp;
  *(uint64_t *)(tp + 0x28) = 0x5bd1e995a7c3f00dULL; // stack-protector slot
  __asm__ volatile("wrmsr" :: "c"(0xC0000100), "a"((uint32_t)tp), "d"((uint32_t)(tp >> 32)));
  uintptr_t heap = (tp + 4096 + 4095) & ~4095UL;
  if (top < heap + (4 << 20)) die("not enough memory (give QEMU at least 32M)");
#ifdef MEM_FILL_A5
  // The debug start: every free byte stands at 0xA5 before the heap is set
  // up, so a read of memory nobody set shows up as the pattern instead of
  // passing by luck. session, quick, warmstart and progwin must pass with
  // it on; a plain build leaves it out.
  for (char *p = (char *)heap; p < (char *)top; p++) *p = (char)0xA5;
#endif
  freelist = (block *)heap;
  // The warm-start counter stands in two bytes of low RAM at 0x2000 and
  // 0x2001, far from the BIOS scratch and the loader's own tables, that the
  // warm-reset probe shows the BIOS leaves alone. The kernel is up, so the
  // count is done: clear it and its check byte, and the next start begins
  // counting from nothing.
  *(volatile uint8_t *)0x2000 = 0;
  *(volatile uint8_t *)0x2001 = 0;
  freelist->size = heap_total = heap_free = (top - heap) & ~15UL;
  freelist->next = 0;
  kmain(magic, (uint64_t)(uintptr_t)info, heap_total);
  // A trap in the kernel (an overflow, an index out of range) unwinds out of
  // kmain, which never returns by itself: the runtime keeps the reason here.
  extern __thread char __blood_export_err[1024];
  die(__blood_export_err[0] ? __blood_export_err : "kmain returned");
}
