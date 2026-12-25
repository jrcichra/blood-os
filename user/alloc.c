// The heap a program of its own lives on: one address-ordered free list with
// coalescing, so a program that allocates and frees for an hour stays flat
// instead of growing. The machine side grows it through alloc_more; the host
// test grows it through its own. The same file serves both, so the test tests
// the allocator the programs run on.
#include <stddef.h>
#include <stdint.h>

typedef struct block { size_t size; struct block *next; } block; // size includes header
static block *freelist;
static size_t heap_total, heap_free, heap_peak, heap_live;

uintptr_t alloc_more(uintptr_t n);
void heap_oom_flag(void);
void *memcpy(void *d, const void *s, size_t n);

static block *link(block *b) {
  block **pp = &freelist;
  while (*pp && *pp < b) pp = &(*pp)->next;
  b->next = *pp;
  *pp = b;
  return b;
}
void *take(size_t n, size_t align) {
  size_t need = ((n ? n : 1) + 15) / 16 * 16 + 16;
  for (block **pp = &freelist; *pp; pp = &(*pp)->next) {
    block *b = *pp;
    uintptr_t start = (uintptr_t)b + 16, at = (start + align - 1) & ~(uintptr_t)(align - 1);
    size_t skip = at - start;
    if (b->size < skip + need) continue;
    if (skip) {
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
  if (n > 1 << 30) { heap_oom_flag(); return 0; }
  uintptr_t end = alloc_more(need);
  if (!end) { heap_oom_flag(); return 0; }
  uintptr_t at = end - ((need + 4095) / 4096) * 4096;
  block *b = (block *)at;
  b->size = end - at;
  b->next = 0;
  link(b);
  heap_total += b->size;
  heap_free += b->size;
  return take(need, align);
}
void *malloc(size_t n) { return take(n, 16); }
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
void *realloc(void *p, size_t n) {
  if (!p) return malloc(n);
  size_t old = ((block *)((char *)p - 16))->size - 16;
  if (old >= n) return p;
  void *q = malloc(n); if (q) { memcpy(q, p, old); free(p); } return q;
}
int munmap(void *p, size_t n) {
  block *b = (block *)((char *)p - 16);
  if (b->size == ((n + 4095) & ~4095UL) + 16) free(p);
  return 0;
}
long u_heap(long what) {
  switch (what) {
  case 0: return (long)heap_free;
  case 1: return (long)heap_total;
  case 2: return (long)heap_peak;
  case 3: return (long)heap_live;
  default: return 0;
  }
}
