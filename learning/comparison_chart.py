"""Paired bars for the two trackers, with the plotted numbers available as table cells."""
from html import escape
from math import ceil

from .study import pick


def tracker_chart(language, caption, groups, *, group_header, axis_label, interval, precision=0, minimum_limit=0):
    """Each group contains a label and two values in ByteTrack, SAM order."""
    largest = max(value for _, pair in groups for value in pair)
    limit = max(interval, minimum_limit, ceil(largest / interval) * interval)
    ticks = ''.join(f'<span style="left:{100 * tick / limit:.4f}%">{tick:,}</span>'
                    for tick in range(0, limit + 1, interval))
    headers = f'<th scope="col">{escape(group_header)}</th>' if group_header else ''
    headers += f'<th scope="col">{pick(language, "跟踪器", "Tracker")}</th>'
    body = []
    for label, pair in groups:
        rows = []
        for model, method, value in zip(('A0', 'B0'), ('ByteTrack', 'SAM 2.1'), pair, strict=True):
            group_cell = f'<th scope="rowgroup" rowspan="2">{escape(label)}</th>' if group_header and not rows else ''
            rows.append(
                f'<tr>{group_cell}<th scope="row">{method}</th><td><div class="error-track">'
                f'<i class="error-bar {model}" aria-hidden="true" style="width:{100 * value / limit:.4f}%"></i>'
                f'<strong>{value:,.{precision}f}</strong></div></td></tr>'
            )
        body.append('<tbody>' + ''.join(rows) + '</tbody>')
    style_class = 'error-chart' if group_header else 'error-chart single-metric'
    return (f'<table class="{style_class}" style="--tick-gap:{100 * interval / limit:.4f}%">'
            f'<caption>{escape(caption)}</caption><thead><tr>{headers}<th scope="col" aria-label="{escape(axis_label)}">'
            f'<div class="error-axis" aria-hidden="true">{ticks}</div></th></tr></thead>'
            + ''.join(body) + '</table>')


def baseline_error_chart(scores, language, count, *, member='', minimum_limit=0):
    groups = [(pick(language, zh, en), [scores[model][key] for model in ('A0', 'B0')])
              for key, zh, en in (('IDSW', '身份切换', 'ID switches'), ('FN', '漏检', 'Misses'),
                                  ('FP', '误检', 'False positives'))]
    caption = pick(language, f'同一批 {count} 段留出视频的错误次数，越少越好。',
                   f'Error counts across the same {count} held-out clips. Lower is better.')
    if member:
        caption = member + ' · ' + caption
    return tracker_chart(language, caption, groups, group_header=pick(language, '错误类型', 'Error type'),
                         axis_label=pick(language, '次数', 'Error count'), interval=500, minimum_limit=minimum_limit)
