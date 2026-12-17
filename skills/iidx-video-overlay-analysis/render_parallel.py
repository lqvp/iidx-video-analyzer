#!/usr/bin/env python3
"""Parallel segmented renderer for iidx-video-overlay-analysis.

Runs render_overlay.py in worker processes, concatenates the resulting mp4 parts,
and copies the original audio track into the final 2560x1080 overlay video.
"""
import argparse, os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import cv2

HERE = Path(__file__).resolve().parent
RENDERER = HERE / 'render_overlay.py'


def add_data_args(ap):
    ap.add_argument('--video', required=True)
    ap.add_argument('--hud-json', required=True)
    ap.add_argument('--hand-overlay', required=True)
    ap.add_argument('--hand-summary', default='')
    ap.add_argument('--lane-csv', required=True)
    ap.add_argument('--events-csv', required=True)
    ap.add_argument('--density-csv', required=True)
    ap.add_argument('--input-summary', required=True)


def data_args(args):
    out=[
        '--video',args.video,
        '--hud-json',args.hud_json,
        '--hand-overlay',args.hand_overlay,
        '--lane-csv',args.lane_csv,
        '--events-csv',args.events_csv,
        '--density-csv',args.density_csv,
        '--input-summary',args.input_summary,
    ]
    if args.hand_summary:
        out += ['--hand-summary',args.hand_summary]
    return out


def run_part(args, start, end, part_path, log_path):
    cmd=[sys.executable,str(RENDERER),*data_args(args),'--start',str(start),'--end',str(end),'--out',str(part_path)]
    with open(log_path,'w') as log:
        rc=subprocess.call(cmd,stdout=log,stderr=subprocess.STDOUT)
    if rc!=0:
        raise RuntimeError(f'render worker failed rc={rc}: {log_path}')
    return part_path


def main():
    ap=argparse.ArgumentParser()
    add_data_args(ap)
    ap.add_argument('--out',required=True)
    ap.add_argument('--workers',type=int,default=4)
    ap.add_argument('--workdir',default='')
    ap.add_argument('--keep-parts',action='store_true')
    ap.add_argument('--skip-decode-check',action='store_true')
    ap.add_argument('--start-frame',type=int,default=0)
    ap.add_argument('--end-frame',type=int,default=-1)
    args=ap.parse_args()

    video=Path(args.video).resolve()
    out=Path(args.out).resolve()
    out.parent.mkdir(parents=True,exist_ok=True)
    workdir=Path(args.workdir).resolve() if args.workdir else out.parent/(out.stem+'_parts')
    if workdir.exists(): shutil.rmtree(workdir)
    workdir.mkdir(parents=True,exist_ok=True)

    cap=cv2.VideoCapture(str(video))
    total=int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); cap.release()
    if total<=0: raise RuntimeError('could not read video frame count')
    range_start=max(0,args.start_frame)
    range_end=total if args.end_frame < 0 else min(total,args.end_frame)
    if range_end<=range_start: raise RuntimeError('empty frame range')
    frame_count=range_end-range_start
    workers=max(1,min(args.workers,frame_count))
    bounds=[]
    per=(frame_count+workers-1)//workers
    for s in range(range_start,range_end,per):
        e=min(range_end,s+per)
        bounds.append((s,e))

    parts=[]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs=[]
        for i,(s,e) in enumerate(bounds):
            part=workdir/f'part_{i:02d}_{s}_{e}.mp4'
            log=workdir/f'part_{i:02d}.log'
            futs.append((i,ex.submit(run_part,args,s,e,part,log)))
        for i,f in sorted(futs,key=lambda x:x[0]):
            parts.append(f.result())

    concat=workdir/'concat.txt'
    concat.write_text(''.join(f"file '{p}'\n" for p in parts))
    cmd=['ffmpeg','-hide_banner','-loglevel','error','-y',
         '-f','concat','-safe','0','-i',str(concat),
         '-ss',f'{range_start/60.0:.6f}','-t',f'{(range_end-range_start)/60.0:.6f}','-i',str(video),
         '-map','0:v:0','-map','1:a:0?','-c:v','copy','-c:a','copy',
         '-movflags','+faststart','-shortest',str(out)]
    subprocess.check_call(cmd)

    if not args.skip_decode_check:
        subprocess.check_call(['ffmpeg','-v','error','-i',str(out),'-f','null','-'])
    if not args.keep_parts:
        shutil.rmtree(workdir)
    print(out)


if __name__=='__main__':
    main()
