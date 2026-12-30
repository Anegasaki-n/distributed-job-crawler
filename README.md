# job_spider

两个招聘站点（`site_a` / `site_b`）的岗位采集 + 字段归一化（Scrapy 2.11）+ MySQL 幂等入库。

> 这是脱敏版本：站点名、域名、接口路径、字段名和 Cookie 名都换成了占位（`site_a` / `site_b`、`*.example.com`），不含真实脚本、登录态、请求样本和数据库凭据。
> `site_config.py` 里的地址是占位符，直接运行不会访问真实站点，单测用手写 fixture 离线跑。仅供技术研究与授权分析使用。

---

## 1. 字段（只有这些）

| 字段 | 说明 |
|---|---|
| `job_id` | 主键：`source-原生ID`（如 `site_a-A1001`、`site_b-B2001`） |
| `source` | 数据来源：`site_a` / `site_b` |
| `job_name` | 岗位名 |
| `salary` | 薪资（原文，不做解析，避免丢信息） |
| `responsibility` | 岗位职责/要求（`site_a` 列表自带；`site_b` 从详情取 `description`，没有时用列表里的经验/学历/技能/标签拼成要求兜底） |
| `company` | 公司名（`site_a` 是列表里的公司名；`site_b` 详情只有品牌名） |
| `province` | 省（直辖市填市名，城市→省映射见 `utils/regions.py`） |
| `detail_url` | 详情链接 |
| `crawl_time` | 采集时间 |

表结构见 `schema.sql`（`jobs` 表，MySQL 8 / utf8mb4，主键 `job_id`）。

---

## 2. 数据流

```
start_requests（列表）
      │
      ▼
SessionMiddleware.process_request
  ├─ provider.lease(site)        # 读 auth/states/<site>/account.json 的 cookie / _meta
  ├─ 注入 Cookie / UA / 固定头
  └─ anti_bot/<site>.py
        ├─ headers()
        └─ before_request()      # 原地改 request；中间件固定 return None
      │
      ▼
Downloader
  ├─ site_a：Scrapy 默认 Twisted TLS
  └─ site_b：scrapy-impersonate → curl_cffi（Chrome TLS / HTTP2 指纹）
      │
      ▼
SessionMiddleware.process_response
  ├─ adapter.is_blocked(response)       # HTTP 403/429 或业务 code != 0
  ├─ 能救 → adapter.retry_on_block() 重排一次
  └─ 救不了 → 停掉整个爬虫 + IgnoreRequest
      │
      ▼
Spider.parse / parse_list / parse_detail  →  yield JobItem
      │
      ▼
CleanPipeline(100) → DedupePipeline(300, 只查 seen.db)
                   → StorageMySQLPipeline(400, 每条立即 commit，成功后再标记 seen.db)
```

---

## 3. 两个站点的设计

### 站点 A：最小参数 + 登录态 Cookie，列表自带全部字段

- `POST https://api.site-a.example.com/v1/jobs/search?platform=13&version=0.0.0&_v=<随机小数>`
- Body（JSON）：`keyword`、`city`、`order=0`、`actionid=<uuid4>`、`pageSize`、`pageIndex`、`anonymous=0`、`clickFilterBlackCompany=false`、`platform=13`、`version=0.0.0`、`sortType=DEFAULT`
- 固定头：`x-client-business-system=1`、`x-client-page-code=0`、`x-client-platform=13`
- 登录态全走 Cookie（`auth/states/site_a/account.json` 注入）
- 不需要的字段：追踪请求 ID 查询参数、action 头、body 里的登录令牌、简历编号、`eventScenario`
- 列表直接返回职责/公司/链接，不请求详情；默认 2 页、3 秒间隔、随机抖动
- 单测覆盖：最小参数、分页、`actionid` 为 uuid4、body 不含多余字段、字段映射

### 站点 B：列表 → 详情 + 请求令牌 + TLS 指纹 + 冷却

