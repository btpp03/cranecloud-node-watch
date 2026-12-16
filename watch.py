#!/usr/bin/env python3
"""CraneCloud 节点+哪吒 监控（GA + cron-job.org 外部腿，无变化静默）。

集群一能调度 pod -> 节点容器自动起 -> 本脚本验证 vless WS 活 + 推 TG；
掉线(running->failed) 告警。状态落 state.json 提交回仓库，避免连发。

非敏感固定值(可被同名 env 覆盖):
  APP_ID / PROJECT_ID / CLUSTER_ID / PUBURL / VUUID / NEZHA_SERVER
Secrets:
  CRANE_EMAIL / CRANE_PASSWORD / TG_BOT_TOKEN / TG_CHAT_ID [/ TG_THREAD_ID]
INPUT_SOURCE=cron 定时腿(无变化静默); manual 手动(推一条)。DRY_RUN=1 只打印。
"""
import json, os, ssl, http.client, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone

API = "https://api.cranecloud.io"
EMAIL = os.environ.get("CRANE_EMAIL", "").strip()
PW = os.environ.get("CRANE_PASSWORD", "").strip()
APP_ID = os.environ.get("CRANE_APP_ID", "09fa390f-d9c3-4de2-8dc0-a51bff0936c8")
PROJECT_ID = os.environ.get("CRANE_PROJECT_ID", "00a7edb8-57bd-49bf-a80f-3a9d490471bb")
CLUSTER_ID = os.environ.get("CRANE_CLUSTER_ID", "9e81a70e-8460-4e5d-b0a8-17abcac30f68")
PUBURL = os.environ.get("CRANE_PUBURL", "cc-node-b15c7d4b.renu-01.cranecloud.io")
VUUID = os.environ.get("CRANE_VUUID", "524be292-aa57-4971-ac48-b28effe23641")
NEZHA = os.environ.get("NEZHA_SERVER", "nezhav2.btppone.hidns.vip:443")
LINK = "vless://%s@%s:443?security=tls&type=ws&path=/wsp&fp=chrome&encryption=none" % (VUUID, PUBURL)
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")
BJ = timezone(timedelta(hours=8))
SOURCE = (os.environ.get("INPUT_SOURCE", "manual") or "manual").strip()
DRY = os.environ.get("DRY_RUN", "").strip() in ("1", "true", "True")


def log(*a):
    print(datetime.now(BJ).strftime("%m-%d %H:%M:%S"), *a, flush=True)


def jreq(m, p, b=None, tok=""):
    d = json.dumps(b).encode() if b is not None else None
    h = {"Content-Type": "application/json"}
    if tok: h["Authorization"] = "Bearer " + tok
    r = urllib.request.Request(API + p, data=d, method=m, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=30) as x:
            return json.load(x)
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode())
        except Exception:
            return {"__http": e.code}


def login():
    j = jreq("POST", "/users/login", {"email": EMAIL, "password": PW})
    return (j or {}).get("data", {}).get("access_token", "")


def app_status(tok):
    j = jreq("GET", "/apps/" + APP_ID, None, tok)
    return ((j or {}).get("data", {}) or {}).get("apps", {}).get("app_running_status", "?")


def ws_check():
    """对 PaaS 入口的 /wsp 做 WS upgrade, 看 sing-box vless-ws 是否活。"""
    try:
        c = http.client.HTTPSConnection(PUBURL, 443, timeout=15,
                                        context=ssl.create_default_context())
        c.request("GET", "/wsp", headers={
            "Upgrade": "websocket", "Connection": "Upgrade",
            "Sec-WebSocket-Version": "13", "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ=="})
        r = c.getresponse()
        code = r.status
        c.close()
        return code  # 101=升级成功; 404/426=front 活但路径不同; 503=edge 未起 pod
    except Exception as e:
        return str(e)[:50]


def tg(text):
    if DRY:
        log("DRY tg:", text.replace("\n", " | ")); return
    tok = os.environ.get("TG_BOT_TOKEN", "").strip()
    chat = os.environ.get("TG_CHAT_ID", "").strip()
    if not tok or not chat:
        log("tg skip (no creds)"); return
    p = {"chat_id": chat, "text": text, "disable_web_page_preview": True}
    th = os.environ.get("TG_THREAD_ID", "").strip()
    if th: p["message_thread_id"] = int(th)
    req = urllib.request.Request("https://api.telegram.org/bot%s/sendMessage" % tok,
                                 data=json.dumps(p).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as x:
        log("tg ->", x.status)


def main():
    prev = {}
    try: prev = json.load(open(STATE))
    except Exception: pass
    now = datetime.now(BJ).isoformat(timespec="seconds")

    tok = login()
    if not tok:
        log("login FAILED (no token) -> write marker state")
        json.dump({"status": "err_login", "ts": now, "prev": prev.get("status")}, open(STATE, "w"))
        if SOURCE == "manual":
            tg("⚠️ CraneCloud 监控腿登录失败(凭据未到位?)，本腿暂不工作")
        return
    status = app_status(tok)
    log("app running =", status, "src =", SOURCE)
    new = {"status": status, "ts": now}

    if status == "running":
        code = ws_check(); log("ws_check", code)
        new["ws"] = str(code)
        up = code in (101, 100)
        # 只在 (之前非 running) 或 (手动触发) 时报, 避免每 5min 连发
        if prev.get("status") != "running" or SOURCE == "manual":
            tg("✅ CraneCloud 节点已上线\n%s\n入口: %s\nWS 探测: %s (%s)\n哪吒 → %s\n[%s 北京时间]" % (
               LINK, PUBURL, code, "OK" if up else "front-only", NEZHA,
               datetime.now(BJ).strftime("%H:%M")))
        json.dump(new, open(STATE, "w"))
    else:
        # failed / unknown / err: 集群容量没恢复, 或 pod 崩了
        if prev.get("status") == "running":
            tg("⚠️ CraneCloud 节点掉线 (%s)\n%s\n集群可能又卡了, 监控腿持续重试中" % (status, LINK))
        elif SOURCE == "manual":
            tg("🔍 CraneCloud 集群仍 [%s], 节点未起\n%s\n一恢复自动报" % (status, LINK))
        json.dump(new, open(STATE, "w"))
    log("done, state ->", json.dumps(new)[:160])


if __name__ == "__main__":
    main()
