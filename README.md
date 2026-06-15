# 🏛️ 重庆政府采购监控系统

自动监控重庆市公共资源交易网等 8 大采购平台的招标/中标公告，支持关键字筛选、定时扫描、Web 管理面板。

## ✨ 功能

- 🔍 **多站点监控** — 覆盖 cqggzy.com、监督网、市政府、ccpc360 等 12+ 页面
- 🔑 **关键字筛选** — 环卫、绿化、保洁、物业、市政等 15 个关键字
- ⏰ **定时扫描** — 自定义扫描时间，到点自动执行
- 📊 **Web 面板** — 可视化配置、扫描日志、累计匹配一览
- 📝 **去重保留** — 10 天内重复项目自动过滤
- 🆕 **实时进度** — 扫描过程逐站点显示日志

## 🚀 快速开始

### 1. 环境要求

- Python 3.10+
- macOS / Linux / Windows

### 2. 安装

```bash
# 克隆项目
git clone https://github.com/yourname/cq-procurement-monitor.git
cd cq-procurement-monitor

# 安装依赖
pip install -r requirements.txt

# 安装 Playwright 浏览器
playwright install chromium
```

### 3. 启动

```bash
# 启动管理面板（默认端口 8090）
python app.py

# 或指定端口
python app.py 8090
```

浏览器打开 `http://localhost:8090`

### 4. 配置

- **关键字**：面板 → 关键字管理 → 编辑保存
- **监控站点**：面板 → 站点管理 → 添加/删除
- **定时扫描**：面板 → 定时设置 → 启用 + 设置时间

### 5. 命令行扫描

```bash
# 不启动面板，直接跑一次扫描
python cq_bid_monitor.py
```

## 📂 文件结构

```
cq-procurement-monitor/
├── app.py                 # Web 管理面板（启动入口）
├── cq_bid_monitor.py      # 监控引擎（Playwright 抓取）
├── monitor_config.json    # 配置文件（关键字 + 站点）
├── requirements.txt       # Python 依赖
├── README.md
├── .gitignore
├── seen_bids.json         # 去重数据（自动生成）
├── scan_log.json          # 扫描日志（自动生成）
├── scan_history.json      # 扫描记录（自动生成）
├── bid_report.html        # 监控报告（自动生成）
└── schedule.json          # 定时配置（自动生成）
```

## 🔧 配置说明

编辑 `monitor_config.json`：

```json
{
  "keywords": ["环卫", "绿化", "保洁", "物业", ...],
  "sites": [
    {"name": "站点名称", "url": "https://..."},
    ...
  ],
  "search_sites": [
    {"name": "搜索聚合", "domain": "example.com"},
    ...
  ]
}
```

| 字段 | 说明 |
|------|------|
| `keywords` | 监控关键字列表 |
| `sites` | 直接抓取的页面 |
| `search_sites` | 搜索引擎聚合（反爬站点备选方案） |

## 🌐 监控范围

| 网站 | 说明 |
|------|------|
| cqggzy.com | 重庆市公共资源交易网（7 个板块） |
| ggzyjyjgj.cq.gov.cn | 公共资源交易监督网 |
| cq.gov.cn | 重庆市人民政府公共资源 |
| ccpc360.com | 重庆招标网、重庆公共资源网 |
| ccgp-chongqing.gov.cn | 重庆市政府采购网（反爬，搜索聚合） |

## 📄 License

MIT
