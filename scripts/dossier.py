"""Create and audit a research folder. Python 3.9+, standard library only."""
import argparse, csv, json, re
from pathlib import Path
from urllib.parse import urlparse

SECTIONS = [
    ("00_审阅摘要", "叙事问题、三条发现、争议、试听建议与待决定事项"),
    ("01_艺人与轨迹", "生涯位置、前后作品、本人说法与外界解读"),
    ("02_时代与发行", "版本、社会文化、行业、同期作品与时间线"),
    ("03_创作故事", "关键转折、人物、手稿、早期版本与轶事"),
    ("04_访谈摘记", "原话、翻译、身份、采访时间、定位及上下文"),
    ("05_逐曲研究", "按原版曲序核对每首的创作、声音、传播和作用"),
    ("06_制作与视觉", "制作人员、编曲、设备、采样、封面及视觉语言"),
    ("07_专业乐评", "首发评价、回顾评价、相反意见及听觉依据"),
    ("08_同行评价", "参与者与其他音乐人的亲历、评价、翻唱与致敬"),
    ("09_听众与争议", "多地区多平台样本、反例、争议与局限"),
    ("10_荣誉与影响", "奖项、提名、榜单、认证、历史地位与传播"),
    ("11_来源与缺口", "来源冲突、未能证实的故事、检索记录与下一步"),
]
FIELDS = {
    'sources': 'id grade title author publisher published accessed url origin locator',
    'claims': 'id scope kind claim sources status note',
    'media': 'id scope kind title source url version ref cue path',
}
def read(folder, name):
    with (folder / (name+'.csv')).open(encoding='utf-8-sig', newline='') as f:
        rows=csv.DictReader(f)
        if rows.fieldnames!=FIELDS[name].split():
            raise ValueError(name+'.csv 列名有误，应为 '+FIELDS[name])
        result=[]
        for r in rows:
            if None in r or None in r.values(): raise ValueError(f'{name}.csv 第 {rows.line_num} 行列数不符')
            result.append({k:v.strip() for k,v in r.items()})
        return result

