#define X652_XGF_HOST_TEST
#include "xgf_test_types.h"
#include <assert.h>
static unsigned char *arena;
static int attempt,allocated,fail_at,freed_count,reset_count;
static uint64_t freed[512];
void xgf_lockprove(const char *tag) { (void)tag; }
void xgf_trace(const char *fmt,...) { (void)fmt; }
void *xgf_kzalloc(size_t size)
{
    void *p;
    assert(size==sizeof(struct xgf_sect));
    if(attempt++==fail_at)return NULL;
    p=arena+0x10000+(allocated++)*0x80;
    memset(p,0,size);return p;
}
void xgf_kfree(const void *p)
{ assert(freed_count<512);freed[freed_count++]=(const unsigned char *)p-arena; }
void xgf_reset_render(struct xgf_proc *p)
{ reset_count++;p->timer_head.first=NULL; }
#include "../x652_xgf_estimator.c"
void xgf_test_setup(void *base,int failure)
{ arena=base;attempt=allocated=freed_count=reset_count=0;fail_at=failure; }
int xgf_test_stat(int field)
{ return field==0?attempt:field==1?allocated:field==2?freed_count:reset_count; }
uint64_t xgf_test_freed(int index) { return freed[index]; }
int xgf_test_run(void)
{
    return x652_xgf_est_slptime((struct xgf_proc *)arena,
        (unsigned long long *)(arena+0x840),(struct xgf_tick *)(arena+0x800),
        (struct xgf_tick *)(arena+0x820),*(int *)(arena+0x850));
}
