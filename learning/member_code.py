"""Line-linked reading guides for the members' published Python sources."""
from html import escape
from pathlib import Path

from .call_map import read_source, write_source_views


def member_catalogs(output, team):
    catalogs = {}
    for member in ('christina', 'jingdi'):
        info = team['members'][member]
        folder = Path(output) / (member + '-code')
        folder.mkdir(exist_ok=True)
        catalog = {}
        for record in info['sources']:
            source = Path(record['source'])
            if source.suffix != '.py':
                continue
            raw = (Path(output) / record['file']).read_bytes()
            item = read_source(raw, record['source_sha256'], record['source'])
            if source.name in catalog:
                raise ValueError(f'Duplicate source filename in {member}: {source.name}')
            catalog[source.name] = item
            version = f"{info['branch']} @ {info['commit']} · {record['source']}"
            write_source_views(folder, source.name, item, record['file'],
                               (member.title()+' 分支源码', member.title()+' branch source'),
                               version, (member, 'code'))
        catalogs[member] = catalog
    return catalogs


def member_code_map(member, catalog, language):
    en = language == 'en'
    suffix = '.en' if en else ''
    def t(zh, english):
        return english if en else zh

    def node(symbol, zh, english, *children):
        module, function = symbol.split('.', 1)
        name = module + '.py'
        line = catalog[name]['definitions'][function]
        url = f'{member}-code/{name}{suffix}.html#L{line}'
        return (f'<li><a class="snapshot-call-node" href="{url}"><code>{escape(symbol)}</code>'
                f'<small>{escape(t(zh, english))} · L{line}</small></a>'
                + ('<ul>'+''.join(children)+'</ul>' if children else '') + '</li>')

    def tree(zh, english, root):
        return '<article><h4>'+t(zh, english)+'</h4><ul class="snapshot-call-tree">'+root+'</ul></article>'

    if member == 'christina':
        intro = t('这三份脚本读取同一批 39 段视频的已保存评分。沿树枝看每个统计入口调用了哪些函数，点击函数可打开分支源码。',
                  'These three scripts read saved scores for the same 39 clips. Follow each entry point down to the functions it calls. Select a function to open the branch source.')
        def inputs():
            return node('_common.load_inputs', '读取配对视频及其评分', 'Load the paired clips and scores')
        def aggregate():
            return node('_common.aggregate_hota', '按类别汇总视频，再等权平均类别', 'Pool clips within each class, then average across classes')
        groups = [
            tree('整批差值有多稳定？', 'How precise is the overall difference?',
                 node('bootstrap.main','配对重抽样入口','Paired bootstrap entry point',
                      node('bootstrap.run','按视频成对重抽样，估计差值区间','Resample paired clips to estimate an interval for the difference',
                           inputs(), aggregate()))),
            tree('哪套系统赢了更多视频？', 'Which system won more clips?',
                 node('sign_test.main','逐视频符号检验入口','Per-clip sign test entry point',
                      node('sign_test.run','对比每段视频的 HOTA','Compare HOTA on each clip', inputs(),
                           node('_common.paired_present_classes','取两套系统共同出现的类别','Select classes present for both systems'),
                           node('sign_test.exact_two_sided_sign_p_value','用胜负数做双侧精确检验','Compute the exact two-sided test from wins and losses')))),
        ]
    else:
        intro = t('前两棵树展示 M4 分支的跟踪与纠正模块。后三棵树分别读取保存的预测、事件日志或分支评分，检验三条策略。点击函数可查看该分支的实现。',
                  'The first two trees show tracking and correction in the M4 branch. The other three trace policy checks that read saved predictions, event logs or branch scores. Select a function to inspect its implementation.')
        groups = [
            tree('整段跟踪与评分','Full-clip tracking and scoring',
                 node('run.execute','调度检测、跟踪与评分','Coordinate detection, tracking and scoring',
                      node('detector.detect_video','生成 YOLO 检测','Generate YOLO detections'),
                      node('bytetrack.run_bytetrack','关联 ByteTrack 轨迹','Associate ByteTrack tracks'),
                      node('sam_baseline.run_sam','用框提示 SAM 并向后传播','Prompt SAM and propagate masks'),
                      node('evaluate.evaluate_all','按视频和类别评分','Score clips and classes'))),
            tree('保留或重置历史','Retain or reset history',
                 node('recovery.execute','重放前史，比较同一帧上的纠正分支','Replay history and compare corrections at the same frame',
                      node('recovery_engines.ByteEngine.step','推进 ByteTrack 分支','Advance a ByteTrack branch'),
                      node('recovery_engines.SamEngine.step','推进 SAM 分支','Advance a SAM branch'))),
            tree('旧编号重接','Relink a retired ID',
                 node('evaluate_sam_relink.main','复核编号重接','Evaluate ID relinking',
                      node('evaluate_sam_relink.score_video','对照原始与重接后的评分','Compare original and relinked scores',
                           node('evaluate_sam_relink.replay','重放保存的预测','Replay the saved predictions',
                                node('sam_relink.SamRelinker.step','判断当前帧能否复用旧 ID','Decide whether to reuse a retired ID'))))),
            tree('漏过刷新后隐藏输出','Suppress output after missed refreshes',
                 node('evaluate_sam_output_gate.main','评估输出规则','Evaluate the output rule',
                      node('evaluate_sam_output_gate.score_group','汇总一组视频的评分','Score a group of clips',
                           node('evaluate_sam_output_gate.replay','重放输出决策','Replay output decisions',
                                node('sam_output.SamOutputGate.visible_ids','选出本帧可输出的 ID','Select IDs to emit on this frame'))))),
            tree('何时选择重置？','When does the rule choose reset?',
                 node('evaluate_sam_recovery_choice.main','评估保留或重置的选择','Evaluate the retain/reset choice',
                      node('evaluate_sam_recovery_choice.prefix_decisions','用纠正前的信息选择保留或重置','Choose using the history before correction'),
                      node('evaluate_sam_recovery_choice.score_choices','读取所选分支的后续评分','Read follow-up scores for the chosen branches'))),
        ]
    return ('<p>'+intro+'</p><div class="snapshot-command-grid member-code-trees">'
            + ''.join(groups)+'</div>')
