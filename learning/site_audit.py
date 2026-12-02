"""Audit saved scientific evidence -> website manifests -> rendered/served pages.

Standard-library reads only. No experiment package imports or model execution.
"""
from hashlib import sha256
import argparse
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
from statistics import mean, median
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from concurrent.futures import ThreadPoolExecutor

from .current_release import RELEASE, SUPPLEMENT, PREFIX, MARKER, read, digest, public, rows, write_json


class Page(HTMLParser):
    def __init__(self,text):
        super().__init__();self.stack=[];self.payloads={};self.tables=[];self.curves={};self.text=[];self.refs=[];self.ids=[];self.script=None;self.script_text=[];self.table=None;self.row=None
        self.slides = {}
        self.slide_links = {}
        self.workspace_links = []
        self.slide_menu = {}
        self.initial_slides = []
        self.correction_steps = []
        self.case_traces = {}
        self.accuracy_points = {}
        self.feed(text)
    def handle_starttag(self,tag,attrs):
        a=dict(attrs);self.stack.append((tag,a))
        if tag=='span' and 'pair-point' in a.get('class','').split():
            self.accuracy_points.setdefault(self.table['section'], []).append(
                (a['class'].split()[1], float(a['style'].removeprefix('left:').removesuffix('%'))))
        if tag=='div' and 'correction-steps' in a.get('class','').split():
            self.correction_steps.append([])
        if tag=='div' and a.get('class')=='step-trace':
            section = next(d['id'] for t,d in reversed(self.stack) if t=='section')
            self.case_traces.setdefault(section, []).append([])
        if tag=='i' and 'data-offset' in a and any(d.get('class')=='step-trace' for _,d in self.stack):
            section = next(d['id'] for t,d in reversed(self.stack) if t=='section')
            self.case_traces[section][-1].append((int(a['data-offset']),a['class']))
        if tag=='i' and len(self.stack)>1 and self.stack[-2][1].get('class')=='correction-steps':
            self.correction_steps[-1].append((int(a['data-offset']), a['class'].split()))
        if a.get('id'):self.ids.append(a['id'])
        if tag == 'section' and 'talk-slide' in a.get('class', '').split():
            self.slides[a['id']] = []
            self.slide_links[a['id']] = []
            if 'hidden' not in a:
                self.initial_slides.append(a['id'])
        if tag == 'option' and any(d.get('id') == 'jump-slide' for _, d in self.stack):
            self.slide_menu[a['value']] = []
        for k in ('href','src','poster'):
            if a.get(k):self.refs.append(a[k])
        if tag == 'a' and any(t == 'nav' and d.get('id') == 'workspace-switcher' for t,d in self.stack):
            self.workspace_links.append((a.get('href'), a.get('aria-current') == 'true'))
        if tag == 'a' and a.get('href') and self.slides:
            section = next((d['id'] for t,d in reversed(self.stack) if t=='section' and d.get('id') in self.slides), None)
            if section:
                self.slide_links[section].append(a['href'])
        if tag=='script':self.script=a;self.script_text=[]
        if tag=='table':
            self.table={'section':next((d.get('id') for t,d in reversed(self.stack) if t=='section'),None),
                        'classes':a.get('class','').split(),'rows':[]};self.tables.append(self.table)
        if tag=='tr' and self.table is not None:self.row=[];self.table['rows'].append(self.row)
        if tag in ('th','td') and self.row is not None:self.row.append('')
        if tag=='polyline' and 'baseline-line' in a.get('class',''):
            vid=next((d.get('data-curve-video') for _,d in reversed(self.stack) if 'data-curve-video' in d),None)
            self.curves.setdefault((vid,'A0' if 'baseline-line-A0' in a['class'] else 'B0'),[]).append(a.get('points'))
        if tag in {'img','input','meta','link','br','hr','source','wbr'}:self.stack.pop()
    def handle_endtag(self,tag):
        if tag=='script' and self.script is not None:
            if self.script.get('type')=='application/json':self.payloads[self.script.get('id')]=json.loads(''.join(self.script_text))
            self.script=None
        if tag=='tr':self.row=None
        if tag=='table':self.table=None
        for index in range(len(self.stack)-1,-1,-1):
            if self.stack[index][0]==tag:self.stack=self.stack[:index];break
    def handle_data(self,data):
        if self.script is not None:self.script_text.append(data);return
        if any(t=='style' for t,_ in self.stack):return
        if self.slides:
            # Speaker notes do not help a first-time listener read the projected slide.
            for tag, attrs in reversed(self.stack):
                if tag == 'details':
                    break
                if tag == 'option' and attrs.get('value') in self.slide_menu:
                    self.slide_menu[attrs['value']].append(data)
                    break
                if tag == 'section' and attrs.get('id') in self.slides:
                    self.slides[attrs['id']].append(data)
                    break
        self.text.append(data)
        if self.row and any(tag in ('th','td') for tag,_ in self.stack):self.row[-1]+=data


