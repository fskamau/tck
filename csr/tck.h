#ifndef TCK_H
#define TCK_H

#include <stddef.h>
#include <stdint.h>

typedef struct Tck Tck;

typedef struct {
    double *epoch;
    float  *o;
    float  *h;
    float  *l;
    float  *c;
    size_t  len;
    double  timeframe;
} ViewPtrs;

Tck *tck_create(size_t arena_bytes);
void tck_destroy(Tck *eng);

size_t tck_add_view(
    Tck *eng,
    double  timeframe,
    size_t len,
    const double *epoch,
    const float  *o,
    const float  *h,
    const float  *l,
    const float  *c
);

ViewPtrs tck_get_view_ptrs(const Tck *eng, size_t view_idx);
size_t tck_num_views(const Tck *eng);
void tck_add_tick(Tck *eng, double epoch, float price, uint8_t* shifted_out);

#endif /* TCK_H */


