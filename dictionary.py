"""词典服务:直接连接有道云 API 获取单词释义,不走本地缓存"""
import requests
from functools import lru_cache


YOUDAO_API = 'https://dict.youdao.com/jsonapi'
YOUDAO_SUGGEST = 'https://dict.youdao.com/suggest'


def suggest(word: str, limit: int = 8):
    """搜索建议,返回 [{ entry, explain }, ...]"""
    word = (word or '').strip()
    if not word:
        return []
    try:
        params = {'q': word, 'le': 'en', 'num': limit, 'doctype': 'json'}
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                          '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Referer': 'https://dict.youdao.com/'
        }
        resp = requests.get(YOUDAO_SUGGEST, params=params, headers=headers, timeout=5)
        if resp.status_code != 200:
            return []
        data = resp.json()
        entries = data.get('data', {}).get('entries', []) or []
        return [
            {
                'entry': e.get('entry') or '',
                'explain': (e.get('explain') or '').replace('\n', ' / ')
            }
            for e in entries if e.get('entry')
        ][:limit]
    except Exception as e:
        print('[dictionary] suggest error:', e)
        return []


def search_word(word: str):
    """搜索单词,直接请求有道云,返回:
        { word, phonetic, meaning, example, uk_phonetic, us_phonetic, translations }
       未找到返回 None
    """
    word = (word or '').strip()
    if not word:
        return None
    return _fetch_from_youdao(word)


@lru_cache(maxsize=500)
def _fetch_from_youdao(word: str):
    try:
        params = {'q': word, 'doctype': 'json', 'jsonversion': '2'}
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                          '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Referer': 'https://dict.youdao.com/'
        }
        resp = requests.get(YOUDAO_API, params=params, headers=headers, timeout=8)
        if resp.status_code != 200:
            return None
        data = resp.json()

        result = {
            'word': word.lower(),
            'phonetic': '',
            'uk_phonetic': '',
            'us_phonetic': '',
            'meaning': '',
            'example': '',
            'translations': [],
        }

        # 音标
        simple = data.get('simple', {})
        words_arr = simple.get('word', [])
        if words_arr:
            w0 = words_arr[0]
            uk = w0.get('ukphone') or ''
            us = w0.get('usphone') or ''
            result['uk_phonetic'] = f'/{uk}/' if uk else ''
            result['us_phonetic'] = f'/{us}/' if us else ''
            base = us or uk or w0.get('phone') or ''
            if base:
                result['phonetic'] = f'/{base}/'
            # 词条本身可能带正确大小写
            if w0.get('return-phrase'):
                result['word'] = w0['return-phrase']

        # 中文释义(英汉词典 ec)
        meaning_lines = []
        translations = []
        ec = data.get('ec', {})
        ec_word = ec.get('word', [])
        if ec_word:
            trs = ec_word[0].get('trs', [])
            for tr in trs:
                inner = tr.get('tr', [])
                for t in inner:
                    l = t.get('l', {})
                    parts = l.get('i', [])
                    if parts:
                        line = ' '.join(parts) if isinstance(parts, list) else str(parts)
                        meaning_lines.append(line)
                        translations.append(line)

        # 中英文同义/兜底:web_trans
        if not meaning_lines:
            web = data.get('web_trans', {}).get('web-translation', [])
            if web:
                trans_list = web[0].get('trans', [])
                vs = [t.get('value', '') for t in trans_list if t.get('value')]
                if vs:
                    meaning_lines.extend(vs)
                    translations.extend(vs)

        # 再兜底:fanyi
        if not meaning_lines:
            fanyi = data.get('fanyi', {})
            tran = fanyi.get('tran') if isinstance(fanyi, dict) else None
            if tran:
                meaning_lines.append(tran)
                translations.append(tran)

        result['meaning'] = '\n'.join(meaning_lines).strip()
        result['translations'] = translations

        if not result['meaning']:
            return None

        # 双语例句
        blng = data.get('blng_sents_part', {}).get('sentence-pair', [])
        if blng:
            sp = blng[0]
            en = sp.get('sentence', '') or ''
            cn = sp.get('sentence-translation', '') or ''
            result['example'] = (en + '\n' + cn).strip()

        return result
    except Exception as e:
        print('[dictionary] fetch error:', e)
        return None
