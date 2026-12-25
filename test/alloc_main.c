// The heap test on the host: the allocator the programs run on (user/alloc.c)
// under a hundred thousand steps of grow chains, clones and frees, with a list
// of what is live beside it to check against: no two live blocks overlap, and
// at the end everything is back in the free list.
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>

void *take(size_t need, size_t align);
void *malloc(size_t n);
void free(void *p);
long u_heap(long what);
void heap_oom_flag(void) { }

static uintptr_t host_end;
uintptr_t alloc_more(uintptr_t n) {
  uintptr_t pages = (n + 4095) / 4096;
  uintptr_t sz = pages * 4096;
  void *p = mmap(0, sz, 3, 0x22, -1, 0);
  if (p == (void *)-1) return 0;
  host_end = (uintptr_t)p + sz;
  return host_end;
}

static struct { void *p; size_t n; } live[8192];
static size_t live_total;
static int nlive;
static unsigned long st = 12345;
static unsigned long rnd(void) { st = st * 6364136223846793005UL + 1442695040888963407UL; return st >> 11; }

static int overlaps(void *p, size_t n) {
  for (int i = 0; i < nlive; i++) {
    uintptr_t a = (uintptr_t)p, b = (uintptr_t)live[i].p;
    if (a < b + live[i].n && b < a + n) return 1;
  }
  return 0;
}
static void put(void *p, size_t n) { live[nlive].p = p; live[nlive].n = n; nlive++; live_total += n; }
static void drop(int i) { free(live[i].p); live_total -= live[i].n; live[i] = live[nlive - 1]; nlive--; }

int main(void) {
  // coalescing: three neighbours freed together leave one block as big
  void *a = malloc(400), *b = malloc(500), *c = malloc(600);
  free(a); free(b); free(c);
  void *big = malloc(1400);
  if (!big) { printf("alloc: the coalesced block did not come back\n"); return 1; }
  free(big);
  for (int step = 0; step < 100000; step++) {
    unsigned long op = rnd() % 10;
    if (op < 4 || nlive == 0) {
      size_t n = 1 + (size_t)(rnd() % (1 << 20));
      while (live_total + n > (64u << 20) && nlive > 0) drop((int)(rnd() % (unsigned)nlive));
      if (nlive == 0 && live_total + n > (64u << 20)) n = 1 << 20;
      void *p = malloc(n);
      if (!p) { printf("alloc: step %d: malloc(%zu) gave nothing\n", step, n); return 1; }
      if (overlaps(p, n)) { printf("alloc: step %d: a block of %zu overlaps a live one\n", step, n); return 1; }
      put(p, n);
    } else if (op < 7) {
      int i = (int)(rnd() % (unsigned)nlive);
      size_t n = live[i].n * 2 + 1;
      if (n > (1u << 20)) n = 1 + (size_t)(rnd() % (1 << 20));
      if (live_total + n > (64u << 20)) { drop(i); continue; }
      live_total -= live[i].n;
      void *p = malloc(n);
      if (!p) { printf("alloc: step %d: the grow gave nothing\n", step); return 1; }
      if (overlaps(p, n)) { printf("alloc: step %d: the grown block overlaps\n", step); return 1; }
      memcpy(p, live[i].p, live[i].n < n ? live[i].n : n);
      free(live[i].p);
      live[i].p = p; live[i].n = n;
    } else if (op < 9) {
      int i = (int)(rnd() % (unsigned)nlive);
      size_t n = live[i].n;
      if (live_total + n > (64u << 20)) { drop(i); continue; }
      live_total -= live[i].n;
      void *p = malloc(n);
      if (!p) { printf("alloc: step %d: the clone gave nothing\n", step); return 1; }
      if (overlaps(p, n)) { printf("alloc: step %d: the clone overlaps\n", step); return 1; }
      memcpy(p, live[i].p, n);
      put(p, n);
      drop(i);
    } else {
      drop((int)(rnd() % (unsigned)nlive));
    }
  }
  while (nlive > 0) drop(0);
  if (u_heap(3) != 0) { printf("alloc: %ld blocks still live at the end\n", u_heap(3)); return 1; }
  if (u_heap(0) != u_heap(1)) { printf("alloc: free %ld of %ld: the heap is not whole\n", u_heap(0), u_heap(1)); return 1; }
  printf("alloc: passed\n");
  return 0;
}
