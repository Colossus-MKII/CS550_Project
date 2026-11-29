"""Independent low-threshold YOLO AP, using COCOeval and the frozen held-out GT."""
import contextlib
import csv
import gzip
import importlib.metadata
import io
import json
from pathlib import Path

import numpy as np
from pycocotools import mask as mask_api, cocoeval, _mask
from pycocotools.coco import COCO as Dataset
from pycocotools.cocoeval import COCOeval

from tracking_lab.common import CLASSES, digest, write_json
from tracking_lab.dataset import load_ground_truth
from .shared import BASE, OUT, context, detect_frame, make_yolo, read, record_env

DEST = OUT/"ap"
CATS = [{"id":i,"name":name} for i,name in enumerate(CLASSES,1)]
IDS = {c["name"]:c["id"] for c in CATS}

def store_zip(path, value):
    with gzip.open(path,"wt",encoding="utf-8") as stream:
        json.dump(value,stream,separators=(",",":"),allow_nan=False)

def load_zip(path):
    with gzip.open(path,"rt",encoding="utf-8") as stream:
        return json.load(stream)

def rle(mask):
    result = mask_api.encode(np.asfortranarray(mask,dtype=np.uint8))
    result["counts"] = result["counts"].decode("ascii")
    return result

def xywh(box):
    x,y,end_x,end_y=map(float,box)
    return [x,y,end_x-x,end_y-y]

def evaluate(gt, det, kind):
    dataset=Dataset()
    dataset.dataset=gt
    with contextlib.redirect_stdout(io.StringIO()):
        dataset.createIndex()
        fields=("image_id","category_id","score", "bbox" if kind=="bbox" else "segmentation")
        if det:
            predictions=dataset.loadRes([{k:d[k] for k in fields} for d in det])
        else:
            predictions=Dataset()
            predictions.dataset={**gt,"annotations":[]}
            predictions.createIndex()
        evaluator=COCOeval(dataset,predictions,kind)
        evaluator.evaluate()
        evaluator.accumulate()
        evaluator.summarize()
    return evaluator

def self_check():
    mask=np.zeros((8,8),dtype=bool)
    mask[1:5,1:5]=True
    obj=dict(image_id=1,category_id=1,bbox=[1,1,4,4],segmentation=rle(mask))
    gt=dict(images=[dict(id=i,height=8,width=8) for i in (1,2,3)],categories=CATS[:2],
            annotations=[dict(obj,id=i,image_id=i,iscrowd=0,area=16) for i in (1,2)])
    good=[dict(obj,score=0.9),dict(obj,image_id=2,score=0.7)]
    for kind in ("bbox","segm"):
        def score(rows):
            return evaluate(gt,rows,kind).stats[0]
        assert np.isclose(score(good),1.0)
        assert 0 < score(good[:1]) < 0.6
        assert score([])==0 and score([dict(o,category_id=2) for o in good])==0
        assert 0 < score(good+[dict(obj,score=0.8)]) < 1
        assert 0 < score(good+[dict(obj,image_id=3,score=0.95)]) < 1

