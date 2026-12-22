/* SPDX-License-Identifier: GPL-2.0-or-later
 * A queued edge may be issued only after LIRO has set the interrupt target
 * and trigger type. Keep the PE status unchanged. Never duplicate a delivered
 * interrupt or update the GIC pending, mask or active state from the device. */
static bool r5_edge_ready(R5Gfx *g){
    GICState *s=g->dist;
    if(!s||s->num_irq<=54)return false;
    const gic_irq_state *irq=&s->irq_state[54];
    unsigned cpu=s->irq_target[54];
    if(!cpu||!irq->enabled||!irq->edge_trigger){
        if(!g->deferred || g->deferred==999)
            fprintf(g->trace,"PE_DEFER mask=%x cpu=%x trigger=%u\n",
                    irq->enabled,cpu,irq->edge_trigger);
        g->deferred++;
        if(!timer_pending(g->drain))
            timer_mod(g->drain,qemu_clock_get_ns(QEMU_CLOCK_VIRTUAL)+1000000);
        return false;
    }
    if(g->edges<3||g->deferred)
        fprintf(g->trace,"PE_EDGE n=%u cpu=%x mask=%x trigger=%u deferred=%u\n",
                g->edges+1,cpu,irq->enabled,irq->edge_trigger,g->deferred);
    g->edges++;
    g->deferred=0;
    return true;
}
