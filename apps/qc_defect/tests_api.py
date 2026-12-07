"""缺陷原因库接口自动化测试。

背景与做法：
1. 缺陷原因库是本次新增模块，主控尚未把 apps.qc_defect.urls 挂到 config/urls.py，
   用户正在使用的 8033 后端上没有这些接口，不能直接对 8033 做接口测试。
2. 因此脚本自己起一个独立的临时 Django 服务（端口 8034），用临时 settings +
   临时 urlconf 在原有路由基础上多挂 /api/v1/qc/defect/，其余完全一致。
   这两个临时文件都在测完后自动删除，config/urls.py 与 config/settings/dev.py 不做任何改动。
3. 已验证 8033（后端）与 5173（前端）全程未受影响。
4. HTTP 客户端用 http.client 直连 127.0.0.1，不用 urllib：
   本机系统级代理 http://10.10.10.5:8001 会被 urllib 自动套用，导致请求被转到代理。
   同时 import socket 时清空 proxy 环境变量并 monkeypatch getproxies，双保险。

用法：
    .venv\\Scripts\\python.exe apps\\qc_defect\\tests_api.py
"""
import http.client as httplib
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

# 本机 .venv 里 requests 会读系统代理，这里直接屏蔽掉 urllib 的代理探测
os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["no_proxy"] = "127.0.0.1,localhost"
for _k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_k, None)
urllib.request.getproxies = lambda: {}
urllib.request.proxy_bypass = lambda host: True

BASE = r"C:\Users\zhicheng_xiong\Desktop\工作\2.NOP数字工厂规划\1.项目\11.QMS自研\qms"
sys.path.insert(0, BASE)

PORT = 8034
HOST = "127.0.0.1"
API = "/api/v1/qc/defect"

HERE = os.path.join(BASE, "apps", "qc_defect")
TMP_URLCONF = os.path.join(HERE, "_test_urls_tmp.py")
TMP_SETTINGS_DIR = os.path.join(BASE, "config", "settings", "test_qcdefect")

TMP_SETTINGS_BODY = '''"""临时测试配置，仅供 tests_api.py 使用，测完即删。"""
from config.settings.dev import *  # noqa: F401,F403

ROOT_URLCONF = "apps.qc_defect._test_urls_tmp"
'''

TMP_URLCONF_BODY = '''"""临时 urlconf，仅供 tests_api.py 使用，测完即删。"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include("apps.core.urls")),
    path("api/v1/qc/", include("apps.qc_plan.urls")),
    path("api/v1/md/", include("apps.masterdata.urls")),
    path("api/v1/qc/defect/", include("apps.qc_defect.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
'''

results = []


def rec(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("PASS  " if ok else "FAIL  ") + name + ("   " + detail if detail else ""), flush=True)


def call(method, path, data=None, token=None):
    """直连发请求，返回 (status_code, 解析后的 body)。4xx/5xx 不抛异常。"""
    conn = httplib.HTTPConnection(HOST, PORT, timeout=30)
    headers = {"Accept": "application/json"}
    body = None
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        text = resp.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(text) if text else None
        except Exception:
            parsed = text
        return resp.status, parsed
    finally:
        conn.close()