- 列表：`POST .../api/search/jobs` 表单（`scene/query/city/page/pageSize` 等）；每条岗位再 `GET .../api/job/detail?security_id=...&list_id=...&_=<ms>`
- 列表和详情的 `Referer` 都带 `?city=...&query=...`，和页面内点进详情时的来源一致
- **请求令牌**（`anti_bot/site_b.py`）：
  - 缓存 `auth/states/site_b/token_cache.json` 有效就直接放进 Cookie（`__stoken`）
  - 没有或过期：不带令牌请求一次列表接口，拿响应里的 `seed/name/ts` 挑战，调 `gen_token.generate_token()` 生成并缓存（仓库里的 `gen_token.py` 只保留函数签名）
  - 响应 `code != 0` 视为被拦：
    - 本次运行**还没有成功请求**过（典型是旧令牌过期）：用挑战重生令牌，把该请求重排一次（`meta["token_retried"]` 防死循环）
    - 本次运行**已经有成功请求**（令牌有效，再被拦更像频率/环境风控）：不再重生令牌，直接交给中间件停爬虫
    - 第二次被拦或救不回来：`engine.close_spider(spider, reason="blocked_site_b")`
- **TLS 指纹**：`site_b` 单独把 `DOWNLOAD_HANDLERS` 换成 `scrapy_impersonate.ImpersonateDownloadHandler`，请求带 `meta["impersonate"] = "chrome131"`（`curl_cffi` 0.9.0 最高支持 chrome131）；UA 和 `sec-ch-ua` 同步写 131；`site_a` 保持 Twisted TLS
- **中文路径坑**：libcurl 在 Windows 上打不开含中文的 `certifi/cacert.pem`（`curl: (77)`）。`job_site_b.py` 的 `_ascii_ca_bundle()` 把 cacert.pem 复制到 `%LOCALAPPDATA%\job_spider\cacert.pem`，再通过 `meta["impersonate_args"] = {"verify": <英文路径>}` 传给 curl_cffi
- **限速与冷却**：
  - 3 秒间隔、12 秒间隔下都是“前 3 个请求成功，第 4 个（第 2 个详情）`code != 0`”
  - 冷却约 4 小时后：1 个列表 + 3 个详情（22 秒固定间隔、chrome131）全部成功
  - 但只隔 6 分钟再跑：列表成功，22 秒后**第 1 个详情**就被拦 → 限制是**跨运行累计**的，窗口大于几分钟
  - 所以默认保守配置：`max_pages=1`、`max_items=3`、固定 `delay=22` 秒（关随机抖动，任意 60 秒最多 3 个请求）、`cooldown=1800` 秒（`auth/states/site_b/last_run.txt`，冷却中直接不跑；`-a force=1` 忽略）
- **全局串行**：`CONCURRENT_REQUESTS=1`、`CONCURRENT_REQUESTS_PER_DOMAIN=1`。之前是 4，engine 会预取 4 个请求进 downloader 的 `slot.queue`；被拦后调 `close_spider`，已排队的请求还会继续发出去（日志里关闭后仍有 blocked）
- **下载器关闭**：`health` 扩展每 30 秒打一行 `req/resp/items/blocked/retry`

---

## 4. 几个实现细节

| 问题 | 现象 | 处理 |
|---|---|---|
| 中间件返回 Request | `scrapy crawl` 卡住、CPU 100%、0 请求 | Scrapy 把返回的 `Request` 当“改写后的新请求”重新排队 → 死循环。中间件固定 `return None`，适配器只原地改 request（改 body 用 `_set_body` 并同步 `Content-Length`） |
| HTTP 200 也可能是被拦 | 解析出 0 条，以为没数据 | `is_blocked` 同时看业务 `code != 0`；被拦页面不交给 `parse` |
| 攒批提交 + 先写 seen | 强退后丢数据，且 `seen.db` 已标记导致永不重采 | MySQL 每条立即 commit，commit 成功后才写 `seen.db` |
| 预取队列 | `close_spider` 后仍在发请求 | `CONCURRENT_REQUESTS=1` |
| 令牌误判 | 频率风控也被当成令牌失效，反复重生令牌 | 适配器记录 `_saw_success`：本次运行成功过就不再重生令牌 |
| 中文路径 CA | `curl: (77) error setting certificate verify locations` | 复制 cacert.pem 到英文目录 + `impersonate_args` |

`run_demo.py` 会把 `site_a` / `site_b` 各起一个独立 `scrapy` 进程并行跑（站点间账号、cookie、限速互不影响），日志写 `logs/<site>.log`。

---

## 5. 目录结构