def main():
    self_check()
    env,config,data,videos,records=context()
    DEST.mkdir(parents=True,exist_ok=True)
    assert not (DEST/"results.json").exists()
    record_env(DEST,env)
    frozen=read(BASE/"input-manifest.json")
    for row in frozen["files"]:
        assert digest(data/row["file"])==row["sha256"]
    model=make_yolo()
    raw=DEST/"predictions"
    raw.mkdir(exist_ok=True)
    images=[]
    for vid_index,video in enumerate(videos):
        file=raw/f"{video.video_id}.json.gz"
        start=len(images)+1
        for t,path in enumerate(video.rgb_paths):
            images.append(dict(id=start+t,file_name=f"{video.video_id}/rgb/{path.name}",
                width=video.width,height=video.height,video_id=video.video_id,step=t))
        if file.exists():
            saved=load_zip(file)
            assert saved["first_image"]==start and saved["frames"]==len(video.rgb_paths) and saved["video"]==video.video_id
            continue
        rows=[]
        for t in range(len(video.rgb_paths)):
            for obj in detect_frame(model,video,t,config,0.001):
                rows.append(dict(image_id=start+t,category_id=IDS[obj.category],score=obj.score,
                    bbox=xywh(obj.box),segmentation=rle(obj.mask)))
        temp=file.with_suffix(".partial")
        store_zip(temp,dict(video=video.video_id,first_image=start,frames=len(video.rgb_paths),detections=rows))
        temp.replace(file)
        print(f"AP inference {vid_index+1}/40, video {video.video_id}, {len(rows)} instances",flush=True)
    del model
    anns=[]
    offset=1
    for record in records:
        for t,objects in enumerate(load_ground_truth(data,record)):
            for obj in objects:
                seg=rle(obj.mask)
                assert np.array_equal(mask_api.decode(seg),obj.mask)
                assert np.array_equal(mask_api.toBbox(seg),xywh(obj.box))
                area=int(mask_api.area(seg))
                assert area==obj.mask.sum()
                anns.append(dict(id=len(anns)+1,image_id=offset+t,category_id=IDS[obj.category],
                    bbox=xywh(obj.box),area=area,segmentation=seg,iscrowd=0))
        offset+=record["frames"]
    gt=dict(images=images,annotations=anns,categories=CATS)
    store_zip(DEST/"ground-truth.json.gz",gt)
    det=[row for v in videos for row in load_zip(raw/f"{v.video_id}.json.gz")["detections"]]
    assert len(images)==1425 and len({im["id"] for im in images})==1425
    assert all(0.001<=d["score"]<=1 and d["image_id"] in range(1,1426) for d in det)
    assert min(d["score"] for d in det)<0.1
    results={}
    pr=[]
    for kind in ("bbox","segm"):
        e=evaluate(load_zip(DEST/"ground-truth.json.gz"),det,kind)
        assert e.params.maxDets==[1,10,100] and len(e.params.recThrs)==101
        assert np.allclose(e.params.iouThrs,np.arange(.5,.951,.05))
        matrix=e.eval["precision"][:,:,:,0,-1]
        assert np.isclose(matrix[matrix>=0].mean(),e.stats[0])
        np.savez_compressed(DEST/(kind+"-accumulated.npz"),precision=e.eval["precision"],recall=e.eval["recall"],
                            scores=e.eval["scores"],iou=e.params.iouThrs,recall_thresholds=e.params.recThrs,category_ids=e.params.catIds)
        per_class={}
        for k,c in enumerate(CATS):
            vals=matrix[:,:,k]
            per_class[c["name"]]=float(vals[vals>=0].mean())
            for i,iou in enumerate(e.params.iouThrs):
                for j,rec in enumerate(e.params.recThrs):
                    pr.append(dict(task=kind,category=c["name"],iou=round(float(iou),2),
                                   recall=round(float(rec),2),precision=float(vals[i,j])))
        results[kind]=dict(AP=float(e.stats[0]),AP50=float(e.stats[1]),AP75=float(e.stats[2]),
            per_class_AP=per_class,raw_COCO_stats=e.stats.tolist())
        assert np.isclose(np.mean(list(per_class.values())),e.stats[0])
    with (DEST/"pr-curves.csv").open("w",newline="",encoding="utf-8") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(pr[0]))
        writer.writeheader()
        writer.writerows(pr)
    result=dict(status="passed",videos=40,images=1425,ground_truth_instances=len(anns),detections=len(det),
        negative_images=len(images)-len({a["image_id"] for a in anns}),actual_detector_calls=1425,
        confidence=0.001,nms_iou=config["detector_nms_iou"],imgsz=config["imgsz"],fp32=True,batch=1,retina_masks=True,
        max_det=300,COCO_maxDets=[1,10,100],class_order=list(CLASSES),area="all",metrics=results,
        pycocotools=importlib.metadata.version("pycocotools"),evaluator_sha256=digest(cocoeval.__file__),
        mask_extension_sha256=digest(_mask.__file__),prediction_sha256={p.name:digest(p) for p in raw.glob("*.gz")},
        gt_sha256=digest(DEST/"ground-truth.json.gz"),self_check="perfect, duplicate, missing, wrong class and empty image passed")
    write_json(DEST/"results.json",result)
    print("AP verified",[(k,v["AP"]) for k,v in results.items()],flush=True)

if __name__=="__main__":
    main()

