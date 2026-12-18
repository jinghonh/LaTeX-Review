"""静态论文选择主页与发布历史，无浏览器端服务依赖。"""
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

STYLE = '''
:root { --ink:#1a211e; --muted:#5f6563; --line:#dfe2e0; --accent:#146c55; }
* { box-sizing:border-box }
body { margin:0; background:#f7f9f8; color:var(--ink); font:14px/1.6 Inter,-apple-system,"PingFang SC","Noto Sans CJK SC",sans-serif }
main { max-width:1120px; margin:auto; padding:44px 36px 64px }
a { color:var(--accent); text-underline-offset:4px }
.eyebrow { display:flex; align-items:center; gap:10px; font-size:16px; font-weight:600; letter-spacing:-.02em }
.eyebrow svg { width:32px; height:32px; background:var(--accent); border-radius:8px; padding:6px; color:white }
header,footer,.history li { display:flex; justify-content:space-between; gap:20px; align-items:center }
header { padding:36px 0 24px }
h1,h2,p { margin:0; overflow-wrap:anywhere }
h1 { font-size:clamp(24px,4vw,32px); letter-spacing:-.03em; margin-bottom:4px }
p,.empty,footer { color:var(--muted) }
.badge { font-size:12px; white-space:nowrap; border-radius:6px; padding:5px 10px; color:var(--accent); background:#e6f7ed }
section { background:white; border:1px solid var(--line); border-radius:8px }
.paper { display:grid; grid-template-columns:40px minmax(0,1fr) auto; gap:20px; padding:24px; align-items:start }
.paper+.paper { border-top:1px solid var(--line) }
.number { display:grid; place-items:center; height:40px; border-radius:7px; font:14px ui-monospace,monospace; color:var(--accent); background:#e6f7ed }
.paper h2 { font-size:18px; line-height:1.4; margin-bottom:6px }
.meta,.empty,summary,.history { font-size:13px }
.primary { background:var(--accent); color:white; padding:9px 14px; text-decoration:none; border-radius:7px; font-size:13px; display:inline-block }
.primary:hover { background:#1d3b31 }
:focus-visible { outline:2px solid var(--accent); outline-offset:4px }
details { margin-top:14px }
summary { cursor:pointer; color:var(--accent); width:fit-content }
.history { list-style:none; padding:0; margin:12px 0 0 }
.history li { padding:10px 0; border-top:1px solid var(--line); flex-wrap:wrap; gap:6px }
.history span { color:var(--muted); font:12px/1.6 ui-monospace,monospace; overflow-wrap:anywhere }
footer { font-size:12px; padding-top:20px; flex-wrap:wrap }
.back { display:inline-block; margin-bottom:20px; font-size:13px }
footer button { border:0; background:none; padding:0; color:var(--accent); font:inherit; cursor:pointer }
@media(max-width:650px) {
  main { padding:24px 16px }
  header { display:block; padding:22px 0 18px }
  .badge { display:inline-block; margin-top:12px }
  .paper { grid-template-columns:32px minmax(0,1fr); gap:12px; padding:18px 14px }
  .number { height:32px }
  .action { grid-column:2 }
  footer { gap:10px }
}
'''


def _date(value):
    return datetime.fromisoformat(value).astimezone(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M")


def render_portal(papers, catalog, selected=None):
    rows = []
    for number, (slug, title) in enumerate(papers.items(), 1):
        if selected and slug != selected:
            continue
        history = catalog.get(slug, [])
        if history:
            latest = history[0]
            meta = f'{escape(_date(latest["published_at"]))} · {escape(latest["comparison"])}'
            action = f'<a class="primary" href="/{slug}/latest/report.html">查看最新报告 ↗</a>'
            entries = ''.join(f'<li><a href="/{slug}/releases/{item["release"]}/report.html">{escape(_date(item["published_at"]))}</a><span>{escape(item["comparison"])}</span></li>' for item in history)
            details = f'<details><summary>发布历史 · {len(history)} 个版本</summary><ol class="history">{entries}</ol></details>'
        else:
            meta, action, details = '尚未发布报告', '<span class="empty">等待首次发布</span>', ''
        rows.append(f'<article class="paper"><div class="number">{number:02d}</div><div><h2>{escape(title)}</h2><p class="meta">{meta}</p>{details}</div><div class="action">{action}</div></article>')
    title = papers[selected] if selected else '论文审阅档案'
    intro = '查看最新审阅报告，或回看此前的修改记录。'
    back = '<a class="back" href="/">← 返回论文列表</a>' if selected else ''
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>{escape(title)} · LaTeX Review</title><style>{STYLE}</style></head><body><main>{back}<div class="eyebrow"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" aria-hidden="true"><path d="M12 6Q9 3 2 4v15q7-1 10 2 3-3 10-2V4Q15 3 12 6Zm0 0v15M5 9h4m6 0h4M5 13h4m6 0h4"/></svg>LaTeX Review</div><header><div><h1>{escape(title)}</h1><p>{intro}</p></div><span class="badge">私有审阅空间</span></header><section aria-label="论文报告">{''.join(rows)}</section><footer><span>LaTeX Review</span><span>每篇保留最近 10 次发布 · 时间：北京时间</span><form action="/logout" method="post"><button type="submit">退出登录</button></form></footer></main></body></html>'''
