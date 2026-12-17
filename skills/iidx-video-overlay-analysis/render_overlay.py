#!/usr/bin/env python3
import argparse, bisect, csv, json, math, os, subprocess, sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont


W, H = 1920, 1080
PW = 640
OUTW, OUTH = W + PW, H
FPS = 60.0

FONT_REG = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FONT_BOLD = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'

def font(size, bold=False):
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)

F10=font(10); F12=font(12); F13=font(13); F14=font(14); F16=font(16); F18=font(18)
F20B=font(20,True); F24B=font(24,True); F28B=font(28,True); F34B=font(34,True); F44B=font(44,True)

# BGR colors for OpenCV overlay
C_L=(255,220,0)       # cyan-ish
C_R=(180,80,255)      # pink/purple
C_WHITE=(240,240,240)
C_GREEN=(80,220,80)
C_YELLOW=(0,220,255)
C_RED=(60,60,255)

LANE_RANGES = {'S':(84,156)}
for i in range(7):
    x0 = 174 + (500-174)*i/7
    x1 = 174 + (500-174)*(i+1)/7
    LANE_RANGES[str(i+1)] = (int(round(x0)), int(round(x1)))
LANES = ['S','1','2','3','4','5','6','7']
LANE_COLORS = {
    'S':(0,230,180),'1':(230,230,230),'2':(80,80,80),'3':(230,230,230),
    '4':(80,80,80),'5':(230,230,230),'6':(80,80,80),'7':(230,230,230)
}
# brighter draw colors in BGR
LANE_DRAW = {
    'S':(0,230,190),'1':(220,220,220),'2':(120,120,120),'3':(220,220,220),
    '4':(120,120,120),'5':(220,220,220),'6':(120,120,120),'7':(220,220,220)
}

RANKS=[('E',2/9),('D',3/9),('C',4/9),('B',5/9),('A',6/9),('AA',7/9),('AAA',8/9)]


def read_csv_dicts(path):
    with open(path, newline='') as f:
        return list(csv.DictReader(f))


def fnum(x, default=0.0):
    try:
        if x in ('', None): return default
        return float(x)
    except Exception:
        return default


def inum(x, default=0):
    try:
        if x in ('', None): return default
        return int(float(x))
    except Exception:
        return default


class Data:
    def __init__(self, paths):
        self.paths = paths
        self.hud = json.load(open(paths.hud_json))
        self.hand = json.load(open(paths.hand_overlay))
        self.input_summary = json.load(open(paths.input_summary))
        self.timeline = self.hud['timeline']
        self.final_idx = max(i for i,e in enumerate(self.timeline) if e.get('phase')=='gameplay')
        self.summary1 = self.hud['summary_1s']
        self.lane_rows = read_csv_dicts(paths.lane_csv)
        self.events = read_csv_dicts(paths.events_csv)
        self.density_rows = read_csv_dicts(paths.density_csv)
        self.event_times = [fnum(e['time_s']) for e in self.events]
        self.traj = self.hand['trajectory_15fps']
        self.traj_times = [r['t'] for r in self.traj]
        self.hand_timeline = self.hand['timeline_1s']
        self.duration = self.hud['metadata']['duration_sec']
        self.max_ex = self.hud['metadata']['max_ex_score']
        self.total_notes = self.hud['metadata']['total_notes']
        self.final = self.hud['result_ground_truth']
        self.hand_summary = json.load(open(paths.hand_summary)) if getattr(paths, 'hand_summary', '') else {}
        self.dense_nps = [fnum(r.get('total_events')) for r in self.density_rows]
        # 1s hand arrays
        self.ht_L = [fnum(r.get('L_palm_speed')) for r in self.hand_timeline]
        self.ht_R = [fnum(r.get('R_palm_speed')) for r in self.hand_timeline]
        self.ht_int = [fnum(r.get('intensity_0_100')) for r in self.hand_timeline]
        milestones = self.hud.get('milestones', {})
        self.gameplay_end_s = float(milestones.get('hud_active_end_sec') or self.timeline[self.final_idx].get('timestamp_sec') or 130.0)

    def hud_at(self,t):
        idx=int(round(t*10))
        idx=max(0,min(len(self.timeline)-1,idx))
        e=self.timeline[idx]
        if e.get('phase')=='gameplay':
            return e
        if t > self.gameplay_end_s + 0.1:
            return self.timeline[self.final_idx]
        return e

    def lane_at(self,t):
        idx=int(round(t*30))
        idx=max(0,min(len(self.lane_rows)-1,idx))
        return self.lane_rows[idx]

    def hand1_at(self,t):
        idx=int(round(t))
        idx=max(0,min(len(self.hand_timeline)-1,idx))
        return self.hand_timeline[idx]

    def traj_window(self,t,span=1.2):
        end=bisect.bisect_right(self.traj_times,t)
        start=bisect.bisect_left(self.traj_times,t-span)
        return self.traj[start:end]

    def events_between(self,t0,t1):
        a=bisect.bisect_left(self.event_times,t0)
        b=bisect.bisect_right(self.event_times,t1)
        return self.events[a:b]


