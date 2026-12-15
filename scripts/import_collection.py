"""Import legacy sources.json and status.json from an existing collection, read-only."""
import argparse, csv, json, re, unicodedata
from pathlib import Path
from dossier import read, web

def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFKC',s).casefold() if c.isalnum())

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('folder',type=Path)
    ap.add_argument('collection',type=Path)
    args=ap.parse_args()
    root=args.folder.resolve()
    old=args.collection.resolve()
    def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
    tracks=load(root/'project.json')['tracks']
    sources=load(old/'sources.json')
    state=load(old/'status.json') if (old/'status.json').exists() else {}
    types={'A':'audio','M':'mv','L':'live','I':'interview','F':'other','C':'cover','R':'other'}
    rows=read(root,'media')
    urls={r['url'] for r in rows}
    count=max([int(r['id'][1:]) for r in rows]+[0])
    pending=[]
    for s in sources:
        key=s['id']
        if s['url'] in urls:continue
        if not re.fullmatch('[AMLIFCR][0-9]+',key) or not web(s['url']):raise ValueError('核对旧清单编号和链接')
        matches=[tid for tid,t in tracks.items() if norm(t)==norm(s['title'])]
        if key[0]=='A' and len(matches)!=1:raise ValueError('原曲未唯一匹配，核对曲序与版本 '+key)
        scope=matches[0] if len(matches)==1 else 'ALL'
        name=state.get(key,{}).get('path','')
        file=(old/name).resolve() if name else None
        if file and not file.is_relative_to(old):raise ValueError('旧清单路径越出素材目录')
        if not file:
            candidates=[p.resolve() for p in (old/'media').glob('*/'+key+'_*') if p.is_file() and p.resolve().is_relative_to(old)]
            completed=[p for p in candidates if p.suffix.lower() in ('.m4a','.mp3','.flac','.wav','.opus','.ogg','.mp4','.webm','.mkv','.mov','.jpg','.png') and not re.search(r'\.f\d+\.',p.name)]
            if len(completed)==1:file=completed[0]
            elif candidates:print(key,'下载中或候选不唯一，仅登记链接')
        count+=1
        pending.append([f'M{count:02}',scope,types[key[0]],s['title'],s['source'],s['url'],key+' · '+s.get('note',''),s.get('ref',''),'',str(file) if file else ''])
        urls.add(s['url'])
    if pending:
        out=root/'media.csv'
        with out.open('a',encoding='utf-8',newline='') as f:
            if not out.read_bytes().endswith((b'\r',b'\n')):f.write('\n')
            csv.writer(f).writerows(pending)
    print(f'新增 {len(pending)} 条，保留 {len(rows)} 条。请检查原版、现场、备用版和素材路径。')

if __name__=='__main__':main()
