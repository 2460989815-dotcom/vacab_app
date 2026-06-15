"""Flask 主程序:背单词应用
- 搜索:直接走有道云 API
- 生词本:支持创建多个、命名,加入单词时把有道云返回的完整信息保存到 MySQL
- 背诵:艾宾浩斯简化版间隔重复 (SM-2 lite)
"""
from datetime import datetime, date
from flask import Flask, render_template, request, jsonify
import db
import dictionary
import srs

app = Flask(__name__)


# ============== 页面 ==============

@app.route('/')
def index():
    return render_template('index.html')


@app.route('/notebooks')
def notebooks_page():
    return render_template('notebooks.html')


@app.route('/review')
def review_page():
    return render_template('review.html')


@app.route('/calendar')
def calendar_page():
    return render_template('calendar.html')


@app.route('/stats')
def stats_page():
    return render_template('stats.html')


# ============== 单词搜索 ==============

@app.route('/api/search')
def api_search():
    word = request.args.get('word', '').strip()
    if not word:
        return jsonify({'success': False, 'message': '请输入单词'})
    result = dictionary.search_word(word)
    if not result:
        return jsonify({'success': False, 'message': f'有道云未找到「{word}」的释义'})
    return jsonify({'success': True, 'data': result})


@app.route('/api/suggest')
def api_suggest():
    word = request.args.get('word', '').strip()
    if not word:
        return jsonify({'success': True, 'data': []})
    return jsonify({'success': True, 'data': dictionary.suggest(word)})


# ============== 生词本管理 ==============

@app.route('/api/notebooks', methods=['GET'])
def api_list_notebooks():
    rows = db.query_all(
        """SELECT n.id, n.name, n.description, n.daily_new, n.daily_review, n.created_at,
                  (SELECT COUNT(*) FROM notebook_words w WHERE w.notebook_id=n.id) AS word_count,
                  (SELECT COUNT(*) FROM notebook_words w WHERE w.notebook_id=n.id AND w.status='MASTERED') AS mastered_count,
                  (SELECT COUNT(*) FROM notebook_words w WHERE w.notebook_id=n.id AND w.status='NEW') AS new_count,
                  (SELECT COUNT(*) FROM notebook_words w WHERE w.notebook_id=n.id AND w.status IN ('LEARNING','REVIEW') AND (w.next_review_at IS NULL OR w.next_review_at<=NOW())) AS due_count
           FROM notebooks n ORDER BY n.id ASC"""
    )
    return jsonify({'success': True, 'data': rows})


@app.route('/api/notebooks', methods=['POST'])
def api_create_notebook():
    data = request.get_json() or {}
    name = (data.get('name') or '').strip()
    desc = (data.get('description') or '').strip()
    if not name:
        return jsonify({'success': False, 'message': '生词本名称不能为空'})
    existed = db.query_one("SELECT id FROM notebooks WHERE name=%s", (name,))
    if existed:
        return jsonify({'success': False, 'message': '该名称已存在'})
    new_id = db.execute(
        "INSERT INTO notebooks (name, description) VALUES (%s, %s)",
        (name, desc)
    )
    return jsonify({'success': True, 'data': {'id': new_id, 'name': name, 'description': desc}})


@app.route('/api/notebooks/<int:nid>', methods=['PUT'])
def api_update_notebook(nid):
    """支持修改名称、描述、每日新词上限、每日复习上限"""
    data = request.get_json() or {}
    nb = db.query_one("SELECT * FROM notebooks WHERE id=%s", (nid,))
    if not nb:
        return jsonify({'success': False, 'message': '生词本不存在'})
    name = (data.get('name') or nb['name']).strip()
    desc = (data.get('description') if data.get('description') is not None else nb['description']) or ''
    daily_new = int(data.get('daily_new') if data.get('daily_new') is not None else nb['daily_new'])
    daily_review = int(data.get('daily_review') if data.get('daily_review') is not None else nb['daily_review'])
    daily_new = max(0, min(500, daily_new))
    daily_review = max(0, min(2000, daily_review))
    db.execute(
        "UPDATE notebooks SET name=%s, description=%s, daily_new=%s, daily_review=%s WHERE id=%s",
        (name, desc, daily_new, daily_review, nid)
    )
    return jsonify({'success': True})


