"""Inventory local media, query YouTube metadata or collect selected assets."""
import argparse, csv, json, re, shutil, subprocess
from pathlib import Path
from urllib.parse import urlparse,parse_qs
from fractions import Fraction
from dossier import read,web

BIN=Path.home()/'AppData/Local/Programs/youtube-dl-gui/resources/app.asar.unpacked/binaries'
def tool(s):
    p=BIN/(s+'.exe')
    return str(p) if p.is_file() else (shutil.which(s) or s)

def run(args,timeout=90):
    p=subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding='utf8',errors='replace',timeout=timeout)
    if p.returncode:raise ValueError((p.stderr.strip() or '命令失败').splitlines()[-1][:230])
    return p.stdout.strip()

def clock(t):
    if not t:return ''
    secs=round(float(t))
    return f'{secs//3600:02d}:{secs//60%60:02d}:{secs%60:02d}'

def seconds(s):
    parts=s.split(':')
    if len(parts)>3:raise ValueError('时间格式有误')
    n=0
    for x in parts:
        if not x.isdigit():raise ValueError('参考时长需为秒数、mm:ss 或 hh:mm:ss')
        n=n*60+int(x)
    return n

def inspect(path,row):
    if path.suffix.lower() in {'.part','.tmp','.ytdl'} or re.search(r'\.f\d+\.\w+$',path.name) or path.stat().st_size==0:
        return dict(status='不完整')
    cmd=[tool('ffprobe'),'-protocol_whitelist','file','-v','error','-show_streams','-show_format','-of','json',str(path.resolve())]
    d=json.loads(run(cmd))
    streams=d.get('streams',[])
    def first(kind):
        return next((s for s in streams if s['codec_type']==kind and not s.get('disposition',{}).get('attached_pic')),None)
    a,v=first('audio'),first('video')
    pic=row['kind']=='cover'
    sec=0 if pic else float(d['format'].get('duration') or 0)
    if not pic and (not a or sec<=0):raise ValueError('缺少音轨或有效时长')
    if row['kind'] in ('mv','live','cover') and not v:raise ValueError('缺少画面')
    if not v and row['kind'] in ('interview','other') and youtube(row['url']) and '纯音频' not in row['version']:
        raise ValueError('视频缺少画面')
    if pic and (a or v['codec_name'] not in ['png','webp','mjpeg','av1','jpeg2000']):raise ValueError('请确认是否为封面图像')
    flags=[]
    if sec and row['ref'] and abs(seconds(row['ref'])-sec)>4:flags.append('时长有差异')
    if pic and min(v['width'],v['height'])<1000:flags.append('封面短边不足1000px')
    result=dict(status='已测量' if not flags else '/'.join(flags),file=str(path),bytes=path.stat().st_size,duration=clock(sec),seconds=round(sec,3) if sec else '')
    if a:
        br=a.get('bit_rate') or (None if v else d['format'].get('bit_rate'))
        result.update(audio=a['codec_name'],hz=a.get('sample_rate',''),channels=a.get('channels',''),kbps=round(int(br)/1000) if br and str(br).isdigit() else '')
    if v:
        result.update(resolution=f"{v['width']}x{v['height']}",video=v['codec_name'])
        fps=v.get('avg_frame_rate')
        if fps and not pic and not fps.endswith('/0'):result.update(fps=round(float(Fraction(fps)),3))
    return result

def youtube(url):
    host=(urlparse(url).hostname or '').lower()
    return host=='youtu.be' or host=='youtube.com' or host.endswith('.youtube.com')

def video_id(url):
    u=urlparse(url)
    if not web(url) or not youtube(url):raise ValueError('请核对视频链接')
    if u.hostname=='youtu.be' or u.path.startswith(('/shorts/','/live/','/embed/')):
        vid=u.path.rstrip('/').split('/')[-1]
    elif u.path.rstrip('/')=='/watch':
        vid=parse_qs(u.query).get('v',[''])[0]
    else:
        vid=''
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}',vid):raise ValueError('请使用单条视频链接')
    return vid

