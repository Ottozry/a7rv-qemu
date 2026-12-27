"""AP ports-only ADC self-test deadline. No guest edits or live services.

In v9c/pair/build.py topology(src), call after base_topology:
    from manual.adc_deadline import with_deadline
    src = with_deadline(src, P / 'gfx/pad.inc')
Does not modify the shared pad source or register an extra timer.
"""
from pathlib import Path


def render(pad):
    text=Path(pad).read_text(encoding='utf-8')
    def replace(a,b):
        nonlocal text
        if text.count(a)!=1:
            raise ValueError('ADC source changed: '+a[:45])
        text=text.replace(a,b)
    replace('#ifdef R5_LIVE\n/* Conversion 1','/* Conversion 1')
    replace('        r5_adc_complete(a);\n    }\n}\n#endif',
            '        r5_adc_complete(a);\n    }\n}')
    replace('    if(off==12||off==16)r5_adc_sample_deadline(a);\n','')
    before='    uint16_t v=a->r[off>>1];'
    replace(before,'''    /* In ports the first start is synchronously read back by LIRO.
     * Complete only a pending first conversion whose own original
     * virtual deadline has elapsed. No wall clock or service hooks. */
    if (off==4 || off==12 || off==16) r5_adc_sample_deadline(a);
'''+before)
    return text


def with_deadline(src,pad):
    marker='#include "pad.inc"'
    if src.count(marker)!=1:
        raise ValueError('expected a single AP pad include')
    if '#define R5_LIVE' in src:
        raise ValueError('this ADC adaptation is for the AP ports build only')
    return src.replace(marker,render(pad))