def init(args):
    root=args.folder
    titles=[s.strip() for s in args.tracks.read_text(encoding='utf-8-sig').splitlines() if s.strip()]
    if not titles or (args.single and len(titles)!=1):raise ValueError('请核对非空曲序，单曲模式只能有一首')
    root.mkdir(parents=True,exist_ok=False)
    tracks={f'T{i:02d}':s for i,s in enumerate(titles,1)}
    meta=dict(artist=args.artist,title=args.title,edition=args.edition,mode='single' if args.single else 'album',tracks=tracks)
    (root/'project.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
    for nm,cols in FIELDS.items():
        with (root/(nm+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:csv.writer(f).writerow(cols.split())
    for nm,desc in SECTIONS:
        content=f"# {args.artist}《{args.title}》 · {nm[3:]}\n\n<!-- {desc} -->\n"
        if nm.startswith('05'):
            for tid,t in tracks.items():
                content+=f'\n## {tid} {t}\n\n<!-- 来历、编曲与可听细节、版本、曲序作用、争议、证据或缺口 -->\n'
        (root/(nm+'.md')).write_text(content,encoding='utf-8')
    print(f'{root} | {len(tracks)} tracks')

def web(s):
    u=urlparse(s)
    return u.scheme in ('http','https') and bool(u.hostname) and not u.username and not u.password

def audit(root):
    meta=json.loads((root/'project.json').read_text(encoding='utf-8'))
    tracks=meta['tracks']
    data={n:read(root,n) for n in FIELDS}
    errors=[]; gaps=[];ids=set(); sources={};covered=set();audio=set(); used=set()
    for name,rows in data.items():
        for r in rows:
            key=r['id']
            if key in ids or not re.fullmatch(name[0].upper()+r'\d{2,}',key):errors.append('重复或非法编号 '+key)
            ids.add(key)
            optional={'note','ref','path','cue'}
            for k,v in r.items():
                if not v and k not in optional:errors.append(f'{key} 缺少 {k}')
            if 'scope' in r and r['scope'] not in [*tracks,'ALL']:errors.append(key+' 无效曲号')
            if 'url' in r and not web(r['url']):errors.append(key+' 网址缺失或无效')
            if name=='sources':
                sources[key]=r
                if r['grade'] not in list('SABCD'):errors.append(key+' 来源等级错误')
                if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',r['accessed']):errors.append(key+' 查阅日期缺失')
            if name=='claims':
                refs=r['sources'].split()
                if not set(refs)<=sources.keys():errors.append(key+' 有未登记来源')
                if r['kind'] not in ('事实','自述','回忆','评论','推断','听辨','线索'):errors.append(key+' 陈述类型错误')
                if r['status'] not in ('交叉核实','单源','有争议','待核'):errors.append(key+' 核实状态错误')
                origins={sources[x]['origin'] for x in refs if x in sources and sources[x]['origin'] not in ('未知','不详','-')}
                if r['status']=='交叉核实' and len(origins)<2:errors.append(key+' 需两个独立来源，转载不重复计算')
                if r['kind']=='事实' and not any(sources.get(x,{}).get('grade') in ['S','A','B'] for x in refs) and r['status'] in ['交叉核实','单源']:errors.append(key+' 弱来源不能独立确认事实')
                if r['status'] in ['待核','有争议'] or r['kind']=='线索':gaps.append(key+' 需复核')
                else:covered.add(r['scope'])
            if name=='media':
                if r['kind'] not in ('audio','mv','live','interview','cover','other'):errors.append(key+' 素材类型错误')
                if r['kind']=='audio':audio.add(r['scope'])
                if r['url'] in used:gaps.append(key+' 链接重复，检查是否为同一素材的不同片段')
                used.add(r['url'])
    body=''
    for name,_ in SECTIONS:
        file=root/(name+'.md')
        if not file.is_file():errors.append('缺少 '+name);continue
        text=re.sub(r'<!--.*?-->','',file.read_text(encoding='utf-8'),flags=re.S)
        body+='\n'+text
        if not re.sub(r'^#+.*','',text,flags=re.M).strip():gaps.append(name+' 尚未填写')
        if name.startswith('05'):
            for tid in tracks:
                match=re.search(r'^## '+tid+r'\s[^\n]*\n(.*?)(?=^## |\Z)',text,flags=re.M|re.S)
                if not match or not match[1].strip():gaps.append(tid+' 逐曲内容缺失')
                elif not any('['+c['id']+']' in match[1] and c['scope']==tid for c in data['claims']):gaps.append(tid+' 缺少对应曲目陈述引用')
    for ref in set(re.findall(r'\[([SCM]\d+)\]',body))-ids:errors.append('正文编号无效 '+ref)
    for tid in tracks:
        if tid not in covered:gaps.append(tid+' 尚无可用陈述')
        if tid not in audio:gaps.append(tid+' 未登记原曲链接')
    for kind in ['mv','interview','cover','live']:
        if not any(r['kind']==kind for r in data['media']):gaps.append('未登记 '+kind)
    msg=[f"{len(tracks)} 首 | {len(sources)} 来源 | {len(data['claims'])} 陈述 | {len(data['media'])} 素材 | {len(errors)} 错误 | {len(gaps)} 待复核"]
    msg+=['错误 · '+s for s in errors]+['复核 · '+s for s in gaps]
    print('\n'.join(msg))
    (root/'audit.txt').write_text('\n'.join(msg)+'\n',encoding='utf-8')
    return 1 if errors else 0

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    sub=cli.add_subparsers(dest='command',required=True)
    a=sub.add_parser('init')
    a.add_argument('folder',type=Path)
    for k in ['artist','title','edition','tracks']:a.add_argument('--'+k,required=True,type=Path if k=='tracks' else str)
    a.add_argument('--single',action='store_true')
    sub.add_parser('audit').add_argument('folder',type=Path)
    args=cli.parse_args()
    raise SystemExit(init(args) if args.command=='init' else audit(args.folder))
