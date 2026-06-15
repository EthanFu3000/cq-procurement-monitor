#!/usr/bin/env python3
"""
重庆政府采购监控系统 v5
覆盖 cqggzy + ccgp + 监督网 + 市政府 + ccpc360
支持直接抓取 + 搜索引擎聚合反爬站点
展示近3天挂网项目
"""

import json
import os
import re
import hashlib
import urllib3
import time
from datetime import datetime, timedelta
from urllib.parse import quote

urllib3.disable_warnings()

from playwright.sync_api import sync_playwright, TimeoutError as PT

DATA_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(DATA_DIR, "monitor_config.json")
SEEN_FILE = os.path.join(DATA_DIR, "seen_bids.json")
OUTPUT_HTML = os.path.join(DATA_DIR, "bid_report.html")
HISTORY_FILE = os.path.join(DATA_DIR, "scan_history.json")

# ===== 日期工具 =====
TODAY = datetime.now().strftime("%Y-%m-%d")
TODAY_DATE = datetime.now().date()

# 近3天的日期（用于筛选最近挂网项目）
RECENT_DATES = set()
for i in range(3):
    d = datetime.now() - timedelta(days=i)
    RECENT_DATES.add(d.strftime("%Y-%m-%d"))
    RECENT_DATES.add(d.strftime("%m-%d"))
    RECENT_DATES.add(d.strftime("%Y/%m/%d"))
    RECENT_DATES.add(d.strftime("%m/%d"))
    RECENT_DATES.add(d.strftime("%Y年%m月%d日"))
    RECENT_DATES.add(d.strftime("%m月%d日"))

UNSTABLE_SITES = {}


def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r") as f:
            return json.load(f)
    return {"keywords": [], "sites": []}


def load_seen():
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE, "r") as f:
            data = json.load(f)
        cutoff = (datetime.now() - timedelta(days=30)).isoformat()
        return {k: v for k, v in data.items() if v.get("first_seen", "") > cutoff}
    return {}


def save_seen(seen):
    with open(SEEN_FILE, "w") as f:
        json.dump(seen, f, ensure_ascii=False, indent=2)


def save_history(records):
    records = records[-50:]
    with open(HISTORY_FILE, "w") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)


def load_history():
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r") as f:
            return json.load(f)
    return []


def is_recent(date_str):
    """判断日期字符串是否为近3天"""
    if not date_str:
        return False
    return date_str.strip() in RECENT_DATES


def match_keywords(text, keywords):
    if not text:
        return []
    return [kw for kw in keywords if kw in text]


def extract_items(page, site_name):
    """提取页面中的项目列表，包含日期"""
    # 先拿到页面所有文字，用正则提取日期+标题组合
    body_text = page.evaluate("() => document.body.innerText")

    # 正则匹配: 日期(YYYY-MM-DD) 附近的链接文本
    items = page.evaluate("""() => {
        const results = [];
        const dateRegex = /\\d{4}-\\d{2}-\\d{2}/;

        // 遍历所有链接
        document.querySelectorAll('a[href]').forEach(a => {
            const title = a.textContent.trim();
            if (title.length < 6) return;

            // 找链接附近的日期文本
            let parent = a.closest('tr, li, div, p');
            let date = '';
            if (parent) {
                const text = parent.textContent;
                const match = text.match(dateRegex);
                if (match) date = match[0];
            }
            // 如果父元素没找到，检查前后兄弟节点
            if (!date && a.parentElement) {
                const siblings = a.parentElement.parentElement ?
                    a.parentElement.parentElement.textContent : '';
                const match = siblings.match(dateRegex);
                if (match) date = match[0];
            }

            results.push({
                title: title,
                url: a.href,
                date: date
            });
        });

        return results.slice(0, 500);
    }""")

    return items