@app.route('/api/notebooks/<int:nid>', methods=['DELETE'])
def api_delete_notebook(nid):
    db.execute("DELETE FROM notebooks WHERE id=%s", (nid,))
    return jsonify({'success': True})


# ============== 单词条目管理 ==============

@app.route('/api/notebooks/<int:nid>/words', methods=['GET'])
def api_list_words(nid):
    rows = db.query_all(
        """SELECT id, word, phonetic, uk_phonetic, us_phonetic, meaning, example, context, note,
                  status, proficiency, review_count, correct_count, wrong_count, consecutive_correct,
                  next_review_at, last_review_at, mastered, added_at
           FROM notebook_words WHERE notebook_id=%s
           ORDER BY added_at DESC""",
        (nid,)
    )
    return jsonify({'success': True, 'data': rows})


@app.route('/api/notebooks/<int:nid>/words', methods=['POST'])
def api_add_word(nid):
    data = request.get_json() or {}
    word = (data.get('word') or '').strip()
    context = (data.get('context') or '').strip() or None
    note = (data.get('note') or '').strip() or None
    if not word:
        return jsonify({'success': False, 'message': '缺少 word 参数'})

    nb = db.query_one("SELECT id FROM notebooks WHERE id=%s", (nid,))
    if not nb:
        return jsonify({'success': False, 'message': '生词本不存在'})

    dup = db.query_one(
        "SELECT id FROM notebook_words WHERE notebook_id=%s AND word=%s",
        (nid, word.lower())
    )
    if dup:
        # 已存在但允许追加 context / note
        if context or note:
            db.execute(
                """UPDATE notebook_words
                   SET context = CASE WHEN %s IS NULL THEN context ELSE %s END,
                       note    = CASE WHEN %s IS NULL THEN note    ELSE %s END
                   WHERE id=%s""",
                (context, context, note, note, dup['id'])
            )
            return jsonify({'success': True, 'data': {'id': dup['id'], 'word': word, 'updated': True}, 'message': '该单词已在,已追加上下文/笔记'})
        return jsonify({'success': False, 'message': '该单词已在此生词本中'})

    info = dictionary.search_word(word)
    if not info:
        return jsonify({'success': False, 'message': '有道云未找到该单词,无法加入'})

    new_id = db.execute(
        """INSERT INTO notebook_words
              (notebook_id, word, phonetic, uk_phonetic, us_phonetic, meaning, example, context, note, status, proficiency)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'NEW', 0)""",
        (nid, info['word'].lower(), info['phonetic'], info['uk_phonetic'],
         info['us_phonetic'], info['meaning'], info['example'], context, note)
    )
    return jsonify({'success': True, 'data': {'id': new_id, **info, 'context': context, 'note': note}})


@app.route('/api/notebooks/<int:nid>/words/batch', methods=['POST'])
def api_batch_add(nid):
    """批量加入: body { words: ['apple','banana',...], context?: '原文上下文(可选,所有词共用)' }"""
    data = request.get_json() or {}
    words = data.get('words') or []
    context = (data.get('context') or '').strip() or None
    if not isinstance(words, list) or not words:
        return jsonify({'success': False, 'message': '请提供单词列表'})
    nb = db.query_one("SELECT id FROM notebooks WHERE id=%s", (nid,))
    if not nb:
        return jsonify({'success': False, 'message': '生词本不存在'})
    added, skipped, failed = [], [], []
    for raw in words:
        w = (raw or '').strip().lower()
        if not w: continue
        dup = db.query_one("SELECT id FROM notebook_words WHERE notebook_id=%s AND word=%s", (nid, w))
        if dup:
            skipped.append(w); continue
        info = dictionary.search_word(w)
        if not info:
            failed.append(w); continue
        db.execute(
            """INSERT INTO notebook_words
                  (notebook_id, word, phonetic, uk_phonetic, us_phonetic, meaning, example, context, status, proficiency)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'NEW', 0)""",
            (nid, info['word'].lower(), info['phonetic'], info['uk_phonetic'],
             info['us_phonetic'], info['meaning'], info['example'], context)
        )
        added.append(w)
    return jsonify({'success': True, 'data': {
        'added': added, 'skipped': skipped, 'failed': failed,
        'summary': f'成功 {len(added)} · 重复 {len(skipped)} · 失败 {len(failed)}'
    }})


