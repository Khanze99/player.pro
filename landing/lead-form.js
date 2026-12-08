/* Отправка без сборки и внешних зависимостей. Контакты не сохраняем в браузере. */
(() => {
  'use strict';
  const form = document.getElementById('lead-form');
  if (!form) return;
  const button = document.getElementById('lead-submit');
  const status = document.getElementById('lead-status');
  let pending = false;
  let submissionId = null;

  function show(message, error) {
    status.textContent = message;
    status.hidden = false;
    status.classList.toggle('is-error', error);
    status.setAttribute('role', error ? 'alert' : 'status');
    status.focus();
  }

  function newId() {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (pending || !form.reportValidity()) return;
    const value = (name) => form.elements.namedItem(name).value.trim();
    if (!value('name') || !value('contact')) {
      show('Укажите имя и email или телефон для обратной связи.', true);
      return;
    }
    submissionId = submissionId || newId();
    const body = {
      submission_id: submissionId, name: value('name'), organization: value('organization'),
      contact: value('contact'), role: value('role'), message: value('message'),
      consent: form.elements.namedItem('consent').checked,
      consent_version: 'lead-2026-12-08', website: value('website'),
    };
    pending = true;
    const controls = form.querySelectorAll('input, select, textarea, button');
    controls.forEach((control) => { control.disabled = true; });
    form.setAttribute('aria-busy', 'true');
    button.textContent = 'Отправляем…';
    status.hidden = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 12000);
    try {
      const response = await fetch(form.getAttribute('action'), {
        method: 'POST', credentials: 'omit', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body), signal: controller.signal,
      });
      const result = await response.json().catch(() => null);
      if (!response.ok) {
        const messages = {
          409: 'Эта заявка уже сохранена. Для новой заявки обновите страницу.',
          422: 'Проверьте имя, корректность email или телефона и согласие на обработку данных.',
          429: 'Слишком много попыток. Пожалуйста, попробуйте позже.',
        };
        show(messages[response.status] || 'Не удалось сохранить заявку. Повторите отправку чуть позже.', true);
        return;
      }
      if (!result || result.accepted !== true || typeof result.id !== 'string') {
        show('Не удалось подтвердить сохранение заявки. Попробуйте отправить ещё раз.', true);
        return;
      }
      submissionId = null;
      form.reset();
      show('Заявка принята. Свяжемся по указанному контакту и подготовим демо-доступ.', false);
    } catch {
      show('Нет ответа от сервера. Проверьте соединение и повторите отправку — повторная попытка не создаст дубль.', true);
    } finally {
      clearTimeout(timeout);
      pending = false;
      controls.forEach((control) => { control.disabled = false; });
      form.setAttribute('aria-busy', 'false');
      button.textContent = 'Отправить заявку';
    }
  });
})();
