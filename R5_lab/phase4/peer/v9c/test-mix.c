/* Host-only, no guest or product assets. */
#include <assert.h>
#include <stdio.h>
#include "mix-rgba.h"
int main(void)
{
    uint32_t a[32]={[0]=1,[8]=0x3d2a1000,[9]=1280,[11]=479};
    uint32_t w[32]={[0]=1,[6]=0x300,[8]=0xfe8f2000,[9]=1280,[11]=479};
    MixPlaneC v;
    assert(mix_plane_c(a,0,&v) && v.addr==a[8] && v.rows==480 && v.pitch==1280);
    assert(mix_plane_c(w,1,&v) && v.addr==0xfe8f2000 && v.rows==480 && v.pitch==1280);
    w[8]=0x8f2000; w[6]=0x3fe;
    assert(mix_plane_c(w,1,&v) && v.addr==0xfe8f2000);
    w[8]=0xcef000;assert(!mix_plane_c(w,1,&v));
    a[0]=0;assert(!mix_plane_c(a,0,&v));
    a[0]=1;a[11]=0xffffffff;assert(!mix_plane_c(a,0,&v));
    a[11]=479;a[9]=1279;assert(!mix_plane_c(a,0,&v));
    a[9]=1280;a[10]=0xffffffff;assert(!mix_plane_c(a,0,&v));
    assert(mix_over_c(0xf00f,0x00f8)==0x708f);
    for(unsigned i=0;i<65536;i++){
        assert(mix_over_c(i,0x0000)==i);
        assert(mix_over_c(i,0x123f)==0x123f);
        if(i&15)assert(mix_over_c(0,i)==i);
    }
    puts("PASS mixer descriptor, split AXI address, bounds, RGBA4444 endpoints and alpha.");
}