@app.route('/api/words/<int:wid>', methods=['DELETE'])
def api_delete_word(wid):
    db.execute("DELETE FROM notebook_words WHERE id=%s", (wid,))
    return jsonify({'success': True})


@app.route('/api/words/<int:wid>', methods=['PUT'])
def api_update_word(wid):
    """修改单词的 context / note(可选 reset 重置背诵进度)"""
    data = request.get_json() or {}
    fields, params = [], []
    if 'context' in data:
        fields.append('context=%s'); params.append((data.get('context') or '').strip() or None)
    if 'note' in data:
        fields.append('note=%s'); params.append((data.get('note') or '').strip() or None)
    if data.get('reset'):
        fields += ['status=%s', 'proficiency=%s', 'consecutive_correct=%s',
                   'review_count=%s', 'correct_count=%s', 'wrong_count=%s',
                   'next_review_at=%s', 'mastered=%s']
        params += ['NEW', 0, 0, 0, 0, 0, None, 0]
    if not fields:
        return jsonify({'success': False, 'message': '没有要更新的字段'})
    params.append(wid)
    db.execute(f"UPDATE notebook_words SET {', '.join(fields)} WHERE id=%s", tuple(params))
    return jsonify({'success': True})


# ============== 背诵核心 ==============

@app.route('/api/notebooks/<int:nid>/hard')
def api_hard_words(nid):
    """困难词专项: 错误次数最多 / 熟练度最低,且未掌握的词"""
    limit = int(request.args.get('limit', 30))
    rows = db.query_all(
        """SELECT id, word, phonetic, uk_phonetic, us_phonetic, meaning, example, context, note,
                  status, proficiency, review_count, correct_count, wrong_count, consecutive_correct
           FROM notebook_words
           WHERE notebook_id=%s AND status <> 'MASTERED'
           ORDER BY wrong_count DESC, proficiency ASC, review_count DESC
           LIMIT %s""",
        (nid, limit)
    )
    return jsonify({'success': True, 'data': rows})


@app.route('/api/notebooks/<int:nid>/cram')
def api_cram(nid):
    """自由复习(无视计划):随机获取一批正在学习或复习中的词"""
    limit = int(request.args.get('limit', 50))
    rows = db.query_all(
        """SELECT id, word, phonetic, uk_phonetic, us_phonetic, meaning, example, context, note,
                  status, proficiency, review_count, correct_count, wrong_count, consecutive_correct
           FROM notebook_words
           WHERE notebook_id=%s AND status IN ('LEARNING', 'REVIEW')
           ORDER BY RAND()
           LIMIT %s""",
        (nid, limit)
    )
    return jsonify({'success': True, 'data': rows})



@app.route('/api/notebooks/<int:nid>/today')
def api_today(nid):
    """获取今日待背诵任务列表(新词 + 到期复习词),受每日限额限制"""
    nb = db.query_one("SELECT * FROM notebooks WHERE id=%s", (nid,))
    if not nb:
        return jsonify({'success': False, 'message': '生词本不存在'})

    today = date.today()
    log = db.query_one(
        "SELECT * FROM study_logs WHERE notebook_id=%s AND study_date=%s",
        (nid, today)
    ) or {'new_count': 0, 'review_count': 0, 'correct_count': 0, 'wrong_count': 0}

    new_quota = max(0, nb['daily_new'] - log['new_count'])
    review_quota = max(0, nb['daily_review'] - log['review_count'])

    # 待复习:status 不是 NEW/MASTERED 且到期(或未设置时间)
    review_words = db.query_all(
        """SELECT id, word, phonetic, uk_phonetic, us_phonetic, meaning, example, context, note,
                  status, proficiency, review_count, correct_count, wrong_count, consecutive_correct
           FROM notebook_words
           WHERE notebook_id=%s AND status IN ('LEARNING','REVIEW')
                 AND (next_review_at IS NULL OR next_review_at <= NOW())
           ORDER BY next_review_at ASC, id ASC
           LIMIT %s""",
        (nid, review_quota if review_quota > 0 else 0)
    )

    # 新词
    new_words = db.query_all(
        """SELECT id, word, phonetic, uk_phonetic, us_phonetic, meaning, example, context, note,
                  status, proficiency, review_count, correct_count, wrong_count, consecutive_correct
           FROM notebook_words
           WHERE notebook_id=%s AND status='NEW'
           ORDER BY added_at ASC
           LIMIT %s""",
        (nid, new_quota if new_quota > 0 else 0)
    )

    # 总单词与已掌握
    summary = db.query_one(
        """SELECT COUNT(*) AS total,
                  SUM(CASE WHEN status='MASTERED' THEN 1 ELSE 0 END) AS mastered,
                  SUM(CASE WHEN status IN ('LEARNING','REVIEW') THEN 1 ELSE 0 END) AS learning,
                  SUM(CASE WHEN status='NEW' THEN 1 ELSE 0 END) AS new_total
           FROM notebook_words WHERE notebook_id=%s""",
        (nid,)
    ) or {}

    return jsonify({'success': True, 'data': {
        'notebook': {
            'id': nb['id'], 'name': nb['name'],
            'daily_new': nb['daily_new'], 'daily_review': nb['daily_review'],
        },
        'today_log': {
            'new_count': log['new_count'],
            'review_count': log['review_count'],
            'correct_count': log['correct_count'],
            'wrong_count': log['wrong_count'],
        },
        'remaining': {
            'new': len(new_words),
            'review': len(review_words),
        },
        'summary': summary,
        'new_words': new_words,
        'review_words': review_words,
    }})


