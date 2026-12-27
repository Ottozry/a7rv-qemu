"""Print a standalone C test of the AP ADC MMIO and deadline code.

Uses the source adaptation in adc_deadline.py. Compile only the generated
device fragment and local timer stubs. No board, VM or guest services.
"""
from pathlib import Path
from adc_deadline import render

pad=Path(__file__).resolve().parents[2]/'gfx/pad.inc'
source=render(pad)
print(r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <inttypes.h>
typedef uint64_t hwaddr;
typedef struct {int64_t when; unsigned pending;} QEMUTimer;
typedef struct {unsigned up,edges;} Wire;
typedef Wire *qemu_irq;
static int64_t now;
enum { QEMU_CLOCK_VIRTUAL=0 };
static int64_t qemu_clock_get_ns(int clock){assert(clock==0);return now;}
static int timer_pending(QEMUTimer *p){return p->pending!=0;}
static int64_t timer_expire_time_ns(QEMUTimer *p){return p->when;}
static void timer_del(QEMUTimer *p){p->pending=0;}
static void timer_mod(QEMUTimer *p,int64_t when){p->when=when;p->pending=1;}
static void qemu_irq_raise(qemu_irq irq){assert(!irq->up);irq->up=1;irq->edges++;}
static void qemu_irq_lower(qemu_irq irq){irq->up=0;}
typedef struct R5Pad R5Pad;
typedef struct {
    R5Pad *pad;
    QEMUTimer *conversion;
    qemu_irq irq;
    unsigned id,busy,done,starts,reads,acks,pressed,last;
    uint16_t r[0x800];
} R5Adc;
struct R5Pad { R5Adc dev[2]; uint16_t drive; FILE *trace; uint32_t contacts; };
#define R5_PANEL_DMA
#define G_N_ELEMENTS(x) (sizeof(x)/sizeof((x)[0]))
''')
print(source[source.index('static void r5_adc_complete'):source.index('static const MemoryRegionOps r5_adc_ops')])
print(r'''
int main(void) {
    R5Pad p={0};
    QEMUTimer t[2]={{0}};
    Wire line[2]={{0}};
    p.trace=stderr;
    p.drive=686;
    for(unsigned unit=0;unit<2;unit++){
        R5Adc *d=&p.dev[unit];
        unsigned offset=unit<<12;
        d->id=unit;d->irq=&line[unit];d->conversion=&t[unit];
        now=100000+10000*unit;
        r5_adc_store(&p,offset,1,2);
        r5_adc_store(&p,offset+4,1,2);
        assert(d->busy && t[unit].when==now+1000);
        now+=999;
        assert(r5_adc_load(&p,offset+4,2)==1 && timer_pending(&t[unit]));
        assert(!line[unit].up && !d->done);
        now++;
        assert(r5_adc_load(&p,offset+4,2)==1 && !timer_pending(&t[unit]));
        assert(!d->busy && d->done && line[unit].up && line[unit].edges==1);
        assert(r5_adc_load(&p,offset+12,2)&1);
        assert(r5_adc_load(&p,offset+20,2)==(unit?1023:686));
        r5_adc_store(&p,offset+12,0x111,2);
        assert(!line[unit].up && !d->done);
        assert(!(r5_adc_load(&p,offset+12,2)&1));
        r5_adc_store(&p,offset+4,1,2);
        now+=1200;
        (void)r5_adc_load(&p,offset+4,2);
        assert(timer_pending(&t[unit]) && !line[unit].up && d->busy);
        timer_del(&t[unit]);
        r5_adc_complete(d);
        assert(line[unit].up && line[unit].edges==2);
        r5_adc_store(&p,offset+12,0x111,2);
    }
    puts("PASS ADC0/1 deadline, IRQ uniqueness, W1C, contact isolation, periodic timer");
    return 0;
}
''')
