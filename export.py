"""
Monica.im 全量对话导出 v4
- Playwright 登录 + cookie 提取
- cursor 分页拉 session 列表
- requests + cookie 拉消息（正确字段：data.chat_item_list.item_list）
- 断点续传：sessions.json + 每个对话 JSON
"""
import sys
import os
import json
import time
import uuid
from pathlib import Path
from datetime import datetime

from playwright.sync_api import sync_playwright
import requests
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

EMAIL = os.environ.get('MONICA_EMAIL', '')
PASSWORD = os.environ.get('MONICA_PASSWORD', '')

if not EMAIL or not PASSWORD:
    print('ERROR: 请设置环境变量 MONICA_EMAIL 和 MONICA_PASSWORD', flush=True)
    print('  export MONICA_EMAIL="your@email.com"', flush=True)
    print('  export MONICA_PASSWORD="your_password"', flush=True)
    sys.exit(1)

WORK_DIR = Path(__file__).parent / 'data'
SESSIONS_FILE = WORK_DIR / 'sessions.json'
MSGS_DIR = WORK_DIR / 'messages'
OUTPUT_MD = Path(__file__).parent / 'monica_conversations_export.md'

BASE = 'https://api.monica.im'


def log(msg):
    print(msg, flush=True)


def login_and_get_cookies():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(
            user_agent='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                       'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36'
        )
        page = ctx.new_page()
        page.goto('https://monica.im/login', wait_until='domcontentloaded', timeout=30000)
        page.wait_for_timeout(2000)
        page.click('text=Log in with Email')
        page.wait_for_timeout(2000)
        page.fill('input[type="text"]', EMAIL)
        page.keyboard.press('Enter')
        page.wait_for_timeout(3000)
        page.fill('input[type="password"]', PASSWORD)
        page.wait_for_timeout(500)
        try:
            page.click('button[type="submit"]')
        except Exception:
            page.keyboard.press('Enter')
        page.wait_for_timeout(6000)

        page.goto('https://monica.im/home/chat/Monica/monica',
                  wait_until='domcontentloaded', timeout=30000)
        page.wait_for_timeout(3000)

        cookies = ctx.cookies()
        browser.close()

    return cookies


def make_api_session(cookies):
    s = requests.Session()
    s.headers.update({
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36',
        'Content-Type': 'application/json',
        'Origin': 'https://monica.im',
        'Referer': 'https://monica.im/',
        'x-client-id': str(uuid.uuid4()),
        'x-client-type': 'web',
        'x-product-name': 'Monica',
    })
    for c in cookies:
        s.cookies.set(c['name'], c['value'],
                      domain=c['domain'].lstrip('.'), path=c.get('path', '/'))
    return s


def fetch_all_sessions(api):
    url = f'{BASE}/agent_v1/session.v1.SessionService/ListSessions'
    all_sessions = []
    seen_uids = set()
    cursor = None
    page_num = 0

    while True:
        body = {"limit": 100, "search": "", "useV2": True}
        if cursor:
            body["cursor"] = cursor

        resp = api.post(url, json=body,
                        headers={'connect-protocol-version': '1'},
                        verify=False, timeout=30)
        if resp.status_code != 200:
            log(f'  ListSessions HTTP {resp.status_code}')
            break

        data = resp.json()
        sessions = data.get('sessions', [])
        nc = data.get('nextCursor', '')

        new_count = 0
        for s in sessions:
            uid = s.get('uid', s.get('conversationId', ''))
            if uid and uid not in seen_uids:
                seen_uids.add(uid)
                all_sessions.append(s)
                new_count += 1

        page_num += 1
        log(f'  page {page_num}: got {len(sessions)}, new={new_count}, total={len(all_sessions)}')

        if not nc or new_count == 0:
            break
        cursor = nc
        time.sleep(0.3)

    return all_sessions


