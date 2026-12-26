// The network door and the wall clock of bloodos.sock's `.Sys` side, as the
// kernel and the unit tests stand them: "not here". The kernel's own Sock is
// `.Direct` and never asks this door; a program of its own asks over the
// calls (64 to 69) in its own machine.c, and this file is what the kernel
// image and the test link stand so every build has the symbols. The port I/O
// stands inline so the file pulls in no other symbol of the machine.
#include <stdint.h>

long hw_net_lookup(const char *name, long len, long wait_ms) { (void)name; (void)len; (void)wait_ms; return -1; }
long hw_net_connect(long ip, long port, long wait_ms) { (void)ip; (void)port; (void)wait_ms; return -1; }
long hw_net_send(long id, const char *buf, long len) { (void)id; (void)buf; (void)len; return -1; }
long hw_net_recv(long id, char *buf, long len) { (void)id; (void)buf; (void)len; return -1; }
long hw_net_state(long id) { (void)id; return -1; }
long hw_net_close(long id) { (void)id; return -1; }
long hw_net_has_address(void) { return -1; }

// The kernel reads its own clock in bloodos.hw; only a program asks this door.
long hw_wall_unix(void) { return -1; }
