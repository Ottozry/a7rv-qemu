/* SPDX-License-Identifier: GPL-2.0-only
 * Standalone 4.00 layout and optical-response tests. Optional --stdin
 * reads the owner's existing IDT image without saving a copy.
 */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#ifdef _WIN32
#include <io.h>
#include <fcntl.h>
#endif
#include "idt_grid.h"

#define WORDS(x) (sizeof(x) / sizeof((x)[0]))
enum { IMAGE = 0x09139000, POOL = 0x3327e000,
       SLOT0 = POOL + 0x6000, SLOT1 = POOL + 0x10000 };
typedef struct {
    uint8_t image[0x40000], slot[2][0x600], desc[2][0x100];
    size_t size;
    uint32_t reads, writes;
    bool fail_rd, fail_wr;
} Local;
static Local storage;
static IdtGridC grid;
static uint32_t idt[0x1800 / 4], l2[0x100 / 4];
static unsigned pixels;
static bool bad_light;

static void profile(Local *m)
{
    /* Sparse structural fixture, without executable program bytes. */
    m->size = 0x28d90;
    idt_grid_store_c(m->image, 0xb03b003d);
    idt_grid_store_c(m->image + 8, 0x40100006);
    idt_grid_store_c(m->image + 0x18, (uint32_t)m->size);
    idt_grid_store_c(m->image + 0x1c, 0x28c80);
    idt_grid_store_c(m->image + 0x28c80 + 48, 0xa400);
    uint8_t *p = m->image + 0xa400;
    idt_grid_store_c(p, 0xb01f003d);
    idt_grid_store_c(p + 8, 0x40100c06);
    idt_grid_store_c(p + 0x10, 0xd0);
    idt_grid_store_c(p + 0x14, 0x1870);
    idt_grid_store_c(p + 0x5f4, 0x50098);
    idt_grid_store_c(p + 0x620, 0x5009c);
    idt_grid_store_c(p + 0x644, 0x500b8);
    idt_grid_store_c(p + 0xd84, 0x500b8);
    for (unsigned k = 0; k < 2; ++k) {
        uint8_t *d = m->desc[k];
        idt_grid_store_c(d, 1);
        idt_grid_store_c(d + 4, (POOL + k * 0xa000) / 4);
        idt_grid_store_c(d + 12, 0x4390);
        idt_grid_store_c(d + 16, 0x2d08);
        for (unsigned i = 0; i <= 11; ++i) d[0x14 + i] = (uint8_t)i;
        for (unsigned j = 0; j <= 9; ++j) d[0x20 + j] = (uint8_t)j;
    }
}

static bool read_ddr(void *opaque, uint32_t a, uint8_t *dst, size_t n)
{
    Local *m = opaque;
    if (m->fail_rd) return false;
    if (a == SLOT0 - 0x100 || a == SLOT1 - 0x100) {
        assert(n == 0x2a);
        memcpy(dst, m->desc[a == SLOT1 - 0x100], n);
        return true;
    }
    if (a >= IMAGE && a - IMAGE < m->size && n <= m->size - (a - IMAGE)) {
        memcpy(dst, m->image + (a - IMAGE), n);
        return true;
    }
    assert((a == SLOT0 || a == SLOT1) && n == 0x4a4);
    memcpy(dst, m->slot[a == SLOT1], n);
    ++m->reads;
    return true;
}

static bool write_ddr(void *opaque, uint32_t a, const uint8_t *src, size_t n)
{
    Local *m = opaque;
    assert((a == SLOT0 || a == SLOT1) && n == 0x4a4);
    assert((idt[IDT_GRID_STATUS_C] & 65535u) == 0);
    if (m->fail_wr) return false;
    memcpy(m->slot[a == SLOT1], src, n);
    ++m->writes;
    return true;
}

static uint16_t scene(unsigned x, unsigned y, unsigned frame, unsigned w, unsigned h)
{
    assert(w == 1568 && h == 904 && x < w && y < h);
    ++pixels;
    if (bad_light && x == w - 1 && y == h - 1) return 4096;
    /* Alternating absolute brightness, known spatial gradient. */
    if (frame == 80) return 4095;
    return (uint16_t)(x + y + (frame % 2) * 512);
}

static void descriptor(uint32_t addr)
{
    idt[0x17dc / 4] = POOL;
    idt[0x108c / 4] = addr / 4 - 0x100;
    idt[0x1098 / 4] = addr / 4 - 0x40;
    idt[0x109c / 4] = addr / 4;
    idt[0x10a4 / 4] = addr / 4 + 0xe80;
    idt[0x10b0 / 4] = addr / 4 - 0x80;
    idt[0x10bc / 4] = addr / 4 + 0xf00;
    idt[0x310 / 4] = 1;
}

