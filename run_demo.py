"""一键演示：先巡检登录态，再把有登录态的站点同时跑起来。

两个站点（site_a / site_b）的账号、cookie、频率限制互不影响，所以站点之间可以并行：
每个站一个独立的 scrapy 进程，各有自己的日志 logs/<site>.log。
同一个站内部仍然按顺序走（列表 → 详情；站点 B 详情间隔 22 秒、每次默认最多 3 个详情）。

用法（项目根目录）：
    python run_demo.py                          # 全部站点并行
    python run_demo.py site_a site_b            # 只跑指定站点
    python run_demo.py -a max_pages=1 -a max_items=3   # 额外参数原样传给每个 scrapy crawl
"""
import os
import subprocess
import sys
import time

from job_spider.auth.check import check_site
from job_spider.site_config import SITES

ROOT = os.path.dirname(os.path.abspath(__file__))


def split_args(argv):
    """把命令行拆成 (站点列表, 传给 scrapy crawl 的额外参数)。"""
    sites, extra = [], []
    for a in argv:
        if a in SITES and not extra:
            sites.append(a)
        else:
            extra.append(a)
    return sites or list(SITES.keys()), extra


def start_site_processes(sites, extra, log_dir):
    """每个站点起一个 scrapy 进程，返回 {site: (Popen, 日志文件, 日志路径, 开始时间)}。"""
    os.makedirs(log_dir, exist_ok=True)
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    procs = {}
    for s in sites:
        spider_name = SITES[s].get("spider") or s
        log_path = os.path.join(log_dir, "%s.log" % s)
        logf = open(log_path, "wb")
        cmd = ["scrapy", "crawl", spider_name] + list(extra)
        p = subprocess.Popen(cmd, cwd=ROOT, stdout=logf, stderr=subprocess.STDOUT, env=env)
        procs[s] = (p, logf, log_path, time.time())
    return procs


def wait_site_processes(procs):
    pending = dict(procs)
    while pending:
        for s, (p, logf, log_path, started) in list(pending.items()):
            code = p.poll()
            if code is not None:
                logf.close()
                print("[%5.1fs] %-8s %s  日志: %s" % (
                    time.time() - started, s, "OK  " if code == 0 else "FAIL(code=%d)" % code, log_path))
                pending.pop(s)
        if pending:
            time.sleep(0.5)


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sites, extra = split_args(list(sys.argv[1:] if argv is None else argv))

    print("== 登录态巡检 ==")
    ok_sites = []
    for s in sites:
        ok, msg = check_site(s)
        print("%-8s %s  %s" % (s, "OK  " if ok else "FAIL", msg))
        if ok:
            ok_sites.append(s)

    if not ok_sites:
        print("没有可用的登录态。先执行: python -m job_spider.auth.login <site> <登录页URL>")
        return 1

    print("== 并行启动 %d 个站点：%s ==" % (len(ok_sites), ", ".join(ok_sites)))
    t0 = time.time()
    procs = start_site_processes(ok_sites, extra, os.path.join(ROOT, "logs"))
    wait_site_processes(procs)
    print("全部结束，总用时 %.1fs。数据在 MySQL jobs 表，各站日志在 logs/" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
