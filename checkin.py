import os
import json
import time
import random
import requests
from pypushdeer import PushDeer
from decimal import Decimal, InvalidOperation
from urllib.parse import quote


CHECKIN_URL = "https://glados.cloud/api/user/checkin"
CHECKIN_PAGE = "https://glados.cloud/console/checkin"
STATUS_URL = "https://glados.cloud/api/user/status"
POINTS_URL = "https://glados.cloud/api/user/points"

HEADERS_BASE = {
    "origin": "https://glados.cloud",
    "referer": CHECKIN_PAGE,
    "user-agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "content-type": "application/json;charset=UTF-8",
}

PAYLOAD = {"token": "glados.cloud"}
TIMEOUT = 10


def push_deer(sckey: str, title: str, text: str):
    """推送消息到 PushDeer"""
    if sckey:
        PushDeer(pushkey=sckey).send_text(title, desp=text)


def push_serverchan(sendkey: str, title: str, content: str):
    """推送消息到 Server 酱 (Turbo 版)"""
    if not sendkey:
        return
    
    # Server 酱 Turbo 版 API
    url = f"https://sctapi.ftqq.com/{sendkey}.send"
    
    data = {
        "title": title,
        "desp": content
    }
    
    try:
        resp = requests.post(url, data=data, timeout=TIMEOUT)
        if resp.status_code == 200:
            result = resp.json()
            if result.get("code") == 0:
                print("✅ Server 酱推送成功")
            else:
                print(f"⚠️ Server 酱推送失败: {result.get('message')}")
        else:
            print(f"⚠️ Server 酱推送失败: HTTP {resp.status_code}")
    except Exception as e:
        print(f"⚠️ Server 酱推送异常: {e}")


def push_bark(bark_key: str, title: str, content: str, click_url: str = ""):
    """推送消息到 Bark"""
    if not bark_key:
        return

    url = f"https://api.day.app/{quote(bark_key)}/{quote(title)}/{quote(content)}"
    params = {
        "icon": "https://glados.rocks/assets/favicon.ico",
        "group": "GLaDOS-Auto-Checkin",
        "level": "active",
        "isArchive": "1",
    }
    if click_url:
        params["url"] = click_url

    try:
        resp = requests.get(url, params=params, timeout=TIMEOUT)
        if resp.status_code == 200:
            result = resp.json()
            if result.get("code") == 200:
                print("✅ Bark 推送成功")
            else:
                print(f"⚠️ Bark 推送失败: {result.get('message')}")
        else:
            print(f"⚠️ Bark 推送失败: HTTP {resp.status_code}")
    except Exception as e:
        print(f"⚠️ Bark 推送异常: {e}")


def push_all(
    sendkey_deer: str,
    sendkey_sc: str,
    bark_key: str,
    title: str,
    content: str,
    bark_content: str = "",
    bark_url: str = "",
):
    """推送到所有配置的服务"""
    # PushDeer 推送
    if sendkey_deer:
        push_deer(sendkey_deer, title, content)
    
    # Server 酱推送
    if sendkey_sc:
        push_serverchan(sendkey_sc, title, content)

    # Bark 推送
    if bark_key:
        push_bark(bark_key, title, bark_content or content, click_url=bark_url)
    
    # 如果都没有配置，打印提醒
    if not sendkey_deer and not sendkey_sc and not bark_key:
        print("⚠️ 未配置任何推送服务，请在 Secrets 中配置 SENDKEY / SERVERCHAN_KEY / BARK_KEY")


def safe_json(resp):
    try:
        payload = resp.json()
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def get_total_points(session: requests.Session, headers: dict):
    """获取账户当前总积分，失败时返回 None"""
    try:
        r = session.get(POINTS_URL, headers=headers, timeout=TIMEOUT)
        j = safe_json(r)
        if j.get("code") != 0:
            return None
        points = j.get("points")
        if points is None:
            return None
        return Decimal(str(points))
    except (InvalidOperation, TypeError, ValueError):
        return None
    except Exception:
        return None


