/* Host LP64 model of selected Linux hlist/rbtree primitives, not a kernel ABI. */
#ifndef X652_XGF_TEST_TYPES_H
#define X652_XGF_TEST_TYPES_H
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <errno.h>
#include <string.h>
typedef int pid_t;
#define NSEC_PER_SEC 1000000000ULL
#define __init
struct hlist_node { struct hlist_node *next, **pprev; };
struct hlist_head { struct hlist_node *first; };
struct rb_node { uintptr_t parent_color; struct rb_node *rb_right, *rb_left; };
struct rb_root { struct rb_node *rb_node; };
#include "xgf_native_types.h"
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
#define entry_safe(p,t,m) ({typeof(p) _p=(p); _p?container_of(_p,t,m):NULL;})
#define INIT_HLIST_HEAD(h) ((h)->first=NULL)
#define hlist_for_each_entry_safe(pos,n,head,member) \
 for(pos=entry_safe((head)->first,typeof(*pos),member); \
     pos && ((n)=pos->member.next,1);pos=entry_safe(n,typeof(*pos),member))
static inline void hlist_del(struct hlist_node *n)
{
    *n->pprev=n->next;
    if(n->next)n->next->pprev=n->pprev;
    n->next=(void *)(uintptr_t)UINT64_C(0xdead000000000100);
    n->pprev=(void *)(uintptr_t)UINT64_C(0xdead000000000200);
}
static inline void hlist_add_head(struct hlist_node *n,struct hlist_head *h)
{
    n->next=h->first;
    if(h->first)h->first->pprev=&n->next;
    h->first=n;n->pprev=&h->first;
}
#endif
