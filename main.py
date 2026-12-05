# main.py 主逻辑：包括字段拼接、模拟请求
import json
import os
import subprocess
import sys
import time
import random
import logging
import hashlib
import requests
import urllib.parse
from datetime import date, datetime, timezone, timedelta
from push import push
from log_utils import setup_logging
from config import (data, headers, cookies, READ_NUM, PUSH_METHOD, book, chapter,
                    WEEKLY_TARGET, DAILY_MIN, DAILY_MAX, TRIGGER_TIME,
                    RANDOM_DELAY_MAX, IN_PROGRESS_TIMEOUT_MINUTES, FORCE_RUN,
                    BOOK_CHAPTERS, SESSIONS_PER_DAY, SESSION_MINUTES,
                    SESSION_GAP_MINUTES)


# 加密盐及其它默认值
KEY = "3c5c8717f3daf09iop3423zafeqoi"
READ_URL = "https://weread.qq.com/web/book/read"
RENEW_URL = "https://weread.qq.com/web/login/renewal"
FIX_SYNCKEY_URL = "https://weread.qq.com/web/book/chapterInfos"
COOKIE_DATA_VARIANTS = [{"rq": "%2Fweb%2Fbook%2Fread", "ql": False},{"rq": "%2Fweb%2Fbook%2Fread", "ql": True},{"rq": "%2Fweb%2Fbook%2Fread"},]
IN_PROGRESS_FILE = 'reading_in_progress.json'
SESSION_STATE_FILE = 'session_state.json'


def encode_data(data):
    """数据编码"""
    return '&'.join(f"{k}={urllib.parse.quote(str(data[k]), safe='')}" for k in sorted(data.keys()))


def cal_hash(input_string):
    """计算哈希值"""
    _7032f5 = 0x15051505
    _cc1055 = _7032f5
    length = len(input_string)
    _19094e = length - 1

    while _19094e > 0:
        _7032f5 = 0x7fffffff & (_7032f5 ^ ord(input_string[_19094e]) << (length - _19094e) % 30)
        _cc1055 = 0x7fffffff & (_cc1055 ^ ord(input_string[_19094e - 1]) << _19094e % 30)
        _19094e -= 2

    return hex(_7032f5 + _cc1055)[2:].lower()

def get_wr_skey():
    """刷新cookie密钥"""
    for cookie_data in COOKIE_DATA_VARIANTS:
        try:
            response = requests.post(RENEW_URL,headers=headers,cookies=cookies,data=json.dumps(cookie_data, separators=(',', ':')),timeout=10)
            
            if 'wr_skey' in response.cookies:
                return response.cookies['wr_skey'][:8]
            else:
                continue
        except requests.RequestException as exc:
            logging.warning(f"refresh_cookie 请求失败，payload={cookie_data}，原因：{exc}")
            continue
        
        
    return None

def fix_no_synckey():
    requests.post(FIX_SYNCKEY_URL, headers=headers, cookies=cookies,data=json.dumps({"bookIds":["3300060341"]}, separators=(',', ':')))

refresh_print = setup_logging()

def refresh_cookie():
    logging.info("刷新 cookie")
    new_skey = get_wr_skey()
    if new_skey:
        cookies['wr_skey'] = new_skey
        logging.info(f"密钥刷新成功，新密钥：{new_skey[:2]}***")
        logging.info("重新本次阅读。")
    else:
        ERROR_CODE = "无法获取新密钥或者 WXREAD_CURL_BASH 配置有误，终止运行。"
        logging.error(ERROR_CODE)
        raise Exception(ERROR_CODE)


# ── 触发时间 / 并发保护辅助函数 ──

def parse_trigger_time(value):
    """解析 HH:MM 格式的触发时间，非法值回退到 05:00"""
    try:
        hour, minute = str(value).strip().split(':')[:2]
        hour, minute = int(hour), int(minute)
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return hour, minute
    except (ValueError, AttributeError):
        pass
    logging.warning(f"TRIGGER_TIME={value!r} 格式无效，使用默认 05:00")
    return 5, 0


def should_start_now(now_bj):
    """未到配置的触发时间则返回 False；FORCE_RUN=1 时强制运行"""
    if FORCE_RUN:
        logging.info("FORCE_RUN 已开启，跳过触发时间检查。")
        return True
    hour, minute = parse_trigger_time(TRIGGER_TIME)
    trigger_dt = now_bj.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if now_bj < trigger_dt:
        logging.info(f"未到触发时间（TRIGGER_TIME={TRIGGER_TIME} 北京时间，"
                     f"当前 {now_bj:%H:%M}），本次退出。")
        return False
    return True