```
job_spider/
├── schema.sql                        # MySQL 建表
├── scrapy.cfg
├── requirements.txt
├── run_demo.py                       # 登录态巡检 + 两站并行
├── job_spider/
│   ├── site_config.py                # 两站配置
│   ├── items.py
│   ├── settings.py                   # 限速、MySQL 配置（环境变量）、管道、扩展
│   ├── spiders/
│   │   ├── base.py                   # 页数、job_id、按站点注入 delay、宽松 JSON 解析
│   │   ├── job_site_a.py             # POST JSON 搜索（最小参数）
│   │   └── job_site_b.py             # 列表 -> 详情（指纹/限速/冷却）
│   ├── anti_bot/
│   │   ├── base.py                   # is_blocked / retry_on_block / on_success 接口
│   │   ├── site_a.py                 # 固定头
│   │   ├── site_b.py                 # 令牌缓存、挑战重生、重试一次
│   │   └── gen_token.py              # 令牌生成接口
│   ├── middlewares/session.py        # 注入身份 cookie/headers；被拦熔断停爬虫
│   ├── pipelines/
│   │   ├── clean.py                  # 去 HTML、压缩空白、补时间
│   │   ├── dedupe.py                 # 查 seen.db，命中 DropItem
│   │   ├── storage_mysql.py          # 每条 commit + 成功后标记 seen
│   │   └── storage.py                # SQLite 版（离线 demo 备用）
│   ├── pools/                        # Identity 抽象 + 单账号 provider（预留多账号池接口）
│   ├── auth/                         # 保存登录态（Playwright / --cdp）/ 巡检
│   ├── extensions/health.py          # 30 秒一次运行状态日志
│   ├── utils/                        # 薪资/城市/时间归一化、城市→省映射
│   └── ...
└── tests/
    ├── fixtures/                     # 测试用假数据（site_a_list / site_b_list / site_b_detail）
    ├── test_normalize.py             # 薪资/城市/时间/HTML 归一化
    └── test_spiders.py               # 两站解析、最小参数、兜底、限速/冷却配置
```

---

## 6. 运行

```bash
# 建议独立 venv：curl_cffi 依赖干净的依赖（老环境里 gevent 20.6.2 与 greenlet 3.1.x 二进制不兼容会报 greenlet.greenlet size changed）
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt      # Linux/macOS: .venv/bin/pip

# 建表（库名、账号通过环境变量配，settings.py 里不写死密码）
#   JOB_DB_HOST / JOB_DB_PORT / JOB_DB_USER / JOB_DB_PASSWORD / JOB_DB_NAME
mysql -u <user> -p <database> < schema.sql

# 登录态（URL 换成你要抓的站点登录页）
python -m job_spider.auth.login site_a "https://www.site-a.example.com/login"
python -m job_spider.auth.login site_b --cdp 9222     # 站点 B 从手动打开的调试 Chrome 读 cookie + 页面 token
python -m job_spider.auth.check site_a

# 采集
scrapy crawl job_site_a                              # 默认 2 页、3 秒间隔
scrapy crawl job_site_b                              # 默认 1 页、最多 3 个详情、22 秒固定间隔、冷却 30 分钟
scrapy crawl job_site_b -a max_items=6               # 加量（先等冷却；-a force=1 可忽略冷却）
python run_demo.py                                   # 两站并行
```

**跑单测**（不需要网络、账号或真实样本）：

```bash
pytest -q
```

---

## 7. 已知限制 / 后续

- **增量刷新未做**：`seen.db` 里已有的 `job_id` 会被 `DedupePipeline` 直接跳过，薪资/职责变了不会更新；需要改成 TTL 或“先 upsert 再更新 seen”
- **站点 B 详情风控是跨运行累计的**：单账号直连只验证到“冷却后 1 列表 + 3 详情”这一档，默认因此很保守；要稳定拿更多数据需要多账号 / 代理池或更长的冷却，不建议单账号硬跑
- **站点 B 公司只有品牌名**，没有工商全称
- **代理池、设备池、多账号池、Redis 分布式、Docker、监控告警**：未实现，`Identity` / `SessionProvider` / `retry_on_block` 等接口已预留
- `gen_token.py` 只保留了接口，实际实现依赖目标站点下发的校验脚本，不在仓库里
- 仅用于技术研究与授权分析；请遵守目标站点条款与法律法规