def audit(output,source,base_url=None):
    output,source=Path(output).resolve(),Path(source).resolve()
    m=read(output/MARKER);errors=[];counts={};claims=[]
    display_videos=list(m['viewer']['videos']);display_events=list(m['events'])
    if m.get('replication'):
        from .replication_site import PREFIX as extra_prefix
        extra=read(output/m['replication']['index'])
        display_videos += [{**v,'stage':'development','batch':'extension','asset_prefix':extra_prefix} for v in extra['videos']]
        display_events += [{**e,'stage':'development','asset_prefix':extra_prefix} for e in extra['events']]
    def check(ok,label):
        counts['checks']=counts.get('checks',0)+1
        if not ok:errors.append(label)
    check(m['run']==RELEASE and source.name==RELEASE,'Current release identity')
    check(m['verification']==public(read(source/'comparison/final-verification.json')),'Final acceptance matches source')
    plan=read(source/'baseline-plan.json');canonical=read(source/'baseline/dev5/summary.json');config=canonical['configuration'];code=canonical['source_files'];weights=canonical['weights']
    required={'imgsz':640,'detector_conf':.1,'detector_nms_iou':.7,'discovery_interval':5,'sam_prompt_conf':.25,'sam_match_iou':.3,'sam_duplicate_iou':.7,'sam_retention_steps':30,'expire_before_association':True,'seed':550,'browse_fps':5}
    check(all(config[k]==v for k,v in required.items()),'Aligned baseline settings')
    check(config['bytetrack']=={'track_high_thresh':.25,'track_low_thresh':.1,'new_track_thresh':.25,'track_buffer':30,'match_thresh':.8,'fuse_score':True},'ByteTrack autonomous low-score settings')
    by_video={};batches={};budgets={};baseline_jobs=[];cache_files=0;cache_origins=set();inputs=0;source_code_files=0
    for job in plan:
        root=Path(job['new']);summary=read(root/'summary.json');metrics=read(root/'metrics.json');batch=next(b for b in m['batches'] if b['label']==job['label'])
        for label,ok in [('configuration',summary['configuration']==config),('source map',summary['source_files']==code),('weights',summary['weights']==weights),('acceptance',read(root/'verification.json')['status']=='passed'),('all metrics',batch['metrics']==metrics)]:check(ok,f'{job["label"]}: {label}')
        check(summary['environment']['versions']==canonical['environment']['versions'] and summary['environment']['sam_revision']==canonical['environment']['sam_revision'],job['label']+': pinned dependency versions')
        for name,expected in summary['source_files'].items():check(digest(root/'code'/(name+'.txt'))==expected,job['label']+': frozen '+name);source_code_files+=1
        data_root=Path(summary['samples_root']);input_manifest=read(root/'input-manifest.json')
        check(digest(data_root/'manifest.json')==summary['sample_manifest_sha256'],job['label']+': frozen data manifest')
        for record in input_manifest['files']:
            check(digest(data_root/record['file'])==record['sha256'],job['label']+': RGB/GT input '+record['file']);inputs+=1
        check(read(output/PREFIX/'batches'/job['label']/'summary.json')==public(summary),job['label']+': copied summary')
        batches[job['label']]=metrics;baseline_jobs.append({'batch':job['label'],'stage':job['stage'],'videos':len(job['ids']),'configuration_sha256':digest(root/'config.json')})
        for v in read(root/'viewer-data.json')['videos']:
            stored=next(x for x in m['viewer']['videos'] if x['id']==v['id'])
            check({k:value for k,value in stored.items() if k not in ('stage','batch')}==v,f'Video {v["id"]}: every diagnostic/event/review value')
            by_video[v['id']]=stored;budgets[v['id']]=summary['videos'][str(v['id'])]['B0']['target_budget']
            detector=summary['videos'][str(v['id'])]['detector'];origin=Path(detector['source']);old_root=origin.parents[1];old=read(old_root/'summary.json');cache_origins.add(str(old_root))
            check(digest(old_root/'summary.json')==detector['source_summary_sha256'],str(v['id'])+': original YOLO cache provenance')
            check(all(old['configuration'][k]==config[k] for k in ('imgsz','detector_conf','detector_nms_iou')) and old['weights']['YOLO']==weights['YOLO'],str(v['id'])+': unchanged cached YOLO parameters and weights')
            check(old['sample_manifest_sha256']==summary['sample_manifest_sha256'],str(v['id'])+': cached YOLO input manifest identity')
            for name,expected in detector['files_sha256'].items():
                check(digest(root/str(v['id'])/'YOLO'/name)==digest(origin/name)==expected,str(v['id'])+': original/current cached observation '+name);cache_files+=1
    check({v for v,b in budgets.items() if b==64}=={2981} and all(b in (32,64) for b in budgets.values()),'Only 2981 has approved 64-target capacity')
    counts.update(baseline_jobs=len(plan),baseline_videos=len(by_video),baseline_steps=sum(v['frames'] for v in by_video.values()),baseline_diagnostic_rows=2*sum(v['frames'] for v in by_video.values()),cache_source_jobs=len(cache_origins),cache_files_compared=cache_files,RGB_GT_input_hashes=inputs,baseline_frozen_code_hashes=source_code_files)
    hr_common=None;hr_conditions=0;checkpoint_metrics=0
    for stage in ('development','validation','evaluation'):
        entries=read(source/'eligibility'/stage/'review.json')['events']
        for n,entry in enumerate(entries,1):
            root=source/'hr'/f'{stage}-{n:02d}';summary=read(root/'summary.json');stored=next(e for e in m['events'] if e['job']==root.name);h=summary['configuration']
            settings={k:h[k] for k in ('window','report_windows','mask_iou_threshold','streak_required','correction_box_min_score','correction_box_min_iou','sam_skip_next_refresh')}
            if hr_common is None:hr_common=settings
            check(settings==hr_common and settings=={'window':30,'report_windows':[8,20,30],'mask_iou_threshold':.5,'streak_required':3,'correction_box_min_score':.25,'correction_box_min_iou':.3,'sam_skip_next_refresh':False},root.name+': intervention settings')
            check(summary['baseline_configuration']==config and summary['source_sha256']==code and summary['weights']==weights,root.name+': shared baseline configuration/source/weights')
            check(stored['event']==public(entry['event']),root.name+': labels, t0, eligibility, boxes and original IDs')
            check(read(root/'verification.json')['status']=='passed',root.name+': acceptance')
            for name,expected in summary['source_sha256'].items():check(digest(root/'code'/(name+'.txt'))==expected,root.name+': frozen '+name)
            curves=rows(root/'frame-curves.csv')
            for box,c in stored['conditions'].items():
                hr_conditions+=1;stem=stored['event']['name']+'-'+box
                if box=='yolo':
                    correction=stored['event']['corrections']['yolo'];truth=stored['event']['corrections']['reference']['box'];b=correction['box']
                    intersection=max(0,min(b[2],truth[2])-max(b[0],truth[0]))*max(0,min(b[3],truth[3])-max(b[1],truth[1]))
                    union=(b[2]-b[0])*(b[3]-b[1])+(truth[2]-truth[0])*(truth[3]-truth[1])-intersection
                    check(correction['score']>=.25 and union>0 and intersection/union>=.3,root.name+': actual corrective box gate')
                checkpoints=read(root/'visuals'/(stem+'-checkpoints.json'));native=read(root/'visuals'/(stem+'-baseline.json'))
                check(c['checkpoints']==checkpoints['checkpoints'],root.name+'/'+box+': all checkpoint fields')
                checkpoint_metrics+=sum(len(x) for x in c['checkpoints'].values())
                check(c['baseline']==native,root.name+'/'+box+': full native N')
                check(c['first_different_target_prompt_offset']==checkpoints['first_different_target_prompt_offset'],root.name+'/'+box+': prompt-fork statement')
                for method in ('A','B'):check(c['curves'][method+'-N']==native[method]['curve'],root.name+'/'+box+'/'+method+': N curve')
                for group in ('A-H','A-R','B-H','B-R'):
                    expected=[{'frame':int(r['frame']),'offset':int(r['offset']),'visible':r['visible']=='True','mask_iou':float(r['mask_iou']) if r['mask_iou'] else None,'correct':r['correct']=='True','output_present':r['output_present']=='True'} for r in curves if r['condition']==box and r['group']==group]
                    check(c['curves'][group]==expected,root.name+'/'+box+'/'+group+': every frame value')
        repeat=read(source/'repeat'/f'{stage}-01'/'repeat-verification.json');check(repeat['status']=='passed',stage+': repeat acceptance')
        repeat_summary=read(source/'repeat'/f'{stage}-01'/'summary.json')
        check(repeat_summary['baseline_configuration']==config and repeat_summary['source_sha256']==code and repeat_summary['weights']==weights,stage+': repeat parameter/source/weight identity')
    counts.update(hr_events=len(m['events']),hr_conditions=hr_conditions,checkpoint_windows=checkpoint_metrics,hr_curve_rows=hr_conditions*6*30)
    # Check every published input/copy hash, including media, curves, tables and code.
    for name,expected in m['scientific_sources'].items():check(digest(source/name)==expected,'Scientific source hash: '+name)
    for name,expected in m['files'].items():check(digest(output/PREFIX/name)==expected,'Published file hash: '+name)
    counts.update(main_source_hashes=len(m['scientific_sources']),main_copy_hashes=len(m['files']))
    for name in ('baseline-scores.csv','baseline-by-class.csv','baseline-by-video-class.csv','hr-pairs.csv','hr-video-weighted.csv','events.csv','repeats.csv'):
        original=rows(source/'comparison'/name);keys=[k for k in original[0] if not k.startswith(('old_','delta_','change_'))]
        check(rows(output/PREFIX/'records'/name)==[{k:r[k] for k in keys} for r in original],'Every current CSV value: '+name)
    check(m['baseline_aggregates']==[{k.removeprefix('new_'):v for k,v in r.items() if k.startswith('new_') or k in ('scope','videos','model')} for r in rows(source/'comparison/baseline-scores.csv')],'Every current aggregate value')
    supplement=m['supplement'];sr=source.parent/SUPPLEMENT;data=read(sr/'website-data.json');proof=read(sr/'verification.json')
    check(supplement['data']==data and supplement['verification']==proof,'Supplement data and acceptance match source')
    for name,expected in proof['artifact_sha256'].items():check(digest(sr/name)==expected,'Supplement original artifact: '+name)
    for name,expected in proof['source_sha256'].items():check(digest(sr/'code'/(name+'.txt'))==expected,'Supplement original code: '+name)
    for name,expected in supplement['files'].items():check(digest(output/name)==expected,'Supplement published hash: '+name)
    # Domain claims use current native labels and saved data, without new scoring.
    for stage in ('development','validation','evaluation'):
        events=[e for e in display_events if e['stage']==stage];conditions=[c for e in events for c in e['conditions'].values()]
        partial=[{'event':e['event']['name'],'visible_steps':next(iter(e['conditions'].values()))['checkpoints']['A-N']['30']['visible_steps']} for e in events if next(iter(e['conditions'].values()))['checkpoints']['A-N']['30']['visible_steps']<30]
        forks=sum(c['first_different_target_prompt_offset'] is not None for c in conditions)
        claims.append({'id':stage+'-scope','events':len(events),'box_pairs':len(conditions),'SAM_prompt_forks':forks,'partial_visibility':partial,'persistent_failure_events':{method:sum(e['event']['new_labels'][method]=='persistent_failure' for e in events) for method in ('A0','B0')}})
        check(forks=={'development':13 if m.get('replication') else 12,'validation':4,'evaluation':1}[stage],stage+': closed-loop prompt divergence count')
    for stage in ('validation','evaluation'):
        a,b=(batches[stage][method]['macro'] for method in ('A0','B0'))
        claims.append({'id':stage+'-system-comparison','A0':a,'B0':b,'B0_HOTA_higher':b['HOTA']>a['HOTA'],'B0_FN_lower':b['FN']<a['FN'],'B0_FP_higher':b['FP']>a['FP']})
    for job,method,box in [('development-01','B','yolo'),('validation-01','B','yolo'),('validation-03','B','yolo'),('validation-04','B','yolo'),('evaluation-01','A','yolo'),('evaluation-02','A','yolo'),('evaluation-02','A','reference')]:
        e=next(e for e in m['events'] if e['job']==job);c=e['conditions'][box]
        claims.append({'id':job+'-'+method+'-'+box,'event':e['event']['name'],'label':e['event']['new_labels'][method+'0'],'N_H_R':[c['checkpoints'][method+'-'+g]['30']['correct_visible_steps'] for g in 'NHR'],'source':f'{PREFIX}hr/{job}/visuals/{e["event"]["name"]}-{box}-checkpoints.json'})
    supplement=m['supplement'];sr=source.parent/SUPPLEMENT;d=read(sr/'website-data.json');proof=read(sr/'verification.json')
    check(supplement['data']==d and supplement['verification']==proof and proof['status']=='passed','Complete authoritative supplementary data and acceptance')
    for name,expected in proof['artifact_sha256'].items():check(digest(sr/name)==expected,'Supplement artifact: '+name)
    for name,expected in proof['source_sha256'].items():check(digest(sr/'code'/(name+'.txt'))==expected,'Supplement frozen source: '+name)
    for name,expected in supplement['files'].items():check(digest(output/name)==expected,'Supplement website copy: '+name)
    ap=read(sr/'ap/results.json');system=read(sr/'system-cost/results.json');cost=read(sr/'correction-cost/results.json');equivalence=read(sr/'system-cost/equivalence.json')
    check(all(x['status']=='passed' for x in (ap,system,cost,equivalence)),'All supplementary acceptance statuses')
    check(d['ap']['metrics']==ap['metrics'],'All AP/class AP/raw COCO stats match scientific AP output')
    check(all(ap[k]==v for k,v in {'videos':40,'images':1425,'ground_truth_instances':2940,'negative_images':45,'confidence':.001,'nms_iou':.7,'imgsz':640,'fp32':True,'batch':1,'retina_masks':True,'max_det':300,'area':'all','COCO_maxDets':[1,10,100]}.items()),'AP-specific parameters and sample scope')
    formal=[r for r in system['passes'] if r['rep']>0]
    check(d['formal_passes']==formal and d['performance']==system['metrics'],'All three-pass speed/memory measurements')
    per_video=rows(sr/'system-cost/per-video.csv')
    for method in ('A0','B0'):
        passes=[r for r in formal if r['system']==method]
        check(len(passes)==3 and {r['rep'] for r in passes}=={1,2,3},method+': three formal passes')
        for r in passes:
            subset=[v for v in per_video if v['system']==method and int(v['rep'])==r['rep']]
            seconds=sum(float(v['seconds']) for v in subset)
            check(len(subset)==40 and sum(int(v['steps']) for v in subset)==1425,method+str(r['rep'])+': complete system timing scope')
            check(sum(int(v['detector_calls']) for v in subset)==r['detector_calls']==(1425 if method=='A0' else 296),method+str(r['rep'])+': native online detector calls')
            check(math.isclose(seconds,r['seconds'],abs_tol=1e-7) and math.isclose(1425/seconds,r['fps'],abs_tol=1e-7),method+str(r['rep'])+': independently aggregated FPS')
        check(median(r['fps'] for r in passes)==d['performance'][method]['median_fps'],method+': median FPS')
        for field,dest in [('peak_allocated_mib','max_peak_allocated_mib'),('peak_reserved_mib','max_peak_reserved_mib')]:check(max(r[field] for r in passes)==d['performance'][method][dest],method+': '+dest)
    check(d['correction_conditions']==cost['condition_medians'] and d['paired_costs']==cost['paired'],'Every correction condition and paired difference')
    raw=rows(sr/'correction-cost/raw.csv');measured=[r for r in raw if int(r['rep'])>0]
    check(len(raw)==192 and len(measured)==144 and cost['conditions']==48 and cost['events']==6,'Correction warmup/formal operation counts')
    fields=('correction_ms','t0_step_ms','next_step_ms')
    condition_medians={}
    for r in d['correction_conditions']:
        subset=[v for v in measured if (v['event'],v['box'],v['group'])==(r['event'],r['box'],r['group'])]
        check(len(subset)==3 and {int(v['rep']) for v in subset}=={1,2,3},r['event']+'/'+r['box']+'/'+r['group']+': three measurements')
        computed={k:median(float(v[k]) for v in subset) for k in fields};condition_medians[(r['event'],r['box'],r['group'])]=computed
        check(all(math.isclose(computed[k],r[k],abs_tol=1e-10) for k in fields),r['event']+'/'+r['group']+': raw-operation medians')
    for group,values in d['correction_milliseconds'].items():
        group_rows=[r for r in d['correction_conditions'] if r['group']==group]
        check(len(group_rows)==12 and all(math.isclose(median(r[k] for r in group_rows),values[k],abs_tol=1e-10) for k in fields),group+': median of 12 condition medians')
    for r in d['paired_costs']:
        h=condition_medians[(r['event'],r['box'],r['model']+'-H')];rr=condition_medians[(r['event'],r['box'],r['model']+'-R')]
        check(all(math.isclose(rr[k]-h[k],r['R_minus_H_'+k],abs_tol=1e-9) for k in fields),r['event']+'/'+r['model']+'/'+r['box']+': paired cost directions')
    counts.update(supplement_artifact_hashes=len(proof['artifact_sha256']),supplement_source_hashes=len(proof['source_sha256']),supplement_copy_hashes=len(supplement['files']),formal_system_video_passes=240,formal_correction_operations=len(measured))
    pages={p.name:Page(p.read_text(encoding='utf-8')) for p in output.glob('*.html') if '.before-refresh-' not in p.name}
    for name,p in pages.items():check(len(p.ids)==len(set(p.ids)),name+': unique anchors')
    for language,suffix in [('zh',''),('en','.en')]:
        for slug,wanted in [('results',[v for v in by_video.values() if v['batch']=='dev5']),('development',[v for v in display_videos if v['stage']=='development']),('validation',[v for v in by_video.values() if v['stage']=='validation']),('evaluation',[v for v in by_video.values() if v['stage']=='evaluation']),('handbook',[v for v in by_video.values() if v['batch']=='dev5'])]:
            p=pages[slug+suffix+'.html'];payload=p.payloads['pilot-data']
            check(payload=={'videos':wanted,'prefix':PREFIX,'language':language,'fps':5},slug+suffix+': complete embedded baseline payload')
            for v in wanted:
                for method in ('A0','B0'):
                    expected=[];segment=[]
                    for i,r in enumerate(v[method]):
                        value=r['mean_best_mask_iou']
                        if value is None:
                            if segment:expected.append(' '.join(segment));segment=[]
                        else:segment.append(f'{48+570*i/max(1,v["frames"]-1):.3f},{178-150*value:.3f}')
                    if segment:expected.append(' '.join(segment))
                    check(p.curves.get((str(v['id']),method),[])==expected,slug+suffix+f': every SVG segment {v["id"]}/{method}')
        for slug,stage in [('development','development'),('recovery','development'),('validation','validation'),('evaluation','evaluation')]:
            p=pages[slug+suffix+'.html'];events=display_events if slug=='recovery' else [e for e in display_events if e['stage']==stage]
            check(p.payloads['current-hr-data']=={'events':events,'language':language,'prefix':PREFIX},slug+suffix+': complete embedded HR payload')
            expected=[]
            for e in events:
                for box,c in e['conditions'].items():
                    for method in ('A','B'):
                        values=[c['checkpoints'][method+'-'+g]['30']['correct_visible_steps'] for g in 'NHR'];event=e['event']
                        expected.append([event['name'],str(event['video_id'])+'/GT'+str(event['gt_id']),method,event['new_labels'][method+'0'],box,'/'.join(map(str,values)),str(values[1]-values[0]),str(values[2]-values[1])])
            table=next(t for t in reversed(p.tables) if t['section']=='events')
            check(table['rows'][1:]==expected,slug+suffix+': every visible event-index cell')
        for slug,batch,section_id in [('results','dev5','scores'),('validation','validation','baseline'),('evaluation','evaluation','baseline')]:
            table=next(t for t in pages[slug+suffix+'.html'].tables if t['section']==section_id);expected=[]
            for method in ('A0','B0'):
                result=batches[batch][method]
                for label,s in [(('五类等权宏平均' if language=='zh' else 'Equal-class macro'),result['macro']),*[(c,v['scores']) for c,v in result['per_class'].items()]]:
                    expected.append([method,label,*[f'{s[k]*100:.2f}' for k in ('HOTA','DetA','AssA','IDF1')],*[str(s[k]) for k in ('TP','FP','FN','IDSW')]])
            check(table['rows'][1:]==expected,slug+suffix+': every rendered baseline score cell')
        cp=pages['costs'+suffix+'.html'];table=next(t for t in cp.tables if t['section']=='ap')
        expected=[[('框' if language=='zh' else 'Box') if key=='bbox' else 'Mask',*[f'{data["ap"]["metrics"][key][k]*100:.2f}' for k in ('AP','AP50','AP75')]] for key in ('bbox','segm')]
        check(table['rows'][1:]==expected,'costs'+suffix+': every AP cell')
        cost_charts = [t['rows'][1:] for t in cp.tables if t['section']=='system-cost' and 'error-chart' in t['classes']]
        expected_costs = [[[label, f'{data["performance"][method][key]:,.{digits}f}']
                           for method,label in [('A0','ByteTrack'),('B0','SAM 2.1')]]
                          for key,digits in [('median_fps',2),('max_peak_allocated_mib',1)]]
        check(cost_charts == expected_costs, 'Throughput and peak allocation charts match formal measurements '+suffix)
        table=next(t for t in cp.tables if t['section']=='correction-cost')
        check([r[1:] for r in table['rows'][1:]]==[[f'{r[k]:.3f}' for k in ('correction_ms','t0_step_ms','next_step_ms')] for r in data['correction_milliseconds'].values()],'costs'+suffix+': correction/t0/next-step costs')
        for slug in ('math','dataset','experiments','program','handbook','research','index','runs'):
            text=' '.join(pages[slug+suffix+'.html'].text)
            for forbidden in ('AP和正式成本仍待完成','AP and formal costs remain pending','both memory conditions must receive the same prompts at the same times','两种记忆条件必须使用相同提示与时点'):
                check(forbidden not in text,slug+suffix+': obsolete conclusion: '+forbidden)
    counts['displayed_baseline_videos']=len(display_videos);counts['displayed_intervention_events']=len(display_events);counts['rendered_root_pages']=len(pages);counts['finite_baseline_points']=sum(sum(r['mean_best_mask_iou'] is not None for r in v[method]) for v in by_video.values() for method in ('A0','B0'));counts['undefined_baseline_points']=counts['baseline_diagnostic_rows']-counts['finite_baseline_points']
    catalog=read(output/'current-results/public-files.json')['files'];allowed={x.casefold() for x in catalog}
    if m.get('replication'):
        from .replication_site import REPLICATION, PREFIX as replication_prefix
        from zipfile import ZipFile
        rep = m['replication']
        saved = read(output / rep['index'])
        portable = source.parents[1] / 'results'
        run = source.parent / REPLICATION
        for path, expected_hash in rep['files'].items():
            check(path.casefold() in allowed and digest(output / path) == expected_hash, 'Replication website copy ' + path)
        for relative, sha in saved['verification']['receipts'].items():
            check(digest(run / relative) == sha, 'Replication scientific receipt ' + relative)
        for date, directory in [('2026-11-29', '2026-11-29'), ('2026-11-30', '2026-11-30-replication')]:
            folder = portable / directory
            with ZipFile(output / replication_prefix / (date + '.zip')) as archive:
                check(set(archive.namelist()) == {p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()}, date + ' package coverage')
                for name in archive.namelist():
                    check(archive.read(name) == (folder / name).read_bytes(), date + ' original result ' + name)
        pairs = {}
        for date, path, prefix in [('main', portable/'2026-11-29/tracking/hr-pairs.csv', 'new_'),
                                   ('replication', portable/'2026-11-30-replication/event-pairs.csv', '')]:
            for row in rows(path):
                if row['window'] == '30':
                    key = date, row['event'], row['box']
                    pairs.setdefault(key, {})[row['model']] = [
                        int(row[prefix + g + ('_correct_visible_steps' if prefix else '')]) for g in 'NHR']
        for suffix, lang in [('', 'zh'), ('.en', 'en')]:
            page = pages['replication' + suffix + '.html']
            clip_page = pages['replication-baselines' + suffix + '.html']
            check(page.payloads['current-hr-data'] == {'events': saved['events'], 'language': lang, 'prefix': replication_prefix}, 'Replication H/R payload ' + lang)
            check(clip_page.payloads['pilot-data'] == {'videos': saved['videos'], 'language': lang, 'prefix': replication_prefix, 'fps': 5}, 'Replication baseline payload ' + lang)
            tables = [tab['rows'][1:] for tab in page.tables if tab['section'] == 'paired']
            for index, box in enumerate(('yolo', 'reference')):
                grid = [[0] * 3 for _ in range(3)]
                expected_rows = {}
                for (_, event, condition), per_model in pairs.items():
                    if condition == box:
                        directions = [0 if h > r else 2 if r > h else 1 for _, h, r in (per_model[m] for m in 'AB')]
                        grid[directions[0]][directions[1]] += 1
                        expected_rows[event] = tuple(' / '.join(map(str, per_model[m])) for m in 'AB')
                check([[int(k) for k in row[1:]] for row in tables[2*index]] == grid, 'Paired direction matrix ' + box + lang)
                check({r[0]: (r[3], r[5]) for r in tables[2*index+1]} == expected_rows, 'Both model triplets at every event ' + box + lang)
            check('review' in pages['index' + suffix + '.html'].ids and (('conclusions' + suffix + '.html' in pages['index' + suffix + '.html'].refs) if (output/'current-results/team/manifest.json').is_file() else ('replication' + suffix + '.html#paired' in pages['index' + suffix + '.html'].refs)), 'Homepage review route ' + lang)
        counts.update(replication_baseline_clips=len(saved['videos']), replication_event_coordinates=len(saved['events']),
                      replication_scientific_receipts=len(saved['verification']['receipts']), replication_copy_hashes=len(rep['files']),
                      replication_review_videos=sum(p.endswith('.mp4') for p in rep['files']),
                      same_event_box_pairs=len(pairs))
    # Team sources are immutable snapshots; they never replace Yupu's scored runs.
    team_path=output/'current-results/team/manifest.json'
    if team_path.is_file():
        import subprocess
        from .team_site import Tables
        team=read(team_path)
        check(team['status']=='passed' and team['statistics']['inputs_unchanged'], 'Member statistics verification passed')
        for name,expected_hash in team['files'].items():
            check(name.casefold() in allowed and digest(output/name)==expected_hash,'Member file '+name)
        for member in ('jingdi','christina'):
            for record in team['members'][member]['sources']:
                source_bytes=subprocess.check_output(['git','show',team['members'][member]['commit']+':'+record['source']],cwd=source.parents[2])
                check(sha256(source_bytes).hexdigest()==record['source_sha256'],'Pinned member source '+member+'/'+record['source'])
        original=(output/'current-results/team/jingdi/report.en.html.txt').read_text(encoding='utf-8')
        check(read(output/'current-results/team/jingdi/tables.json')['tables']==Tables(original).tables,'Every Jingdi table cell matches the committed report')
        jd=read(output/'current-results/team/jingdi/split.json')
        jd_ids={v['video_id'] for k,values in jd['splits'].items() if k!='excluded' for v in values}
        check({v['id'] for v in display_videos}<=jd_ids,'Yupu videos overlap the fixed Jingdi split')
        christina=read(output/'current-results/team/christina/metrics.json')
        selected=read(output/'current-results/team/christina/selection.json')['video_ids']
        check(set(selected)=={v['id'] for v in display_videos if v['stage']=='evaluation'}-{2981},'Christina paired cohort is the same evaluation split minus resource-excluded 2981')
        sign=read(output/'current-results/team/christina/sign-test-recomputed.json')
        boot=read(output/'current-results/team/christina/bootstrap-recomputed.json')
        check((sign['wins'],sign['losses'],sign['ties_excluded_from_test'])==(31,7,1),'Latest Christina reconstructed sign test')
        check(math.isclose(sign['two_sided_exact_binomial_p_value'],.00011616700794547796,abs_tol=1e-15),'Exact sign-test probability')
        check(boot['results']['HOTA']['ci_95_percentile'][0]<0<boot['results']['HOTA']['ci_95_percentile'][1],'HOTA macro bootstrap interval crosses zero')
        check(boot['resamples']==5000 and boot['seed']==550 and all(error==0 for group in boot['full_sample_recomputation_absolute_errors'].values() for error in group.values()),'Published bootstrap settings and six exact full-sample metrics')
        combined=rows(output/'current-results/yupu-events.csv.txt')
        expected_rows=[]
        for e in display_events:
            ev=e['event']
            for box,c in e['conditions'].items():
                for model in ('A','B'):
                    for window in ('8','20','30'):
                        scores=[c['checkpoints'][model+'-'+g][window] for g in 'NHR']
                        values=[score['correct_visible_steps'] for score in scores]
                        expected_rows.append((e['job'],box,model,window,*values,*[score['visible_steps'] for score in scores],values[1]-values[0],values[2]-values[1]))
        actual=[(r['job'],r['box'],r['model'],r['window'],*[int(r[k]) for k in ('N','H','R','N_visible','H_visible','R_visible','H_minus_N','R_minus_H')]) for r in combined]
        check(actual==expected_rows and len(actual)==630,'Every combined Yupu checkpoint/export row')
        check(len(rows(output/'current-results/yupu-baselines.csv.txt'))==143,'Complete Yupu baseline download index')
        from .presentation import CAT_RUN, CAT_MEDIA
        cat_run = source.parent / CAT_RUN
        cat_proof = read(cat_run/'verification.json')
        cat_data = read(cat_run/'presentation-data.json')
        cat_settings = read(cat_run/'provenance.json')
        check(cat_proof['status']=='passed' and cat_proof['on_video_id']=='relinked' and
              cat_proof['decoded_label_frames_checked']==45 and cat_proof['decoded_native_label_steps']==list(range(45,54)) and
              cat_settings['config']['sam_retention_steps']==15 and
              cat_settings['config']['discovery_interval']==5 and cat_settings['commit']==team['members']['jingdi']['commit'] and
              cat_proof['files']['presentation-data.json']==digest(cat_run/'presentation-data.json') and
              all(digest(output/CAT_MEDIA/name)==digest(cat_run/'media'/name)==cat_proof['files']['media/'+name]
                  for name in ('sam-cat-dual-id.mp4','poster.jpg')), 'Isolated 15-step SAM replay and verified presentation assets')
        cat_tracks = []
        cat_preds = [read(cat_run/folder/'predictions.json') for folder in ('B0','relinked')]
        for i,(native,public_ids) in enumerate(zip(*cat_preds,strict=True)):
            cat_tracks.append({'step':i, **{key:[o['id'] for o in frame['objects'] if o['category']=='cat']
                         for key,frame in [('native',native),('relinked',public_ids)]}})
        check(cat_tracks==cat_data['frames'] and len(cat_tracks)==54 and
              [r['native'] for r in cat_tracks]==[[1]]*36+[[]]*9+[[3]]*9 and
              [r['relinked'] for r in cat_tracks]==[[1]]*36+[[]]*9+[[1]]*9 and
              all(round(100*cat_data['cat_scores'][k]['IDF1'],2)==v for k,v in [('native',72.73),('relinked',90.91)]),
              'Clip 2689 complete native/relinked timeline and cat IDF1')
        for suffix in ('','.en'):
            talk_name = 'presentation'+suffix+'.html'
            talk = pages[talk_name]
            check(all(talk_name in page.refs for name,page in pages.items()
                      if name!=talk_name and name.endswith('.en.html') == bool(suffix)), 'Presentation entry from project and teaching pages '+suffix)
            slide_ids = ('title','question','methods','clip-2909','systems','statistics','m4-cat','intervention','m4','rule','yupu-scope','matched','case-2896','case-2717','pooled-history','conclusion','qa')
            check(tuple(talk.slides) == slide_ids and tuple(talk.slide_menu) == slide_ids,
                  'Projected slide order and jump menu '+suffix)
            check(talk.initial_slides == ['title'], 'Only the cover is visible on initial load '+suffix)
            check(all(not talk.slide_links[key] for key in slide_ids[:-1]) and len(talk.slide_links['qa']) == 6,
                  'Slide evidence links grouped on Q&A '+suffix)
            check(talk.workspace_links == [('index'+suffix+'.html',False),('handbook'+suffix+'.html',False),(talk_name,True)],
                  'Presentation header offers all three workspaces in the current language '+suffix)
            check(any(ref.endswith('/jingdi/heldout.'+('en' if suffix else 'zh')+'.png') for ref in talk.refs),
                  'M4 report figure embedded in the presentation '+suffix)
            cat_source = 'current-results/team/jingdi/cat-2689.png'
            cat_record, = [r for r in team['members']['jingdi']['sources'] if r['file']==cat_source]
            cat_text = ' '.join(talk.slides['m4-cat'])
            check(CAT_MEDIA+'sam-cat-dual-id.mp4' in talk.refs and CAT_MEDIA+'poster.jpg' in talk.refs and
                  'dataset-samples/2689/rgb.mp4' not in talk.refs and
                  talk.payloads['cat-clip-data']=={'fps':5,'frames':cat_tracks} and
                  talk.refs.count(cat_source)==3 and
                  cat_record['source_sha256']==digest(output/cat_source) and
                  all(term in cat_text for term in ('YouTube-VIS 2021','2689','Apple M4','35','40','45','#1','#3','0.864','72.73','90.91')),
                  'M4 native and relinked cat IDs shown with all three original case panels '+suffix)
            example = next(e for e in display_events if (e['event']['video_id'], e['event']['gt_id'], e['event']['frame']) == (2909,1,20))
            checkpoint = example['conditions']['yolo']['checkpoints']
            timeline = next(t['rows'][1:] for t in talk.tables if t['section']=='intervention')
            curves = example['conditions']['yolo']['curves']
            different = {p['offset'] for p,r in zip(curves['A-H'],curves['A-R'],strict=True) if p['correct']!=r['correct']}
            for group, row, cells in zip('NHR',timeline,talk.correction_steps,strict=True):
                score = checkpoint['A-'+group]['30']
                check(row[0].startswith(group) and row[-1]==f'{score["correct_visible_steps"]}/{score["visible_steps"]}',
                      'Dog 2909 correct steps and denominator '+group+suffix)
                expected_cells = [(p['offset'], ['hit' if p['correct'] else 'miss']
                                   + (['difference'] if group!='N' and p['offset'] in different else []))
                                  for p in curves['A-'+group]]
                check(cells==expected_cells, 'Dog 2909 timeline and H/R difference '+group+suffix)
            check(any(all(term in s for term in ('YouTube-VIS 2021','SlotCurri','2909','RTX 3080'))
                      for s in talk.slides['intervention']), 'Intervention example names dataset, clip and run '+suffix)
            speakers = ['Christina'] * 6 + ['Jingdi'] * 4 + ['Yupu'] * 6 + ['All speakers' if suffix else '全组']
            check(all(name in ''.join(talk.slide_menu.get(key, [])) for key, name in zip(slide_ids, speakers)),
                  'Speaker assignments and shared Q&A '+suffix)
            check('Q&A' in ''.join(talk.slide_menu.get('qa', [])) and
                  '15:00–18:00' in ' '.join(talk.slides.get('qa', [])), 'Three-minute Q&A after the conclusion '+suffix)
            cover = ' '.join(talk.slides.get('title', []))
            check(all(name in cover for name in ('Christina Ross', 'Jingdi Wu', 'Yupu Guo')) and
                  bool(re.search(r'Dec(?:ember|\.)?\s+2,?\s+2026|2\s+December\s+2026|2026\s*年\s*12\s*月\s*2\s*日|2026-12-02', cover, re.I)),
                  'Projected cover with team and presentation date '+suffix)
            check(all(re.search(pattern, cover, re.I) for pattern in (r'(?<!\d)0?8:48(?!\d)', r'(?<!\d)0?9:06(?!\d)', r'SEC\s*117')),
                  'Confirmed presentation time and room on the cover '+suffix)
            task = ' '.join(talk.slides.get('question', []))
            check(bool(re.search(r'YouTube[\s-]*VIS\s*2021', task, re.I)), 'Dataset introduced before system results '+suffix)
            check(any(all(term in text for term in ('YouTube-VIS 2021', 'SlotCurri', '2909')) for text in talk.slides['question']),
                  'Opening clip caption names the dataset, release and video ID '+suffix)
            methods = ' '.join(talk.slides.get('methods', []))
            check(all(name in methods for name in ('YOLO','ByteTrack','SAM')), 'Projected pipeline introduction before system results '+suffix)
            clip = by_video[2909]
            dog = talk.payloads['dog-clip-data']
            geo = read(output/'current-results'/f'{RELEASE}-viewer-boxes.json')['2909']
            check((dog['width'],dog['height'],dog['fps'],len(dog['frames']))==(geo['width'],geo['height'],5,clip['frames']),
                  'Dog comparison media dimensions, speed and length '+suffix)
            for method in ('A0','B0'):
                ids = [next(t['matched_prediction_id'] for t in frame['targets'] if t['gt_id']==1) for frame in clip[method]]
                for frame, row, boxes in zip(clip[method],dog['frames'],geo['frames'],strict=True):
                    check(set(row)==set(boxes['GT']) and all(
                        row[str(t['gt_id'])]['gt']==boxes['GT'][str(t['gt_id'])] and
                        row[str(t['gt_id'])][method]=={'id':t['matched_prediction_id'],
                        'box':boxes[method].get(str(t['matched_prediction_id']))} for t in frame['targets']),
                        'All visible targets, matched IDs and screen boxes '+method+suffix)
                if method=='A0':
                    check(ids[17:22]==[2,None,None,None,15] and ids.count(None)==7, 'Dog example: three misses, then a new ID '+suffix)
                else:
                    check(set(ids)=={2,3} and ids[20:22]==[3,2], 'Dog example: both SAM IDs and full frame coverage '+suffix)
            check(talk.refs.count(m['prefix']+'2909/comparison.mp4')==2 and 2909 not in selected and
                  all(s in ' '.join(talk.slides['clip-2909']) for s in ('2909','53','60','#15','GT #1')),
                  'Paired tracker demo from the development clip precedes the held-out sample '+suffix)
            chart_rows = next((table['rows'][1:] for table in talk.tables if table['section']=='systems'), [])
            expected_errors = []
            for key, zh, en in [('IDSW','身份切换','ID switches'),('FN','漏检','Misses'),('FP','误检','False positives')]:
                expected_errors.append([en if suffix else zh, 'ByteTrack', f'{christina["A0"]["macro"][key]:,}'])
                expected_errors.append(['SAM 2.1', f'{christina["B0"]["macro"][key]:,}'])
            check(chart_rows == expected_errors, 'Labeled tracker error counts match the paired 39-clip evidence '+suffix)
            retain = 'Retention leads by {} pp' if suffix else '保留领先 {} 个百分点'
            reset = 'Reset leads by {} pp' if suffix else '重置领先 {} 个百分点'
            expected_leads = [[retain.format(a),retain.format(b)] for a,b in
                              [('4.2','4.2'),('4.4','4.4'),('11.7','12.7'),('2.0','2.1')]]
            project_match = next(table for table in pages['conclusions'+suffix+'.html'].tables if table['section']=='history')
            check([r[-2:] for r in project_match['rows'][1:]]==expected_leads,
                  'Same-coordinate, video-weighted percentage points on project page '+suffix)
            chart, = [t['rows'] for t in talk.tables if t['section']=='matched' and 'paired-accuracy' in t['classes']]
            expected_rates = [((65.4,69.6),(65.4,69.6)), ((65.4,69.8),(65.4,69.8)),
                              ((82.4,94.0),(85.2,97.9)), ((92.0,94.0),(95.5,97.6))]
            printed = [[re.findall(r'[\d.]+%', cell) for cell in row[1:]] for row in chart[1:]]
            check(all('60%80%100%' in cell for cell in chart[0][1:]) and
                  printed==[[[f'{v:.1f}%' for v in run] for run in pair] for pair in expected_rates] and
                  [(arm,round(60+.4*position,1)) for arm,position in talk.accuracy_points['matched']]
                  ==[(arm,v) for pair in expected_rates for run in pair for arm,v in zip(('reset','keep'),run)],
                  'Matched-event point chart, shared scale and labeled accuracy for both runs '+suffix)
            m4 = next(table for table in talk.tables if table['section']=='m4')
            check([r[-1] for r in m4['rows'][1:]] == [retain.format('14.4'), reset.format('0.3')],
                  'M4 correction advantages by box source '+suffix)
            m4_text = ' '.join(talk.slides['m4'])
            check(all(value in m4_text for value in ('100.0%', '93.3%', '6.7%')),
                  'M4 distinguishes stable and distractor scenes '+suffix)
            rule = talk.slides['rule']
            check(all(term in rule for term in ('25/30','30/30')), 'M4 clip 2909 retains its recorded H/R totals '+suffix)
            rule_table = next(table for table in talk.tables if table['section']=='rule')
            splits = ('Development','Validation') if suffix else ('开发集','验证集')
            check(rule_table['rows'][1:]==[[splits[0],'35','34','1'],[splits[1],'7','7','0']] and
                  all(label in rule for label in (('Fewer than 10 steps','10 steps or more') if suffix else ('不到 10 步','10 步或更久'))),
                  'YOLO-eligible corrections, keep/reset decisions and inclusive threshold '+suffix)
            matched_text = ' '.join(talk.slides['yupu-scope'])
            dog_table = next(table for table in talk.tables if table['section']=='yupu-scope')
            unit = 'steps' if suffix else '步'
            check(dog_table['rows'][1:] == [['Jingdi · M4',f'15 {unit}','25/30','30/30'],
                                            ['Yupu · RTX 3080',f'30 {unit}','30/30','30/30']]
                  and all(k in matched_text for k in ('143','53','16')),
                  'SAM timeouts and scores for dog 2909, and size of the RTX study '+suffix)
            pooled = ' '.join(talk.slides['pooled-history'])
            paired = [e for e in display_events if {'yolo', 'reference'} <= e['conditions'].keys()]
            check(len(paired) == 52 and len({e['event']['video_id'] for e in paired}) == 50
                  and all(term in pooled for term in ('52','50','53')), 'Pooled chart cohort and clip weighting '+suffix)
            pooled_rows, = [table['rows'] for table in talk.tables if table['section']=='pooled-history' and 'paired-accuracy' in table['classes']]
            expected_points = []
            expected_rows = []
            for model, tracker in [('A','ByteTrack'),('B','SAM 2.1')]:
                for box, label in [('yolo','YOLO box' if suffix else 'YOLO 检测框'),('reference','GT box' if suffix else '数据集标注框')]:
                    values = []
                    for arm, name in [('R','reset'),('H','keep')]:
                        by_clip = {}
                        for event in paired:
                            frames = event['conditions'][box]['curves'][model+'-'+arm]
                            visible = [p for p in frames if 1 <= p['offset'] <= 30 and p['visible']]
                            by_clip.setdefault(event['event']['video_id'], []).append(mean(p['correct'] for p in visible))
                        rate = 100 * mean(mean(values_in_clip) for values_in_clip in by_clip.values())
                        expected_points.append((name,round(rate,1)))
                        values.append(f'{rate:.1f}%')
                    expected_rows.append((tracker+label,values))
            check('60%80%100%' in pooled_rows[0][1] and
                  [(row[0],re.findall(r'[\d.]+%',row[1])) for row in pooled_rows[1:]]==expected_rows and
                  [(arm,round(60+.4*pos,1)) for arm,pos in talk.accuracy_points['pooled-history']]==expected_points,
                  'Pooled H/R accuracy labels and plotted positions against visible frames in 50 equally weighted clips '+suffix)
            check(('retention won 7 events, reset won 7, and 38 tied' if suffix else '保留胜 7 次、重置胜 7 次、38 次持平') in ' '.join(talk.text),
                  'ByteTrack YOLO event outcomes retained in speaker notes '+suffix)
            event = next(e for e in display_events if e['event']['video_id']==2717)
            case = event['conditions']['reference']
            check(event['event']['new_labels']['A0'] == 'maintenance', '2717 maintenance case '+suffix)
            surf = next(e for e in display_events if (e['event']['video_id'],e['event']['gt_id'],e['event']['frame'])==(2896,1,22))
            surf_box = surf['conditions']['yolo']
            check([p['frame'] for p in surf_box['curves']['A-H'] if p['correct']]==list(range(32,51)) and
                  [p['frame'] for p in surf_box['curves']['A-R'] if p['correct']]==[29], '2896 retained-history recovery '+suffix)
            for slide_id, record, box in [('case-2896',surf,surf_box),('case-2717',event,case)]:
                case_rows = next(t['rows'] for t in talk.tables if t['section']==slide_id)
                expected_counts = []
                for source_box in ('yolo','reference'):
                    scores = record['conditions'][source_box]['checkpoints']
                    expected_counts.append([f'{scores["A-"+g]["30"]["correct_visible_steps"]}/{scores["A-"+g]["30"]["visible_steps"]}' for g in 'NHR'])
                expected_traces = [[(p['offset'],'hit' if p['correct'] else 'miss') for p in box['curves']['A-'+g]] for g in 'HR']
                check([r[1:] for r in case_rows[1:]] == expected_counts and talk.case_traces.get(slide_id) == expected_traces,
                      'Saved N/H/R counts for both boxes and H/R video timelines '+slide_id+suffix)
            for slide_id, record, condition in [('case-2717',event,case),('case-2896',surf,surf_box),('intervention',example,example['conditions']['yolo'])]:
                check(condition['video'] in talk.refs and talk.payloads['case-readout'][slide_id]=={
                    't0':record['event']['frame'],
                    'rows':{g:{str(v['frame']):[v['mask_iou'],v['output_present']] for v in condition['curves']['A-'+g]} for g in 'HR'}
                }, 'Saved H/R video, original-ID presence and per-frame IoU '+slide_id+suffix)
            for ref in talk.refs:
                target = urlsplit(ref)
                if target.fragment and (target.path or talk_name) in pages:
                    check(target.fragment in pages[target.path or talk_name].ids, 'Presentation deep link '+ref)
            table=next(t for t in pages['conclusions'+suffix+'.html'].tables if t['section']=='evidence')['rows'][1:]
            check({(r[0],r[1],r[2],r[3]) for r in table}=={('Yupu','40','A0','63.23'),('Yupu','40','B0','62.84'),('Jingdi','40','A0','63.2'),('Jingdi','40','B0','65.3'),('Christina','39','A0','64.07'),('Christina','39','B0','66.06')},'Member metrics and cohort identities '+suffix)
            expected=[]
            for owner,n,metrics in [('Yupu',40,batches['evaluation']),('Christina',39,christina)]:
                for model in ('A0','B0'):
                    score=metrics[model]['macro']
                    expected.append([owner,str(n),model,*[f'{score[k]*100:.2f}' for k in ('HOTA','DetA','AssA','IDF1')],*[str(score[k]) for k in ('FP','FN','IDSW')]])
                    check(metrics['B0']['macro']['AssA']>metrics['A0']['macro']['AssA'] and metrics['B0']['macro']['FP']>metrics['A0']['macro']['FP'] and metrics['B0']['macro']['FN']<metrics['A0']['macro']['FN'] and metrics['B0']['macro']['IDSW']<metrics['A0']['macro']['IDSW'],owner+': shared association/false-positive/miss/ID conclusion')
            jd_table=read(output/'current-results/team/jingdi/tables.json')['tables'][0]
            expected += [['Jingdi','40',row[1],*[cell.rstrip('%') for cell in row[2:]]] for row in jd_table[1:] if row[0]=='Held-out evaluation']
            check(sorted(table)==sorted(expected),'Every cross-member baseline comparison cell '+suffix)
            for member in ('Yupu','Jingdi','Christina'):
                page = pages[member.lower()+suffix+'.html']
                source_rows = sorted(r for r in expected if r[0]==member)
                charts = [t['rows'][1:] for t in page.tables if 'error-chart' in t['classes']]
                expected_errors = []
                for i,zh,en in [(-1,'身份切换','ID switches'),(-2,'漏检','Misses'),(-3,'误检','False positives')]:
                    expected_errors.append([en if suffix else zh, 'ByteTrack', f'{int(source_rows[0][i]):,}'])
                    expected_errors.append(['SAM 2.1', f'{int(source_rows[1][i]):,}'])
                check(charts==[expected_errors], member+' paired chart matches its own held-out cohort '+suffix)
            check('Yupu' in ''.join(pages['yupu'+suffix+'.html'].text),'Original main study attributed to Yupu '+suffix)
        counts.update(member_source_files=sum(len(team['members'][m]['sources']) for m in ('jingdi','christina')),member_site_files=len(team['files']),combined_export_rows=len(combined))
    legacy=['summary.json','environment.txt','yolo_records.jsonl','sam2_records.jsonl','comparison.mp4','frames/00000.jpg','pilot-results/manifest.json','validation-results/manifest.json','evaluation-results/manifest.json','recovery-results/manifest.json','natural-recovery-results/manifest.json','history/pre-aligned-20261129/index.html']
    check(not any(x.casefold() in allowed for x in legacy),'No historical outputs in current public catalog')
    if base_url:
        base_url=base_url.rstrip('/')+'/'
        extensions={'.html','.mp4','.jpg','.png','.svg','.ico','.json','.jsonl','.txt','.pdf','.zip','.tex'}
        refs=[x for x in catalog if Path(x).suffix.lower() in extensions]
        def get_status(ref):
            try:
                with urlopen(Request(base_url+quote(ref,safe='/'),method='HEAD'),timeout=15) as response:return ref,response.status
            except HTTPError as error:return ref,error.code
            except Exception as error:return ref,str(error)
        with ThreadPoolExecutor(max_workers=8) as pool:
            for name,status in pool.map(get_status,refs):check(status==200,'HTTP current '+name+': '+str(status))
            for name,status in pool.map(get_status,legacy):check(status==403,'HTTP old '+name+': '+str(status))
        for name in pages:
            with urlopen(base_url+name,timeout=15) as response:check(response.read()==(output/name).read_bytes(),name+': served bytes match audited file')
        counts['http_current_resources']=len(refs);counts['http_blocked_legacy']=len(legacy)
    return {'status':'passed' if not errors else 'failed','checked_utc':datetime.now(timezone.utc).isoformat(),'release':RELEASE,'supplement':SUPPLEMENT,'replication':m.get('replication',{}).get('run'),'counts':counts,'parameters':{'baseline':config,'hr':hr_common,'weights':weights,'B0_target_budget':{'default':32,'2981':64,**({'2782':64} if m.get('replication') else {})},'baseline_code_files':len(code)},'claims':claims,'batches':baseline_jobs,'errors':errors,'limits':['Audit of saved evidence and rendering; no model inference or scientific rerun.','COCO AP, online system timing and cached local correction timing have distinct boundaries.','Validation and evaluation coordinates were previously inspected; results are paired reanalysis.','GT-only data audits, synthetic teaching examples and historical proposal text are separately labeled.']}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--source',type=Path,required=True);p.add_argument('--base-url');p.add_argument('--report',type=Path,required=True);a=p.parse_args()
    report=audit(a.output,a.source,a.base_url);write_json(a.report,report)
    print(json.dumps({'status':report['status'],'counts':report['counts'],'errors':report['errors'][:15]},ensure_ascii=False))
    if report['errors']:raise SystemExit(1)


if __name__=='__main__':main()
