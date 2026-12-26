// The slice of libc a program of its own gets: the same shape as boot/shim.c,
// but every allocation and every line of output goes out through a system
// call, and a trap or an abort leaves by exit with a code instead of taking
// the machine with it.
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>

extern char __tdata_start[], __tdata_size[], __tls_size[], __tls_raw_size[];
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

// A trap in a program must never leave by code 0: the runtime's weak
// blood_restore_abnormal_exit is replaced here, and every trap leaves with the
// program's name, what it was, and a code that is not zero. The runtime's last
// words are kept as they are written, so "what" is the runtime's own message.
static const char *prog_name = "program";
static char last_msg[512];
static int last_msg_len;
static int heap_oom;
void shim_note_argv(char **argv) { if (argv && argv[0]) prog_name = argv[0]; }
static void note_msg(const char *s, size_t n) {
  if (n > sizeof last_msg - 1) n = sizeof last_msg - 1;
  for (size_t i = 0; i < n; i++) last_msg[i] = s[i];
  last_msg_len = (int)n;
  last_msg[n] = 0;
}
static void out_s(const char *s) { long n = 0; while (s[n]) n++; sys(1, 1, (long)s, n, 0, 0, 0); }
void shim_unwind_report(void) {
  out_s(prog_name);
  out_s(": ");
  // A heap that cannot grow is a plain statement, not a trap report: the
  // program says it has no room and leaves with its own code.
  if (heap_oom) out_s("out of memory: the machine has no room left to grow");
  else if (last_msg_len > 0) out_s(last_msg);
  else out_s("trap");
  out_s("\n");
  exit_code(3);
  __builtin_unreachable();
}
void blood_restore_abnormal_exit(void) {
  shim_unwind_report();
}

void *take(size_t need, size_t align);
void *malloc(size_t n);
void free(void *p);
void heap_oom_flag(void) { heap_oom = 1; }
void *memcpy(void *d, const void *s, size_t n);
void *memset(void *d, int c, size_t n);
void *memmove(void *d, const void *s, size_t n);

// ---- the heap lives in user/alloc.c; the machine side grows it ------------
uintptr_t alloc_more(uintptr_t n) {
  uintptr_t pages = (n + 4095) / 4096;
  long r = sys(2, (long)pages, 0, 0, 0, 0, 0);
  if (r < 0) return 0;
  return (uintptr_t)r;
}

void *calloc(size_t a, size_t b) {
  size_t n; if (__builtin_mul_overflow(a, b, &n)) return 0;
  void *p = malloc(n); if (p) memset(p, 0, n); return p;
}
int posix_memalign(void **out, size_t align, size_t n) {
  if (align < 16) align = 16;
  void *p = take((n + 15) & ~(size_t)15, align); if (!p) return 12; *out = p; return 0;
}
void *mmap(void *a, size_t n, int prot, int flags, int fd, long off) {
  (void)a; (void)prot; (void)flags; (void)off;
  void *p = malloc((n + 4095) & ~4095UL);
  return p ? p : (void *)-1;
}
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
int snprintf(char *o, size_t c, const char *f, ...) { va_list a; va_start(a, f); int n = fmt(o, c, f, a); va_end(a); note_msg(o, n < 0 ? 0 : (size_t)n); return n; }
static int emit(const char *f, va_list a) { char b[512]; int n = fmt(b, sizeof b, f, a); note_msg(b, strlen(b)); write(1, b, strlen(b)); return n; }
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
  ts[0] = t / 1000; ts[1] = t % 1000 * 1000000; return 0;   // a tick is a millisecond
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
  // The thread pointer stands at the unaligned end of the block, where the
  // linker resolved the thread-local symbols of user/linker.ld: the aligned
  // size would shift every TLS access by the padding, and the budgets of the
  // runtime (initialised to -1 in .tdata) would read as 0 and trap the first
  // buffer copy of every program.
  uintptr_t tp = tp0 + (size_t)__tls_raw_size;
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