static bool cmd(unsigned c)
{
    return idt_grid_request_c(&grid, idt, WORDS(idt), c, read_ddr, &storage);
}
static bool begin(unsigned frame)
{
    return idt_grid_begin_c(&grid, frame, l2, WORDS(l2));
}
static bool finish(unsigned frame)
{
    return idt_grid_finish_c(&grid, idt, WORDS(idt), frame, scene,
                             read_ddr, write_ddr, &storage);
}
static void prepare(unsigned frame)
{
    descriptor(frame % 2 ? SLOT0 : SLOT1);
    assert(begin(frame) && cmd(2) && cmd(4));
    assert(idt[IDT_GRID_STATUS_C] == 0xa5010000u);
}
static void verify(unsigned frame)
{
    unsigned k = (frame + 1) % 2;
    const uint8_t *p = storage.slot[k];
    uint64_t total = 0;
    for (unsigned j = 0; j < 9; ++j) {
        unsigned y0 = j * 904 / 9, y1 = (j + 1) * 904 / 9;
        for (unsigned i = 0; i < 11; ++i, p += 12) {
            unsigned x0 = i * 1568 / 11, x1 = (i + 1) * 1568 / 11;
            unsigned n = (x1 - x0) * (y1 - y0);
            unsigned two_avg = x0 + x1 + y0 + y1 - 2 + 1024 * (frame % 2);
            uint32_t sum = frame == 80 ? 4095 * 32 * n : n * two_avg * 16;
            assert((idt_grid_le_c(p) & 65535u) == n);
            assert(idt_grid_le_c(p + 4) == sum);
            assert(p[2] == 0x73 && p[3] == 0x73);
            assert(idt_grid_le_c(p + 8) == (frame == 80 ? 4095u * 32u : two_avg * 16u));
            total += sum;
        }
    }
    for (unsigned i = 0x4a4; i < 0x600; ++i) assert(storage.slot[k][i] == 0x73);
    printf("frame=%u dma=%08x samples=%u sum=%llu\n", frame,
           (unsigned)grid.dma, pixels, (unsigned long long)total);
}
int main(int argc, char **argv)
{
    if (argc == 2 && !strcmp(argv[1], "--stdin")) {
#ifdef _WIN32
        assert(_setmode(_fileno(stdin), _O_BINARY) != -1);
#endif
        storage.size = fread(storage.image, 1, 0x28d90, stdin);
        assert(storage.size == 0x28d90);
        assert(fread(storage.desc, 1, sizeof(storage.desc), stdin) == sizeof(storage.desc));
        assert(fgetc(stdin) == EOF && !ferror(stdin));
        puts("local table #12 and two DMA descriptors");
    } else {
        assert(argc == 1);
        profile(&storage);
        puts("sparse fixture");
    }
    memset(storage.slot, 0x73, sizeof(storage.slot));
    assert(IDT_GRID_BYTES_C == 0x4a4);
    idt[0] = idt[1] = 1;
    idt[0x30 / 4] = IMAGE;
    idt[0x110 / 4] = 0x40000;
    idt[IDT_GRID_STATUS_C] = 0xa5010000u;
    l2[0x18 / 4] = 0x20000;
    l2[0x1c / 4] = 0x0389061f;
    l2[0xcc / 4] = 0x00e20188;
    l2[0xd0 / 4] = 0x03880620;
    descriptor(SLOT0);
    assert(!begin(66) && !cmd(2) && !cmd(4) && !finish(66));
    const unsigned tags[] = {0, 8, 0x1c, 0x28cb0, 0xa400, 0xa408,
                             0xa9f4, 0xaa20, 0xaa44, 0xb184};
    for (unsigned i = 0; i < WORDS(tags); ++i) {
        storage.image[tags[i]] ^= 1;
        assert(!cmd(1));
        storage.image[tags[i]] ^= 1;
    }
    assert(cmd(1));
    assert(begin(66) && !cmd(4) && !finish(66));
    assert(begin(66) && cmd(2) && !finish(66));
    assert(begin(66) && cmd(2));
    descriptor(SLOT1);
    assert(!cmd(4) && !finish(66));
    l2[0xd0 / 4] ^= 8;
    assert(!begin(66));
    l2[0xd0 / 4] ^= 8;
    assert(pixels == 0 && !storage.writes);
    for (unsigned frame = 67; frame <= 70; ++frame) {
        pixels = 0;
        prepare(frame);
        assert(finish(frame));
        assert(idt[IDT_GRID_STATUS_C] == 0xa5011000u);
        assert(!finish(frame) && pixels == 1568 * 904);
        verify(frame);
    }
    prepare(71); assert(!finish(72));
    prepare(72); descriptor(SLOT0); assert(!finish(72));
    prepare(73); idt[0x109c / 4] = 0x1f33f7c / 4; assert(!finish(73));
    prepare(74); idt[1] = 0; assert(!finish(74)); idt[1] = 1;
    prepare(75); bad_light = true; assert(!finish(75)); bad_light = false;
    prepare(76); storage.fail_rd = true; assert(!finish(76)); storage.fail_rd = false;
    prepare(77); storage.fail_wr = true; assert(!finish(77)); storage.fail_wr = false;
    prepare(78); assert(begin(79) && !finish(79));
    prepare(79); storage.desc[0][0x18] ^= 1;
    assert(!finish(79));
    assert(begin(79) && cmd(2) && !cmd(4) && !finish(79));
    storage.desc[0][0x18] ^= 1;
    assert(storage.writes == 4 && idt[IDT_GRID_STATUS_C] == 0xa5010000u);
    prepare(80);
    pixels = 0;
    assert(finish(80));
    verify(80);
    assert(storage.writes == 5);
    assert(!idt_grid_begin_c(&grid, 81, l2, 0xd0 / 4));
    assert(!idt_grid_request_c(&grid, idt, 1, 1, read_ddr, &storage));
    puts("IDT grid PASS 99 cells, command pair, slots, bounds, no stale DMA");
    return 0;
}