@app.route('/api/words/<int:wid>/study', methods=['POST'])
def api_submit_study(wid):
    """提交一次背诵反馈
    body: { action: 'know' | 'vague' | 'unknown' }
    返回 should_repeat: 当 action=unknown 时为 True,前端应将该词重新加回当前队列
    """
    data = request.get_json() or {}
    action = data.get('action')
    if action not in ('know', 'vague', 'unknown'):
        return jsonify({'success': False, 'message': 'action 必须是 know / vague / unknown'})

    w = db.query_one("SELECT * FROM notebook_words WHERE id=%s", (wid,))
    if not w:
        return jsonify({'success': False, 'message': '单词不存在'})

    was_new = (w['status'] == 'NEW')
    prev_cc = w.get('consecutive_correct') or 0
    new_p, new_status, next_at, new_cc = srs.calc_next(
        w['proficiency'] or 0, action, prev_cc
    )
    mastered = 1 if new_status == 'MASTERED' else 0

    correct_inc = 1 if action == 'know' else 0
    wrong_inc = 1 if action == 'unknown' else 0

    db.execute(
        """UPDATE notebook_words
              SET status=%s, proficiency=%s, mastered=%s,
                  review_count=review_count+1,
                  correct_count=correct_count+%s,
                  wrong_count=wrong_count+%s,
                  consecutive_correct=%s,
                  next_review_at=%s,
                  last_review_at=NOW()
            WHERE id=%s""",
        (new_status, new_p, mastered, correct_inc, wrong_inc, new_cc, next_at, wid)
    )

    today = date.today()
    db.execute(
        """INSERT INTO study_logs (notebook_id, study_date, new_count, review_count, correct_count, wrong_count)
           VALUES (%s, %s, %s, 1, %s, %s)
           ON DUPLICATE KEY UPDATE
              new_count = new_count + VALUES(new_count),
              review_count = review_count + 1,
              correct_count = correct_count + VALUES(correct_count),
              wrong_count = wrong_count + VALUES(wrong_count)""",
        (w['notebook_id'], today, 1 if was_new else 0, correct_inc, wrong_inc)
    )

    return jsonify({'success': True, 'data': {
        'proficiency': new_p,
        'consecutive_correct': new_cc,
        'required_correct': srs.REQUIRED_CORRECT,
        'status': new_status,
        'mastered': bool(mastered),
        'should_repeat': action == 'unknown',
        'next_review_at': next_at.strftime('%Y-%m-%d %H:%M:%S'),
        'proficiency_label': srs.proficiency_label(new_p),
    }})


# ============== 统计 ==============

@app.route('/api/notebooks/<int:nid>/stats')
def api_stats(nid):
    """近 7 天学习日志"""
    rows = db.query_all(
        """SELECT study_date, new_count, review_count, correct_count, wrong_count
           FROM study_logs WHERE notebook_id=%s
           ORDER BY study_date DESC LIMIT 7""",
        (nid,)
    )
    return jsonify({'success': True, 'data': rows})


