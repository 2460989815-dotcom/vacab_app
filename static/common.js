// 公共工具
// type: 'success' | 'error' | 'info'
function showToast(msg, type = 'info', duration = 2000) {
    let t = document.getElementById('toast');
    if (!t) {
        t = document.createElement('div');
        t.id = 'toast';
        document.body.appendChild(t);
    }
    t.textContent = msg;
    t.classList.remove('toast-success', 'toast-error', 'toast-info');
    t.classList.add('toast-' + type);
    t.style.display = 'block';
    clearTimeout(t._timer);
    t._timer = setTimeout(() => { t.style.display = 'none'; }, duration);
}

async function api(url, options = {}) {
    const opts = Object.assign({ headers: { 'Content-Type': 'application/json' } }, options);
    const resp = await fetch(url, opts);
    return await resp.json();
}

async function fetchNotebooks() {
    const r = await api('/api/notebooks');
    return r.success ? r.data : [];
}

// TTS 朗读 (浏览器原生 SpeechSynthesis)
function speak(text, lang = 'en-US') {
    if (!window.speechSynthesis) { showToast('当前浏览器不支持朗读', 'error'); return; }
    try {
        window.speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(text);
        u.lang = lang;
        u.rate = 0.95;
        // 优先选英语女声
        const voices = window.speechSynthesis.getVoices();
        const enVoice = voices.find(v => /en[-_]?us/i.test(v.lang)) ||
                        voices.find(v => v.lang.toLowerCase().startsWith('en'));
        if (enVoice) u.voice = enVoice;
        window.speechSynthesis.speak(u);
    } catch (e) { console.warn('speak err', e); }
}

// 渲染一个 🔊 按钮
function speakBtn(word, size = '') {
    const w = (word || '').replace(/'/g, '&#39;');
    return `<button class="speak-btn ${size}" type="button" onclick="event.stopPropagation();speak('${w}')" title="朗读">🔊</button>`;
}

// 预热语音合成引擎,解决首次播放延迟问题
function warmupSpeechEngine() {
    if (!window.speechSynthesis) return;
    // 如果声音已经加载,则无需操作
    if (window.speechSynthesis.getVoices().length > 0) {
        // console.log('Speech engine already warm.');
        return;
    }
    // 监听声音列表加载完成事件
    window.speechSynthesis.onvoiceschanged = () => {
        // console.log('Speech engine warmed up by onvoiceschanged.');
    };
    // 在某些浏览器(如 Chrome)上,需要首次 speak 才能触发 onvoiceschanged
    // 播放一个无声、空内容的 utterance 来“唤醒”引擎
    const u = new SpeechSynthesisUtterance('');
    u.volume = 0;
    u.rate = 10; // 快速播放
    window.speechSynthesis.speak(u);
}

// 页面加载完成后尽快执行预热
document.addEventListener('DOMContentLoaded', warmupSpeechEngine);
