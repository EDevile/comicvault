export function el(tag, attributes = {}, children = []) {
  const node = document.createElement(tag);
  Object.entries(attributes).forEach(([key, value]) => {
    if (key === 'class') node.className = value;
    else if (key === 'html') node.innerHTML = value;
    else if (key === 'text') node.textContent = value;
    else if (key === 'dataset') Object.assign(node.dataset, value);
    else if (key.startsWith('on') && typeof value === 'function') node.addEventListener(key.slice(2), value);
    else if (value !== null && value !== undefined && value !== false) node.setAttribute(key, value === true ? '' : value);
  });
  (Array.isArray(children) ? children : [children]).forEach((child) => {
    if (child === null || child === undefined || child === false) return;
    node.appendChild(typeof child === 'string' ? document.createTextNode(child) : child);
  });
  return node;
}

let toastTimer = null;
export function toast(message, isError = false) {
  const node = document.getElementById('toast');
  node.textContent = message;
  node.style.borderColor = isError ? 'var(--danger)' : 'var(--border)';
  node.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.classList.add('hidden'), 3200);
}

export function openModal(title, content, actions = []) {
  const host = document.getElementById('modal');
  const box = el('div', { class: 'modal-box' }, [
    el('h2', { text: title }),
    content,
    el('div', { class: 'button-row' }, actions),
  ]);
  host.innerHTML = '';
  host.appendChild(box);
  host.classList.remove('hidden');
  host.onclick = (event) => { if (event.target === host) closeModal(); };
  return box;
}

export function closeModal() {
  const host = document.getElementById('modal');
  host.classList.add('hidden');
  host.innerHTML = '';
}

export function field(label, input) {
  return el('div', { class: 'field' }, [el('label', { text: label }), input]);
}

export function input(value, attributes = {}) {
  return el('input', { value: value ?? '', ...attributes });
}

export function checkbox(label, checked, onChange) {
  const box = el('input', { type: 'checkbox', onchange: (event) => onChange(event.target.checked) });
  box.checked = !!checked;
  return el('label', { class: 'chip' }, [box, label]);
}

export function stars(value, onPick) {
  const node = el('div', { class: 'stars' });
  for (let index = 1; index <= 5; index += 1) {
    node.appendChild(el('span', {
      class: index <= (value || 0) ? 'on' : '',
      text: '★',
      onclick: () => onPick(index === value ? 0 : index),
    }));
  }
  return node;
}

export const debounce = (callback, delay = 250) => {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => callback(...args), delay);
  };
};