def load_in_progress():
    """读取进行中标记"""
    try:
        with open(IN_PROGRESS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def another_run_active(now_bj):
    """当天已有运行实例（且未超时）时返回 True，避免重复阅读"""
    marker = load_in_progress()
    if not marker or marker.get('date') != now_bj.date().isoformat():
        return False
    try:
        started = datetime.fromisoformat(marker['started_at'])
    except (KeyError, ValueError, TypeError):
        return False
    age = now_bj - started
    if age < timedelta(minutes=IN_PROGRESS_TIMEOUT_MINUTES):
        logging.info(f"检测到正在运行的阅读任务（开始于 {marker['started_at']}），本次退出。")
        return True
    logging.warning(f"发现过期任务标记（开始于 {marker['started_at']}，已 {age}），接管本次运行。")
    return False


def mark_in_progress(now_bj):
    """写入进行中标记"""
    with open(IN_PROGRESS_FILE, 'w', encoding='utf-8') as f:
        json.dump({'date': now_bj.date().isoformat(),
                   'started_at': now_bj.isoformat()},
                  f, ensure_ascii=False, indent=2)


def clear_in_progress():
    """删除进行中标记"""
    try:
        os.remove(IN_PROGRESS_FILE)
    except FileNotFoundError:
        pass


# ── 每日多段阅读状态辅助函数 ──

def load_session_state(today_str):
    """读取当日多段阅读进度，跨天自动重置"""
    try:
        with open(SESSION_STATE_FILE, 'r', encoding='utf-8') as f:
            state = json.load(f)
        if state.get('date') == today_str:
            return state
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return {'date': today_str, 'sessions_done': 0, 'last_session_end': None}


def save_session_state(state):
    """写入当日多段阅读进度"""
    with open(SESSION_STATE_FILE, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


# ── 周目标模式辅助函数 ──

def get_today_beijing():
    """返回北京时间（UTC+8）今天的 date 对象"""
    return datetime.now(timezone(timedelta(hours=8))).date()


def get_week_monday(today):
    """返回 today 所在周的周一 date 对象"""
    return today - timedelta(days=today.weekday())


def load_weekly_tracking():
    """读取 weekly_reading.json，不存在或损坏则返回 None"""
    try:
        with open('weekly_reading.json', 'r', encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def save_weekly_tracking(tracking):
    """写入 weekly_reading.json"""
    with open('weekly_reading.json', 'w', encoding='utf-8') as f:
        json.dump(tracking, f, ensure_ascii=False, indent=2)


def calculate_daily_target(tracking, today, weekly_target, min_daily, max_daily):
    """计算今日需要阅读的目标分钟数和对应的 read_num。

    返回 (read_num, target_minutes) 或 (None, None) 表示今日已完成。
    每日目标在 [min_daily, max_daily] 内随机；周目标仅作为兜底约束，
    保证周末前能补足，但每天都至少 min_daily 分钟。
    """
    # 今日已完成？
    if today.isoformat() in tracking.get('days', {}):
        return None, None

    cumulative = sum(d['minutes'] for d in tracking.get('days', {}).values())
    random_target = random.randint(min_daily, max_daily)

    # 本周目标已达标 → 仍保持每日随机目标
    if cumulative >= weekly_target:
        logging.info(f"本周目标 {weekly_target} 分钟已达标（累计 {cumulative} 分钟），"
                     f"今日随机阅读 {random_target} 分钟。")
        target = random_target
    else:
        week_monday = date.fromisoformat(tracking['week_start_monday'])
        day_index = (today - week_monday).days          # 0=周一 … 6=周日
        days_after_today = 6 - day_index                 # 今天之后还剩几天

        if day_index == 6:
            # 周日：兜底，确保达标（但不低于每日下限）
            target = max(min_daily, min(weekly_target - cumulative, max_daily))
        else:
            # 周一到周六：随机目标，但检查后面的日子能不能补回来
            remaining_needed = weekly_target - cumulative - random_target
            if days_after_today > 0 and remaining_needed > days_after_today * max_daily:
                # 后面补不回来，今天多读
                target = max(min_daily, min(weekly_target - cumulative, max_daily))
            else:
                target = random_target

    target = max(target, 0)
    read_num = int(target * 2)  # 每次迭代 0.5 分钟
    return read_num, target


# ── Git 持久化辅助函数 ──

def git_persist():
    """将状态文件提交并推送到远程仓库（跨运行持久化）"""
    try:
        subprocess.run(['git', 'config', 'user.name', 'github-actions[bot]'], check=False)
        subprocess.run(['git', 'config', 'user.email', 'github-actions[bot]@users.noreply.github.com'], check=False)
        # 只添加实际存在的文件，避免 git add 因文件不存在而报错
        for f in ('last_read.txt', 'weekly_reading.json', IN_PROGRESS_FILE,
                  SESSION_STATE_FILE):
            if os.path.exists(f):
                subprocess.run(['git', 'add', f], check=False)
        if not os.path.exists(IN_PROGRESS_FILE):
            # 标记已删除：从暂存区移除（若曾被跟踪）
            subprocess.run(['git', 'rm', '--cached', '--ignore-unmatch', '-q',
                            IN_PROGRESS_FILE], check=False)
        result = subprocess.run(['git', 'diff', '--staged', '--quiet'])
        if result.returncode != 0:
            subprocess.run(['git', 'commit', '-m', 'Update reading progress [skip ci]'], check=False)
            push_result = subprocess.run(['git', 'push'], check=False)
            if push_result.returncode != 0:
                # 远端可能被手动提交推进：先同步再重试一次
                subprocess.run(['git', 'pull', '--rebase', '--autostash'], check=False)
                subprocess.run(['git', 'push'], check=False)
    except FileNotFoundError:
        logging.info("未检测到 git 环境，跳过状态持久化（本地/Docker 部署可忽略）")

# ── 主流程 ──

read_num = 0         # 今日目标阅读次数（异常处理时用于判断进度）
completed_reads = 0  # 已成功完成的阅读次数
beijing_tz = timezone(timedelta(hours=8))
today_str = ''

try:
    now_bj = datetime.now(beijing_tz)
    today_str = now_bj.strftime('%Y-%m-%d')

    # 0. 未到触发时间则不运行（触发时间由 TRIGGER_TIME 配置，北京时间 HH:MM）
    if not should_start_now(now_bj):
        sys.exit(0)
    logging.info(f"配置：TRIGGER_TIME={TRIGGER_TIME}, WEEKLY_TARGET={WEEKLY_TARGET}, "
                 f"SESSIONS_PER_DAY={SESSIONS_PER_DAY}, SESSION_MINUTES={SESSION_MINUTES}, "
                 f"SESSION_GAP_MINUTES={SESSION_GAP_MINUTES}, DAILY_MIN={DAILY_MIN}, "
                 f"DAILY_MAX={DAILY_MAX}, READ_NUM={READ_NUM}")

    # 1. 确定今日阅读目标
    if WEEKLY_TARGET > 0:
        # ── 周目标模式 ──
        tracking = load_weekly_tracking()
        today_date = get_today_beijing()
        week_monday = get_week_monday(today_date)

        if tracking is None or date.fromisoformat(tracking['week_start_monday']) != week_monday:
            tracking = {
                'week_start_monday': week_monday.isoformat(),
                'target_minutes': WEEKLY_TARGET,
                'days': {},
            }
            logging.info(f"新的一周开始，周一日期：{week_monday.isoformat()}，目标：{WEEKLY_TARGET} 分钟")

        read_num, target_minutes = calculate_daily_target(
            tracking, today_date, WEEKLY_TARGET, DAILY_MIN, DAILY_MAX
        )

        if read_num is None:
            logging.info(f"今日（{today_str}）已完成阅读，无需重复执行，退出。")
            sys.exit(0)

        cumulative_before = sum(d['minutes'] for d in tracking.get('days', {}).values())
        logging.info(f"周目标模式：今日目标 {target_minutes} 分钟（{read_num} 次），"
                     f"本周累计 {cumulative_before}/{WEEKLY_TARGET} 分钟")
        skip_reading = False
    else:
        # ── 每日多段阅读模式：每天约 SESSIONS_PER_DAY 次，每次约 SESSION_MINUTES 分钟 ──
        # 今日已全部完成？
        try:
            with open('last_read.txt', 'r') as f:
                if f.read().strip() == today_str:
                    logging.info(f"今日（{today_str}）已完成全部阅读，无需重复执行，退出。")
                    sys.exit(0)
        except FileNotFoundError:
            pass

        session_state = load_session_state(today_str)
        sessions_done = int(session_state.get('sessions_done') or 0)
        if sessions_done >= SESSIONS_PER_DAY:
            logging.info(f"今日已完成 {sessions_done}/{SESSIONS_PER_DAY} 次阅读，退出。")
            sys.exit(0)

        # 与上一次阅读保持最小间隔，让多次阅读自然分散在全天
        last_end = session_state.get('last_session_end')
        if last_end:
            try:
                last_end_dt = datetime.fromisoformat(last_end)
                elapsed_minutes = (now_bj - last_end_dt).total_seconds() / 60
                if elapsed_minutes < SESSION_GAP_MINUTES:
                    logging.info(f"距上次阅读结束仅 {elapsed_minutes:.0f} 分钟"
                                 f"（最小间隔 {SESSION_GAP_MINUTES} 分钟），本次退出。")
                    sys.exit(0)
            except (TypeError, ValueError):
                pass

        # 本次阅读时长随机浮动 ±2 分钟
        session_minutes = random.randint(max(1, SESSION_MINUTES - 2), SESSION_MINUTES + 2)
        read_num = session_minutes * 2
        logging.info(f"今日第 {sessions_done + 1}/{SESSIONS_PER_DAY} 次阅读："
                     f"本次约 {session_minutes} 分钟（{read_num} 次请求）。")

    # 2. 并发保护：同一天只允许一个实例真正开始阅读
    if another_run_active(now_bj):
        sys.exit(0)
    mark_in_progress(now_bj)
    git_persist()  # 先把“进行中”标记推送到远程，供后续触发的运行识别
    if RANDOM_DELAY_MAX > 0:
        delay_seconds = random.randint(0, RANDOM_DELAY_MAX * 60)
        logging.info(f"随机延迟 {delay_seconds // 60} 分 {delay_seconds % 60} 秒后开始阅读...")
        time.sleep(delay_seconds)

    # 3. 执行阅读
    refresh_cookie()
    index = 1
    lastTime = int(time.time()) - 30
    consecutive_failures = 0

    while index <= read_num:
        data.pop('s')
        data['b'] = random.choice(book)
        chapters_for_book = BOOK_CHAPTERS.get(data['b'])
        if chapters_for_book:
            # 每本书使用自己的章节与位置信息，避免跨书错配
            chapter_meta = random.choice(chapters_for_book)
            data['c'] = chapter_meta['c']
            data['ci'] = chapter_meta.get('ci', data['ci'])
            data['co'] = chapter_meta.get('co', data['co'])
            data['pr'] = chapter_meta.get('pr', data['pr'])
            data['sm'] = chapter_meta.get('sm', data['sm'])
        else:
            data['c'] = random.choice(chapter)
        thisTime = int(time.time())
        data['ct'] = thisTime
        data['rt'] = thisTime - lastTime
        data['ts'] = int(thisTime * 1000) + random.randint(0, 1000)
        data['rn'] = random.randint(0, 1000)
        data['sg'] = hashlib.sha256(f"{data['ts']}{data['rn']}{KEY}".encode()).hexdigest()
        data['s'] = cal_hash(encode_data(data))

        refresh_print(f"阅读进度: 第 {index}/{read_num} 次，已完成 {(index - 1) * 0.5:.1f} 分钟")
        logging.debug("data: %s", data)
        try:
            response = requests.post(READ_URL, headers=headers, cookies=cookies,
                                     data=json.dumps(data, separators=(',', ':')), timeout=30)
            resData = response.json()
        except (requests.RequestException, ValueError) as exc:
            consecutive_failures += 1
            logging.warning(f"阅读请求异常（连续失败 {consecutive_failures}/10）：{exc}")
            if consecutive_failures > 10:
                raise Exception(f"连续 {consecutive_failures} 次阅读请求异常，终止运行") from exc
            time.sleep(30)
            continue
        logging.debug("response: %s", resData)

        if 'succ' in resData:
            consecutive_failures = 0
            if 'synckey' in resData:
                lastTime = thisTime
                index += 1
                completed_reads = index - 1
                time.sleep(30)
                refresh_print(f"阅读进度: 第 {min(index, read_num + 1) - 1}/{read_num} 次，"
                             f"已完成 {(index - 1) * 0.5:.1f} 分钟")
            else:
                logging.warning("无 synckey，尝试修复...")
                fix_no_synckey()
        else:
            consecutive_failures += 1
            if consecutive_failures > 10:
                raise Exception(f"连续 {consecutive_failures} 次阅读请求失败，"
                                f"请检查 book ID 是否正确或 cookie 是否已过期")
            logging.warning(f"cookie 已过期，尝试刷新...（连续失败 {consecutive_failures}/10）")
            refresh_cookie()

    logging.info("本次阅读已完成。")
    actual_minutes = (index - 1) * 0.5

    # 3. 持久化状态
    day_finished = False
    if WEEKLY_TARGET > 0:
        tracking['days'][today_date.isoformat()] = {
            'minutes': actual_minutes,
            'read_num': index - 1,
            'completed_at': datetime.now(beijing_tz).isoformat(),
        }
        save_weekly_tracking(tracking)
        cumulative_after = sum(d['minutes'] for d in tracking['days'].values())
        logging.info(f"本周累计：{cumulative_after}/{WEEKLY_TARGET} 分钟")
        with open('last_read.txt', 'w') as f:
            f.write(today_str)
        day_finished = True
    else:
        session_state = load_session_state(today_str)
        session_state['sessions_done'] = int(session_state.get('sessions_done') or 0) + 1
        session_state['last_session_end'] = datetime.now(beijing_tz).isoformat()
        save_session_state(session_state)
        remaining = SESSIONS_PER_DAY - session_state['sessions_done']
        logging.info(f"今日已完成 {session_state['sessions_done']}/{SESSIONS_PER_DAY} 次阅读"
                     f"（本次 {actual_minutes:.0f} 分钟，剩余 {max(remaining, 0)} 次）")
        if remaining <= 0:
            with open('last_read.txt', 'w') as f:
                f.write(today_str)
            day_finished = True

    clear_in_progress()
    git_persist()

    # 4. 全部完成时推送（多段模式中间各次不推送，避免一天 10 条通知）
    if day_finished and PUSH_METHOD not in (None, ''):
        logging.info("开始推送...")
        if WEEKLY_TARGET > 0:
            push_title = f"微信读书 {int(cumulative_after)}/{WEEKLY_TARGET}min"
            push_msg = (f"微信读书自动阅读完成。\n"
                        f"今日阅读：{actual_minutes} 分钟\n"
                        f"本周累计：{cumulative_after}/{WEEKLY_TARGET} 分钟")
        else:
            push_title = f"微信读书今日 {session_state['sessions_done']} 次阅读完成"
            push_msg = (f"微信读书自动阅读今日完成。\n"
                        f"共 {session_state['sessions_done']} 次，每次约 {SESSION_MINUTES} 分钟。")
        push(push_msg, PUSH_METHOD, is_success=True, title=push_title)
    elif not day_finished:
        logging.info("本次阅读完成，未达到每日次数目标，不推送。")
    else:
        logging.info("未配置推送渠道，跳过推送。")
except Exception as e:
    error_msg = f"微信读书自动阅读失败。\n错误信息：{e}"
    logging.error(error_msg)
    # 已完成大部分时，按部分完成计数，避免重复阅读
    if read_num and completed_reads >= read_num * 0.6:
        logging.warning(f"异常前已完成 {completed_reads}/{read_num} 次"
                        f"（{completed_reads * 0.5:.0f} 分钟），按本次已完成记录。")
        try:
            if WEEKLY_TARGET > 0:
                today_date = get_today_beijing()
                tracking = load_weekly_tracking() or {
                    'week_start_monday': get_week_monday(today_date).isoformat(),
                    'target_minutes': WEEKLY_TARGET,
                    'days': {},
                }
                tracking.setdefault('days', {})[today_date.isoformat()] = {
                    'minutes': completed_reads * 0.5,
                    'read_num': completed_reads,
                    'completed_at': datetime.now(beijing_tz).isoformat(),
                    'partial': True,
                }
                save_weekly_tracking(tracking)
                with open('last_read.txt', 'w') as f:
                    f.write(today_str)
            else:
                # 多段模式：按一次阅读计数，下次触发继续后续次数
                session_state = load_session_state(today_str)
                session_state['sessions_done'] = int(session_state.get('sessions_done') or 0) + 1
                session_state['last_session_end'] = datetime.now(beijing_tz).isoformat()
                save_session_state(session_state)
                logging.warning(f"今日已完成 {session_state['sessions_done']}/{SESSIONS_PER_DAY} 次阅读。")
        except Exception as inner_exc:
            logging.error(f"记录部分进度失败：{inner_exc}")
    # 清除进行中标记
    clear_in_progress()
    git_persist()
    if PUSH_METHOD not in (None, ''):
        push(error_msg, PUSH_METHOD, is_success=False)
    raise
