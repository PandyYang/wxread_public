# config.py 自定义配置,包括阅读次数、推送token的填写
import os
import re

"""
可修改区域
默认使用本地值如果不存在从环境变量中获取值
"""

# 阅读次数（每次 30 秒 = 0.5 分钟）。
# 默认 0 表示未设置：固定模式下按 DAILY_MIN~DAILY_MAX 随机选择当日阅读时长；
# WEEKLY_TARGET>0 时本项被忽略，由每日随机目标决定。
READ_NUM = int(os.getenv('READ_NUM') or 0)
# 每周阅读目标（分钟），设为 0 则使用"每日多段阅读"模式
WEEKLY_TARGET = int(os.getenv('WEEKLY_TARGET') or 0)
# 每日阅读分钟数范围（仅周目标模式使用）
DAILY_MIN = int(os.getenv('DAILY_MIN') or 180)
DAILY_MAX = int(os.getenv('DAILY_MAX') or 240)
if DAILY_MIN > DAILY_MAX:
    DAILY_MIN, DAILY_MAX = DAILY_MAX, DAILY_MIN
# ── 每日多段阅读模式（WEEKLY_TARGET=0 时生效）──
# 每天阅读次数（约）
SESSIONS_PER_DAY = int(os.getenv('SESSIONS_PER_DAY') or 10)
# 每次阅读分钟数（约，实际会 ±2 分钟浮动）
SESSION_MINUTES = int(os.getenv('SESSION_MINUTES') or 20)
# 两次阅读之间的最小间隔（分钟，从上一次阅读结束算起）
SESSION_GAP_MINUTES = int(os.getenv('SESSION_GAP_MINUTES') or 30)
# 每日触发时间（北京时间 HH:MM）。定时任务需频繁唤醒（如每 30 分钟），
# 到达该时间后才真正开始阅读，因此可自由调整开始时间。
TRIGGER_TIME = os.getenv('TRIGGER_TIME') or '05:00'
# 触发后随机延迟上限（分钟），避免固定时间打卡被检测
RANDOM_DELAY_MAX = int(os.getenv('RANDOM_DELAY_MAX') or 20)
# “进行中”标记超时分钟数：超过该时长视为上次运行已中断，可被新运行接管
IN_PROGRESS_TIMEOUT_MINUTES = int(os.getenv('IN_PROGRESS_TIMEOUT_MINUTES') or 60)
# 强制运行（手动触发时跳过触发时间检查），取值 1/true/yes 生效
FORCE_RUN = os.getenv('FORCE_RUN', '').lower() in ('1', 'true', 'yes')
# 收藏书籍列表（逗号分隔的 book ID），为空则使用全部 12 本书
FAVORITE_BOOKS = os.getenv('FAVORITE_BOOKS') or ''
# 需要推送时可选，可选pushplus、wxpusher、telegram
PUSH_METHOD = "" or os.getenv('PUSH_METHOD')
# pushplus推送时需填
PUSHPLUS_TOKEN = "" or os.getenv("PUSHPLUS_TOKEN")
# telegram推送时需填
TELEGRAM_BOT_TOKEN = "" or os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = "" or os.getenv("TELEGRAM_CHAT_ID")
# wxpusher推送时需填
WXPUSHER_SPT = "" or os.getenv("WXPUSHER_SPT")
# SeverChan推送时需填
SERVERCHAN_SPT = "" or os.getenv("SERVERCHAN_SPT")


# read接口的bash命令，本地部署时可对应替换headers、cookies
curl_str = os.getenv('WXREAD_CURL_BASH')

# headers、cookies是一个省略模版，本地或者docker部署时对应替换
cookies = {
    'RK': 'oxEY1bTnXf',
    'ptcz': '53e3b35a9486dd63c4d06430b05aa169402117fc407dc5cc9329b41e59f62e2b',
    'pac_uid': '0_e63870bcecc18',
    'iip': '0',
    '_qimei_uuid42': '183070d3135100ee797b08bc922054dc3062834291',
    'wr_avatar': 'https%3A%2F%2Fthirdwx.qlogo.cn%2Fmmopen%2Fvi_32%2FeEOpSbFh2Mb1bUxMW9Y3FRPfXwWvOLaNlsjWIkcKeeNg6vlVS5kOVuhNKGQ1M8zaggLqMPmpE5qIUdqEXlQgYg%2F132',
    'wr_gender': '0',
}

headers = {
    'accept': 'application/json, text/plain, */*',
    'accept-language': 'zh-CN,zh;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6,ko;q=0.5',
    'baggage': 'sentry-environment=production,sentry-release=dev-1730698697208,sentry-public_key=ed67ed71f7804a038e898ba54bd66e44,sentry-trace_id=1ff5a0725f8841088b42f97109c45862',
    'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0',
}