def fetch_messages(api, conv_id):
    url = f'{BASE}/api/custom_bot/get_chat_item_list_v2'
    all_items = []
    offset = 0
    limit = 100

    while True:
        body = {"limit": limit, "offset": offset, "conversation_id": conv_id}
        resp = api.post(url, json=body, verify=False, timeout=30)

        if resp.status_code != 200:
            log(f'    HTTP {resp.status_code}')
            break

        data = resp.json()
        if data.get('code') != 0:
            log(f'    API error: {data.get("msg")}')
            break

        chat_item_list = data.get('data', {}).get('chat_item_list', {})
        items = chat_item_list.get('item_list', [])
        total = chat_item_list.get('total', 0)

        if not items:
            break
        all_items.extend(items)

        if len(all_items) >= total or len(items) < limit:
            break
        offset += limit
        time.sleep(0.2)

    return all_items


def extract_content(item):
    item_data = item.get('data', {})
    content = item_data.get('content', '')
    if not content:
        content = item.get('summary', '')
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict):
                t = part.get('type', '')
                if t == 'text':
                    parts.append(part.get('text', ''))
                elif t in ('image', 'image_url'):
                    url = part.get('image_url', {}).get('url', '') or part.get('url', '')
                    parts.append(f'[图片: {url[:80]}]' if url else '[图片]')
                else:
                    parts.append(part.get('text', '') or str(part)[:300])
            else:
                parts.append(str(part))
        return '\n'.join(p for p in parts if p)
    if isinstance(content, dict):
        return content.get('text', str(content)[:200])
    return str(content) if content else ''


def get_role(item):
    item_type = item.get('item_type', '')
    data_type = item.get('data', {}).get('type', '')

    if item_type == 'question' or item_type == '':
        if 'question_id' not in item.get('data', {}):
            return 'user'
    if item_type == 'reply':
        return 'ai'
    if data_type == 'error':
        return 'error'

    parent = item.get('parent_item_id', '')
    if not parent:
        return 'user'
    return 'ai'


def build_markdown(sessions, msgs_dir, output_path):
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    total_msgs = 0

    session_messages = []
    for sess in sessions:
        uid = sess.get('uid', sess.get('conversationId', ''))
        safe_id = uid.replace(':', '_')
        msg_file = msgs_dir / f'{safe_id}.json'
        msgs = []
        if msg_file.exists():
            msgs = json.loads(msg_file.read_text('utf-8'))
        total_msgs += len(msgs)
        session_messages.append((sess, msgs))

    lines = [
        '# Monica.im 全量对话记录\n\n',
        f'- **账号**: {EMAIL}\n',
        f'- **导出时间**: {now}\n',
        f'- **对话总数**: {len(sessions)}\n',
        f'- **消息总数**: {total_msgs}\n\n',
        '---\n\n',
        '## 目录\n\n',
    ]

    for i, (sess, msgs) in enumerate(session_messages):
        title = sess.get('title', f'对话 {i+1}')
        lt = str(sess.get('lastMessageTime', '')).replace('T', ' ').split('.')[0].rstrip('Z')
        lines.append(f'{i+1}. **{title}** ({lt}, {len(msgs)} 条)\n')
    lines.append('\n---\n\n')

    for i, (sess, msgs) in enumerate(session_messages):
        title = sess.get('title', f'对话 {i+1}')
        uid = sess.get('uid', sess.get('conversationId', ''))
        lt = str(sess.get('lastMessageTime', '')).replace('T', ' ').split('.')[0].rstrip('Z')
        bot = sess.get('chatBotName', sess.get('botName', ''))

        lines.append(f'## {i+1}. {title}\n\n')
        lines.append(f'| 字段 | 值 |\n|------|----|\n')
        lines.append(f'| ID | `{uid}` |\n')
        lines.append(f'| 最后更新 | {lt} |\n')
        if bot:
            lines.append(f'| 助手 | {bot} |\n')
        lines.append(f'| 消息数 | {len(msgs)} |\n\n')

        if msgs:
            sorted_msgs = sorted(msgs, key=lambda x: x.get('seq', 0))
            for item in sorted_msgs:
                role = get_role(item)
                content = extract_content(item)
                ts = item.get('created_at', '')
                if ts and 'T' in str(ts):
                    ts = str(ts).replace('T', ' ').split('.')[0].rstrip('Z')
                model = item.get('data', {}).get('use_model', '')

                if role == 'user':
                    prefix = '### 你'
                elif role == 'ai':
                    model_tag = f' ({model})' if model else ''
                    prefix = f'### AI{model_tag}'
                elif role == 'error':
                    prefix = '### ⚠ 错误'
                else:
                    prefix = f'### {role}'

                time_str = f'\n*{ts}*' if ts else ''
                lines.append(f'{prefix}{time_str}\n\n{content.strip() or "(空)"}\n\n')
        else:
            lm = sess.get('lastMessage', '')
            if lm:
                lines.append(f'> {lm[:500]}\n\n*(完整消息获取失败)*\n\n')
            else:
                lines.append('*(无消息)*\n\n')

        lines.append('---\n\n')

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(''.join(lines), encoding='utf-8')
    return total_msgs


