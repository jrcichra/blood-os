// The slice of libc a program of its own gets: the same shape as boot/shim.c,
// but every allocation and every line of output goes out through a system
// call, and a trap or an abort leaves by exit with a code instead of taking
// the machine with it.
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>

extern char __tdata_start[], __tdata_size[], __tls_size[];
extern uint64_t umain(uint64_t argc, uint64_t argv);

// ---- the way out -----------------------------------------------------------
static long sys(long n, long a0, long a1, long a2, long a3, long a4, long a5) {
  long ret; register long r8 __asm__("r8") = a5;
  __asm__ volatile("int $0x80"
                   : "=a"(ret)
                   : "a"(n), "b"(a0), "c"(a1), "d"(a2), "S"(a3), "D"(a4), "r"(r8)
                   : "memory");
  return ret;
}
static void exit_code(int c) { sys(0, c, 0, 0, 0, 0, 0); for (;;) __asm__ volatile("cli; hlt"); }

static void *take(size_t need, size_t align);
void *memcpy(void *d, const void *s, size_t n);
void *memset(void *d, int c, size_t n);
void *memmove(void *d, const void *s, size_t n);

// ---- the heap: more_heap pages, bump handed out ------------------------------
static uintptr_t cur, end;
static uintptr_t more(uintptr_t n) {
  uintptr_t pages = (n + 4095) / 4096;
  long r = sys(2, (long)pages, 0, 0, 0, 0, 0);
  if (r < 0) return 0;
  end = (uintptr_t)r;
  if (!cur) cur = end - pages * 4096;
  return end;
}
void *malloc(size_t n) {
  size_t need = (n + 15) & ~(size_t)15;
  if (!need) need = 16;
  return take(need, 16);
}
static void *take(size_t need, size_t align) {
  uintptr_t at = (cur + 16 + align - 1) & ~(uintptr_t)(align - 1);
  if (at + need > end) {
    if (!more(16 + need)) return 0;
    at = (cur + 16 + align - 1) & ~(uintptr_t)(align - 1);
  }
  *(size_t *)(at - 16) = need;
  cur = at + need;
  return (void *)at;
}
void free(void *p) { (void)p; }
void *calloc(size_t a, size_t b) {
  size_t n; if (__builtin_mul_overflow(a, b, &n)) return 0;
  void *p = malloc(n); if (p) memset(p, 0, n); return p;
}
void *realloc(void *p, size_t n) {
  if (!p) return malloc(n);
  size_t old = ((size_t *)p)[-1];
  if (old >= n + 16) return p;
  void *q = malloc(n); if (q) { memcpy(q, p, old - 16); } return q;
}
int posix_memalign(void **out, size_t align, size_t n) {
  if (align < 16) align = 16;
  size_t need = (n + 15) & ~(size_t)15;
  if (!need) need = 16;
  void *p = take(need, align); if (!p) return 12; *out = p; return 0;
}
void *mmap(void *a, size_t n, int prot, int flags, int fd, long off) {
  (void)a; (void)prot; (void)flags; (void)off;
  void *p = malloc((n + 4095) & ~4095UL);
  return p ? p : (void *)-1;
}
int munmap(void *p, size_t n) { (void)p; (void)n; return 0; }
int mprotect(void *p, size_t n, int f) { (void)p; (void)n; (void)f; return 0; }
int madvise(void *p, size_t n, int f) { (void)p; (void)n; (void)f; return 0; }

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