@app.route('/api/notebooks/<int:nid>/calendar')
def api_calendar(nid):
    """打卡日历: 返回最近 N 天(默认 90 天)的每日学习记录,用于前端绘制打卡热力图。
       nid=0 表示汇总所有生词本。
    """
    days = int(request.args.get('days', 90))
    days = max(7, min(365, days))
    if nid == 0:
        rows = db.query_all(
            """SELECT study_date,
                      SUM(new_count) AS new_count,
                      SUM(review_count) AS review_count,
                      SUM(correct_count) AS correct_count,
                      SUM(wrong_count) AS wrong_count
               FROM study_logs
               WHERE study_date >= DATE_SUB(CURDATE(), INTERVAL %s DAY)
               GROUP BY study_date
               ORDER BY study_date ASC""",
            (days,)
        )
    else:
        rows = db.query_all(
            """SELECT study_date, new_count, review_count, correct_count, wrong_count
               FROM study_logs
               WHERE notebook_id=%s AND study_date >= DATE_SUB(CURDATE(), INTERVAL %s DAY)
               ORDER BY study_date ASC""",
            (nid, days)
        )
    out = []
    for r in rows:
        d = r['study_date']
        out.append({
            'date': d.strftime('%Y-%m-%d') if hasattr(d, 'strftime') else str(d),
            'new_count': int(r['new_count'] or 0),
            'review_count': int(r['review_count'] or 0),
            'correct_count': int(r['correct_count'] or 0),
            'wrong_count': int(r['wrong_count'] or 0),
        })

    today = date.today()
    log_set = {row['date'] for row in out}
    streak = 0
    cur = today
    while cur.strftime('%Y-%m-%d') in log_set:
        streak += 1
        cur = cur.fromordinal(cur.toordinal() - 1)

    total_days = len(log_set)
    total_words = sum(r['new_count'] for r in out)
    total_reviews = sum(r['review_count'] for r in out)
    return jsonify({'success': True, 'data': {
        'days': out,
        'streak': streak,
        'total_days': total_days,
        'range_days': days,
        'total_new': total_words,
        'total_reviews': total_reviews,
    }})


# ============== 数据可视化 ==============

def _stats_where(nid):
    """nid=0 表示全部生词本"""
    if nid == 0:
        return '', ()
    return ' AND notebook_id=%s', (nid,)


@app.route('/api/visual/overview')
def api_visual_overview():
    """总览数字: 总词数 / 已掌握 / 学习中 / 新词 / 平均熟练度 / 累计答对答错 / 连续打卡"""
    nid = int(request.args.get('notebook_id', 0))
    where, params = _stats_where(nid)
    base_sql = f"SELECT 1=1 {where}"  # 占位

    if nid == 0:
        sums = db.query_one(
            """SELECT COUNT(*) AS total,
                      SUM(status='MASTERED') AS mastered,
                      SUM(status='REVIEW') AS in_review,
                      SUM(status='LEARNING') AS learning,
                      SUM(status='NEW') AS new_words,
                      ROUND(AVG(proficiency), 2) AS avg_prof,
                      SUM(correct_count) AS correct_total,
                      SUM(wrong_count) AS wrong_total,
                      SUM(review_count) AS review_total
               FROM notebook_words"""
        )
        nb_count = db.query_one("SELECT COUNT(*) AS c FROM notebooks")['c']
    else:
        sums = db.query_one(
            """SELECT COUNT(*) AS total,
                      SUM(status='MASTERED') AS mastered,
                      SUM(status='REVIEW') AS in_review,
                      SUM(status='LEARNING') AS learning,
                      SUM(status='NEW') AS new_words,
                      ROUND(AVG(proficiency), 2) AS avg_prof,
                      SUM(correct_count) AS correct_total,
                      SUM(wrong_count) AS wrong_total,
                      SUM(review_count) AS review_total
               FROM notebook_words WHERE notebook_id=%s""",
            (nid,)
        )
        nb_count = 1

    total = int(sums['total'] or 0)
    mastered = int(sums['mastered'] or 0)
    correct_total = int(sums['correct_total'] or 0)
    wrong_total = int(sums['wrong_total'] or 0)

    accuracy = round(correct_total * 100 / max(1, correct_total + wrong_total), 1)
    mastery_rate = round(mastered * 100 / max(1, total), 1)

    # 连续打卡
    if nid == 0:
        cal_rows = db.query_all(
            """SELECT study_date FROM study_logs
               WHERE study_date >= DATE_SUB(CURDATE(), INTERVAL 365 DAY)
               GROUP BY study_date ORDER BY study_date DESC"""
        )
    else:
        cal_rows = db.query_all(
            """SELECT study_date FROM study_logs
               WHERE notebook_id=%s AND study_date >= DATE_SUB(CURDATE(), INTERVAL 365 DAY)
               ORDER BY study_date DESC""",
            (nid,)
        )
    log_set = set()
    for r in cal_rows:
        d = r['study_date']
        log_set.add(d.strftime('%Y-%m-%d') if hasattr(d, 'strftime') else str(d))

    today = date.today()
    streak = 0
    cur = today
    while cur.strftime('%Y-%m-%d') in log_set:
        streak += 1
        cur = cur.fromordinal(cur.toordinal() - 1)

    return jsonify({'success': True, 'data': {
        'notebook_count': int(nb_count),
        'total': total,
        'mastered': mastered,
        'in_review': int(sums['in_review'] or 0),
        'learning': int(sums['learning'] or 0),
        'new_words': int(sums['new_words'] or 0),
        'avg_proficiency': float(sums['avg_prof'] or 0),
        'correct_total': correct_total,
        'wrong_total': wrong_total,
        'review_total': int(sums['review_total'] or 0),
        'accuracy': accuracy,
        'mastery_rate': mastery_rate,
        'streak': streak,
        'active_days': len(log_set),
    }})


