#!/usr/bin/env python3
"""
重庆政府采购监控 - 管理界面 v2
功能: 关键字编辑、站点管理、扫描日志、进度实时显示、10天数据保留
"""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta

DATA_DIR = os.path.dirname(os.path.abspath(__file__))
SEEN_FILE = os.path.join(DATA_DIR, "seen_bids.json")
CONFIG_FILE = os.path.join(DATA_DIR, "monitor_config.json")
OUTPUT_HTML = os.path.join(DATA_DIR, "bid_report.html")
MONITOR_SCRIPT = os.path.join(DATA_DIR, "cq_bid_monitor.py")
HISTORY_FILE = os.path.join(DATA_DIR, "scan_history.json")
SCAN_LOG_FILE = os.path.join(DATA_DIR, "scan_log.json")
SCHEDULE_FILE = os.path.join(DATA_DIR, "schedule.json")

# ---------- 数据存取 ----------
def load_config():
    with open(CONFIG_FILE, "r") as f:
        return json.load(f)

def save_config(config):
    with open(CONFIG_FILE, "w") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)

def load_seen():
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE, "r") as f:
            return json.load(f)
    return {}

def load_history():
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r") as f:
            return json.load(f)
    return []

def save_history(records):
    records = records[-50:]
    with open(HISTORY_FILE, "w") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)

def load_scan_log():
    if os.path.exists(SCAN_LOG_FILE):
        with open(SCAN_LOG_FILE, "r") as f:
            return json.load(f)
    return []

def load_schedule():
    if os.path.exists(SCHEDULE_FILE):
        with open(SCHEDULE_FILE, "r") as f:
            return json.load(f)
    return {"enabled": False, "times": ["08:00", "15:00", "22:00"]}

def save_schedule(sched):
    with open(SCHEDULE_FILE, "w") as f:
        json.dump(sched, f, ensure_ascii=False, indent=2)

def save_scan_log(logs):
    cutoff = (datetime.now() - timedelta(days=10)).isoformat()
    logs = [l for l in logs if l.get("time", "") >= cutoff]
    with open(SCAN_LOG_FILE, "w") as f:
        json.dump(logs, f, ensure_ascii=False, indent=2)

def cleanup_old_data():
    cutoff = datetime.now() - timedelta(days=10)
    cutoff_str = cutoff.strftime("%Y-%m-%d")
    for fname in [SEEN_FILE, SCAN_LOG_FILE, HISTORY_FILE]:
        if not os.path.exists(fname):
            continue
        with open(fname, "r") as f:
            data = json.load(f)
        if isinstance(data, dict):
            data = {k: v for k, v in data.items()
                    if v.get("first_seen", "")[:10] >= cutoff_str}
        elif isinstance(data, list):
            data = [d for d in data if d.get("time", "2000")[:10] >= cutoff_str]
        with open(fname, "w") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