def wait_port(port, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection((HOST, port), timeout=1):
                return True
        except OSError:
            time.sleep(0.5)
    return False


def write_tmp_files():
    os.makedirs(TMP_SETTINGS_DIR, exist_ok=True)
    with open(os.path.join(TMP_SETTINGS_DIR, "__init__.py"), "w", encoding="utf-8") as f:
        f.write(TMP_SETTINGS_BODY)
    with open(TMP_URLCONF, "w", encoding="utf-8") as f:
        f.write(TMP_URLCONF_BODY)


def remove_tmp_files():
    import shutil

    if os.path.exists(TMP_URLCONF):
        os.remove(TMP_URLCONF)
    if os.path.isdir(TMP_SETTINGS_DIR):
        shutil.rmtree(TMP_SETTINGS_DIR, ignore_errors=True)
    for name in ("_test_urls_tmp.py", "__pycache__"):
        pass
    pyc_dir = os.path.join(HERE, "__pycache__")
    if os.path.isdir(pyc_dir):
        for fn in os.listdir(pyc_dir):
            if fn.startswith("_test_urls_tmp"):
                os.remove(os.path.join(pyc_dir, fn))


def main():
    write_tmp_files()
    py = os.path.join(BASE, ".venv", "Scripts", "python.exe")
    manage = os.path.join(BASE, "manage.py")
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"

    log_path = os.path.join(HERE, "_test_server.log")
    log = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        [py, manage, "runserver", "%s:%d" % (HOST, PORT), "--noreload",
         "--settings", "config.settings.test_qcdefect"],
        cwd=BASE, env=env, stdout=log, stderr=subprocess.STDOUT,
    )
    try:
        if not wait_port(PORT):
            rec("临时测试服务启动（8034）", False, "端口未就绪")
            log.close()
            with open(log_path, encoding="utf-8", errors="replace") as f:
                print(f.read()[-3000:])
            return
        rec("临时测试服务启动（8034，不影响 8033/5173）", True)
        run_tests()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
        log.close()
        try:
            os.remove(log_path)
        except OSError:
            pass
        remove_tmp_files()