def main():
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    MSGS_DIR.mkdir(parents=True, exist_ok=True)

    log('=== Monica.im 对话导出 v4 ===')

    # Step 1: Login
    log('[1/4] 登录中...')
    cookies = login_and_get_cookies()
    log(f'  获取 {len(cookies)} 个 cookies')

    api = make_api_session(cookies)

    # Step 2: Session list
    if SESSIONS_FILE.exists():
        sessions = json.loads(SESSIONS_FILE.read_text('utf-8'))
        log(f'[2/4] 已有缓存 sessions.json，共 {len(sessions)} 个对话')
    else:
        log('[2/4] 获取对话列表（cursor 分页）...')
        sessions = fetch_all_sessions(api)
        SESSIONS_FILE.write_text(json.dumps(sessions, ensure_ascii=False, indent=2), encoding='utf-8')
        log(f'  共 {len(sessions)} 个对话，已保存 sessions.json')

    if not sessions:
        log('没有对话，退出')
        sys.exit(0)

    # Step 3: Messages
    log(f'[3/4] 获取消息（{len(sessions)} 个对话）...')
    downloaded = 0
    skipped = 0
    failed = 0
    for i, sess in enumerate(sessions):
        uid = sess.get('uid', sess.get('conversationId', ''))
        title = sess.get('title', f'对话{i+1}')
        safe_id = uid.replace(':', '_')
        msg_file = MSGS_DIR / f'{safe_id}.json'

        if msg_file.exists():
            skipped += 1
            cached = json.loads(msg_file.read_text('utf-8'))
            log(f'  [{i+1:3d}/{len(sessions)}] SKIP ({len(cached)} msgs) {title[:50]}')
            continue

        log(f'  [{i+1:3d}/{len(sessions)}] {title[:50]}')
        if uid:
            try:
                msgs = fetch_messages(api, uid)
                msg_file.write_text(json.dumps(msgs, ensure_ascii=False), encoding='utf-8')
                downloaded += 1
                log(f'    → {len(msgs)} 条消息')
            except Exception as e:
                failed += 1
                log(f'    FAIL: {e}')
        else:
            log(f'    SKIP: no uid')
        time.sleep(0.3)

    log(f'  下载: {downloaded}, 跳过(缓存): {skipped}, 失败: {failed}')

    # Step 4: Markdown
    log('[4/4] 拼装 Markdown...')
    total_msgs = build_markdown(sessions, MSGS_DIR, OUTPUT_MD)
    size = OUTPUT_MD.stat().st_size

    log(f'\n=== 完成 ===')
    log(f'对话数: {len(sessions)}')
    log(f'消息总数: {total_msgs}')
    log(f'文件: {OUTPUT_MD}')
    log(f'大小: {size:,} bytes ({size // 1024} KB)')


if __name__ == '__main__':
    main()
