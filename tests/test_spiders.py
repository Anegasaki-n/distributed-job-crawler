import json
import os
import tempfile
import time

from job_spider.spiders.job_site_a import SiteASpider
from job_spider.spiders.job_site_b import SiteBSpider
from job_spider.utils.regions import to_province

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(HERE, "tests", "fixtures")


def _load(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return json.loads(f.read(), strict=False)


def test_site_a_parse():
    data = _load("site_a_list.json")
    sp = SiteASpider()
    items = [sp.make_item(it) for it in data["data"]["list"]]
    assert len(items) == 3
    it = items[0]
    assert it["source"] == "site_a"
    assert it["job_id"] == "site_a-A1001"
    assert it["job_name"] == "Python 开发工程师（示例）"
    assert it["salary"] == "10-15K"
    assert it["responsibility"].startswith("岗位职责")
    assert it["company"] == "示例科技有限公司"
    assert it["province"] == "北京"
    assert it["detail_url"] == "https://www.site-a.example.com/job/A1001"


def test_site_a_start_requests():
    sp = SiteASpider()
    reqs = list(sp.start_requests())
    assert sp.max_pages == 2 and len(reqs) == 2
    assert all(r.method == "POST" for r in reqs)
    url = reqs[0].url
    assert "platform=13" in url and "version=0.0.0" in url and "_v=" in url
    assert "x-client-page-request-id" not in url and "x-client-id" not in url
    body = json.loads(reqs[0].body.decode("utf-8"))
    assert body["keyword"] == sp.cfg["keyword"]
    assert body["city"] == "1001"
    assert body["pageIndex"] == 1 and json.loads(reqs[1].body.decode("utf-8"))["pageIndex"] == 2
    assert len(body["actionid"]) == 36 and body["actionid"].count("-") == 4
    for k in ("at", "rt", "resume_id", "eventScenario"):
        assert k not in body
    assert body["anonymous"] == 0 and body["platform"] == 13 and body["sortType"] == "DEFAULT"


def test_site_b_make_item():
    sp = SiteBSpider(cooldown=0)
    j = {
        "job_name": "Python 开发工程师", "salary": "15-25K", "city": "深圳",
        "company": "示例公司", "job_id": "B2001",
        "experience": "3-5年", "degree": "本科",
        "skills": ["Python", "爬虫"], "tags": ["3-5年", "本科"],
    }
    info = {"job_name": "Python 开发工程师", "description": "岗位职责：示例", "city": "深圳"}
    it = sp.make_item(j, info, {"brand_name": "示例科技有限公司"})
    assert it["source"] == "site_b"
    assert it["job_id"] == "site_b-B2001"
    assert it["job_name"] == "Python 开发工程师"
    assert it["salary"] == "15-25K"
    assert it["company"] == "示例科技有限公司"
    assert it["province"] == "广东"
    assert it["detail_url"] == "https://www.site-b.example.com/job/B2001.html"
    assert it["responsibility"] == "岗位职责：示例"

    # 详情里没有职责原文时，用列表的要求字段兜底
    it2 = sp.make_item(j, {}, {})
    assert it2["responsibility"] == "经验：3-5年；学历：本科；技能：Python、爬虫"
    assert it2["company"] == "示例公司"

    # detail 的 salary 为空时用列表的
    it3 = sp.make_item(j, {"description": "d", "salary": ""}, {})
    assert it3["salary"] == "15-25K"


def test_site_b_list_sample():
    from scrapy.http import Request, TextResponse

    data = _load("site_b_list.json")
    jobs = data["data"]["jobs"]
    assert len(jobs) == 5

    sp = SiteBSpider(cooldown=0)
    assert sp.max_pages == 1 and sp.max_items == 3
    reqs = list(sp.start_requests())
    assert len(reqs) == 1
    assert reqs[0].method == "POST"
    assert "page=1" in reqs[0].body.decode()
    assert "query=" in reqs[0].headers.get(b"Referer", b"").decode()
    # 站点 B 走 scrapy-impersonate（curl_cffi chrome131）
    assert reqs[0].meta["impersonate"] == "chrome131"
    verify = reqs[0].meta["impersonate_args"]["verify"]
    assert verify.endswith("cacert.pem") and verify.isascii()   # libcurl 不认中文路径
    handlers = SiteBSpider.custom_settings["DOWNLOAD_HANDLERS"]
    assert handlers["https"] == "scrapy_impersonate.ImpersonateDownloadHandler"

    # 显式 -a max_pages=2 时才抓 2 页
    sp_multi = SiteBSpider(max_pages=2, cooldown=0)
    reqs2 = list(sp_multi.start_requests())
    assert len(reqs2) == 2
    assert "page=1" in reqs2[0].body.decode() and "page=2" in reqs2[1].body.decode()

    resp = TextResponse(
        url="https://www.site-b.example.com/api/search/jobs",
        body=json.dumps(data, ensure_ascii=False).encode("utf-8"),
        encoding="utf-8",
        request=Request("https://www.site-b.example.com/api/search/jobs", meta={"page": 1}),
    )
    # 默认最多 3 个详情请求
    detail_reqs = list(sp.parse_list(resp))
    assert len(detail_reqs) == 3
    first = detail_reqs[0]
    assert "security_id=" in first.url and "list_id=" in first.url
    assert "list_id=" + jobs[0]["list_id"] in first.url
    assert first.meta["job"]["job_id"] == jobs[0]["job_id"]
    assert first.meta["impersonate"] == "chrome131"
    assert first.meta["impersonate_args"]["verify"].isascii()

    # max_items=0 不限量
    sp_all = SiteBSpider(max_items=0, cooldown=0)
    assert len(list(sp_all.parse_list(resp))) == 5

    # max_items 限制详情请求数
    sp2 = SiteBSpider(max_items=2, cooldown=0)
    assert len(list(sp2.parse_list(resp))) == 2

    # 列表返回非 0 不产出详情请求
    bad = TextResponse(
        url=resp.url, body=json.dumps({"code": 37, "message": "challenge"}).encode("utf-8"),
        encoding="utf-8", request=Request(resp.url, meta={"page": 1}),
    )
    assert list(sp.parse_list(bad)) == []


def test_site_b_detail_sample():
    from scrapy.http import Request, TextResponse

    job = _load("site_b_list.json")["data"]["jobs"][0]
    with open(os.path.join(FIXTURES, "site_b_detail.json"), encoding="utf-8") as f:
        body = f.read()

    sp = SiteBSpider(cooldown=0)
    url = "https://www.site-b.example.com/api/job/detail"
    resp = TextResponse(
        url=url, body=body.encode("utf-8"), encoding="utf-8",
        request=Request(url, meta={"job": job}),
    )
    items = list(sp.parse_detail(resp))
    assert len(items) == 1
    it = items[0]
    assert it["job_id"] == "site_b-" + job["job_id"]
    assert it["job_name"] == job["job_name"]
    assert it["salary"] == job["salary"]              # detail 没给薪资，用列表兜底
    assert it["responsibility"].startswith("岗位职责")
    assert len(it["responsibility"]) > 20
    assert it["company"] == "示例科技有限公司"        # 详情只有品牌名
    assert it["province"] == "北京"
    assert it["detail_url"] == "https://www.site-b.example.com/job/%s.html" % job["job_id"]

    # 详情接口返回非 0 时不产出 item
    bad = TextResponse(
        url=url, body=json.dumps({"code": 37, "message": "challenge"}).encode("utf-8"),
        encoding="utf-8", request=Request(url, meta={"job": job}),
    )
    assert list(sp.parse_detail(bad)) == []


def test_site_b_cooldown():
    tmp = os.path.join(tempfile.mkdtemp(), "last_run.txt")
    sp = SiteBSpider()
    sp.LAST_RUN_FILE = tmp
    sp.cooldown = 1800
    # 刚跑过：冷却中，不产出请求
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(str(int(time.time())))
    assert list(sp.start_requests()) == []
    # -a force=1 忽略冷却
    sp.force = True
    assert len(list(sp.start_requests())) == 1


def test_delay_settings():
    from scrapy.settings import Settings

    s = Settings()
    s.set("DOWNLOAD_DELAY", 3.0, priority="project")
    s.set("RANDOMIZE_DOWNLOAD_DELAY", True, priority="project")
    SiteBSpider.update_settings(s)
    assert s.getfloat("DOWNLOAD_DELAY") == 22.0
    assert s.getbool("RANDOMIZE_DOWNLOAD_DELAY") is False

    s2 = Settings()
    s2.set("DOWNLOAD_DELAY", 22.0, priority="project")
    SiteASpider.update_settings(s2)
    assert s2.getfloat("DOWNLOAD_DELAY") == 3.0


def test_region():
    assert to_province("北京") == "北京"
    assert to_province("深圳市") == "广东"
    assert to_province("杭州") == "浙江"
