"""Six offline rounds for the real screen renderer, ucode events and delivery."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from helpers import TOP, ucode

NATIVE = TOP / 'devices/u30pro/native/tools'
OVERLAY = TOP / 'devices/u30pro/overlay'
PROJECT = OVERLAY / 'usr/share/ucode/u30pro/traffic-screen.uc'
LIB = TOP / 'openwrt/luci-app-mu300/root/usr/libexec/unisoc-modem'


@unittest.skipUnless(os.name == 'posix', 'native screen fixtures require POSIX')
class ScreenTraffic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='u30pro-screen-traffic-')
        cls.base = Path(cls.tmp.name)
        code = r'''#define UI_HOST
#define UI_RUN "TEST_RUN"
#define main simulator_main
#include "u30pro_ui.c"
#undef main
#include <assert.h>
static void frame(int kind, const char *key, unsigned check) {
 char n[24];
 feed_set("traffic_ready","1");feed_set("traffic_slot","0");
 snprintf(n,sizeof n,"%d",kind);feed_set("traffic_alert",n);
 snprintf(n,sizeof n,"%u",check);feed_set("traffic_check",n);
 feed_set("traffic_key",(char *)key);feed_set("traffic_label","内置卡1");
 feed_set("traffic_used","190000000000");feed_set("traffic_limit","190000000000");
 feed_set("traffic_today","1260000000");feed_set("traffic_month","12800000000");
 feed_set("traffic_alert_used","190000000000");feed_set("traffic_end","2027-01-01");
 traffic_receive();
}
static void tap(int x,int y) {
 compose();ui_touch(T_DOWN,x,y,vclock);g_ms=vclock+=40;ui_touch(T_UP,x,y,vclock);compose();
}
int main(int argc,char **argv) {
 assert(argc==2);ui_init_canvases();g_ms=vclock=10000;last_act=g_ms;D.feed_ok=1;
 assert(gx_has_all(FN14,"套餐剩余本周期上滑查看明细今日用量本月用量下次重置流量统计暂不可用已达断网线正在暂停上网请留意用量"));
 assert(gx_has_all(FN16,"流量提醒好的不限量"));
 int group=atoi(argv[1]);
 if(group==1) {
  for(int p=0;p<NPAGES;p++) {
   page=p;frame(1,"cycle-limit",0);assert(traffic_popup);compose();
   assert(nhits==1 && hits[0].id==H_TRAFFIC_OK && hits[0].w==108 && hits[0].h==44);
   tap(120,195);assert(!traffic_popup && page==p);
   frame(1,"cycle-limit",0);assert(!traffic_popup);
   frame(0,"",0);
  }
  frame(3,"cutoff",0);tap(120,195);assert(!traffic_popup);
  go_sleep();assert(asleep);wake();assert(!asleep && traffic_waiting && !traffic_popup);
  frame(3,"cutoff",traffic_check-1);assert(traffic_waiting && !traffic_popup);
  frame(3,"cutoff",traffic_check);assert(!traffic_waiting && traffic_popup);
  tap(120,195);frame(3,"cutoff",traffic_check);assert(!traffic_popup);
  // Every true off -> on edge requests a fresh check; an on -> on request does not.
  for(int i=0;i<8;i++) {
   unsigned n=traffic_check;go_sleep();wake();assert(traffic_check==n+1);
   wake();assert(traffic_check==n+1);
   frame(3,"cutoff",traffic_check);assert(traffic_popup);tap(120,195);
  }
  // Simple warnings remain acknowledged across wakes; cutoff reminders repeat.
  frame(1,"warn",traffic_check);tap(120,195);go_sleep();wake();
  frame(1,"warn",traffic_check);assert(!traffic_popup);
  frame(3,"cutoff",traffic_check);tap(120,195);go_sleep();wake();
  frame(0,"",traffic_check);assert(!traffic_popup && !traffic_waiting);
  // Failed or old replies cannot paint a stale warning on wake.
  feed_set("traffic_ready","0");traffic_receive();assert(!traffic_popup);
  frame(3,"new",traffic_check);assert(traffic_popup);
 } else if(group==2) {
  page=PG_SIGNAL;locked=lock_on=1;pin_mode=PIN_LOCKSCR;
  frame(3,"cutoff",0);compose();assert(traffic_popup && nhits==1);
  ui_key(102,100);assert(page==PG_SIGNAL && locked);
  // Swipes and long holds on the global dialog never navigate or unlock.
  ui_touch(T_DOWN,180,120,vclock);g_ms=vclock+=20;
  ui_touch(T_MOVE,40,120,vclock);ui_touch(T_UP,40,120,vclock);
  assert(page==PG_SIGNAL && locked && traffic_popup);
  tap(120,195);assert(locked && pin_mode==PIN_LOCKSCR && !traffic_popup);
  frame(2,"pending",0);compose();assert(traffic_popup);
  D.bat_ok=D.charging=1;D.bat_pct=78;assert(!charging_animation_visible());
  wp_live_pages=LIVE_HOME;assert(!live_here());
  wp_live_pages=LIVE_POPUP;assert(live_here());wp_live_pages=-1;
  IncomingCall calls[1]={{.id="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",.number="10086",.label="内置卡1"}};
  incoming_replace(calls,1);compose();assert(incoming_visible() && nhits==2);
  incoming_replace(calls,0);compose();assert(traffic_popup && nhits==1);
  ui_key(116,POWER_HOLD_MS);compose();assert(power_menu && nhits>1);
  power_menu=0;compose();assert(traffic_popup);tap(120,195);
  // Clearing/rollover removes an open popup. Partial unrelated feed does not.
  frame(1,"rollover",0);feed_set("high_rail","1");traffic_receive();assert(traffic_popup);
  frame(0,"",0);assert(!traffic_popup);
  frame(1,"sim0",0);tap(120,195);
  feed_set("traffic_ready","0");traffic_receive();assert(!traffic_popup);
  frame(1,"sim1",0);feed_set("traffic_slot","1");traffic_receive();assert(traffic_popup);
  tap(120,195);frame(1,"sim0",0);assert(!traffic_popup);
  // No wakeups in charge-only mode and no loss of its existing screen behavior.
  charger_only=1;unsigned n=traffic_check;asleep=1;wake();assert(n==traffic_check);
 } else if(group==3) {
  frame(0,"",0);feed_set("traffic_used","28440000000");
  char b[32];fmt_traffic(190000000000ull,b,sizeof b);assert(!strcmp(b,"190.00 GB"));
  fmt_traffic(1260000000ull,b,sizeof b);assert(!strcmp(b,"1.26 GB"));
  char pair[80];fmt_traffic_pair(28440000000ull,190000000000ull,pair,sizeof pair);
  assert(!strcmp(pair,"已用 28.44 / 190 GB") && gx_text_w(FN14,pair)<=152);
  fmt_traffic_pair(512000000ull,190000000000ull,pair,sizeof pair);assert(gx_text_w(FN14,pair)<=152);
  assert(gx_has_all(FN12,"今日用量套餐剩余已用请稍后重试"));
  page=PG_TRAFFIC;compose();shot_write(UI_RUN,"traffic-overview");
  assert(nhits==1 && hits[0].id==H_OPEN_TRAFFIC && hits[0].w==164);
  assert(hits[0].x==38 && abs((240-hits[0].y-hits[0].h)-46)<=2);
  // Both columns and the footer are one target, even before the menu was opened.
  tap(78,150);assert(page==PG_FUNC && fn_entries[fn_sub].fn==FN_TRAFFIC);
  page=PG_TRAFFIC;fn_sub=-1;compose();tap(162,150);
  assert(page==PG_FUNC && fn_entries[fn_sub].fn==FN_TRAFFIC && !press_on);
  page=PG_TRAFFIC;fn_sub=-1;compose();tap(120,186);
  assert(page==PG_FUNC && fn_entries[fn_sub].fn==FN_TRAFFIC);
  // A horizontal swipe across the card remains page navigation, not a tap.
  page=PG_TRAFFIC;fn_sub=-1;compose();
  ui_touch(T_DOWN,185,145,vclock);g_ms=vclock+=40;
  ui_touch(T_MOVE,60,145,vclock);g_ms=vclock+=40;ui_touch(T_UP,60,145,vclock);
  assert(fn_sub==-1);
  page=PG_TRAFFIC;anim_on=0;tx_off=0;compose();
  fn_build();assert(fn_entries[FN_DATA_SIM].fn==FN_DATA_SIM && fn_entries[FN_TRAFFIC].fn==FN_TRAFFIC);
  assert(strcmp(fn_builtin_icons[FN_SYSTEM],fn_builtin_icons[FN_TRAFFIC]));
  page=PG_FUNC;fn_sub=-1;scroll_pos[0]=216;compose();shot_write(UI_RUN,"system-icon");
  assert(gx_has_all(FN14,"认证信息设备型号中国制造中兴通讯股份有限公司"));
  assert(gx_has_all(FN12,"进网许可设备号上滑查看更多"));
  fn_open(FN_CERT);compose();assert(fn_entries[fn_sub].fn==FN_CERT && scroll_max[1]>100);
  feed_set("imei","000000000000000");scroll_pos[1]=scroll_max[1];compose();
  assert(!strcmp(D.imei,"000000000000000") && nhits==1 && hits[0].id==H_BACK);
  feed_set("imei","");compose();assert(D.imei[0]==0);
  fn_open(FN_TRAFFIC);page=PG_FUNC;compose();assert(scroll_max[1]>150);
  shot_write(UI_RUN,"traffic-detail");
  scroll_pos[1]=scroll_max[1];compose();shot_write(UI_RUN,"traffic-detail-lower");
  assert(scroll_live==1 && nhits==1 && hits[0].id==H_BACK);
  feed_set("traffic_plan","超长套餐名称用来验证屏幕按宽度截断不会挤出圆形区域");
  feed_set("traffic_limit","0");page=PG_TRAFFIC;fn_sub=-1;compose();shot_write(UI_RUN,"traffic-unlimited");
  tap(162,150);assert(page==PG_FUNC && fn_entries[fn_sub].fn==FN_TRAFFIC);
  // Known zero use, over-quota and large values keep navigation available.
  feed_set("traffic_today","0");feed_set("traffic_limit","1000");feed_set("traffic_used","2000");
  page=PG_TRAFFIC;fn_sub=-1;compose();tap(78,150);assert(fn_entries[fn_sub].fn==FN_TRAFFIC);
  feed_set("traffic_today","100000000000000");feed_set("traffic_limit","100000000000000");
  page=PG_TRAFFIC;fn_sub=-1;compose();
  feed_set("traffic_ready","0");traffic_receive();compose();assert(!traffic_popup);
  tap(120,150);assert(page==PG_FUNC && fn_entries[fn_sub].fn==FN_TRAFFIC);
  frame(3,"cutoff",0);compose();shot_write(UI_RUN,"traffic-cutoff");
 } else if(group==5) {
  assert(gx_has_all(FN16,"自动休眠已选不休眠分钟小时"));
  feed_set("wifi_sleep_ready","1");feed_set("wifi_sleep_minutes","10");feed_set("wifi_sleeping","1");
  page=PG_FUNC;fn_build();fn_open(FN_WIFI);compose();
  assert(!wifi_sleep_menu && !strcmp(wifi_sleep_label(),"10 分钟"));
  int toggle_y=-1,sleep_y=-1;
  for(int i=0;i<nhits;i++){if(hits[i].id==H_WIFI_TOGGLE)toggle_y=hits[i].y;if(hits[i].id==H_WIFI_SLEEP_OPEN)sleep_y=hits[i].y;}
  assert(toggle_y>=0 && sleep_y==toggle_y+50);
  do_action(H_WIFI_SLEEP_OPEN);compose();assert(wifi_sleep_menu);
  for(int i=0;i<6;i++) {
   do_action(H_WIFI_SLEEP_TIME+i);assert(D.wifi_sleep_minutes==10);
  }
  feed_set("wifi_sleep_minutes","30");assert(!strcmp(wifi_sleep_label(),"30 分钟"));
  do_action(H_BACK);assert(!wifi_sleep_menu && fn_sub==FN_WIFI);
  do_action(H_BACK);assert(fn_sub==-1);
  feed_set("wifi_sleep_ready","0");assert(!strcmp(wifi_sleep_label(),"--"));
 } else if(group==6) {
  assert(gx_has_all(FN14,"已触发达量断网关闭当前卡的功能并开启数据？取消"));
  assert(gx_has_all(FN16,"关闭保护并开启"));assert(gx_has_all(FB22,"开启数据"));
  sheet=SH_CTRL;sheet_pos=1;sheet_anim=0;D.data_ready=1;D.data_enabled=0;D.data_slot=0;
  compose();int data_y=-1,redial_y=-1;
  for(int i=0;i<nhits;i++) {
   assert(hits[i].id!=H_THEME);
   if(hits[i].id==H_DATA_TOGGLE){assert(hits[i].x==92);data_y=hits[i].y;}
   if(hits[i].id==H_RECONNECT){assert(hits[i].x==64);redial_y=hits[i].y;}
  }
  assert(data_y==42 && redial_y==132);shot_write(UI_RUN,"data-control");
  do_action(H_DATA_TOGGLE);assert(data_toggle_busy_until && !D.data_enabled && !data_confirm);
  unsigned token=data_toggle_request;do_action(H_DATA_TOGGLE);assert(token==data_toggle_request);
  data_toggle_complete(token-1,0,1,1,"");assert(data_toggle_busy_until && !data_confirm);
  data_toggle_complete(token,1,1,1,"");assert(data_toggle_busy_until && !data_confirm);
  data_toggle_complete(token,0,1,1,"");compose();assert(data_confirm && !data_toggle_busy_until && nhits==2);
  assert(hits[0].id==H_DATA_CONFIRM && hits[1].id==H_DATA_CANCEL);shot_write(UI_RUN,"data-cutoff-confirm");
  ui_key(102,100);assert(data_confirm);tap(120,194);assert(!data_confirm && !data_toggle_busy_until && !D.data_enabled);
  do_action(H_DATA_TOGGLE);data_toggle_complete(data_toggle_request,0,1,1,"");
  D.data_slot=1;do_action(H_DATA_CONFIRM);assert(!data_confirm && !data_toggle_busy_until);
  D.data_slot=0;do_action(H_DATA_TOGGLE);data_toggle_complete(data_toggle_request,0,1,1,"");
  tap(120,148);assert(data_toggle_busy_until && !data_confirm && !D.data_enabled);
  data_toggle_complete(data_toggle_request,0,1,0,"");assert(!data_toggle_busy_until && !D.data_enabled);
  do_action(H_DATA_TOGGLE);go_sleep();data_toggle_complete(data_toggle_request,0,1,1,"");assert(!data_confirm);
  wake();traffic_waiting=0;traffic_popup=0;D.data_ready=0;do_action(H_DATA_TOGGLE);assert(!data_toggle_busy_until);
 } else if(group==4) {
  // Sustained event replay, including acknowledgement, faults and wake races.
  for(int i=0;i<12000;i++) {
   unsigned n=traffic_check;frame(3,"sustained",n);traffic_ack();
   frame(3,"sustained",n);assert(!traffic_popup);
   if(i%20==0) {
    go_sleep();wake();frame(3,"sustained",n);assert(!traffic_popup);
    frame(3,"sustained",traffic_check);assert(traffic_popup);traffic_ack();
   }
   if(i%11==0) {feed_set("traffic_ready","0");traffic_receive();assert(!traffic_popup);}
  }
 }
 return 0;
}
'''.replace('TEST_RUN', str(cls.base))
        (cls.base / 'test.c').write_text(code)
        cls.binary = cls.base / 'screen'
        compiled = subprocess.run(['gcc', '-std=gnu11', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
                        '-fsanitize=undefined', '-fno-sanitize-recover=all',
                        '-I', str(NATIVE), str(cls.base / 'test.c'), '-lm', '-o', str(cls.binary)],
                       capture_output=True, text=True)
        if compiled.returncode:
            raise AssertionError(compiled.stdout + compiled.stderr)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_data_toggle_layout_confirmation_and_stale_results(self):
        self.native(6)

    def test_wifi_sleep_native_layout_choices_and_back(self):
        self.native(5)

    def native(self, group):
        result = subprocess.run([str(self.binary), str(group)], capture_output=True, text=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stdout[-3000:] + result.stderr)

    def uc(self, program):
        cmd = ucode()
        if not cmd:
            self.skipTest('real ucode interpreter required')
        source = PROJECT.read_text().replace('export function ', 'function ')
        result = subprocess.run(cmd + ['-e', source + '\n' + program], capture_output=True, text=True, timeout=35)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_round1_projection_uses_existing_accounting_and_quota_semantics(self):
        self.uc(r'''
function check(v,label) {if(!v)die(label);}
let s={slot:0,clock_ok:true,cycle_used:28.44e9,monthly_limit:190e9,daily_limit:0,
 today_used:1.26e9,month_used:12.8e9,cycle_start:'2026-11-10',cycle_end:'2026-12-10'};
let q={enabled:false,limit_gb:190}, run={active_slot:0,blocked:true}, wan={up:0,autostart:false,pending:false};
function p() {return project({status:s},q,run,wan,'0','内置卡2');}
let a=p();check(a.traffic_ready==1 && a.traffic_alert==0 && a.traffic_used==28.44e9,'ledger projection');
check(a.traffic_label=='内置卡2' && a.traffic_end=='2026-12-10','physical label/date');
s.cycle_used=190e9;check(p().traffic_alert==1,'disabled cutoff must only warn');
q.enabled=true;check(p().traffic_alert==3,'confirmed cutoff');
wan.up=1;check(p().traffic_alert==2,'not yet down must not claim disconnected');
wan.up=0;run.active_slot=1;check(p().traffic_alert==2,'other SIM policy result');
wan.pending=true;check(p().traffic_alert==2,'pending teardown is not confirmed down');wan.pending=false;
run.active_slot=0;run.error='failure';check(p().traffic_alert==2,'failed policy cannot claim success');
delete run.error;q.enabled=false;s.monthly_limit=0;check(p().traffic_alert==0,'unlimited');
s.daily_limit=1e9;a=p();check(a.traffic_alert==1 && a.traffic_daily==1 && a.traffic_alert_used==s.today_used,'daily warning');
let key=a.traffic_key;s.today_used=2e9;check(p().traffic_key==key,'usage changes must not repeat warning');
s.daily_limit=0;q.enabled=true;check(p().traffic_alert==3,'cutoff independent of plan quota');
s.clock_ok=false;check(p().traffic_ready==0,'unsynchronized clock');s.clock_ok=true;
s.mapping_error=true;check(p().traffic_ready==0,'duplicate mapping');delete s.mapping_error;
s.slot=1;check(p().traffic_ready==0,'cross-slot snapshot');
check(project(null,q,run,wan,'0','').traffic_ready==0,'service unavailable');
''')

    def test_round2_global_dialog_acknowledgement_and_every_wake(self):
        self.native(1)

    def test_round3_lock_incoming_power_and_selection_faults(self):
        self.native(2)

    def test_round4_layout_navigation_units_and_empty_state(self):
        self.native(3)

    def test_round5_real_ucode_event_dispatch(self):
        source = (OVERLAY / 'usr/sbin/u30pro-ui-feed').read_text()
        body = source[source.index('let requested='):source.index('uloop.run();')]
        self.uc(r'''
let listeners={},timers=[],frames=[],reads=0,flip=false;
let files={
 '/etc/unisoc-modem/traffic/policy.json':{slots:{'0':{enabled:true,limit_gb:190},'1':{enabled:false,limit_gb:0}}},
 '/run/unisoc-modem-traffic/policy-status.json':{active_slot:0,blocked:true}};
const fs={readfile:p=>p in files?sprintf('%J',files[p]):'',stat:()=>null,mkdir:()=>true,writefile:()=>true,rename:()=>true};
const config={unload:()=>true,load:()=>true,get:(p,s,k)=>k=='data_interface'?'wan':'0'};
let view={modem:{data_sim:0},wan:{up:0,autostart:false,pending:false}};
function info() {return view;}
function status() {return {};}
function carrier_name(v) {return v || '';}
const client={status:()=>({})};
let panel={traffic_check:7}, ledger={status:{slot:0,clock_ok:true,cycle_used:190e9,monthly_limit:190e9,
 daily_limit:0,today_used:1e9,month_used:12e9,cycle_start:'2026-12-01',cycle_end:'2027-01-01'}};
const bus={listener:(n,f)=>{listeners[n]=f;return {};},call:(o,m,a)=>{
 if(o=='u30pro.panel' && m=='status')return panel;
 if(o=='u30pro.panel' && m=='feed'){push(frames,a);return {};}
 if(o=='mu300dash' && m=='sim_get')return {physical:{ready:true,active_card:1}};
 if(o=='network.interface.wan')return view.wan;
 if(o=='unisoc.traffic'){
  reads++;if(flip){flip=false;view.modem.data_sim=1;listeners['mu300.sim-state']('',{});}
  return ledger;
 }
 return {};
}};
const uloop={timer:(d,f)=>{let t;t={delay:d,callback:f,set:n=>{t.delay=n;}};push(timers,t);return t;},signal:()=>({}),end:()=>true};
BODY
function check(v,label){if(!v)die(label);}
function refresh(){traffic_timer.delay=-1;traffic_timer.callback();}
refresh();check(reads==1 && frames[-1].data.traffic_alert=='3','initial cutoff');
check(frames[-1].data.traffic_check=='7','recover missed wake/feeder restart');
check(traffic_timer.delay==-1,'refresh must not rearm itself');
panel.traffic_check=8;listeners['u30pro.panel.request']('',{request:'traffic_wake',check:8});
check(traffic_timer.delay==1,'wake one-shot deadline');refresh();
check(frames[-1].data.traffic_check=='8','wake response sequence');
listeners['unisoc.traffic']('',{});check(traffic_timer.delay==1,'accounting event');refresh();
listeners['network.interface']('',{interface:'wan'});check(traffic_timer.delay==1,'WAN policy event');refresh();
flip=true;refresh();check(frames[-1].data.traffic_ready=='0','old SIM frame must be discarded');
ledger.status.slot=1;ledger.status.cycle_used=0;refresh();check(frames[-1].data.traffic_slot=='1' && frames[-1].data.traffic_alert=='0','new SIM projection');
listeners['ubus.object.remove']('',{path:'unisoc.traffic'});check(frames[-1].data.traffic_ready=='0','owner removal');
listeners['ubus.object.add']('',{path:'unisoc.traffic'});check(traffic_timer.delay==1,'owner recovery');
ledger=null;refresh();check(frames[-1].data.traffic_ready=='0','failed RPC withdrawal');
panel.screen_on=false;let before=reads;refresh();check(reads==before,'sleeping screen queried accounting');
panel.screen_on=true;
'''.replace('BODY', body))

    def test_round6_sustained_events_and_no_duplicate_popup(self):
        self.native(4)

    def test_actual_ubusd_accounting_and_feeder_lifecycle(self):
        image = os.environ.get('U30PRO_ROOTFS_IMAGE', 'mu300-openwrt-ra-native:25.12.5')
        result = subprocess.run(['docker','run','--rm','--network','none','--cpus=1','--memory=128m',
            '--mount',f'type=bind,src={TOP},dst=/src,readonly', '--entrypoint','/bin/sh',
            image,'/src/tests/u30pro_screen_traffic_rpc.sh'],
            capture_output=True,text=True,timeout=40)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
