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
        """SELECT id, word, phonetic, uk_phonetic, us_phonetic, meaning, example,
                  status, proficiency, review_count, correct_count, wrong_count,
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
        return jsonify({'success': False, 'message': '该单词已在此生词本中'})

    info = dictionary.search_word(word)
    if not info:
        return jsonify({'success': False, 'message': '有道云未找到该单词,无法加入'})

    new_id = db.execute(
        """INSERT INTO notebook_words
              (notebook_id, word, phonetic, uk_phonetic, us_phonetic, meaning, example, status, proficiency)
           VALUES (%s, %s, %s, %s, %s, %s, %s, 'NEW', 0)""",
        (nid, info['word'].lower(), info['phonetic'], info['uk_phonetic'],
         info['us_phonetic'], info['meaning'], info['example'])
    )
    return jsonify({'success': True, 'data': {'id': new_id, **info}})


@app.route('/api/words/<int:wid>', methods=['DELETE'])
def api_delete_word(wid):
    db.execute("DELETE FROM notebook_words WHERE id=%s", (wid,))
    return jsonify({'success': True})


# ============== 背诵核心 ==============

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
        """SELECT id, word, phonetic, uk_phonetic, us_phonetic, meaning, example,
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
        """SELECT id, word, phonetic, uk_phonetic, us_phonetic, meaning, example,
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


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
