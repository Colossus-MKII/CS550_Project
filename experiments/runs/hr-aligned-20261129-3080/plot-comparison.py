"""Plot 30-step event-level effects from the verified paired comparison."""
import csv
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Rectangle

dest=Path(__file__).resolve().parent/"comparison"
def rows(name):
    with (dest/name).open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
font=font_manager.FontProperties(fname="C:/Windows/Fonts/msyh.ttc")
font_manager.fontManager.addfont(font.get_file())
plt.rcParams.update({"font.family":font.get_name(),"axes.unicode_minus":False})
events=rows("events.csv")
data={(r["cohort"],r["event"],r["model"],r["box"]):r for r in rows("hr-pairs.csv") if r["window"]=="30"}
cols=[("A","yolo"),("A","reference"),("B","yolo"),("B","reference")]
cohorts={"rider_cat":"骑手 / 猫","independent":"独立开发","natural":"自然失败","reserve":"备用","reference":"单参考框","validation":"验证","evaluation":"保留"}
groups=[c for i,c in enumerate([r["cohort"] for r in events]) if i==0 or c!=events[i-1]["cohort"]]
n=len(events)
fig,ax=plt.subplots(figsize=(9.6,max(6,n*0.29+2.1)))
fig.patch.set_facecolor("white")
ax.set_xlim(-1.8,4); ax.set_ylim(n,0); ax.axis("off")
fig.text(.04,.976,"同一事件内，重置相对保留多跟对了几步？",fontsize=17,va="top",fontweight="bold")
fig.text(.04,.943,"每格为旧版 → 新版的 R−H 正确步数。正值表示重置多，负值表示保留多；纠正步排除。",fontsize=9,va="top")
fig.text(.04,.923,"蓝底表示 R−H 增大，橙底表示减小，白底表示持平。灰格标明缺少比较的原因。",fontsize=9,va="top")
for j,title in enumerate(["ByteTrack / YOLO","ByteTrack / 参考框","SAM / YOLO","SAM / 参考框"]):
    ax.text(j+.5,-.36,title,ha="center",va="center",fontsize=9,fontweight="bold",clip_on=False)
ax.text(-1.74,-.36,"批次 · 视频 / GT / 纠正步",fontsize=9,va="center",clip_on=False)
for i,e in enumerate(events):
    if i==0 or e["cohort"]!=events[i-1]["cohort"]:
        ax.hlines(i,-1.8,4,color="#80909c",linewidth=1.2,zorder=4)
    ax.text(-1.74,i+.50,cohorts[e["cohort"]],va="center",fontsize=8)
    ax.text(-.98,i+.50,f'{e["video"]} / {e["gt_id"]} / {e["t0"]}',va="center",fontsize=8)
    for j,(m,s) in enumerate(cols):
        r=data.get((e["cohort"],e["event"],m,s))
        if r:
            a=int(r["old_R_minus_H_correct_visible_steps"]); b=int(r["new_R_minus_H_correct_visible_steps"])
            face="#b8dcec" if b>a else "#ffdbbc" if b<a else "#ffffff"
            label=f"{a:+d}  →  {b:+d}".replace("+0","0")
        else:
            face="#f0f1f2"
            label="无此框来源" if s=="yolo" and e["cohort"]=="reference" else "未通过资格" if e["eligible"]=="False" else "未核验"
        ax.add_patch(Rectangle((j,i),1,1,facecolor=face,edgecolor="#dce1e4",linewidth=.45))
        ax.text(j+.5,i+.50,label,ha="center",va="center",fontsize=8,color="#253244")
ax.hlines(n,-1.8,4,color="#80909c",linewidth=.8)
fig.subplots_adjust(left=.04,right=.99,top=.88,bottom=.018)
fig.savefig(dest/"hr-old-new-30.png",dpi=165)
plt.close(fig)