def text_size(draw, xy, text, fnt):
    b=draw.textbbox(xy,text,font=fnt)
    return b[2]-b[0], b[3]-b[1]


def draw_text_outline(draw, xy, text, fnt, fill, outline=(0,0,0,220), width=2):
    x,y=xy
    for dx in range(-width,width+1):
        for dy in range(-width,width+1):
            if dx*dx+dy*dy <= width*width:
                draw.text((x+dx,y+dy),text,font=fnt,fill=outline)
    draw.text((x,y),text,font=fnt,fill=fill)


def sparkline(draw, box, values, vmax, color, fill_alpha=45, width=2):
    x0,y0,x1,y1=box
    n=len(values)
    if n<2: return
    pts=[]
    for i,v in enumerate(values):
        x=x0+(x1-x0)*i/(n-1)
        y=y1-(y1-y0)*max(0,min(v,vmax))/vmax
        pts.append((x,y))
    poly=pts+[(x1,y1),(x0,y1)]
    draw.polygon(poly, fill=color[:3]+(fill_alpha,))
    draw.line(pts, fill=color, width=width)


def hline(draw,x0,y0,x1,y1,color,width=1):
    draw.line((x0,y0,x1,y1),fill=color,width=width)


def rank_for(score,maxex):
    rate=score/maxex if maxex else 0
    rank='—'
    next_name='AAA'; next_need=None
    for name,ratio in RANKS:
        if rate>=ratio: rank=name
        else:
            next_name=name; next_need=math.ceil(maxex*ratio)-score; break
    return rank,rate,next_name,next_need


def comment_for(t, hudrow, lane, handrow, data):
    bursts=data.input_summary.get('burst_sections_threshold_15nps_2s') or []
    if bursts:
        peak=max(bursts,key=lambda r:r.get('mean_nps',0))
        longest=max(bursts,key=lambda r:r.get('duration_s',0))
        for r in bursts:
            a=float(r.get('start_s',0)); b=float(r.get('end_s',0))
            if a-0.2<=t<=b+0.2:
                mean=float(r.get('mean_nps',0)); mx=float(r.get('peak_1s_nps',0))
                lr=float(r.get('hand_L_ratio',0.5))*100
                side='左手寄り' if lr>=55 else ('右手寄り' if lr<=45 else '左右均衡')
                if r is longest and r is not peak:
                    return f'最長発狂 {float(r.get("duration_s",0)):.1f}s / {int(r.get("event_count",0))}打・{side}'
                return f'高密度 {mean:.1f} NPS・peak {mx:.0f} / {side}'
    ms=data.hud.get('milestones',{})
    final=data.final
    rival=final.get('rival_score')
    best=final.get('prev_best_score')
    for key,label in [
        ('surpassed_rival_1624_sec',f'ライバル{rival or ""}を逆転'),
        ('surpassed_mybest_1660_sec',f'自己ベスト{best or ""}を更新'),
    ]:
        mt=ms.get(key)
        if mt and abs(t-float(mt))<1.2: return label
    low=ms.get('lowest_gauge_after_80pct') or {}
    if low.get('timestamp_sec') and abs(t-float(low['timestamp_sec']))<1.2:
        return f'ゲージ{low.get("gauge")}%まで低下 → ここが耐えどころ'
    first_input=ms.get('first_judged_note_sec') or 0
    last_input=ms.get('last_judged_note_sec') or data.gameplay_end_s
    if t < first_input: return f'開幕：{first_input:.1f}sから入力開始 / 解析準備完了'
    if t >= last_input:
        parts=[]
        if final.get('score') is not None: parts.append(f'最終EX {final["score"]}')
        if final.get('clear_type'): parts.append(final['clear_type'])
        if final.get('score') is not None and final.get('prev_best_score') is not None:
            parts.append(f'BEST{final["score"]-final["prev_best_score"]:+d}')
        return '演奏終了：' + ' / '.join(parts)
    fs=hudrow.get('fast_minus_slow')
    gauge=hudrow.get('groove_gauge')
    intensity=fnum(handrow.get('intensity_0_100'))
    nps=fnum(lane.get('nps_1s'))
    if gauge is not None and gauge < 75: return 'ゲージ警戒帯：回復優先の区間'
    if nps >= 15: return '高密度区間：同時押しと左右入れ替わりに注意'
    if intensity >= 65: return '手元強度が高い区間：移動量と皿処理に注目'
    if fs is not None and fs <= -10: return f'SLOW寄り傾向（FAST-SLOW {fs}）'
    if fs is not None and fs >= 10: return f'FAST寄り傾向（FAST-SLOW +{fs}）'
    return '通常密度区間：判定内訳と左右負荷を表示中'


