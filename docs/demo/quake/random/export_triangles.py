#!/usr/bin/env python3
# 把 quake_district 的 DAE 模型轉成三角形清單（每個三角形 9 個 float32），給 truth.cpp 用
# 用法：export_triangles.py <rescue-drone-sim> <輸出.f32>
import array
import glob
import os
import re
import sys

M=sys.argv[1]+'/models/quake_district/meshes/'
out=array.array('f')
for f in sorted(glob.glob(M+'*.dae')):
    t=open(f,encoding='utf-8').read()
    src=re.search(r'<source id="pos".*?<float_array[^>]*>(.*?)</float_array>',t,re.S).group(1)
    v=array.array('f',map(float,src.split())); n=0
    for mat,cnt,body in re.findall(r'<triangles material="(\w+)" count="(\d+)">(.*?)</triangles>',t,re.S):
        st=max(int(o) for o in re.findall(r'offset="(\d)"',body))+1
        p=list(map(int,re.search(r'<p>(.*?)</p>',body,re.S).group(1).split())); assert len(p)==int(cnt)*3*st
        for i in p[::st]: out.extend(v[3*i:3*i+3])
        n+=int(cnt)
    print(os.path.basename(f),n)
out.tofile(open(sys.argv[2],'wb'))
