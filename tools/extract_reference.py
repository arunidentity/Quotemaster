import sys, zipfile, json
from lxml import etree
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
def ptxt(p): return ''.join(t.text or '' for t in p.iter(W+'t'))
def paras(c): return [ptxt(p) for p in c.findall(W+'p')]
def dump(f):
    z=zipfile.ZipFile(f); d=etree.fromstring(z.read('word/document.xml')); body=d.find(W+'body')
    out={'file':f,'tables':[]}
    for ch in body:
        if ch.tag==W+'tbl':
            rows=[]
            for r in ch.findall(W+'tr'):
                rows.append([paras(c) for c in r.findall(W+'tc')])
            out['tables'].append(rows)
    out['paras']=[ptxt(p) for p in body.findall(W+'p')]
    fz={}
    for n in z.namelist():
        if 'footer' in n and n.endswith('.xml'):
            fz[n]=''.join(t.text or '' for t in etree.fromstring(z.read(n)).iter(W+'t'))
    out['footers']=fz
    return out
import glob
res={}
for f in sorted(glob.glob('*.docx')):
    if f.startswith('layout'): continue
    res[f]=dump(f)
json.dump(res,open('/home/claude/work/ref_dump.json','w'),ensure_ascii=False,indent=1)
for f,o in res.items():
    print('=====',f); print('footers',o['footers'])
    print('quote box',o['tables'][0] if len(o['tables'])<2 or True else '')
