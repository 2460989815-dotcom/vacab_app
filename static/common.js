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