// The pipe buffer: where a program's read and write calls move bytes. One page
// of it in, one page of it out, so a program never needs a pointer of its own.
static unsigned char iobuf[131072];
uint64_t u_buf(void) { return (uint64_t)(uintptr_t)iobuf; }
unsigned char u_buf_get(uint64_t i) { return iobuf[i & 131071]; }
void u_buf_put(uint64_t i, unsigned char b) { iobuf[i & 131071] = b; }
uint64_t u_arg_len(uint64_t argv, uint64_t i) {
  const char *s = ((const char *const *)(uintptr_t)argv)[i];
  uint64_t n = 0;
  while (s[n]) n++;
  return n;
}

// The handles calls by name: open, read, write, close, and an argument as a
// string in the program's own buffer.
// The path arrives as the buffer the program filled, and the buffer is
// longer than the name in it: the length that counts is the name's own.
long u_open(char *s, long n, long mode) {
  long k = 0;
  while (k < n && s[k]) k++;
  return sys(6, (long)s, k, mode, 0, 0, 0);
}
long u_read(long h, char *buf) { return sys(7, h, (long)buf, 512, 0, 0, 0); }
/* the slice's own length: a buffer of bytes need not end in a zero, so strlen
   would count past it into whatever the heap holds next */
long u_write_file(long h, char *buf, long n) { return sys(8, h, (long)buf, n, 0, 0, 0); }
long u_close(long h) { return sys(9, h, 0, 0, 0, 0, 0); }
// The pipe calls a program makes for its own ends: create one, attach an end
// (0 read, 1 write) by its id, read from an end. The answers are handles or ids.
long u_pipe_create(void) { return sys(26, 0, 0, 0, 0, 0, 0); }
long u_pipe_attach(long id, long end) { return sys(27, id, end, 0, 0, 0, 0); }
long u_pipe_read(long h, char *buf, long n) { return sys(28, h, (long)buf, n, 0, 0, 0); }
// The end code of a child started with SYS_RUN: its code once it ended,
// EWOULDBLOCK while it runs (50).
long u_child_exit(long pid) { return sys(50, pid, 0, 0, 0, 0, 0); }
// Bytes out of a handle, raw: no NUL is taken as the end (write_file, 8). Handle 1 is
// the program's standard output.
long u_write_raw(long h, char *buf, long n) { return sys(8, h, (long)buf, n, 0, 0, 0); }
// A 64-bit word written into the program's own memory, at an address it owns.
void u_put64(long a, long v) { *(volatile uint64_t *)(uintptr_t)a = (uint64_t)v; }
// The SYS_RUN ask of a name and a path: the two strings NUL-terminated in the
// scratch of their own, and the argv array [name, path] beside them, so the
// blood side never needs an address of its own memory.
static char u_ask_name[256];
static char u_ask_path[256];
static uint64_t u_ask_argv[2];
long u_ask_run(const char *name, long nlen, const char *path, long plen) {
  if (nlen < 0 || nlen > 255) return -1;
  long k = 0;
  while (k < nlen) { u_ask_name[k] = name[k]; k++; }
  u_ask_name[nlen] = 0;
  u_ask_argv[0] = (uint64_t)(uintptr_t)u_ask_name;
  long argc = 1;
  if (plen > 0) {
    if (plen > 255) plen = 255;
    k = 0;
    while (k < plen) { u_ask_path[k] = path[k]; k++; }
    u_ask_path[plen] = 0;
    u_ask_argv[1] = (uint64_t)(uintptr_t)u_ask_path;
    argc = 2;
  }
  return sys(46, (long)(uintptr_t)u_ask_name, nlen, (long)(uintptr_t)u_ask_argv, argc, 0, 0);
}
long u_wait(long h, long want) { return sys(40, h, want, 0, 0, 0, 0); }
long u_pipe_write(long h, char *buf, long n) { return sys(29, h, (long)buf, n, 0, 0, 0); }
long u_net_send(long h, char *buf, long n) { return sys(66, h, (long)buf, n, 0, 0, 0); }
long u_net_recv(long h, char *buf, long n) { return sys(67, h, (long)buf, n, 0, 0, 0); }
long u_list(long h, char *buf) { return sys(10, h, (long)buf, 512, 0, 0, 0); }
uint64_t u_arg_str(uint64_t argv, uint64_t i, char *buf) {
  const char *s = ((const char *const *)(uintptr_t)argv)[i];
  uint64_t n = 0;
  while (s[n]) { buf[n] = s[n]; n++; }
  buf[n] = 0;
  return n;
}