# 书籍与章节配对（2026-12-05 更新：6 本，均来自实际抓包）
# 每本书使用自己的章节 ID 与位置信息，避免跨书错配
BOOK_CHAPTERS = {
    # 《资治通鉴·横排版（胡三省注）》
    "f093266071965d0df09f8de": [
        {"c": "c81322c012c81e728d9d180", "ci": 2, "co": 1543, "pr": 0,
         "sm": "版权信息书名：资治通鉴·横排版（胡三省注"},
    ],
    # 《诡秘之主》
    "704322a0713e6ca8704cb24": [
        {"c": "c4c329b011c4ca4238a0201", "ci": 1, "co": 0, "pr": 0,
         "sm": "痛！好痛！头好痛！光怪陆离满是低语的梦境"},
    ],
    # 《中华好诗词：唐宋诗词名家精选》（标题按抓包截断）
    "2fe325f0715379612febe6e": [
        {"c": "4c5327a02794c56ff4ce24c", "ci": 2, "co": 529, "pr": 0,
         "sm": "版权信息书名：中华好诗词：唐宋诗词名家精"},
    ],
    # 《名著套装50册》
    "50332a10719bdc6550339ed": [
        {"c": "c81322c012c81e728d9d180", "ci": 2, "co": 1543, "pr": 0,
         "sm": "版权信息书名：名著套装50册作者：[法"},
    ],
    # 《大汉帝国全史（全5册）》
    "98e32f60813ab805dg013978": [
        {"c": "c81322c012c81e728d9d180", "ci": 2, "co": 567, "pr": 0,
         "sm": "版权信息书名：大汉帝国全史（全5册）作者"},
    ],
    # 《中国考古探秘纪实丛书》（标题按抓包截断）
    "796324e072740bdb7961943": [
        {"c": "ce7325f0333dce78d1da92b", "ci": 2, "co": 1543, "pr": 0,
         "sm": "版权信息书名：中国考古探秘纪实丛书（全1"},
    ],
}

_ALL_BOOKS = list(BOOK_CHAPTERS.keys())

if FAVORITE_BOOKS:
    favorite_ids = [b.strip() for b in FAVORITE_BOOKS.split(',') if b.strip()]
    if favorite_ids:
        book = favorite_ids
    else:
        book = _ALL_BOOKS
else:
    book = _ALL_BOOKS

# 全部章节 ID（仅当 FAVORITE_BOOKS 指定了未配对的书籍时用于兜底）
chapter = [ch["c"] for chapters in BOOK_CHAPTERS.values() for ch in chapters]

"""
建议保留区域|基础模板（书籍/章节/位置信息会在阅读循环中按 BOOK_CHAPTERS 随机覆盖）
"""
data = {
    "appId": "wb182564874663h1027615565",
    "b": "f093266071965d0df09f8de",
    "c": "c81322c012c81e728d9d180",
    "ci": 2,
    "co": 1543,
    "sm": "版权信息书名：资治通鉴·横排版（胡三省注",
    "pr": 0,
    "rt": 15,
    "ts": 1796460367000,
    "rn": 466,
    "sg": "2b2ec618394b99deea35104168b86381da9f8946d4bc234e062fa320155409fb",
    "ct": 1796460367,
    "ps": "799327107ab52e52g013113",
    "pc": "f7a32fb07ab52e54g014a1f",
    "s": "37edccb0"
}


def convert(curl_command):
    """提取bash接口中的headers与cookies
    支持 -H 'Cookie: xxx' 和 -b 'xxx' 两种方式的cookie提取
    """
    # 提取 headers
    headers_temp = {}
    for match in re.findall(r"-H '([^:]+): ([^']+)'", curl_command):
        headers_temp[match[0]] = match[1]

    # 提取 cookies
    cookies = {}
    
    # 从 -H 'Cookie: xxx' 提取
    cookie_header = next((v for k, v in headers_temp.items() 
                         if k.lower() == 'cookie'), '')
    
    # 从 -b 'xxx' 提取
    cookie_b = re.search(r"-b '([^']+)'", curl_command)
    cookie_string = cookie_b.group(1) if cookie_b else cookie_header
    
    # 解析 cookie 字符串
    if cookie_string:
        for cookie in cookie_string.split('; '):
            if '=' in cookie:
                key, value = cookie.split('=', 1)
                cookies[key.strip()] = value.strip()
    
    # 移除 headers 中的 Cookie/cookie
    headers = {k: v for k, v in headers_temp.items() 
              if k.lower() != 'cookie'}

    return headers, cookies


headers, cookies = convert(curl_str) if curl_str else (headers, cookies)