def format_points(value):
    """格式化积分，去掉无意义尾随 0"""
    if isinstance(value, Decimal):
        text = format(value, "f")
    else:
        text = str(value)
    text = text.rstrip("0").rstrip(".")
    return text or "0"


def main():
    sendkey_deer = os.getenv("SENDKEY", "")
    sendkey_sc = os.getenv("SERVERCHAN_KEY", "")
    bark_key = os.getenv("BARK_KEY", "")
    cookies_env = os.getenv("COOKIES", "")
    cookies = [cookie.strip() for cookie in cookies_env.split("&") if cookie.strip()]

    if not cookies:
        message = "❌ 未检测到 COOKIES"
        print(message)
        push_all(sendkey_deer, sendkey_sc, bark_key, "GLaDOS 签到失败", message)
        return 1

    session = requests.Session()
    ok = fail = repeat = 0
    needs_verification = False
    lines = []

    for idx, cookie in enumerate(cookies, 1):
        headers = dict(HEADERS_BASE)
        headers["cookie"] = cookie

        email = "unknown"
        points = "-"
        days = "-"
        gained = "?"
        before_points = get_total_points(session, headers)

        try:
            response = session.post(
                CHECKIN_URL,
                headers=headers,
                data=json.dumps(PAYLOAD),
                timeout=TIMEOUT,
            )
        except requests.RequestException:
            fail += 1
            status = "❌ 签到请求失败"
        else:
            result = safe_json(response)
            message = str(result.get("message") or "")
            message_lower = message.lower()
            if (
                response.headers.get("cf-mitigated") == "challenge"
                or "cloudflare verification failed" in message_lower
            ):
                needs_verification = True
                fail += 1
                status = "❌ 需在网页完成安全验证，本次未签到"
            elif response.ok and "got" in message_lower:
                ok += 1
                status = "✅ 成功"
                points_raw = result.get("points")
                if points_raw is not None:
                    try:
                        points = format_points(Decimal(str(points_raw)))
                    except (InvalidOperation, TypeError, ValueError):
                        points = str(points_raw)
            elif response.ok and any(
                keyword in message_lower
                for keyword in ("repeat", "already", "duplicate", "try tomorrow", "已签到", "重复", "明天", "明日")
            ):
                repeat += 1
                status = "🔁 已签到"
            else:
                fail += 1
                status = f"❌ 失败({message or f'HTTP {response.status_code}'})"

        # 账户详情查询失败不影响已得到的签到结果。
        try:
            account = safe_json(session.get(STATUS_URL, headers=headers, timeout=TIMEOUT)).get("data")
            if isinstance(account, dict):
                email = account.get("email") or email
                if account.get("leftDays") is not None:
                    days = f"{int(float(account['leftDays']))} 天"
        except (requests.RequestException, TypeError, ValueError, OverflowError):
            pass

        after_points = get_total_points(session, headers)
        if before_points is not None and after_points is not None:
            gained = format_points(after_points - before_points)
            points = format_points(after_points)

        print(f"{idx}. {status}")
        lines.append(f"{idx}. {email} | {status} | 总积分:{points} | 本次+{gained} | 剩余:{days}")
        time.sleep(random.uniform(1, 2))

    outcome = "需人工验证" if needs_verification else "结果"
    title = f"GLaDOS 签到{outcome} ✅{ok} ❌{fail} 🔁{repeat}"
    content = "\n".join(lines)
    if needs_verification:
        content += f"\n\n请打开签到页完成验证：{CHECKIN_PAGE}"
    bark_content = "📊 签到结果明细\n\n" + content

    push_all(
        sendkey_deer,
        sendkey_sc,
        bark_key,
        title,
        content,
        bark_content=bark_content,
        bark_url=CHECKIN_PAGE if needs_verification else "",
    )
    return 1 if fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
