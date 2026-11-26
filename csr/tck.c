
#define ARENA_IMPLEMENTATION
#include "arena.h"
#include "tck.h"

#include <math.h>
#include <string.h>

#define ray_error(fmt, ...) do {                                        \
    fprintf(stderr, "%s:%d: Error " fmt, __FILE__, __LINE__, ##__VA_ARGS__); \
    exit(1);                                                            \
} while (0)

#define ASSERT(cond) if (!(cond)) ray_error("(assert) " #cond " failed\n")
#define ASSERTM(cond, fmt, ...) if (!(cond)) ray_error(fmt, ##__VA_ARGS__)

typedef struct View {
    double       timeframe;
    size_t       len;
    double      *epoch;
    float       *o;
    float       *h;
    float       *l;
    float       *c;
    struct View *next;
} View;

struct Tck {
    Arena  *arena;
    View   *head;
    View   *tail;
    size_t  num_views;
};

Tck *tck_create(size_t arena_bytes) {
    Arena *arena = arena_create(arena_bytes);
    Tck *eng = (Tck *)arena_alloc(arena, sizeof(Tck));
    eng->arena     = arena;
    eng->head      = NULL;
    eng->tail      = NULL;
    eng->num_views = 0;
    return eng;
}

void tck_destroy(Tck *eng) {
    if (!eng) return;
    Arena *arena = eng->arena;
    arena_free(arena);
}

size_t tck_add_view(
    Tck *eng,
    double        timeframe,
    size_t        len,
    const double *epoch,
    const float  *o,
    const float  *h,
    const float  *l,
    const float  *c
) {
    ASSERT(eng != NULL);
    ASSERTM(timeframe > 0.0, "timeframe must be > 0, got %f\n", timeframe);
    ASSERTM(len > 0, "view length must be > 0\n");
    ASSERT(epoch && o && h && l && c);

    for (View *cur = eng->head; cur != NULL; cur = cur->next) {
        ASSERTM(
            cur->timeframe != timeframe,
            "duplicate timeframe %f already exists in tck\n",
            timeframe
        );
    }

    /* Allocate new View node and its buffers from the Arena */
    View *v      = (View *)arena_alloc(eng->arena, sizeof(View));
    v->timeframe = timeframe;
    v->len       = len;
    v->epoch     = (double *)arena_alloc(eng->arena, len * sizeof(double));
    v->o         = (float  *)arena_alloc(eng->arena, len * sizeof(float)*4);
    v->h         = v->o+len*1;
    v->l         = v->o+len*2;
    v->c         = v->o+len*3;
    v->next      = NULL;

    memcpy(v->epoch, epoch, len * sizeof(double));
    memcpy(v->o,     o,     len * sizeof(float));
    memcpy(v->h,     h,     len * sizeof(float));
    memcpy(v->l,     l,     len * sizeof(float));
    memcpy(v->c,     c,     len * sizeof(float));

    /* Append to tail so traversal order matches view_idx 0..N-1 */
    if (eng->tail == NULL) {
        eng->head = v;
        eng->tail = v;
    } else {
        eng->tail->next = v;
        eng->tail       = v;
    }

    return eng->num_views++;
}

ViewPtrs tck_get_view_ptrs(const Tck *eng, size_t view_idx) {
    ASSERT(eng != NULL);
    ASSERTM(view_idx < eng->num_views, "view_idx %zu out of range (%zu)\n", view_idx, eng->num_views);

    const View *v = eng->head;
    for (size_t i = 0; i < view_idx; ++i) {
        v = v->next;
    }

    ViewPtrs ptrs = {
        .epoch     = v->epoch,
        .o         = v->o,
        .h         = v->h,
        .l         = v->l,
        .c         = v->c,
        .len       = v->len,
        .timeframe = v->timeframe,
    };
    return ptrs;
}

size_t tck_num_views(const Tck *eng) {
    ASSERT(eng != NULL);
    return eng->num_views;
}

void tck_add_tick(
    Tck *eng,
    double        epoch,
    float         price,
    uint8_t      *shifted_out
) {
    ASSERT(eng != NULL);
    ASSERT(shifted_out != NULL);

    size_t i = 0;
    for (View *v = eng->head; v != NULL; v = v->next, ++i) {
        size_t last    = v->len - 1;
        double last_ep = v->epoch[last];
        double base    = last_ep - fmod(last_ep, v->timeframe);

        if ((epoch - base) >= v->timeframe) {
            if (v->len > 1) {
                memmove(v->epoch, v->epoch + 1, last * sizeof(double));
                memmove(v->o,     v->o + 1,     last * sizeof(float));
                memmove(v->h,     v->h + 1,     last * sizeof(float));
                memmove(v->l,     v->l + 1,     last * sizeof(float));
                memmove(v->c,     v->c + 1,     last * sizeof(float));
                v->epoch[last - 1] = base;
            }
            v->epoch[last] = epoch;
            v->o[last]     = price;
            v->h[last]     = price;
            v->l[last]     = price;
            v->c[last]     = price;
            shifted_out[i] = 1;
        } else {
            v->epoch[last] = epoch;
            if (price > v->h[last]) v->h[last] = price;
            if (price < v->l[last]) v->l[last] = price;
            v->c[last]     = price;
            shifted_out[i] = 0;
        }
    }
}
