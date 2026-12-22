#define UNIT_TEST
#include "tasks.c"
#include <assert.h>
int main(void) {
    /* Synthetic proc lines only. Never inspect a host process. */
    assert(run(1,NULL)==64);
    char s[]="72 (App) Fw) S 1 2 3 4 5 6 7 8 9 10 61 9 0 0 0 0 0 0 123 0\n";
    struct task t={0};
    assert(parse_stat(s,&t) && t.start==123 && t.state=='S' && t.cpu==70);
    assert(!strcmp(t.name,"App__Fw"));
    assert(classify("MPGRM_GPE0")==GPE && classify("ExternalOSDIF")==DISPLAY);
    assert(classify("AppFw")==APP && classify("KeyTask")==INPUT);
    assert(classify("MenuCtrl")==MENU && classify("osalMsg")==MSG);
    t.id=72; t.ctx_valid=3;
    strcpy(t.wait,"osal_rcv_msg_tmo"); strcpy(t.name,"AppFw");
    before.t[0]=t; t.cpu+=8; t.vcs+=3; t.ics++;
    after.t[0]=t;
    t.id=90; strcpy(t.name,"MPGRM_GPE0"); before.t[1]=t; t.cpu+=130;after.t[1]=t;
    t.id=95; before.t[2]=t; t.start++; after.t[2]=t;
    before.count=after.count=3; after.at=1000;
    assert(report() && paired[0].ticks==130 && paired[1].ticks==8);
    char n1[]="/dev/dmm", n2[]="/dev/dmm\n", n3[]="/usr/lib/x.so";
    device(n1,0); device(n2,1); device(n3,1);
    assert(used==1 && devs[0].fds==1 && devs[0].maps==1);
    return 0;
}
