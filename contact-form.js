// お問い合わせフォーム。script.js（動きの演出）が止まっても送信できるよう、単独で動かす。
// お礼画面へ進むのは、受付が「メールを送れた」と返したときだけ。
(() => {
    const form = document.querySelector('.js-contact-form');
    if (!form || !window.fetch) return;
    const button = form.querySelector('.submit-btn');
    const label = button.querySelector('.btn-text');
    const alertBox = form.querySelector('.form-alert');
    const idleText = label.textContent;
    const PHONE = '<a href="tel:0562513167">0562-51-3167</a>';
    const KEPT = '入力した内容はこの画面に残っています。';
    const ALERTS = {
        429: ['短い時間に送信が重なったため、受け付けできませんでした。', KEPT + '1分ほどたってから、もう一度送信してください。'],
        503: ['ただいま、フォームでの受付を止めています。', 'お手数ですが、お電話でご連絡ください。<br>' + PHONE],
        422: ['送信を受け付けできませんでした。', KEPT + 'お手数ですが、お電話でご連絡ください。<br>' + PHONE],
        400: ['入力内容を確認できませんでした。', KEPT + '内容を見直してもう一度送信していただくか、お電話でご連絡ください。<br>' + PHONE],
        other: ['送信の完了を確認できませんでした。', KEPT + '時間をおいてもう一度送信していただくか、お電話でご連絡ください。<br>' + PHONE]
    };
    const EMAIL = /^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/;
    const RULES = {
        name: (v) => !v ? 'お名前を入力してください。' : v.length > 100 ? 'お名前は100字以内で入力してください。' : '',
        company: (v) => v.length > 200 ? '会社名は200字以内で入力してください。' : '',
        email: (v) => !v ? 'メールアドレスを入力してください。' : v.length > 254 || !EMAIL.test(v) ? 'メールアドレスの形が正しくないようです。もう一度ご確認ください。' : '',
        category: (v) => !v ? 'お問い合わせ種別を選んでください。' : '',
        message: (v) => !v ? 'お問い合わせ内容を入力してください。' : v.length > 5000 ? 'お問い合わせ内容は5000字以内で入力してください。' : ''
    };
    let sending = false;

    const valueOf = (key) => {
        // 表計算などから貼り付けたときの見えない文字で受付に断られないよう、受付と同じ形にそろえる
        const raw = form.elements[key].value.replace(/\r\n?|[\u000b\u000c\u2028\u2029]/g, '\n').replace(/[\u0000-\u0008\u000e-\u001f\u007f]/g, '');
        const value = (key === 'message' ? raw : raw.replace(/[\t\n]+/g, ' ')).trim();
        return key === 'email' ? value.normalize('NFKC') : value;
    };
    const check = (key) => {
        const field = form.elements[key];
        const error = document.getElementById(key + '-error');
        const text = RULES[key](valueOf(key));
        error.textContent = text;
        error.hidden = !text;
        if (text) {
            field.setAttribute('aria-invalid', 'true');
            field.setAttribute('aria-describedby', error.id);
        } else {
            field.removeAttribute('aria-invalid');
            field.removeAttribute('aria-describedby');
        }
        return !text;
    };
    const setSending = (on) => {
        sending = on;
        label.textContent = on ? '送信しています…' : idleText;
        if (on) button.setAttribute('aria-disabled', 'true');
        else button.removeAttribute('aria-disabled');
    };
    const hideAlert = () => { alertBox.hidden = true; alertBox.textContent = ''; };
    const showAlert = (status) => {
        const [title, body] = ALERTS[status] || ALERTS.other;
        alertBox.hidden = false;
        alertBox.innerHTML = '<strong>' + title + '</strong>' + body;
        alertBox.scrollIntoView({ block: 'center' });
    };

    form.noValidate = true; // JSが動かないときはブラウザ標準の確認が働く
    Object.keys(RULES).forEach((key) => {
        ['input', 'change'].forEach((type) => form.elements[key].addEventListener(type, () => {
            if (form.elements[key].hasAttribute('aria-invalid')) check(key);
        }));
    });
    // 「戻る」で戻ったときだけ解除する（最初の読み込み完了でも起きるため、送信中に解除しない）
    window.addEventListener('pageshow', (event) => { if (event.persisted) setSending(false); });

    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (sending) return;
        hideAlert();
        const wrong = Object.keys(RULES).filter((key) => !check(key));
        if (wrong.length) { form.elements[wrong[0]].focus(); return; }

        const data = { company_url: form.elements.company_url.value };
        Object.keys(RULES).forEach((key) => { data[key] = valueOf(key); });
        setSending(true);
        const abort = new AbortController();
        const timer = setTimeout(() => abort.abort(), 20000);
        let status = 0;
        try {
            const response = await fetch(form.action, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data), signal: abort.signal });
            status = response.status;
            if (response.ok && (await response.json()).success === true) {
                window.location.href = form.dataset.thanks;
                return;
            }
        } catch (error) { /* 通信の失敗。下で案内する */ }
        finally { clearTimeout(timer); }
        setSending(false);
        showAlert([403, 405, 415].includes(status) ? 422 : status);
    });
})();