@app.route('/api/visual/status')
def api_visual_status():
    """单词状态分布(用于环形图)"""
    nid = int(request.args.get('notebook_id', 0))
    if nid == 0:
        rows = db.query_all(
            """SELECT status, COUNT(*) AS c FROM notebook_words GROUP BY status"""
        )
    else:
        rows = db.query_all(
            """SELECT status, COUNT(*) AS c FROM notebook_words
               WHERE notebook_id=%s GROUP BY status""",
            (nid,)
        )
    label_map = {'NEW': '新词', 'LEARNING': '学习中', 'REVIEW': '复习中', 'MASTERED': '已掌握'}
    counts = {k: 0 for k in label_map}
    for r in rows:
        counts[r['status']] = int(r['c'])
    return jsonify({'success': True, 'data': {
        'labels': [label_map[k] for k in ['NEW', 'LEARNING', 'REVIEW', 'MASTERED']],
        'values': [counts[k] for k in ['NEW', 'LEARNING', 'REVIEW', 'MASTERED']],
    }})


@app.route('/api/visual/proficiency')
def api_visual_proficiency():
    """熟练度分布(0-5 柱状图)"""
    nid = int(request.args.get('notebook_id', 0))
    if nid == 0:
        rows = db.query_all(
            """SELECT proficiency, COUNT(*) AS c FROM notebook_words GROUP BY proficiency"""
        )
    else:
        rows = db.query_all(
            """SELECT proficiency, COUNT(*) AS c FROM notebook_words
               WHERE notebook_id=%s GROUP BY proficiency""",
            (nid,)
        )
    counts = {i: 0 for i in range(6)}
    for r in rows:
        p = int(r['proficiency'] or 0)
        if 0 <= p <= 5:
            counts[p] = int(r['c'])
    labels = ['0 ☆☆☆☆☆', '1 ★', '2 ★★', '3 ★★★', '4 ★★★★', '5 ★★★★★']
    return jsonify({'success': True, 'data': {
        'labels': labels,
        'values': [counts[i] for i in range(6)],
    }})


