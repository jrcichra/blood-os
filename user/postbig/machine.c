/* postbig's machine door: the net calls the kernel's page-side code refers
 * to, answered for ring 3 over the system calls the door is wired to; the
 * memory door the direct path would reach is a fault from ring 3 and stands
 * here so the link closes, never walked, because the door is in .Sys mode. */
#include <stdint.h>

static long sys(long n, long a0, long a1, long a2, long a3, long a4, long a5) {
  long ret; register long r8 __asm__("r8") = a5;
  __asm__ volatile("int $0x80"
                   : "=a"(ret)
                   : "a"(n), "b"(a0), "c"(a1), "d"(a2), "S"(a3), "D"(a4), "r"(r8)
                   : "memory");
  return ret;
}

static void no_device(void) {
  /* ring 3 has no devices: cli faults here, the kernel ends the program */
  for (;;) __asm__ volatile("cli; hlt");
}

long hw_net_lookup(const char *name, long len, long wait_ms) { return sys(64, (long)name, len, wait_ms, 0, 0, 0); }
long hw_net_connect(long ip, long port, long wait_ms) { return sys(65, ip, port, wait_ms, 0, 0, 0); }
long hw_net_send(long id, const char *buf, long len) { return sys(66, id, (long)buf, len, 0, 0, 0); }
long hw_net_recv(long id, char *buf, long len) { return sys(67, id, (long)buf, len, 0, 0, 0); }
long hw_net_state(long id) { return sys(68, id, 0, 0, 0, 0, 0); }
long hw_net_close(long id) { return sys(69, id, 0, 0, 0, 0, 0); }

uint32_t hw_load(uint64_t at) { (void)at; no_device(); return 0; }
void hw_store(uint64_t at, uint32_t v) { (void)at; (void)v; no_device(); }
void hw_copy(uint64_t to, const uint32_t *from) { (void)to; (void)from; no_device(); }