def yt(row,folder,mode):
    url='https://www.youtube.com/watch?v='+video_id(row['url'])
    cmd=[tool('yt-dlp'),'--ignore-config','--no-playlist','--socket-timeout','12','--retries','2','--extractor-retries','1','--encoding','utf-8']
    if shutil.which('node'):cmd+=['--js-runtimes','node']
    if mode=='probe':
        data=json.loads(run(cmd+['-J','--skip-download','--',url],120))
        return dict(status='仅平台元数据',web_title=data.get('title'),channel=data.get('channel'),web_duration=clock(data.get('duration')),web_resolution=data.get('resolution',''))
    folder.mkdir(exist_ok=True,parents=True)
    cmd+=['--no-overwrites','--continue','--abort-on-unavailable-fragments','--print','after_move:filepath','--no-simulate',
          '-o',str(folder.resolve()/(row['id']+'_%(id)s.%(ext)s'))]
    if Path(tool('ffmpeg')).is_file():cmd+=['--ffmpeg-location',str(Path(tool('ffmpeg')).parent)]
    if row['kind']=='audio' or '纯音频' in row['version']:cmd+=['-f','ba/b','-x','--audio-format','best']
    else:cmd+=['-f','bv*+ba/b','--merge-output-format','mkv']
    return inspect(Path(run(cmd+['--',url],3600).splitlines()[-1]),row)

def collect(row,root,mode):
    if not re.fullmatch('M[0-9]{2,}',row['id']) or row['kind'] not in ['audio','mv','live','interview','cover','other']:raise ValueError('编号或类型无效')
    folder=root/'media'/row['kind']
    if row['path']:
        path=root/row['path']
        if path.is_file():return inspect(path,row)
        if mode!='download' or not youtube(row['url']):return dict(status='已有路径失效')
    url=row['url']
    if youtube(url):
        vid=video_id(url)
        local=[p for p in folder.glob(row['id']+'_'+vid+'.*') if p.is_file() and p.suffix.lower() in ('.m4a','.opus','.ogg','.webm','.mov','.mp4','.mp3','.mkv','.aac','.flac','.wav') and not re.search(r'\.f\d+\.',p.name)]
        if len(local)>1:raise ValueError('多个候选文件，填写 path')
        if local:return inspect(local[0],row)
        if mode!='scan' and row['kind']!='cover':return yt(row,folder,mode)
    return dict(status='仅链接')

def main():
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path)
    p.add_argument('--mode',choices=['scan','probe','download'],default='download')
    p.add_argument('--only',nargs='+')
    args=p.parse_args()
    root=args.folder.resolve()
    rows=read(root,'media')
    chosen=set(args.only or [r['id'] for r in rows if '备用' not in r['version']])
    if len({r['id'] for r in rows})!=len(rows):p.error('重复素材编号')
    if chosen-{r['id'] for r in rows}:p.error('未知素材编号')
    dest=root/'inventory.csv'
    fields=list(rows[0]) if rows else 'id scope kind title source url version ref cue path'.split()
    fields+='status file bytes duration seconds resolution fps video audio hz channels kbps web_title channel web_duration web_resolution error'.split()
    results=[];failed=0;offline=False;verified={}
    for r in rows:
        mode=args.mode if r['id'] in chosen and not offline else 'scan'
        try:
            key=None
            if youtube(r['url']) and r['kind']!='cover':
                key=(video_id(r['url']), r['kind']=='audio' or '纯音频' in r['version'])
            if key and key in verified and not r['path']:
                info=inspect(verified[key],r)
            else:
                info=collect(r,root,mode)
            if key and info['status']=='已测量':verified[key]=Path(info['file'])
            if info['status']=='仅链接' and r['id'] not in chosen and '备用' in r['version']:
                info['status']='备用未下载'
            elif info['status']=='仅链接' and offline and r['id'] in chosen and key:
                info.update(status='未完成',error='网络不可用，尚未下载')
        except Exception as e:
            msg=re.sub(r'https?://\S+','[URL]',str(e))[:230]
            if 'sign in' in msg.lower() or 'not a bot' in msg.lower():
                info=dict(status='需登录验证',error='YouTube 要求登录验证，未取得文件')
            else:info=dict(status='未完成',error=msg)
            if any(k in msg.lower() for k in ('unable to connect to proxy','getaddrinfo failed','failed to resolve')):offline=True
        if r['id'] in chosen and (info['status'] not in ('已测量','仅平台元数据','仅链接') or (info['status']=='仅链接' and args.mode!='scan' and youtube(r['url']) and r['kind']!='cover')):failed+=1
        results.append({**r,**info})
        print(r['id'],info['status'],info.get('duration',''),info.get('resolution',''),flush=True)
    with (root/'inventory.tmp').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields)
        w.writeheader()
        for row in results:
            w.writerow({k:("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for k,v in row.items()})
    (root/'inventory.tmp').replace(dest)
    return int(failed>0)
if __name__=='__main__':raise SystemExit(main())
