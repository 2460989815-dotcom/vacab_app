"""背诵逻辑:艾宾浩斯简化版间隔重复算法
规则:
- 必须连续答对 2 次才能标记为已掌握 (MASTERED)
- 答错 (unknown) -> 熟练度归零, 连续答对计数清零, 1 分钟后再来
- 模糊 (vague)   -> 熟练度不变, 连续答对计数清零
- 认识 (know)    -> 连续答对计数 +1, 熟练度 +1
"""
from datetime import datetime, timedelta

INTERVAL_MAP = {
    0: 1,
    1: 10,
    2: 60 * 24,
    3: 60 * 24 * 2,
    4: 60 * 24 * 4,
    5: 60 * 24 * 7,
}

MAX_PROFICIENCY = 5
REQUIRED_CORRECT = 2


def calc_next(prev_proficiency: int, action: str, prev_consecutive: int = 0):
    """根据用户反馈计算新的状态。
    返回: (proficiency, status, next_review_at, consecutive_correct)
    """
    p = prev_proficiency or 0
    cc = prev_consecutive or 0

    if action == 'know':
        p = min(MAX_PROFICIENCY, p + 1)
        cc += 1
    elif action == 'vague':
        cc = 0
    elif action == 'unknown':
        p = 0
        cc = 0
    else:
        raise ValueError('invalid action: ' + action)

    minutes = INTERVAL_MAP.get(p, INTERVAL_MAP[MAX_PROFICIENCY])
    if action == 'vague':
        minutes = max(5, minutes // 2)
    elif action == 'unknown':
        minutes = 1

    next_at = datetime.now() + timedelta(minutes=minutes)

    # 必须连续答对 REQUIRED_CORRECT 次,且熟练度达到上限,才视为掌握
    if cc >= REQUIRED_CORRECT and p >= MAX_PROFICIENCY:
        status = 'MASTERED'
    elif p == 0:
        status = 'LEARNING'
    else:
        status = 'REVIEW'

    return p, status, next_at, cc


def proficiency_label(p: int) -> str:
    return ['陌生', '初识', '熟悉', '了解', '掌握', '精通'][min(p, MAX_PROFICIENCY)]