@app.route('/api/visual/trend')
def api_visual_trend():
    """每日学习趋势(折线 + 柱状混合)"""
    nid = int(request.args.get('notebook_id', 0))
    days = int(request.args.get('days', 30))
    days = max(7, min(180, days))

    if nid == 0:
        rows = db.query_all(
            """SELECT study_date,
                      SUM(new_count) AS new_count,
                      SUM(review_count) AS review_count,
                      SUM(correct_count) AS correct_count,
                      SUM(wrong_count) AS wrong_count
               FROM study_logs
               WHERE study_date >= DATE_SUB(CURDATE(), INTERVAL %s DAY)
               GROUP BY study_date
               ORDER BY study_date ASC""",
            (days,)
        )
    else:
        rows = db.query_all(
            """SELECT study_date, new_count, review_count, correct_count, wrong_count
               FROM study_logs
               WHERE notebook_id=%s AND study_date >= DATE_SUB(CURDATE(), INTERVAL %s DAY)
               ORDER BY study_date ASC""",
            (nid, days)
        )

    log_map = {}
    for r in rows:
        d = r['study_date']
        key = d.strftime('%Y-%m-%d') if hasattr(d, 'strftime') else str(d)
        log_map[key] = r

    today = date.today()
    labels, new_arr, review_arr, accuracy_arr = [], [], [], []
    for i in range(days - 1, -1, -1):
        d = date.fromordinal(today.toordinal() - i)
        key = d.strftime('%Y-%m-%d')
        labels.append(d.strftime('%m-%d'))
        r = log_map.get(key)
        if r:
            nc = int(r['new_count'] or 0)
            rc = int(r['review_count'] or 0)
            cc = int(r['correct_count'] or 0)
            wc = int(r['wrong_count'] or 0)
            new_arr.append(nc)
            review_arr.append(rc)
            accuracy_arr.append(round(cc * 100 / max(1, cc + wc), 1))
        else:
            new_arr.append(0)
            review_arr.append(0)
            accuracy_arr.append(None)

    return jsonify({'success': True, 'data': {
        'labels': labels,
        'new_count': new_arr,
        'review_count': review_arr,
        'accuracy': accuracy_arr,
    }})


@app.route('/api/visual/hardest')
def api_visual_hardest():
    """最难记的 Top N(错误次数最多)"""
    nid = int(request.args.get('notebook_id', 0))
    limit = int(request.args.get('limit', 10))
    if nid == 0:
        rows = db.query_all(
            """SELECT w.id, w.word, w.wrong_count, w.correct_count, w.proficiency,
                      w.review_count, w.status, n.name AS notebook_name
               FROM notebook_words w
               LEFT JOIN notebooks n ON n.id=w.notebook_id
               WHERE w.wrong_count > 0
               ORDER BY w.wrong_count DESC, w.proficiency ASC
               LIMIT %s""",
            (limit,)
        )
    else:
        rows = db.query_all(
            """SELECT w.id, w.word, w.wrong_count, w.correct_count, w.proficiency,
                      w.review_count, w.status, n.name AS notebook_name
               FROM notebook_words w
               LEFT JOIN notebooks n ON n.id=w.notebook_id
               WHERE w.notebook_id=%s AND w.wrong_count > 0
               ORDER BY w.wrong_count DESC, w.proficiency ASC
               LIMIT %s""",
            (nid, limit)
        )
    return jsonify({'success': True, 'data': rows})


@app.route('/api/visual/notebooks_compare')
def api_visual_notebooks_compare():
    """多个生词本对比: 总数 / 掌握数 / 平均熟练度 / 正确率"""
    rows = db.query_all(
        """SELECT n.id, n.name,
                  COUNT(w.id) AS total,
                  SUM(w.status='MASTERED') AS mastered,
                  ROUND(AVG(w.proficiency), 2) AS avg_prof,
                  SUM(w.correct_count) AS correct_total,
                  SUM(w.wrong_count) AS wrong_total
           FROM notebooks n
           LEFT JOIN notebook_words w ON w.notebook_id=n.id
           GROUP BY n.id, n.name
           ORDER BY n.id ASC"""
    )
    out = []
    for r in rows:
        total = int(r['total'] or 0)
        mastered = int(r['mastered'] or 0)
        correct = int(r['correct_total'] or 0)
        wrong = int(r['wrong_total'] or 0)
        out.append({
            'id': r['id'],
            'name': r['name'],
            'total': total,
            'mastered': mastered,
            'avg_proficiency': float(r['avg_prof'] or 0),
            'mastery_rate': round(mastered * 100 / max(1, total), 1),
            'accuracy': round(correct * 100 / max(1, correct + wrong), 1),
            'correct': correct,
            'wrong': wrong,
        })
    return jsonify({'success': True, 'data': out})


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)