def search_site_items(page, site, keywords):
    """通过搜索引擎聚合反爬站点（DuckDuckGo Lite，纯HTML无验证码）
    
    注意：DuckDuckGo 对中国政府网站的索引覆盖有限。
    百度搜索效果好但有人机验证，无法自动化。
    Google 搜索较好但大陆访问受限。
    此方法作为补充，主要数据来源仍是直接抓取的站点。
    """
    domain = site.get("domain", "")
    if not domain:
        return []

    name = site["name"]
    search_kws = " OR ".join(keywords[:4])
    query = f'site:{domain} {search_kws}'
    search_url = f"https://lite.duckduckgo.com/lite/?q={quote(query)}"

    try:
        page.goto(search_url, wait_until="domcontentloaded", timeout=15000)
        page.wait_for_timeout(2000)

        items = page.evaluate("""(domain) => {
            const results = [];
            const rows = document.querySelectorAll('table tr');
            rows.forEach(row => {
                const link = row.querySelector('a[href]');
                const text = row.textContent;
                if (!link || !text) return;
                const url = link.href;
                if (!url.includes(domain)) return;
                const title = link.textContent.trim();
                if (title.length < 6) return;
                const dateMatch = text.match(/(\\d{4}-\\d{1,2}-\\d{1,2})/);
                const date = dateMatch ? dateMatch[0] : '';
                results.push({title, url, date});
            });
            return results.slice(0, 30);
        }""", domain)

        return items

    except Exception as e:
        return []


