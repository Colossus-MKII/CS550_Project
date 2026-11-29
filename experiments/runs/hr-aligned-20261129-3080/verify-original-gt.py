"""Read-only verification against the original archive, without extracting or rewriting data."""
import hashlib, io, json, tarfile, zipfile
from pathlib import Path
import numpy as np
from PIL import Image
out=Path(__file__).resolve().parent
raw=Path("../data/raw/youtube_vis_2021_slotcurri")
archive=raw/"ytvis2021_resized.zip"
def read(p):return json.loads(p.read_text(encoding="utf-8"))
audit=read(raw/"audit/audit.json")
with archive.open("rb") as stream: actual=hashlib.file_digest(stream,"sha256").hexdigest()
assert actual==audit["archive_sha256"] and not audit["partial_audit"]
tracks={s["video_id"]:s for sh in audit["shards"] for s in sh["samples"]}
lookup={}; counts={}
for batch in read(out/"baseline-plan.json"):
    folder=Path(batch["data"])
    m=read(folder/"manifest.json")
    assert m["source_sha256"]==actual and archive.stat().st_size==m["source_bytes"]
    old_inputs=read(Path(batch["old"])/"input-manifest.json")
    assert old_inputs["source_archive_sha256"]==actual
    for vid in batch["ids"]:
        row=next(r for r in m["samples"] if r["id"]==vid)
        assert row==next(r for r in old_inputs["videos"] if r["id"]==vid)
        lookup[vid]=(row,folder)
        counts[vid]={"steps":row["frames"],"target_channels":0,"target_mask_frames":0,"visible_target_instances":0}
seen=set(); shard_names={row["source_shard"] for row,_ in lookup.values()}
with zipfile.ZipFile(archive) as outer:
    for name in sorted(shard_names):
        with outer.open(name) as zipped,tarfile.open(fileobj=zipped,mode="r|") as tar:
            for item in tar:
                parts=Path(item.name).name.split(".")
                if len(parts)!=3 or not parts[0].isdigit() or parts[1:]!=["segmentations","npy"]:continue
                vid=int(parts[0])
                if vid not in lookup:continue
                row,folder=lookup[vid]; assert row["source_shard"]==name and vid not in seen
                with tar.extractfile(item) as stream: masks=np.load(io.BytesIO(stream.read()),allow_pickle=False)
                assert list(masks.shape)==row["mask_shape"] and masks.shape[:3]==(row["frames"],row["height"],row["width"])
                assert len(row["channels"])==masks.shape[-1]
                assert set(c["index"] for c in row["channels"])==set(range(masks.shape[-1]))
                for ch in row["channels"]:
                    ci=ch["index"]
                    a=next(t for t in tracks[vid]["tracks"] if t["channel"]==ci)
                    assert (ch["category"],ch["category_id"],ch["areas"])==(a["category"],a["category_id"],a["areas"])
                    if ch["category"] not in {"person","car","dog","cat","horse"}:continue
                    counts[vid]["target_channels"]+=1
                    for t,gt in enumerate(masks[...,ci]):
                        assert not np.any((gt!=0)&(gt!=ch["category_id"]))
                        with Image.open(folder/str(vid)/f"mask-{ci}"/f"{t:05d}.png") as im:
                            alpha=np.asarray(im.getchannel("A"))
                        assert np.array_equal(gt>0,alpha>0) and np.count_nonzero(gt)==ch["areas"][t]
                        counts[vid]["target_mask_frames"]+=1
                        counts[vid]["visible_target_instances"]+=int(ch["areas"][t]>0)
                seen.add(vid)
        print("checked shard",name,len(seen),flush=True)
assert seen==set(lookup) and len(seen)==123
result={"status":"passed","archive_sha256":actual,"archive_bytes":archive.stat().st_size,"verified_videos":len(seen),
        "totals":{k:sum(r[k] for r in counts.values()) for k in next(iter(counts.values()))},
        "verified_per_video":counts,"checks":"original mask pixels, dimensions, class, channel/ID, visible area, frozen input manifest records"}
(out/"original-gt-verification.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
print(result["totals"])