# ---------- HTML 模板 ----------
HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>重庆政府采购监控面板</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;background:#f0f2f5;color:#333}
.header{background:linear-gradient(135deg,#1a365d,#2b6cb0);color:#fff;padding:18px 28px;display:flex;justify-content:space-between;align-items:center}
.header h1{font-size:20px}
.header .time{font-size:13px;opacity:.8}
.container{max-width:1400px;margin:0 auto;padding:16px}
.row{display:flex;gap:16px;margin-bottom:16px;flex-wrap:wrap}
.col{flex:1;min-width:340px}
.card{background:#fff;border-radius:8px;padding:18px;box-shadow:0 1px 3px rgba(0,0,0,.08);margin-bottom:16px}
.card h2{font-size:15px;color:#1a365d;margin-bottom:12px;padding-bottom:8px;border-bottom:2px solid #e2e8f0}
.stat-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
.stat-item{background:#f7fafc;padding:14px;border-radius:6px;text-align:center;border:1px solid #e2e8f0}
.stat-item .num{font-size:26px;font-weight:bold;color:#2b6cb0}
.stat-item .label{font-size:12px;color:#718096;margin-top:4px}
.stat-item.new .num{color:#e53e3e}
.btn{display:inline-block;padding:8px 18px;border-radius:6px;font-size:13px;cursor:pointer;border:none;text-decoration:none}
.btn-primary{background:#2b6cb0;color:#fff}
.btn-danger{background:#e53e3e;color:#fff}
.btn-green{background:#38a169;color:#fff}
.btn-sm{padding:4px 10px;font-size:12px}
.tag{display:inline-block;padding:2px 8px;border-radius:4px;font-size:12px;margin:2px;background:#edf2f7;color:#4a5568}
.tag.active{background:#ebf8ff;color:#2b6cb0}
.keyword-input{width:100%;padding:8px 12px;border:1px solid #e2e8f0;border-radius:6px;font-size:14px}
.site-list{max-height:350px;overflow-y:auto}
.site-item{display:flex;justify-content:space-between;align-items:center;padding:10px 0;border-bottom:1px solid #f0f0f0;font-size:13px}
.site-item .name{font-weight:500;flex:1}
.site-item .url{color:#718096;font-size:12px;margin:0 10px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:2}
table{width:100%;border-collapse:collapse}
th{background:#edf2f7;padding:8px;text-align:left;font-size:12px;color:#4a5568}
td{padding:8px;border-bottom:1px solid #f0f0f0;font-size:13px}
.log-row{font-size:12px}
.log-row td{padding:5px 8px}
.success{color:#38a169}
.error{color:#e53e3e}
.empty{text-align:center;padding:40px;color:#718096}
.form-row{display:flex;gap:10px;margin-bottom:12px;align-items:center}
.form-row input{flex:1;padding:8px 12px;border:1px solid #e2e8f0;border-radius:6px;font-size:14px}
.form-row input:first-child{flex:3}
.scanning{color:#d69e2e;font-weight:bold}
.scan-log-box{background:#f7fafc;padding:12px;border-radius:6px;margin-top:10px;max-height:300px;overflow-y:auto;font-size:12px;line-height:1.5;border:1px solid #e2e8f0;white-space:pre-wrap;font-family:monospace}
</style>
</head>
<body>
<div class="header">
    <h1>🏛️ 重庆政府采购监控面板</h1>
    <span class="time">{{ now }}</span>
</div>
<div class="container">
    <div class="card">
        <div class="stat-grid">
            <div class="stat-item new">
                <div class="num">{{ seen_count }}</div>
                <div class="label">📋 10日匹配</div>
            </div>
            <div class="stat-item">
                <div class="num">{{ site_count }}</div>
                <div class="label">🔍 监控站点</div>
            </div>
            <div class="stat-item">
                <div class="num">{{ kw_count }}</div>
                <div class="label">🔑 关键字</div>
            </div>
            <div class="stat-item">
                <div class="num">{{ log_count }}</div>
                <div class="label">📝 扫描次数</div>
            </div>
        </div>
        <div style="margin-top:14px;display:flex;gap:10px;align-items:center">
            <a href="javascript:void(0)" class="btn btn-green" onclick="scan()">🔄 立即扫描</a>
            <a href="/report" class="btn btn-primary" target="_blank">📊 查看报告</a>
            <span id="scan-status" style="line-height:36px;margin-left:10px;font-size:14px">🟢 系统就绪</span>
        </div>
        <pre id="scan-log" class="scan-log-box" style="display:none"></pre>
    </div>

    <div class="row">
        <div class="col">
            <div class="card">
                <h2>🔑 关键字管理</h2>
                <div style="margin-bottom:10px">{% for kw in keywords %}<span class="tag active">{{ kw }}</span>{% endfor %}</div>
                <form class="form-row" onsubmit="event.preventDefault();updateKeywords()">
                    <input type="text" id="kw-input" placeholder="逗号分隔，如：环卫, 绿化, 保洁" value="{{ keywords_str }}">
                    <button class="btn btn-primary btn-sm" type="submit">保存</button>
                </form>
            </div>
        </div>
        <div class="col">
            <div class="card">
                <h2>🌐 监控站点 ({{ site_count }}个)</h2>
                <form class="form-row" onsubmit="event.preventDefault();addSite()">
                    <input type="text" id="site-name" placeholder="站点名称"><input type="text" id="site-url" placeholder="URL"><button class="btn btn-green btn-sm" type="submit">添加</button>
                </form>
                <div class="site-list">{% for site in sites %}
                    <div class="site-item"><span class="name">{{ site.name }}</span><span class="url">{{ site.url }}</span><button class="btn btn-danger btn-sm" onclick="deleteSite({{ loop.index0 }})">删除</button></div>{% endfor %}
                </div>
            </div>
        </div>
    </div>

    <div class="card">
        <h2>⏰ 定时扫描设置</h2>
        <div style="display:flex;gap:20px;align-items:center;flex-wrap:wrap">
            <label style="cursor:pointer"><input type="checkbox" id="schedule-enabled" onchange="toggleSchedule()" {{ 'checked' if schedule_enabled else '' }}> 启用定时扫描</label>
            <span style="font-size:13px;color:#718096">扫描时间(多个用逗号分隔):</span>
            <input type="text" id="schedule-times" value="{{ schedule_times }}" style="width:300px;padding:6px 10px;border:1px solid #e2e8f0;border-radius:6px;font-size:13px" placeholder="08:00, 15:00, 22:00">
            <button class="btn btn-primary btn-sm" onclick="updateSchedule()">保存定时</button>
            <span id="schedule-status" style="font-size:13px;margin-left:10px">
                {% if schedule_enabled %}
                <span style="color:#38a169">✅ 定时已启用 | 上次扫描: {{ last_scan_time }} | 下次: {{ next_scan_time }}</span>
                {% else %}
                <span style="color:#a0aec0">⏸ 定时已关闭</span>
                {% endif %}
            </span>
        </div>
    </div>

    <div class="row">
        <div class="col">
            <div class="card">
                <h2>📝 扫描日志 (最多保留10天)</h2>
                <table><thead><tr><th>时间</th><th>状态</th><th>匹配</th><th>耗时</th></tr></thead>
                <tbody>{% if scan_logs %}{% for l in scan_logs|reverse %}
                    <tr class="log-row"><td>{{ l.time }}</td><td class="success">✅ 成功</td><td>{{ l.matches }}</td><td>{{ l.duration }}</td></tr>{% endfor %}{% else %}
                    <tr><td colspan="4" class="empty">暂无，点击「立即扫描」开始</td></tr>{% endif %}
                </tbody></table>
            </div>
        </div>
        <div class="col">
            <div class="card">
                <h2>📋 累计匹配项目 (最近10天)</h2>
                <table><thead><tr><th>日期</th><th>项目</th><th>来源</th></tr></thead>
                <tbody>{% if recent_items %}{% for item in recent_items %}
                    <tr class="log-row"><td style="white-space:nowrap">{{ item.date[:10] }}</td><td><a href="{{ item.url }}" target="_blank" style="color:#2b6cb0;text-decoration:none">{{ item.title[:50] }}</a></td><td style="font-size:11px;color:#718096">{{ item.source }}</td></tr>{% endfor %}{% else %}
                    <tr><td colspan="3" class="empty">暂无匹配</td></tr>{% endif %}
                </tbody></table>
            </div>
        </div>
    </div>
</div>
<script>
window.onload=function(){document.getElementById('scan-status').innerHTML='🟢 系统就绪'}
var scanTimer=null
async function scan(){
    if(scanTimer)return
    var log=document.getElementById('scan-log'),s=document.getElementById('scan-status')
    s.innerHTML='⏳ 启动...';log.style.display='block';log.textContent='连接中...'
    try{var r=await fetch('/api/run');var d=await r.json();if(!d.success){s.innerHTML='❌ 失败';return}}catch(e){s.innerHTML='❌ 请求失败';return}
    var c=0;scanTimer=setInterval(async function(){
        c++;try{var p=await fetch('/api/progress');var j=await p.json()
        if(j.text){log.textContent=j.text;log.scrollTop=log.scrollHeight}
        s.innerHTML='⏳ 扫描中... '+(c*2)+'秒'
        if(j.completed){clearInterval(scanTimer);scanTimer=null;s.innerHTML='✅ 完成！刷新中...';setTimeout(function(){location.reload()},2000)}
        }catch(e){s.innerHTML='⏳ 扫描中... '+(c*2)+'秒'}
    },2000)
}
async function updateKeywords(){
    var k=document.getElementById('kw-input').value
    var r=await fetch('/api/keywords',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({keywords:k.split(/[,，]/).map(function(x){return x.trim()}).filter(function(x){return x})})})
    if((await r.json()).success)location.reload()
}
async function addSite(){
    var n=document.getElementById('site-name').value.trim(),u=document.getElementById('site-url').value.trim()
    if(!n||!u)return alert('请填写名称和URL')
    var r=await fetch('/api/sites',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:n,url:u})});if((await r.json()).success)location.reload()
}
async function deleteSite(i){if(!confirm('确认删除？'))return;var r=await fetch('/api/sites/'+i,{method:'DELETE'});if((await r.json()).success)location.reload()}
async function toggleSchedule(){var e=document.getElementById('schedule-enabled').checked;var t=document.getElementById('schedule-times').value;await fetch('/api/schedule',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled:e,times:t.split(/[,，]/).map(function(x){return x.trim()}).filter(function(x){return x})})});location.reload()}
async function updateSchedule(){var e=document.getElementById('schedule-enabled').checked;var t=document.getElementById('schedule-times').value;await fetch('/api/schedule',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled:e,times:t.split(/[,，]/).map(function(x){return x.trim()}).filter(function(x){return x})})});location.reload()}
</script>
</body>
</html>"""

# ---------- HTTP 服务 ----------
class MonitorManager:
    def __init__(self, port=8888):
        self.port = port

    def start(self):
        from http.server import HTTPServer, BaseHTTPRequestHandler
        from socketserver import ThreadingMixIn
        import urllib.parse

        class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
            daemon_threads = True

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_GET(self):
                p = urllib.parse.urlparse(self.path).path
                if p in ["/", "/index.html"]: self._render()
                elif p == "/report": self._report()
                elif p == "/api/run": self._scan()
                elif p == "/api/progress": self._progress()
                elif p.startswith("/api/"): self._json({"error": "Unknown API"})
                else: self._json({"error": "Not found"}, 404)

            def do_POST(self):
                p = urllib.parse.urlparse(self.path).path
                body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0)))) if self.headers.get('Content-Length') else {}
                if p == "/api/keywords": self._update_kw(body)
                elif p == "/api/sites": self._add_site(body)
                elif p == "/api/schedule": self._update_schedule(body)
                else: self._json({"error": "Unknown API"}, 404)

            def do_DELETE(self):
                p = urllib.parse.urlparse(self.path).path
                if p.startswith("/api/sites/"):
                    idx = int(p.split("/")[-1])
                    config = load_config()
                    if 0 <= idx < len(config["sites"]): config["sites"].pop(idx)
                    save_config(config)
                    self._json({"success": True})
                else: self._json({"error": "Unknown API"}, 404)

            def _render(self):
                config = load_config()
                seen = load_seen()
                scan_logs = load_scan_log()
                schedule = load_schedule()
                cutoff = (datetime.now() - timedelta(days=10)).isoformat()

                # 最近10天的匹配项目
                recent = []
                for k, v in seen.items():
                    if v.get("first_seen", "") >= cutoff:
                        recent.append({
                            "date": v.get("first_seen", ""),
                            "title": v.get("title", ""),
                            "url": v.get("url", ""),
                            "source": v.get("source", ""),
                        })
                recent.sort(key=lambda x: x["date"], reverse=True)

                # 计算上下次扫描时间
                last_scan = scan_logs[-1]["time"] if scan_logs else "-"
                next_scan = "-"
                if schedule.get("enabled") and schedule.get("times"):
                    now = datetime.now()
                    upcoming = []
                    for t in schedule["times"]:
                        try:
                            h, m = map(int, t.split(":"))
                            dt = now.replace(hour=h, minute=m, second=0, microsecond=0)
                            if dt > now: upcoming.append(dt)
                        except: pass
                    next_scan = min(upcoming).strftime("%H:%M") if upcoming else ("明天 " + schedule["times"][0])

                from jinja2 import Template
                h = Template(HTML).render(
                    now=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    seen_count=len(recent),
                    site_count=len(config["sites"]),
                    kw_count=len(config["keywords"]),
                    log_count=len(scan_logs),
                    keywords=config["keywords"],
                    keywords_str=", ".join(config["keywords"]),
                    sites=config["sites"],
                    scan_logs=scan_logs,
                    recent_items=recent[:30],
                    schedule_enabled=schedule.get("enabled", False),
                    schedule_times=", ".join(schedule.get("times", ["08:00", "15:00", "22:00"])),
                    last_scan_time=last_scan,
                    next_scan_time=next_scan,
                )
                self._html(h)

            def _report(self):
                if os.path.exists(OUTPUT_HTML):
                    with open(OUTPUT_HTML, "r") as f:
                        self._html(f.read())
                else:
                    self._html("<h2>报告尚未生成</h2>")

            def _scan(self):
                import threading
                log_file = os.path.join(DATA_DIR, "scan_progress.log")

                def bg():
                    start = datetime.now()
                    try:
                        with open(log_file, "w", encoding="utf-8") as log:
                            log.write(f"🔄 扫描启动: {start.strftime('%H:%M:%S')}\n")
                            sites = load_config()["sites"]
                            ss = load_config().get("search_sites", [])
                            log.write(f"📋 来源: {len(sites)} 直接抓取 + {len(ss)} 搜索聚合\n\n")
                            log.flush()

                            proc = subprocess.Popen(
                                [sys.executable, "-u", MONITOR_SCRIPT],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, cwd=DATA_DIR,
                                env={**os.environ, "PYTHONUNBUFFERED": "1"}
                            )

                            match_count = 0
                            for line in proc.stdout:
                                line = line.strip()
                                if not line: continue
                                log.write(line + "\n"); log.flush()
                                if "近3天挂网:" in line:
                                    try:
                                        import re
                                        m = re.search(r'近3天挂网:\s*(\d+)', line)
                                        if m: match_count = int(m.group(1))
                                    except: pass

                            proc.wait(timeout=300)
                            dur = (datetime.now() - start).total_seconds()
                            log.write(f"\n✅ 完成 | {dur:.1f}s | {datetime.now().strftime('%H:%M:%S')}\n")
                            log.flush()

                        # 追加到持久日志
                        logs = load_scan_log()
                        logs.append({
                            "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
                            "matches": match_count,
                            "duration": f"{dur:.1f}s",
                            "sites": len(sites),
                        })
                        save_scan_log(logs)
                        cleanup_old_data()
                    except: pass

                threading.Thread(target=bg, daemon=True).start()
                self._json({"success": True, "status": "started"})

            def _progress(self):
                log_file = os.path.join(DATA_DIR, "scan_progress.log")
                if os.path.exists(log_file):
                    with open(log_file, "r") as f:
                        lines = f.readlines()
                    text = "".join(lines[-60:] if len(lines) > 60 else lines)
                    completed = any("✅ 完成" in l for l in lines)
                    self._json({"text": text, "completed": completed, "lines": len(lines)})
                else:
                    self._json({"text": "", "completed": False, "lines": 0})

            def _update_kw(self, body):
                config = load_config()
                config["keywords"] = body.get("keywords", config["keywords"])
                save_config(config)
                self._json({"success": True})

            def _add_site(self, body):
                config = load_config()
                config["sites"].append({"name": body.get("name",""), "url": body.get("url","")})
                save_config(config)
                self._json({"success": True})

            def _update_schedule(self, body):
                sched = load_schedule()
                sched["enabled"] = body.get("enabled", False)
                sched["times"] = body.get("times", ["08:00", "15:00", "22:00"])
                save_schedule(sched)
                self._json({"success": True})

            def _html(self, html):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(html.encode("utf-8"))

            def _json(self, data, code=200):
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

        srv = ThreadingHTTPServer(("0.0.0.0", self.port), Handler)

        # 后台定时调度线程
        import threading, time as time_mod
        def scheduler():
            last_run = None
            while True:
                try:
                    sched = load_schedule()
                    if sched.get("enabled") and sched.get("times"):
                        now = datetime.now()
                        current = now.strftime("%H:%M")
                        run_key = now.strftime("%Y-%m-%d") + "_" + current
                        if current in sched["times"] and run_key != last_run:
                            last_run = run_key
                            subprocess.Popen(
                                [sys.executable, "-u", MONITOR_SCRIPT],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                text=True, cwd=DATA_DIR,
                                env={**os.environ, "PYTHONUNBUFFERED": "1"}
                            )
                    time_mod.sleep(55)
                except: time_mod.sleep(55)
        threading.Thread(target=scheduler, daemon=True).start()

        print(f"管理面板已启动: http://localhost:{self.port}")
        srv.serve_forever()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8090
    MonitorManager(port=port).start()