def draw_panel(data,t):
    hudrow=data.hud_at(t)
    lane=data.lane_at(t)
    handrow=data.hand1_at(t)
    img=Image.new('RGB',(PW,H),(9,12,20))
    d=ImageDraw.Draw(img,'RGBA')
    # background accents
    d.rectangle((0,0,PW,72),fill=(18,23,35,255))
    d.rectangle((0,72,PW,74),fill=(0,220,255,180))
    d.text((22,10),'IIDX PLAY ANALYSIS',font=F20B,fill=(235,240,255,255))
    meta=data.hud.get('metadata',{})
    title_line=f"{meta.get('song','')} / {meta.get('artist','')}  •  {meta.get('difficulty','')} Lv.{meta.get('level','')}"
    d.text((22,42),title_line,font=F13,fill=(170,185,210,255))
    mm=int(t//60); ss=t-mm*60
    d.text((500,15),f'{mm:02d}:{ss:04.1f}',font=F24B,fill=(255,120,190,255))

    valid=hudrow.get('phase')=='gameplay' or t>data.gameplay_end_s
    def val(k,default=0):
        v=hudrow.get(k)
        return default if v is None else v
    score=int(val('score'))
    pg=int(val('pg')); gr=int(val('gr')); gd=int(val('gd')); bd=int(val('bd')); pr=int(val('pr')); cb=int(val('cb'))
    miss=int(val('miss_count')); gauge=int(val('groove_gauge'))
    judged=int(val('judged_notes'))
    rank,rate,nextrank,need=rank_for(score,data.max_ex)

    # SCORE section
    y=88
    d.text((22,y),'SCORE / JUDGE',font=F16,fill=(130,145,175,255))
    d.text((22,y+25),f'{score}',font=F44B,fill=(255,255,255,255))
    d.text((145,y+47),f'/ {data.max_ex}',font=F18,fill=(150,165,190,255))
    d.text((275,y+29),f'{rate*100:.2f}%',font=F28B,fill=(0,230,255,255))
    d.text((275,y+62),f'累計{rank}',font=F16,fill=(255,190,90,255))
    if need is not None:
        d.text((410,y+62),f'最終{nextrank}まで -{need}',font=F13,fill=(150,160,180,255))
    # score progress
    bx,by,bw,bh=22,y+98,594,13
    d.rounded_rectangle((bx,by,bx+bw,by+bh),radius=6,fill=(35,40,55,255))
    fillw=bw*min(1,score/data.max_ex)
    if fillw>0: d.rounded_rectangle((bx,by,bx+fillw,by+bh),radius=6,fill=(0,190,255,230))
    rival_score=int(data.final.get('rival_score') or 0)
    best_score=int(data.final.get('prev_best_score') or 0)
    marker_rows=[(rival_score,'RIVAL',(255,90,150)),(best_score,'BEST',(255,210,80))]
    for xpos,label,col in marker_rows:
        if xpos:
            x=bx+bw*xpos/data.max_ex
            d.line((x,by-4,x,by+bh+4),fill=col+(255,),width=2)
    d.text((22,y+116),f'RIVAL {score-rival_score:+d}   BEST {score-best_score:+d}   MISS {miss}',font=F14,fill=(220,225,235,255))
    # judge stacked bar
    jx,jy,jw,jh=22,y+145,594,16
    total=max(1,judged)
    colors={'PG':(0,230,255),'GR':(80,230,100),'GD':(255,210,50),'BD':(255,130,40),'PR':(255,55,75),'CB':(180,80,255)}
    xx=jx
    for key,v in [('PG',pg),('GR',gr),('GD',gd),('BD',bd),('PR',pr),('CB',cb)]:
        ww=jw*v/total
        if ww>0:
            d.rectangle((xx,jy,xx+ww,jy+jh),fill=colors[key]+(230,))
        xx+=ww
    d.rectangle((jx,jy,jx+jw,jy+jh),outline=(90,95,115,255),width=1)
    d.text((22,y+166),f'PG {pg}  GR {gr}  GD {gd}  BD {bd}  PR {pr}  CB {cb}',font=F12,fill=(190,198,215,255))
    # gauge bar
    gx,gy,gw,gh=22,y+193,594,15
    d.rounded_rectangle((gx,gy,gx+gw,gy+gh),radius=7,fill=(35,40,55,255))
    gcol=(255,70,90) if gauge<80 else (70,230,130)
    if gauge>0: d.rounded_rectangle((gx,gy,gx+gw*gauge/100,gy+gh),radius=7,fill=gcol+(230,))
    x80=gx+gw*0.8
    d.line((x80,gy-3,x80,gy+gh+3),fill=(255,255,255,200),width=1)
    d.text((22,y+212),f'GROOVE {gauge}%',font=F13,fill=(210,220,235,255))
    d.text((512,y+212),'CLEAR 80%',font=F11 if 'F11' in globals() else F10,fill=(145,155,175,255))

    # INPUT section
    y=330
    d.text((22,y),'INPUT DENSITY',font=F16,fill=(130,145,175,255))
    nps1=fnum(lane.get('nps_1s')); nps3=fnum(lane.get('nps_3s'))
    chord=int(fnum(lane.get('active_lane_count')))
    d.text((22,y+25),f'{nps1:.0f}',font=F34B,fill=(255,255,255,255))
    d.text((82,y+38),'NPS',font=F16,fill=(0,230,255,255))
    d.text((150,y+34),f'3s {nps3:.1f} / ACTIVE {chord}',font=F14,fill=(190,200,220,255))
    if int(fnum(lane.get('is_burst'))):
        d.rounded_rectangle((470,y+26,610,y+56),radius=10,fill=(255,45,100,220))
        d.text((492,y+31),'BURST',font=F16,fill=(255,255,255,255))
    # last 20 sec density sparkline
    sec=int(math.floor(t))
    vals=[]
    for s in range(max(0,sec-19),sec+1):
        vals.append(data.dense_nps[s] if s < len(data.dense_nps) else 0)
    if len(vals)<2: vals=[0,0]
    sparkline(d,(22,y+72,616,y+132),vals,20,(0,210,255,255))
    d.rectangle((22,y+72,616,y+132),outline=(70,80,100,255),width=1)
    d.text((24,y+135),'last 20s density / scale 0-20 NPS',font=F10,fill=(105,118,145,255))
    # lane activity bars
    ly=y+165
    lane_w=594/8
    for i,ln in enumerate(LANES):
        x0=22+i*lane_w+5; x1=22+(i+1)*lane_w-5
        act=fnum(lane.get(('s' if ln=='S' else 'k'+ln)+'_act'))
        onset=int(fnum(lane.get(('s' if ln=='S' else 'k'+ln)+'_onset')))
        bh=42*min(1,act)
        base=(30,35,50,255)
        d.rounded_rectangle((x0,ly,x1,ly+48),radius=5,fill=base)
        col=LANE_DRAW[ln]
        colrgb=(col[2],col[1],col[0])
        if bh>0:
            d.rounded_rectangle((x0,ly+48-bh,x1,ly+48),radius=5,fill=colrgb+(230,))
        if onset:
            d.rectangle((x0,ly,x1,ly+48),outline=(255,80,180,255),width=3)
        d.text(((x0+x1)/2-7,ly+52),ln,font=F14,fill=(220,225,235,255))
    # lane cumulative distribution
    counts=data.input_summary['detection_totals']['lane_counts']
    maxcnt=max(counts.values())
    d.text((22,ly+78),'lane total:',font=F10,fill=(105,118,145,255))
    for i,ln in enumerate(LANES):
        cnt=counts.get(ln,0)
        x0=100+i*62
        d.rectangle((x0,ly+80,x0+46,ly+88),fill=(35,40,55,255))
        d.rectangle((x0,ly+80,x0+46*cnt/maxcnt,ly+88),fill=(0,170,230,220))
        d.text((x0,ly+91),str(cnt),font=F10,fill=(145,155,175,255))

    # HAND section
    y=600
    d.text((22,y),'HAND MOTION',font=F16,fill=(130,145,175,255))
    intensity=fnum(handrow.get('intensity_0_100'))
    lspeed=fnum(handrow.get('L_palm_speed')); rspeed=fnum(handrow.get('R_palm_speed'))
    ltip=fnum(handrow.get('L_tip_speed')); rtip=fnum(handrow.get('R_tip_speed'))
    d.text((22,y+26),f'{intensity:.0f}',font=F34B,fill=(255,255,255,255))
    d.text((88,y+39),'INTENSITY',font=F14,fill=(255,100,190,255))
    # intensity meter
    bx,by,bw,bh=205,y+38,300,16
    d.rounded_rectangle((bx,by,bx+bw,by+bh),radius=8,fill=(35,40,55,255))
    d.rounded_rectangle((bx,by,bx+bw*intensity/100,by+bh),radius=8,fill=(255,80,180,230))
    d.text((520,y+32),f'{lspeed:.0f}/{rspeed:.0f} px/s',font=F13,fill=(195,205,220,255))
    # speed sparkline last 20 sec
    sec=int(math.floor(t))
    idxs=list(range(max(0,sec-19),sec+1))
    lv=[data.ht_L[i] if i<len(data.ht_L) else 0 for i in idxs]
    rv=[data.ht_R[i] if i<len(data.ht_R) else 0 for i in idxs]
    if len(lv)<2: lv=[0,0]; rv=[0,0]
    sparkline(d,(22,y+72,616,y+132),lv,400,(0,220,255,255),35,2)
    sparkline(d,(22,y+72,616,y+132),rv,400,(255,80,210,255),30,2)
    d.rectangle((22,y+72,616,y+132),outline=(70,80,100,255),width=1)
    d.text((24,y+135),f'L palm {lspeed:.0f} px/s (tip {ltip:.0f})   R palm {rspeed:.0f} px/s (tip {rtip:.0f})',font=F11 if 'F11' in globals() else F10,fill=(170,180,200,255))
    hs=data.hand_summary or {}
    lh=hs.get('left_hand',{}); rh=hs.get('right_hand',{})
    ltr=lh.get('travel_distance',{}).get('total_px'); rtr=rh.get('travel_distance',{}).get('total_px')
    lks=lh.get('keystroke_like_motion',{}).get('event_count'); rks=rh.get('keystroke_like_motion',{}).get('event_count')
    ltt=lh.get('turntable_reach',{}).get('ratio_of_detected_pct')
    if ltr is not None and rtr is not None:
        line=f'累積: L移動 {ltr:,.0f}px / R移動 {rtr:,.0f}px   打鍵様 L{lks}/R{rks}'
        if ltt is not None: line += f'   皿到達 L{ltt:.1f}%'
    else:
        line='累積手元統計: hand_summary.json があれば移動量・打鍵様・皿到達を表示'
    d.text((22,y+158),line,font=F12,fill=(185,195,215,255))
    roles=hs.get('role_division_by_key',{})
    if roles:
        left=[]; right=[]; shared=[]
        for ki in range(1,8):
            rr=roles.get(f'key_{ki}',{})
            primary=rr.get('primary_hand')
            if primary=='left': left.append(str(ki))
            elif primary=='right': right.append(str(ki))
            elif primary=='shared': shared.append(str(ki))
        bits=[]
        if left: bits.append('L=' + ','.join(left))
        if shared: bits.append('共有=' + ','.join(shared))
        if right: bits.append('R=' + ','.join(right))
        role_line='鍵分担 ' + ' / '.join(bits)
    else:
        role_line='鍵分担: hand_summary.json の role_division_by_key から表示'
    d.text((22,y+178),role_line,font=F12,fill=(150,165,190,255))

    # FULL TIMELINE section
    y=812
    d.text((22,y),'FULL TIMELINE',font=F16,fill=(130,145,175,255))
    tx0,ty0,tx1,ty1=22,y+30,616,y+160
    d.rectangle((tx0,ty0,tx1,ty1),fill=(18,22,32,255),outline=(70,80,100,255),width=1)
    # grid every 20 sec
    dur=max(1.0,data.gameplay_end_s)
    for s in range(0,131,20):
        x=tx0+(tx1-tx0)*s/dur
        d.line((x,ty0,x,ty1),fill=(45,52,72,255),width=1)
        d.text((x+2,ty1+3),str(s),font=F10,fill=(95,105,130,255))
    n=len(data.summary1)
    # gauge green, EX yellow, density cyan
    def series_points(values,vmax):
        pts=[]
        for i,v in enumerate(values):
            x=tx0+(tx1-tx0)*i/(n-1)
            yy=ty1-(ty1-ty0)*max(0,min(v,vmax))/vmax
            pts.append((x,yy))
        return pts
    gauge_vals=[r.get('gauge_end') or 0 for r in data.summary1]
    ex_vals=[(r.get('cum_ex_rate_total') or 0)*100 for r in data.summary1]
    dens_vals=[r.get('nps') or 0 for r in data.summary1]
    d.line(series_points(gauge_vals,100),fill=(70,230,130,190),width=2)
    d.line(series_points(ex_vals,70),fill=(255,210,70,190),width=2)
    d.line(series_points(dens_vals,20),fill=(0,210,255,220),width=2)
    bursts=data.input_summary.get('burst_sections_threshold_15nps_2s') or []
    if bursts:
        peak=max(bursts,key=lambda r:r.get('mean_nps',0))
        longest=max(bursts,key=lambda r:r.get('duration_s',0))
        bands=[(float(peak.get('start_s',0)),float(peak.get('end_s',0)),(255,80,180,38)),
               (float(longest.get('start_s',0)),float(longest.get('end_s',0)),(255,80,80,45))]
    else:
        bands=[]
    ms=data.hud.get('milestones',{})
    if ms.get('surpassed_rival_1624_sec'):
        a=float(ms['surpassed_rival_1624_sec']); bands.append((a,a+3.0,(255,220,70,35)))
    for a,b,col in bands:
        xa=tx0+(tx1-tx0)*a/dur; xb=tx0+(tx1-tx0)*b/dur
        d.rectangle((xa,ty0,xb,ty1),fill=col)
    # redraw lines over bands
    d.line(series_points(gauge_vals,100),fill=(70,230,130,190),width=2)
    d.line(series_points(ex_vals,70),fill=(255,210,70,190),width=2)
    d.line(series_points(dens_vals,20),fill=(0,210,255,220),width=2)
    # playhead
    x=tx0+(tx1-tx0)*min(t,dur)/dur
    d.line((x,ty0,x,ty1),fill=(255,255,255,240),width=2)
    d.polygon([(x-5,ty0),(x+5,ty0),(x,ty0+8)],fill=(255,255,255,240))
    d.text((410,y+165),'cyan=NPS green=GAUGE yellow=EX%',font=F10,fill=(120,132,155,255))
    # comment
    cmt=comment_for(t,hudrow,lane,handrow,data)
    d.rounded_rectangle((16,1008,624,1064),radius=12,fill=(24,29,43,245),outline=(75,85,115,255),width=1)
    d.text((30,1020),'COMMENT',font=F11 if 'F11' in globals() else F10,fill=(255,110,180,255))
    d.text((30,1038),cmt,font=F13,fill=(230,235,245,255))
    return cv2.cvtColor(np.array(img),cv2.COLOR_RGB2BGR)


def alpha_rect(frame, x0,y0,x1,y1, color, alpha):
    x0=max(0,int(x0)); y0=max(0,int(y0)); x1=min(frame.shape[1],int(x1)); y1=min(frame.shape[0],int(y1))
    if x1<=x0 or y1<=y0: return
    roi=frame[y0:y1,x0:x1]
    overlay=np.full_like(roi,color)
    cv2.addWeighted(overlay,alpha,roi,1-alpha,0,roi)


def draw_original_overlay(frame,data,t):
    lane=data.lane_at(t)
    # lane activity strip in dead space above controller UI; hide it outside gameplay/result transitions
    gameplay_on = int(fnum(lane.get('in_gameplay'))) == 1
    if gameplay_on:
        alpha_rect(frame,72,632,508,704,(10,10,18),0.35)
        cv2.putText(frame,'INPUT',(78,650),cv2.FONT_HERSHEY_SIMPLEX,0.38,(160,170,190),1,cv2.LINE_AA)
        for i,ln in enumerate(LANES):
            sx0=120+(382/8)*i+3; sx1=120+(382/8)*(i+1)-3
            act=fnum(lane.get(('s' if ln=='S' else 'k'+ln)+'_act'))
            onset=int(fnum(lane.get(('s' if ln=='S' else 'k'+ln)+'_onset')))
            cv2.rectangle(frame,(int(sx0),654),(int(sx1),696),(35,38,48),-1)
            if act>0:
                hh=int(42*min(1,act))
                cv2.rectangle(frame,(int(sx0),696-hh),(int(sx1),696),LANE_DRAW[ln],-1)
            if onset:
                cv2.rectangle(frame,(int(sx0),654),(int(sx1),696),(80,40,255),2)
            cv2.putText(frame,ln,(int((sx0+sx1)/2)-4,699),cv2.FONT_HERSHEY_SIMPLEX,0.35,(225,225,225),1,cv2.LINE_AA)
        # event flashes in lane proper, subtle
        for e in data.events_between(t-0.16,t):
            et=fnum(e['time_s']); age=t-et
            ln=e['lane']
            if ln not in LANE_RANGES: continue
            x0,x1=LANE_RANGES[ln]
            alpha=max(0,0.42*(1-age/0.16))
            col=(0,220,255) if ln=='S' else (80,160,255)
            alpha_rect(frame,x0+3,585,x1-3,615,col,alpha)
    # hand trajectory overlay
    rows=data.traj_window(t,1.2) if t < data.gameplay_end_s + 0.1 else []
    overlay=frame.copy()
    for hand,col in [('L',C_L),('R',C_R)]:
        pts=[]
        for r in rows:
            v=r.get(hand)
            if v:
                pts.append((int(round(v[2])),int(round(v[3])),r['t'],v))
        # draw segments, breaking at missing detections/time gaps
        last=None
        for p in pts:
            if last is not None and p[2]-last[2] < 0.12:
                age=t-p[2]
                thickness=max(1,int(5-3*age/1.2))
                cv2.line(overlay,(last[0],last[1]),(p[0],p[1]),col,thickness,cv2.LINE_AA)
            last=p
        if pts:
            p=pts[-1]; age=t-p[2]
            if age<0.25:
                cv2.circle(overlay,(p[0],p[1]),8,col,-1,cv2.LINE_AA)
                cv2.circle(overlay,(p[0],p[1]),12,(255,255,255),1,cv2.LINE_AA)
                if p[3][5]:
                    cv2.circle(overlay,(p[0],p[1]),20,(255,255,0),2,cv2.LINE_AA)
    cv2.addWeighted(overlay,0.72,frame,0.28,0,frame)
    # keystroke event rings
    for r in rows[-12:]:
        for hand,col in [('L',C_L),('R',C_R)]:
            v=r.get(hand)
            if v and v[6]:
                age=t-r['t']
                if 0<=age<0.35:
                    radius=int(12+age*100)
                    alpha=max(0,1-age/0.35)
                    ring=frame.copy()
                    cv2.circle(ring,(int(v[2]),int(v[3])),radius,col,3,cv2.LINE_AA)
                    cv2.addWeighted(ring,alpha*0.75,frame,1-alpha*0.75,0,frame)
    # compact hand speed labels near camera top corners
    hrow=data.hand1_at(t)
    if hrow.get('active') and t < data.gameplay_end_s + 0.1:
        ls=fnum(hrow.get('L_palm_speed')); rs=fnum(hrow.get('R_palm_speed'))
        cv2.putText(frame,f'L {ls:.0f}px/s',(560,640),cv2.FONT_HERSHEY_SIMPLEX,0.55,(0,230,255),2,cv2.LINE_AA)
        cv2.putText(frame,f'R {rs:.0f}px/s',(1320,640),cv2.FONT_HERSHEY_SIMPLEX,0.55,(220,100,255),2,cv2.LINE_AA)
    return frame


BADGE_CACHE={}
def badge_image(text):
    if text in BADGE_CACHE: return BADGE_CACHE[text]
    w,h=650,46
    im=Image.new('RGBA',(w,h),(0,0,0,0))
    d=ImageDraw.Draw(im,'RGBA')
    d.rounded_rectangle((0,0,w-1,h-1),radius=12,fill=(8,12,22,215),outline=(255,90,180,230),width=2)
    d.text((18,10),text,font=F16,fill=(245,245,250,255))
    arr=cv2.cvtColor(np.array(im),cv2.COLOR_RGBA2BGRA)
    BADGE_CACHE[text]=arr
    return arr


def overlay_badge(frame,data,t):
    milestones=[
      (27.6,'ゲージ80%突破'),(34.0,'最大密度 20 NPS'),(47.8,'高密度 20 NPS'),
      (91.8,'最長発狂ピーク帯'),(117.7,'RIVAL逆転'),(120.1,'BEST更新'),
      (121.0,'GAUGE 68% 急落'),(128.08,'最終クライマックス')]
    for mt,label in milestones:
        dt=t-mt
        if 0<=dt<2.4:
            alpha=1.0 if dt<1.8 else (2.4-dt)/0.6
            img=badge_image(label)
            x,y=560,108
            hh,ww=img.shape[:2]
            roi=frame[y:y+hh,x:x+ww]
            if roi.shape[0]!=hh or roi.shape[1]!=ww: return
            rgb=img[:,:,:3]; a=(img[:,:,3:4].astype(np.float32)/255.0)*alpha
            out=(rgb.astype(np.float32)*a + roi.astype(np.float32)*(1-a)).astype(np.uint8)
            frame[y:y+hh,x:x+ww]=out
            return


def render_frame(src,data,t):
    frame=src.copy()
    frame=draw_original_overlay(frame,data,t)
    overlay_badge(frame,data,t)
    panel=draw_panel(data,t)
    out=np.zeros((OUTH,OUTW,3),dtype=np.uint8)
    out[:,:W]=frame
    out[:,W:]=panel
    return out


def validate_video_geometry(path):
    cap=cv2.VideoCapture(path)
    width=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); height=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps=float(cap.get(cv2.CAP_PROP_FPS) or 0)
    cap.release()
    if (width,height)!=(W,H):
        raise RuntimeError(f'this renderer currently expects 1920x1080 input, got {width}x{height}')
    if abs(fps-60.0)>0.5:
        raise RuntimeError(f'this renderer currently expects 60fps input, got {fps:.3f}fps')


