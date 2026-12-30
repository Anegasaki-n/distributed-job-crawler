"""字段归一化：薪资、城市、学历、经验、发布时间。纯函数，方便单测。"""
import re
from datetime import datetime, timedelta

_MULT = {"万": 10000, "千": 1000, "k": 1000, "K": 1000}
_UNIT_FIX = {"日": "天", "小时": "时"}


def strip_html(s):
    if s is None:
        return ""
    s = re.sub(r"<[^>]+>", " ", str(s))
    s = s.replace("&nbsp;", " ").replace("&amp;", "&")
    return re.sub(r"\s+", " ", s).strip()


def _num(v, unit):
    return int(round(float(v) * _MULT.get(unit or "", 1)))


def parse_salary(text):
    """解析薪资文案 -> (min, max, unit)

    "1-1.5万/月" -> (10000, 15000, "月")
    "8千-1.2万"   -> (8000, 12000, "")
    "15-20K·13薪" -> (15000, 20000, "")
    "300-500元/天" -> (300, 500, "天")
    "面议" / 空   -> (None, None, "")
    """
    if not text:
        return (None, None, "")
    t = str(text).replace(" ", "").strip()
    if "面议" in t:
        return (None, None, "")

    unit = ""
    m = re.search(r"[/·]\s*(月|天|日|时|小时|周)", t)
    if m:
        unit = _UNIT_FIX.get(m.group(1), m.group(1))

    core = re.split(r"[/·]", t)[0]
    m = re.search(
        r"(\d+(?:\.\d+)?)\s*([万千kK]?)\s*元?\s*[-~—–至]\s*(\d+(?:\.\d+)?)\s*([万千kK]?)\s*元?",
        core,
    )
    if m:
        u1, u2 = m.group(2), m.group(4)
        if not u1 and u2:
            u1 = u2
        return (_num(m.group(1), u1), _num(m.group(3), u2), unit)

    # 只有一个数字，如 "8000元/月"
    m = re.search(r"(\d+(?:\.\d+)?)\s*([万千kK]?)\s*元?", core)
    if m:
        v = _num(m.group(1), m.group(2))
        return (v, v, unit)
    return (None, None, "")


def split_city(s):
    """'北京·朝阳区' / '北京-朝阳区' / '北京' -> (city, district)"""
    s = (s or "").strip()
    if not s:
        return "", ""
    parts = re.split(r"[·\-—\s/]+", s, maxsplit=1)
    city = parts[0]
    district = parts[1] if len(parts) > 1 else ""
    if len(city) > 2 and city.endswith("市"):
        city = city[:-1]
    return city, district


_EDU_MAP = {
    "初中及以下": "初中及以下", "初中": "初中及以下",
    "中专/中技": "中专/中技", "中专": "中专/中技", "中技": "中专/中技",
    "高中": "高中", "高中/中专": "高中",
    "大专": "大专", "本科": "本科", "硕士": "硕士", "博士": "博士",
    "MBA/EMBA": "硕士", "学历不限": "不限", "不限": "不限",
}


def normalize_education(s):
    s = (s or "").strip()
    return _EDU_MAP.get(s, s)


def normalize_experience(s):
    s = (s or "").strip()
    s = s.replace("在校/应届", "应届生").replace("应届/在校", "应届生")
    s = s.replace("经验不限", "不限").replace("无需经验", "1年以下")
    return s


def normalize_time(s):
    """统一成 YYYY-MM-DD；解析不了就返回原文本"""
    s = (s or "").strip()
    if not s:
        return ""
    if re.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}", s):
        d = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s)
        return "%s-%02d-%02d" % (d.group(1), int(d.group(2)), int(d.group(3)))
    now = datetime.now()
    if s in ("刚刚", "今天"):
        return now.strftime("%Y-%m-%d")
    if s == "昨天":
        return (now - timedelta(days=1)).strftime("%Y-%m-%d")
    m = re.match(r"^(\d{1,2})[-/月](\d{1,2})日?$", s)
    if m:
        return "%d-%02d-%02d" % (now.year, int(m.group(1)), int(m.group(2)))
    m = re.match(r"^(\d+)\s*(分钟|小时|天)前", s)
    if m:
        n = int(m.group(1))
        delta = {"分钟": timedelta(minutes=n), "小时": timedelta(hours=n), "天": timedelta(days=n)}[m.group(2)]
        return (now - delta).strftime("%Y-%m-%d")
    return s