def scan_page(page, site, keywords):
    """扫描单个页面，返回匹配项（含反爬检测）"""
    name = site["name"]
    url = site["url"]

    try:
        # 注入反检测脚本
        page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
            Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh', 'en']});
            window.chrome = { runtime: {} };
            delete navigator.__proto__.webdriver;
        """)

        page.goto(url, wait_until="domcontentloaded", timeout=20000)

        # 等待JS渲染
        try:
            page.wait_for_load_state("networkidle", timeout=10000)
        except PT:
            pass

        page.wait_for_timeout(3000)

        raw_items = extract_items(page, name)
        matches = []

        for item in raw_items:
            title = item.get("title", "").strip()
            item_url = item.get("url", "")
            date = item.get("date", "").strip()

            if not title or len(title) < 5:
                continue

            matched_kw = match_keywords(title, keywords)
            if not matched_kw:
                continue

            # 检查是否近3天
            is_recent_item = is_recent(date)

            item_id = hashlib.md5(f"{title}{item_url}".encode()).hexdigest()[:16]

            matches.append({
                "id": item_id,
                "title": title,
                "url": item_url,
                "date": date,
                "source": name,
                "keywords": matched_kw,
                "is_recent": is_recent_item,
            })

        return matches

    except Exception as e:
        return []


def main():
    config = load_config()
    keywords = config["keywords"]
    sites = config["sites"]
    search_sites = config.get("search_sites", [])

    total_pages = len(sites) + len(search_sites)

    print("=" * 60)
    print(f"  重庆政府采购监控系统 v5")
    print(f"  启动: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  今日日期: {TODAY}")
    print(f"  监控站点: {len(sites)} 直接抓取 + {len(search_sites)} 搜索聚合")
    print(f"  关键字: {', '.join(keywords)}")
    print(f"  规则: 展示近3天挂网项目")
    print("=" * 60)

    seen = load_seen()
    all_matches = []
    new_count = 0
    recent_count = 0

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"]
        )
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            locale="zh-CN",
            viewport={"width": 1440, "height": 900},
        )

        for site in sites:
            site_name = site["name"]
            print(f"\n[扫描] {site_name}")

            page_obj = context.new_page()
            try:
                matches = scan_page(page_obj, site, keywords)
                print(f"  提取匹配: {len(matches)} 条")

                for item in matches:
                    if item["is_recent"]:
                        recent_count += 1

                    if item["id"] in seen:
                        item["is_new"] = False
                    else:
                        item["is_new"] = True
                        new_count += 1
                        seen[item["id"]] = {
                            "title": item["title"],
                            "url": item["url"],
                            "source": site_name,
                            "first_seen": datetime.now().isoformat(),
                            "keywords": item["keywords"],
                        }

                    all_matches.append(item)

            except Exception as e:
                print(f"  [ERROR] {e}")
            finally:
                page_obj.close()

        # 搜索引擎聚合反爬站点
        if search_sites and keywords:
            search_page = context.new_page()
            search_page.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
                window.chrome = { runtime: {} };
            """)
            try:
                for ssite in search_sites:
                    raw_items = search_site_items(search_page, ssite, keywords)
                    print(f"  搜索结果: {len(raw_items)} 条")

                    for item in raw_items:
                        title = item.get("title", "").strip()
                        item_url = item.get("url", "")
                        date = item.get("date", "").strip()

                        if not title or len(title) < 5:
                            continue

                        matched_kw = match_keywords(title, keywords)
                        if not matched_kw:
                            continue

                        is_recent_item = is_recent(date)
                        if is_recent_item:
                            recent_count += 1

                        item_id = hashlib.md5(f"{title}{item_url}".encode()).hexdigest()[:16]

                        if item_id in seen:
                            is_new = False
                        else:
                            is_new = True
                            new_count += 1
                            seen[item_id] = {
                                "title": title,
                                "url": item_url,
                                "source": ssite["name"],
                                "first_seen": datetime.now().isoformat(),
                                "keywords": matched_kw,
                            }

                        all_matches.append({
                            "id": item_id,
                            "title": title,
                            "url": item_url,
                            "date": date,
                            "source": ssite["name"],
                            "keywords": matched_kw,
                            "is_recent": is_recent_item,
                            "is_new": is_new,
                        })
            except Exception as e:
                print(f"  [搜索聚合异常] {e}")
            finally:
                search_page.close()

        browser.close()

    save_seen(seen)

    # 只展示近3天项目
    recent_matches = [m for m in all_matches if m["is_recent"]]
    recent_matches.sort(key=lambda x: (x["is_new"], x.get("date", "")), reverse=True)

    print(f"\n{'='*60}")
    print(f"扫描完成:")
    print(f"  全部匹配: {len(all_matches)} 条")
    print(f"  近3天挂网: {recent_count} 条 (其中新增 {sum(1 for m in recent_matches if m['is_new'])} 条)")

    # 生成报告
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    items_html = ""
    for item in recent_matches:
        badge = '<span style="background:#e53e3e;color:white;padding:2px 8px;border-radius:4px;font-size:12px;font-weight:bold;">NEW</span>' if item["is_new"] else ""
        kws = " ".join([
            f'<span style="background:#edf2f7;padding:2px 8px;border-radius:3px;font-size:12px;margin-right:4px;">{k}</span>'
            for k in item.get("keywords", [])
        ])

        items_html += f"""
        <tr style="border-bottom:1px solid #e2e8f0;{'background:#fffff0;' if item['is_new'] else ''}">
            <td style="padding:10px 12px;text-align:center;">{badge}</td>
            <td style="padding:10px 12px;">
                <a href="{item['url']}" target="_blank" style="color:#2b6cb0;text-decoration:none;font-size:14px;">{item['title']}</a>
                <div style="margin-top:4px;">{kws}</div>
            </td>
            <td style="padding:10px 12px;font-size:12px;color:#718096;white-space:nowrap;">{item.get('date', '-')}</td>
            <td style="padding:10px 12px;font-size:12px;color:#718096;">{item['source']}</td>
        </tr>"""

    # 不可用站点提示
    unavailable_html = ""
    for name, reason in UNSTABLE_SITES.items():
        unavailable_html += f'<tr><td style="padding:6px 12px;">{name}</td><td style="padding:6px 12px;color:#e53e3e;">❌ {reason}</td></tr>'

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>重庆政府采购监控 - 近3天</title>
<style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif; background:#f7fafc; color:#2d3748; }}
.header {{ background: linear-gradient(135deg, #1a365d 0%, #2b6cb0 50%, #3182ce 100%); color:white; padding:32px 40px; }}
.header h1 {{ font-size:24px; margin-bottom:8px; }}
.header p {{ opacity:0.85; font-size:14px; }}
.stats {{ display:flex; gap:20px; padding:20px 40px; background:white; border-bottom:1px solid #e2e8f0; }}
.stat-card {{ background:#f7fafc; padding:16px 24px; border-radius:8px; border:1px solid #e2e8f0; flex:1; text-align:center; }}
.stat-card .number {{ font-size:32px; font-weight:bold; color:#2b6cb0; }}
.stat-card .label {{ font-size:13px; color:#718096; margin-top:4px; }}
.stat-card.new {{ border-color:#fc8181; }}
.stat-card.new .number {{ color:#e53e3e; }}
.stat-card.warn {{ border-color:#fbd38d; }}
.stat-card.warn .number {{ color:#d69e2e; }}
.table-wrap {{ margin:20px 40px; background:white; border-radius:8px; box-shadow:0 1px 3px rgba(0,0,0,0.08); overflow:hidden; }}
table {{ width:100%; border-collapse:collapse; }}
th {{ background:#edf2f7; padding:12px; text-align:left; font-size:13px; color:#4a5568; border-bottom:2px solid #e2e8f0; }}
.keywords {{ display:flex; flex-wrap:wrap; gap:8px; padding:16px 40px; background:white; }}
.keyword-tag {{ background:#ebf4ff; color:#2b6cb0; padding:4px 12px; border-radius:20px; font-size:13px; }}
.footer {{ text-align:center; padding:24px; color:#a0aec0; font-size:12px; }}
.no-data {{ text-align:center; padding:60px; color:#a0aec0; }}
.unavailable {{ background:#fff5f5; border:1px solid #fed7d7; border-radius:6px; padding:12px 16px; margin:12px 40px; font-size:13px; }}
.unavailable table {{ width:auto; }}
</style>
</head>
<body>
<div class="header">
    <h1>🏛️ 重庆政府采购监控</h1>
    <p>报告日期: {TODAY} | 生成时间: {now} | 直接抓取 + 搜索聚合 | 展示近3天挂网项目</p>
</div>
<div class="stats">
    <div class="stat-card new">
        <div class="number">{sum(1 for m in recent_matches if m['is_new'])}</div>
        <div class="label">🆕 新增项目</div>
    </div>
    <div class="stat-card">
        <div class="number">{len(recent_matches)}</div>
        <div class="label">📋 近3天挂网</div>
    </div>
    <div class="stat-card">
        <div class="number">{total_pages}</div>
        <div class="label">🔍 监控来源</div>
    </div>
    <div class="stat-card warn">
        <div class="number">{len(UNSTABLE_SITES)}</div>
        <div class="label">⚠️ 暂不可用</div>
    </div>
</div>
<div class="keywords">
    <span style="font-size:13px;color:#718096;margin-right:8px;line-height:30px;">监控关键字:</span>
    {''.join([f'<span class="keyword-tag">🔑 {k}</span>' for k in keywords])}
</div>

<div class="unavailable">
    <strong>⚠️ 以下站点因反爬机制暂时无法监控：</strong>
    <table style="margin-top:6px;">
        {unavailable_html}
    </table>
    <div style="margin-top:6px;color:#718096;">建议：手动访问这些网站查看今日公告。</div>
</div>

<div class="table-wrap">
    <table>
        <thead>
            <tr>
                <th width="60" style="text-align:center;">状态</th>
                <th>项目名称（近3天挂网）</th>
                <th width="100">日期</th>
                <th width="160">来源板块</th>
            </tr>
        </thead>
        <tbody>
            {items_html if items_html else f'<tr><td colspan="4" class="no-data">✅ 扫描完成，近3天暂无匹配项目的挂网公告。<br><br>监控站点: {len(sites)}个 | 关键字: {len(keywords)}个</td></tr>'}
        </tbody>
    </table>
</div>
<div class="footer">
    <p>数据来源: cqggzy.com / ggzyjyjgj.cq.gov.cn / cq.gov.cn / ccpc360.com | {now}</p>
</div>
</body>
</html>"""

    with open(OUTPUT_HTML, "w", encoding="utf-8") as f:
        f.write(html)

    # 记录历史
    history = load_history()
    history.append({
        "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "status": "success",
        "pages": len(sites),
        "total_matches": len(all_matches),
        "today_matches": len(recent_matches),
        "new_items": sum(1 for m in recent_matches if m["is_new"]),
    })
    save_history(history)

    # 打印摘要
    if recent_matches:
        print(f"\n📋 近3天挂网项目:")
        for item in recent_matches:
            tag = "🆕" if item["is_new"] else "  "
            print(f"  {tag} [{item['source']}] {item['title'][:70]}")
            print(f"      {item.get('date', '-')} | 关键字: {', '.join(item['keywords'])}")

    print(f"\n报告: {OUTPUT_HTML}")
    return OUTPUT_HTML


if __name__ == "__main__":
    main()