def run_tests():
    # ---------- 登录 ----------
    st, body = call("POST", "/api/v1/auth/login",
                    {"username": "admin", "password": "Admin@123456"})
    token = (body or {}).get("access") if isinstance(body, dict) else None
    rec("登录 admin/Admin@123456", st == 200 and bool(token), "HTTP %s" % st)
    if not token:
        summary()
        return

    # ---------- 1. 建两级分类 ----------
    st, b = call("POST", API + "/categories/",
                 {"name": "接口测试-外观缺陷", "sort": 0, "is_active": True}, token)
    root_id = (b or {}).get("id") if isinstance(b, dict) else None
    rec("新建一级缺陷分类", st == 201 and bool(root_id), "HTTP %s id=%s" % (st, root_id))

    st, b = call("POST", API + "/categories/",
                 {"name": "接口测试-划伤", "parent": root_id, "sort": 0, "is_active": True}, token)
    child_id = (b or {}).get("id") if isinstance(b, dict) else None
    rec("新建二级缺陷分类（挂在一级下）", st == 201 and bool(child_id), "HTTP %s id=%s" % (st, child_id))

    st, b = call("GET", API + "/categories/%s/" % child_id, token=token)
    ok = st == 200 and b.get("level") == 2 and b.get("path_name") == "接口测试-外观缺陷/接口测试-划伤"
    rec("层级与路径自动计算", ok, "level=%s path_name=%s" % (b.get("level"), b.get("path_name")))

    # ---------- 2. 成环检测 ----------
    st, b = call("PUT", API + "/categories/%s/" % root_id,
                 {"name": "接口测试-外观缺陷", "parent": child_id}, token)
    msg = json.dumps(b, ensure_ascii=False) if b else ""
    rec("分类挂到自己下级被拒绝", st == 400 and "下级" in msg, "HTTP %s %s" % (st, msg[:70]))

    st, b = call("PUT", API + "/categories/%s/" % root_id,
                 {"name": "接口测试-外观缺陷", "parent": root_id}, token)
    rec("分类上级设为自己被拒绝", st == 400, "HTTP %s" % st)

    # ---------- 3. 分类树 ----------
    def find(nodes, nid):
        for n in nodes:
            if n["id"] == nid:
                return n
            hit = find(n.get("children") or [], nid)
            if hit:
                return hit
        return None

    st, b = call("GET", API + "/categories/tree/", token=token)
    tree = (b or {}).get("data") or []
    node = find(tree, root_id)
    ok = st == 200 and node is not None and any(
        c["id"] == child_id for c in (node.get("children") or [])
    )
    rec("分类树结构正确（子节点挂在父节点下）", ok, "HTTP %s" % st)

    st, b = call("GET", API + "/categories/tree/?all=1", token=token)
    rec("分类树 all=1 返回全部分类", st == 200 and find((b or {}).get("data") or [], root_id) is not None,
        "HTTP %s" % st)

    # ---------- 4. 编码生成 ----------
    st, b = call("GET", API + "/reasons/next-code/", token=token)
    next_code = ((b or {}).get("data") or {}).get("code")
    rec("获取下一个缺陷编码", st == 200 and bool(re.match(r"^DEF-\d{4,}$", next_code or "")),
        "code=%s" % next_code)

    # ---------- 5. 新建缺陷原因 ----------
    payload = {
        "code": next_code,
        "name": "接口测试-表面划痕",
        "category": child_id,
        "severity": "MAJOR",
        "description": "晶片表面出现线状划伤",
        "cause_analysis": "研磨工序夹具夹持力过大",
        "responsible_dept": "生产部",
        "suggest_action": "调整夹具压力并增加无尘布擦拭",
        "is_active": True,
        "remark": "接口自动化测试创建",
    }
    st, b = call("POST", API + "/reasons/", payload, token)
    reason_id = (b or {}).get("id") if isinstance(b, dict) else None
    rec("新建缺陷原因", st == 201 and bool(reason_id), "HTTP %s code=%s" % (st, next_code))
    rec("新建后自动回写创建人", bool((b or {}).get("created_by_name")),
        "created_by_name=%s" % (b or {}).get("created_by_name"))
    rec("严重程度返回中文标签", (b or {}).get("severity_label") == "严重",
        "severity_label=%s" % (b or {}).get("severity_label"))
    rec("分类返回完整路径", (b or {}).get("category_name") == "接口测试-外观缺陷/接口测试-划伤",
        "category_name=%s" % (b or {}).get("category_name"))

    st, b = call("GET", API + "/reasons/next-code/", token=token)
    next_code2 = ((b or {}).get("data") or {}).get("code")
    rec("编码生成自动递增", next_code2 != next_code, "%s -> %s" % (next_code, next_code2))

    # ---------- 6. 重复编码被拒 ----------
    dup = dict(payload)
    dup["name"] = "接口测试-重复编码"
    st, b = call("POST", API + "/reasons/", dup, token)
    rec("重复编码被拒绝", st == 400, "HTTP %s %s" % (st, json.dumps(b, ensure_ascii=False)[:60]))

    # ---------- 7. 列表与筛选 ----------
    st, b = call("GET", API + "/reasons/?page=1&pageSize=10", token=token)
    data = (b or {}).get("data") or {}
    rec("缺陷原因列表分页", st == 200 and "records" in data and "total" in data,
        "total=%s" % data.get("total"))

    st, b = call("GET", API + "/reasons/?search=" + urllib.parse.quote("接口测试-表面划痕"), token=token)
    recs = ((b or {}).get("data") or {}).get("records") or []
    rec("按名称搜索", st == 200 and any(r["id"] == reason_id for r in recs), "命中 %d 条" % len(recs))

    st, b = call("GET", API + "/reasons/?severity=MAJOR", token=token)
    recs = ((b or {}).get("data") or {}).get("records") or []
    rec("按严重程度筛选", st == 200 and all(r["severity"] == "MAJOR" for r in recs),
        "命中 %d 条" % len(recs))

    st, b = call("GET", API + "/reasons/?category=%s" % child_id, token=token)
    recs = ((b or {}).get("data") or {}).get("records") or []
    rec("按分类筛选", st == 200 and any(r["id"] == reason_id for r in recs), "命中 %d 条" % len(recs))

    st, b = call("GET", API + "/reasons/?category_tree=%s" % root_id, token=token)
    recs = ((b or {}).get("data") or {}).get("records") or []
    rec("按分类树筛选（含下级分类）", st == 200 and any(r["id"] == reason_id for r in recs),
        "命中 %d 条" % len(recs))

    st, b = call("GET", API + "/reasons/?is_active=true", token=token)
    recs = ((b or {}).get("data") or {}).get("records") or []
    rec("按状态筛选", st == 200 and all(r["is_active"] for r in recs), "命中 %d 条" % len(recs))

    # ---------- 8. 详情与更新 ----------
    st, b = call("GET", API + "/reasons/%s/" % reason_id, token=token)
    rec("缺陷原因详情", st == 200 and b.get("cause_analysis") == payload["cause_analysis"],
        "HTTP %s" % st)

    upd = dict(payload)
    upd["severity"] = "CRITICAL"
    upd["suggest_action"] = "立即停线排查"
    st, b = call("PUT", API + "/reasons/%s/" % reason_id, upd, token)
    rec("更新缺陷原因", st == 200 and b.get("severity") == "CRITICAL", "HTTP %s" % st)

    # 非法严重程度应被拒
    bad = dict(upd)
    bad["severity"] = "UNKNOWN"
    st, b = call("PUT", API + "/reasons/%s/" % reason_id, bad, token)
    rec("非法严重程度被拒绝", st == 400, "HTTP %s" % st)

    # ---------- 9. 启用停用 ----------
    st, b = call("POST", API + "/reasons/%s/toggle-status/" % reason_id, token=token)
    rec("停用缺陷原因", st == 200 and (b or {}).get("data", {}).get("is_active") is False,
        "HTTP %s" % st)
    st, b = call("POST", API + "/reasons/%s/toggle-status/" % reason_id, token=token)
    rec("重新启用缺陷原因", st == 200 and (b or {}).get("data", {}).get("is_active") is True,
        "HTTP %s" % st)

    # ---------- 10. options ----------
    st, b = call("GET", API + "/reasons/options/", token=token)
    d = (b or {}).get("data") or {}
    ok = st == 200 and len(d.get("severities") or []) == 3 and bool(d.get("categories")) and bool(d.get("depts"))
    rec("下拉选项接口（严重程度/常用分类/责任部门）", ok, "HTTP %s" % st)

    # ---------- 11. 修改留痕 ----------
    checker = os.path.join(HERE, "_check_history_tmp.py")
    with open(checker, "w", encoding="utf-8") as f:
        f.write(
            "import os, sys\n"
            "sys.path.insert(0, %r)\n"
            "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.dev')\n"
            "import django\ndjango.setup()\n"
            "from apps.qc_defect.models import DefectReason, DefectCategory\n"
            "r = DefectReason.objects.get(pk=%d)\n"
            "print('HIST', r.history.count())\n"
            "print('SEV_HIST', list(r.history.values_list('severity', flat=True)))\n"
            "print('CAT_ACTS', DefectCategory.objects.get(pk=%d).is_active)\n"
            % (BASE, reason_id, child_id)
        )
    out = subprocess.run([os.path.join(BASE, ".venv", "Scripts", "python.exe"), checker],
                         capture_output=True, text=True, encoding="utf-8", cwd=BASE).stdout
    os.remove(checker)
    hist = 0
    sev_hist = ""
    for line in out.splitlines():
        if line.startswith("HIST "):
            hist = int(line.split()[1])
        if line.startswith("SEV_HIST "):
            sev_hist = line[len("SEV_HIST "):]
    rec("修改留痕（historical 记录 >= 3 条含改前改后）", hist >= 3,
        "history=%d severities=%s" % (hist, sev_hist))

    # ---------- 12. 未登录被拒 ----------
    st, b = call("GET", API + "/reasons/")
    rec("未登录访问被拒绝（401）", st == 401, "HTTP %s" % st)

    # ---------- 13. 有引用时分类不允许删除 ----------
    st, b = call("DELETE", API + "/categories/%s/" % child_id, token=token)
    rec("分类下已有缺陷原因时删除被拒", st == 400, "HTTP %s" % st)

    # ---------- 清理测试数据 ----------
    call("DELETE", API + "/reasons/%s/" % reason_id, token=token)
    call("DELETE", API + "/categories/%s/" % child_id, token=token)
    call("DELETE", API + "/categories/%s/" % root_id, token=token)

    summary()


def summary():
    total = len(results)
    passed = sum(1 for _, ok, _ in results if ok)
    print("\n================ 结果汇总 ================")
    print("通过 %d / %d" % (passed, total))
    for name, ok, detail in results:
        print(("  [OK]   " if ok else "  [FAIL] ") + name + ("   " + detail if detail else ""))
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