def render_part(start,end,outpath,paths):
    validate_video_geometry(paths.video)
    data=Data(paths)
    cap=cv2.VideoCapture(paths.video)
    cap.set(cv2.CAP_PROP_POS_FRAMES,start)
    cmd=['ffmpeg','-hide_banner','-loglevel','error','-y',
         '-f','rawvideo','-pix_fmt','bgr24','-s',f'{OUTW}x{OUTH}','-r',str(int(FPS)),'-i','-',
         '-an','-c:v','libx264','-threads','1','-preset','veryfast','-crf','23','-pix_fmt','yuv420p',outpath]
    proc=subprocess.Popen(cmd,stdin=subprocess.PIPE)
    n=0
    try:
        for fi in range(start,end):
            ok,src=cap.read()
            if not ok: break
            t=fi/FPS
            out=render_frame(src,data,t)
            proc.stdin.write(out.tobytes())
            n+=1
    finally:
        cap.release()
        if proc.stdin: proc.stdin.close()
        rc=proc.wait()
    if rc!=0: raise RuntimeError(f'ffmpeg rc={rc}')
    return n


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--video',required=True)
    ap.add_argument('--hud-json',required=True)
    ap.add_argument('--hand-overlay',required=True)
    ap.add_argument('--hand-summary',default='')
    ap.add_argument('--lane-csv',required=True)
    ap.add_argument('--events-csv',required=True)
    ap.add_argument('--density-csv',required=True)
    ap.add_argument('--input-summary',required=True)
    ap.add_argument('--start',type=int,default=0)
    ap.add_argument('--end',type=int,default=-1)
    ap.add_argument('--out',default='overlay_part.mp4')
    ap.add_argument('--framepng',default='')
    ap.add_argument('--time',type=float,default=60.0)
    args=ap.parse_args()
    if args.framepng:
        validate_video_geometry(args.video)
        data=Data(args)
        cap=cv2.VideoCapture(args.video)
        fi=int(round(args.time*FPS))
        cap.set(cv2.CAP_PROP_POS_FRAMES,fi)
        ok,src=cap.read(); cap.release()
        if not ok: raise RuntimeError('frame read failed')
        out=render_frame(src,data,args.time)
        cv2.imwrite(args.framepng,out)
        print(args.framepng)
        return
    cap=cv2.VideoCapture(args.video)
    total=int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); cap.release()
    end=args.end if args.end>=0 else total
    n=render_part(args.start,end,args.out,args)
    print(f'rendered {n} frames -> {args.out}')

if __name__=='__main__':
    main()
