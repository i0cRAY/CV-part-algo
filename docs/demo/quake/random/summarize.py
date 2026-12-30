#!/usr/bin/env python3
"""把程式的結果跟標準答案比，印出統計和每一點的結果；不一致的地點另外畫框存成 <工作資料夾>/missed/<編號>.png。

用法：summarize.py <點檔> <工作資料夾>
"""
import collections
import glob
import json
import os
import subprocess
import sys

points = [line.split() for line in open(sys.argv[1])]
work = sys.argv[2]
results = {}
for path in glob.glob(work + "/part*/res.jsonl"):
    for line in open(path):
        r = json.loads(line)
        r["image"] = f"{os.path.dirname(path)}/{r['i']}.ppm"
        results[r["i"]] = r

print(f"# 點數 {len(points)}，有結果 {len(results)}")
for group, name in (("A", "全區隨機"), ("B", "只在有起伏處隨機")):
    count = collections.Counter(
        ("可投" if p[4] == "ok" else "不可投", results[i]["ok"]) for i, p in enumerate(points) if p[0] == group and i in results)
    print(f"# {group} {name}：" + "，".join(f"標準答案{t}、程式 {ok} = {n}" for (t, ok), n in sorted(count.items())))
print("# 編號 組別 x y 地面高 標準答案 坡度 粗糙度 最高凸起 最深低處 低處正方形邊長 凸起像素 | 程式 原因 各幀原因 | 不一致")

# 相機水平、在地面上方 4.5 m，框的大小固定；畫面 640×480、hfov 60°，焦距 554.26 px
PX_PER_M = 554.2563 / 4.5
os.makedirs(work + "/missed", exist_ok=True)
for i, p in enumerate(points):
    if i not in results:
        print(i, *p, "| 沒有結果")
        continue
    r = results[i]
    differs = (p[4] == "ok") != (r["ok"] == "true")
    print(i, *p, "|", r["ok"], r["reason"], r["counts"], "|", "不一致" if differs else "")
    if differs:
        draw = []
        for half_m, width in ((0.5, 3), (1.25, 5)):
            d = half_m * PX_PER_M
            draw += ["-strokewidth", str(width), "-draw", f"rectangle {320 - d:.1f},{240 - d:.1f} {320 + d:.1f},{240 + d:.1f}"]
        color = "#22dd55" if r["ok"] == "true" else "#ff3030"
        subprocess.run(["magick", r["image"], "-fill", "none", "-stroke", color, *draw, "-depth", "8", f"{work}/missed/{i}.png"], check=True)
