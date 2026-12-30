from job_spider.utils.normalize import (
    normalize_education,
    normalize_experience,
    normalize_time,
    parse_salary,
    split_city,
    strip_html,
)


def test_parse_salary():
    assert parse_salary("1-1.5万/月") == (10000, 15000, "月")
    assert parse_salary("8千-1.2万") == (8000, 12000, "")
    assert parse_salary("15-20K·13薪") == (15000, 20000, "")
    assert parse_salary("300-500元/天") == (300, 500, "天")
    assert parse_salary("8000元/月") == (8000, 8000, "月")
    assert parse_salary("面议") == (None, None, "")
    assert parse_salary("") == (None, None, "")


def test_split_city():
    assert split_city("北京·朝阳区") == ("北京", "朝阳区")
    assert split_city("上海-浦东新区") == ("上海", "浦东新区")
    assert split_city("深圳市") == ("深圳", "")
    assert split_city("") == ("", "")


def test_education_experience():
    assert normalize_education("本科") == "本科"
    assert normalize_education("学历不限") == "不限"
    assert normalize_experience("在校/应届") == "应届生"
    assert normalize_experience("经验不限") == "不限"


def test_normalize_time():
    assert normalize_time("2026-12-28") == "2026-12-28"
    assert normalize_time("12-28").endswith("-12-28")
    assert normalize_time("") == ""


def test_strip_html():
    assert strip_html("<b>你好</b>&nbsp; 世界") == "你好 世界"
    assert strip_html(None) == ""