// The keys a Terminal window sent: drained into a static buffer, one call a
// turn, so a program needs no buffer of its own to read them.
static char tbuf[256];
long u_term_poll() { return sys(49, (long)tbuf, 256, 0, 0, 0, 0); }
long u_term_ch(long i) { if (i < 0 || i > 255) return -1; return (long)(unsigned char)tbuf[i]; }
long u_call(long n, long a0, long a1, long a2, long a3, long a4, long a5) {
  return sys(n, a0, a1, a2, a3, a4, a5);
}
// The run door: a program of its own starts another, the way the shell's run
// does; the answer is the pid, or the errno of the lie.
long u_run(const char *path, long plen, uint64_t argv, long argc) { return sys(46, (long)path, plen, (long)argv, argc, 0, 0); }
// The same door with the caller's pipe ends for the child: in_h a read end, out_h
// a write end, 0 for the console (the child's stdin and stdout).
long u_run_io(const char *path, long plen, uint64_t argv, long argc, long in_h, long out_h) { return sys(46, (long)path, plen, (long)argv, argc, in_h, out_h); }
// The System monitor's numbers: the ps lines, the memory, and the power.
long u_proc_list(char *out, long cap) { return sys(43, (long)out, cap, 0, 0, 0, 0); }
long u_mem_info(uint64_t out) { return sys(44, (long)out, 0, 0, 0, 0, 0); }
long u_power(long off) { return sys(45, off, 0, 0, 0, 0, 0); }
// The kill door: a pid, and 0 once the program has ended; ENOENT for no such
// pid, EACCES for 0 and for the caller itself.
long u_kill(long pid) { return sys(54, pid, 0, 0, 0, 0, 0); }
// The last monitor sample as text, one line each, for a program that draws
// the rows with the built-in window's own renderer.
long u_mon_sample(char *out, long cap) { return sys(53, (long)out, cap, 0, 0, 0, 0); }
// A tone through the sound card: the frequency in Hz and the length in ms.
long u_tone(long freq, long ms) { return sys(55, (long)freq, (long)ms, 0, 0, 0, 0); }
// A sound file played through the sound card, by its path.
long u_play(const char *p, long l) { return sys(57, (long)p, l, 0, 0, 0, 0); }
// The machine's settings: the text as it is, and the text a program saves.
long u_settings_get(char *out, long cap) { return sys(47, (long)out, cap, 0, 0, 0, 0); }
long u_settings_put(const char *text, long len) { return sys(48, (long)text, len, 0, 0, 0, 0); }
// ---- the arguments, as the programs want to look at them --------------------
uint64_t u_arg_ptr(uint64_t argv, uint64_t i) { return ((uint64_t *)(uintptr_t)argv)[i]; }
long u_arg_num(uint64_t argc, uint64_t argv, uint64_t i, long dflt) {
  if (i >= argc) return dflt;
  const char *s = ((const char *const *)(uintptr_t)argv)[i];
  long v = 0; int any = 0;
  while (*s >= '0' && *s <= '9') { v = v * 10 + (*s - '0'); s++; any = 1; }
  return any ? v : dflt;
}
// The window calls of WIN-ABI, for the programs that draw (32 to 39).
static char evbuf[32];
long u_win_open(const char *t, long tlen, long w, long h) { return sys(32, (long)t, tlen, w, h, 0, 0); }
long u_win_buffer(long id) { return sys(33, id, 0, 0, 0, 0, 0); }
long u_win_present(long id, long x, long y, long w, long h) { return sys(34, id, x, y, w, h, 0); }
long u_win_event(long wait) { return sys(35, (long)evbuf, wait, 0, 0, 0, 0); }
long u_ev_kind() { unsigned v; __builtin_memcpy(&v, evbuf, 4); return (long)v; }
long u_ev_a() { int v; __builtin_memcpy(&v, evbuf + 4, 4); return (long)v; }
long u_ev_b() { int v; __builtin_memcpy(&v, evbuf + 8, 4); return (long)v; }
long u_ev_c() { int v; __builtin_memcpy(&v, evbuf + 12, 4); return (long)v; }
long u_ev_time() { long v; __builtin_memcpy(&v, evbuf + 16, 8); return v; }
long u_win_timer(long ms) { return sys(37, ms, 0, 0, 0, 0, 0); }
void u_put32(long a, unsigned v) { *(volatile unsigned *)a = v; }
// A whole frame at once: a call for each pixel was most of what a window cost.
void u_blit(long to, const unsigned *from, long n) { __builtin_memcpy((void *)to, from, (size_t)n * 4); }
long u_get8(long a) { return (long)*(volatile unsigned char *)a; }
long u_get64(long a) { return (long)*(volatile unsigned long *)a; }
// ---- the library's own calls: the same numbers as kernel/abi.blood ----------
// The library (user/lib/mach.blood) reaches these; the buffers live here so a
// program never needs a raw pointer of its own: it asks for one and reads or
// fills it a byte at a time.
static char lbuf[65536];
static char wbuf[8192];
static char cbuf[4096];
long sys_exit(int c) { exit_code(c); __builtin_unreachable(); }
long u_win_title(const char *t, long l) { return sys(36, (long)t, l, 0, 0, 0, 0); }
long u_win_set_title(const char *t, long l) { return sys(56, (long)t, l, 0, 0, 0, 0); }
long sys_font_map(long i) { return sys(42, i, 0, 0, 0, 0, 0); }
long sys_time(void) { return sys(3, 0, 0, 0, 0, 0, 0); }
long sys_clock(void) { return sys(51, 0, 0, 0, 0, 0, 0); }
long sys_cpu_name(char *buf, long cap) { return sys(52, (long)buf, cap, 0, 0, 0, 0); }
long sys_open(const char *p, long l) { return sys(6, (long)p, l, 0, 0, 0, 0); }
long sys_read(long h, char *out, long n) { return sys(7, h, (long)out, n, 0, 0, 0); }
long sys_write_file(long h, const char *p, long n) { return sys(8, h, (long)p, n, 0, 0, 0); }
long sys_close(long h) { return sys(9, h, 0, 0, 0, 0, 0); }
long sys_list(const char *d, long dl, char *out, long cap) { return sys(10, (long)d, dl, (long)out, cap, 0, 0); }
// The file doors of the library (TASK29): the list by handle, the open with a
// mode, and the changes. The slice length is kept, as everywhere here.
long sys_open_w(const char *p, long l, long mode) { return sys(6, (long)p, l, mode, 0, 0, 0); }
long sys_list_h(long h, char *out, long cap) { return sys(10, h, (long)out, cap, 0, 0, 0); }
long sys_truncate(long h, long size) { return sys(13, h, size, 0, 0, 0, 0); }
long sys_mkdir(const char *p, long l) { return sys(14, (long)p, l, 0, 0, 0, 0); }
long sys_remove(const char *p, long l) { return sys(15, (long)p, l, 0, 0, 0, 0); }
long sys_rename(const char *f, long fl, const char *t, long tl) { return sys(16, (long)f, fl, (long)t, tl, 0, 0); }
long sys_stat(const char *p, long l) { return sys(17, (long)p, l, 0, 0, 0, 0); }
long sys_clip_get(char *out, long cap) { return sys(38, (long)out, cap, 0, 0, 0, 0); }
long sys_clip_put(const char *p, long n) { return sys(39, (long)p, n, 0, 0, 0, 0); }
long sys_alloc_buf(long n) { return (n <= 65536) ? (long)lbuf : 0; }
long sys_wbuf(void) { return (long)wbuf; }
long sys_cbuf(void) { return (long)cbuf; }
void sys_put8(long a, long v) { *(volatile unsigned char *)a = (unsigned char)v; }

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

// ---- the bounds of the program's own memory, for the edges test -----------
// Where text ends and where data ends, from the linker's own symbols, and one
// address in each of the read-only and the text parts: a program that lies
// about its own memory needs the true edges to lie against.
extern char __text_end[], __data_end[];
uint64_t u_text_end(void) { return (uint64_t)(uintptr_t)__text_end; }
uint64_t u_data_end(void) { return (uint64_t)(uintptr_t)__data_end; }
uint64_t u_ro_addr(void) { static const unsigned char ro_byte = 7; return (uint64_t)(uintptr_t)&ro_byte; }
uint64_t u_text_addr(void) { return (uint64_t)(uintptr_t)&u_text_addr; }