// ---- output: one line at a time out through the call --------------------------
long write(int fd, const void *p, size_t n) { return sys(1, fd, (long)p, (long)n, 0, 0, 0); }
int putchar(int c) { char k = (char)c; return (int)write(1, &k, 1); }
int fflush(void *f) { (void)f; return 0; }
static int fmt(char *out, size_t cap, const char *f, va_list ap) {
  size_t n = 0;
#define OUT(ch) do { char c_ = (ch); if (n + 1 < cap) out[n] = c_; n++; } while (0)
  for (; *f; f++) {
    if (*f != '%') { OUT(*f); continue; }
    int lng = 0, prec = -1; f++;
    while (*f == '0' || *f == '-' || (*f >= '1' && *f <= '9')) f++;
    if (*f == '.') { f++; if (*f == '*') { prec = va_arg(ap, int); f++; } else { prec = 0; while (*f >= '0' && *f <= '9') prec = prec * 10 + (*f++ - '0'); } }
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
static int emit(const char *f, va_list a) { char b[512]; int n = fmt(b, sizeof b, f, a); write(1, b, strlen(b)); return n; }
int printf(const char *f, ...) { va_list a; va_start(a, f); int n = emit(f, a); va_end(a); return n; }
int dprintf(int fd, const char *f, ...) { (void)fd; va_list a; va_start(a, f); int n = emit(f, a); va_end(a); return n; }

// ---- the rest of the runtime's little list ------------------------------------
static int err; char **environ = (char *[]){0};
int *__errno_location(void) { return &err; }
static long nope(void) { err = 38; return -1; }
int atexit(void (*f)(void)) { (void)f; return 0; }
int close(int fd) { (void)fd; return 0; }
int open(const char *p, int f, ...) { (void)f; return (int)sys(6, (long)p, (long)strlen(p), 0, 0, 0, 0); }
long read(int fd, void *p, size_t n) { return sys(7, fd, (long)p, (long)n, 0, 0, 0); }
int fcntl(int fd, int c, ...) { (void)fd; (void)c; return 0; }
int fstat(int fd, void *s) { (void)fd; (void)s; return nope(); }
long syscall(long n, ...) { (void)n; return nope(); }
void *dlsym(void *h, const char *s) { (void)h; (void)s; return 0; }
unsigned long getauxval(unsigned long t) { return t == 6 ? 4096 : 0; }
int getpagesize(void) { return 4096; }
int getpid(void) { return 1; }
int getppid(void) { return 0; }
int sched_yield(void) { sys(4, 0, 0, 0, 0, 0, 0); return 0; }
int sigprocmask(int h, const void *s, void *o) { (void)h; (void)s; if (o) memset(o, 0, 128); return 0; }
void raise(int s) { (void)s; exit_code(1); }
void _exit(int c) { exit_code(c); __builtin_unreachable(); }
void abort(void) { exit_code(2); __builtin_unreachable(); }
unsigned long pthread_self(void) { return 1; }
int pthread_atfork(void (*a)(void), void (*b)(void), void (*c)(void)) { (void)a; (void)b; (void)c; return 0; }
int pthread_key_create(unsigned *k, void (*d)(void *)) { static unsigned next; (void)d; *k = next++; return 0; }
int pthread_setspecific(unsigned k, const void *v) { (void)k; (void)v; return 0; }
int clock_gettime(int id, long ts[2]) {
  (void)id; uint64_t t = (uint64_t)sys(3, 0, 0, 0, 0, 0, 0);
  ts[0] = t / 100; ts[1] = t % 100 * 10000000; return 0;
}
void nanosleep(void) { (void)0; }

// ---- the thread-local block, from the linker's own numbers --------------------
void user_tls_init(void) {
  uintptr_t end_of_heap = 0;
  long r = sys(2, 2, 0, 0, 0, 0, 0);          // two pages for the block
  if (r > 0) end_of_heap = (uintptr_t)r;
  if (!end_of_heap) return;                   // no heap yet: no thread block
  uintptr_t tp0 = (end_of_heap - 8192) & ~(uintptr_t)15;
  size_t tdata = (size_t)__tdata_size, block = (size_t)__tls_size;
  if (block < tdata) block = tdata;
  memcpy((void *)tp0, __tdata_start, tdata);
  memset((char *)tp0 + tdata, 0, block - tdata);
  uintptr_t tp = tp0 + block;
  *(uintptr_t *)tp = tp;
  *(uint64_t *)(tp + 0x28) = 0x5bd1e995a7c3f00dULL;   // stack-protector slot
  sys(41, (long)tp, 0, 0, 0, 0, 0);
}
// ---- the little helpers the programs call: the unsafe six, and the raw calls --
void u_crash(int n) {
  switch (n) {
  case 1: { volatile int *q = (volatile int *)0; *q = 1; break; }
  case 2: { volatile int *q = (volatile int *)0x1000; (void)*q; break; }
  case 3: { volatile int d = 0; volatile int q = 10 / d; (void)q; break; }
  case 4: __asm__ volatile("hlt"); break;
  case 5: {
    // push until the stack runs into its guard page: a page fault no compiler
    // can talk it out of, whatever it decides the stack is for
    __asm__ volatile("1: push $0\n\t jmp 1b");
    break;
  }
  case 6: {
    static const char data_page[16] = "not code";
    void (*f)(void) = (void (*)(void))(const void *)data_page;   // NX: jump into data
    f();
    break;
  }
  default: break;
  }
}
long u_puts(const char *s, long len) { return sys(1, 1, (long)s, len, 0, 0, 0); }
long u_more(long pages) {
  long r = sys(2, pages, 0, 0, 0, 0, 0);
  return r < 0 ? 0 : r;                 // 0 when the machine refused: the room
}                                      // left, or none, and the errno is not
                                       // something a program can test for
long u_sleep(long ms) { return sys(5, ms, 0, 0, 0, 0, 0); }
long u_call(long n, long a0, long a1, long a2, long a3, long a4, long a5) {
  return sys(n, a0, a1, a2, a3, a4, a5);
}
// ---- the arguments, as the programs want to look at them --------------------
uint64_t u_arg_ptr(uint64_t argv, uint64_t i) { return ((uint64_t *)(uintptr_t)argv)[i]; }
long u_arg_num(uint64_t argc, uint64_t argv, uint64_t i, long dflt) {
  if (i >= argc) return dflt;
  const char *s = ((const char *const *)(uintptr_t)argv)[i];
  long v = 0; int any = 0;
  while (*s >= '0' && *s <= '9') { v = v * 10 + (*s - '0'); s++; any = 1; }
  return any ? v : dflt;
}
long u_read_file(const char *src, long len) {
  char path[256];
  if (len > 255) len = 255;
  for (long i = 0; i < len; i++) path[i] = src[i];
  path[len] = 0;
  long h = sys(6, (long)path, len, 0, 0, 0, 0);
  if (h < 0) return h;
  char buf[512];
  long n = sys(7, h, (long)buf, 511, 0, 0, 0);
  sys(9, h, 0, 0, 0, 0, 0);
  if (n < 0) return n;
  sys(1, 1, (long)buf, n, 0, 0, 0);     // the file, to the serial line
  return n;
}
