import { api } from './api.js';
import { can, state } from './state.js';
import { closeModal, el, field, input, openModal, toast } from './ui.js';

const ROLES = [['admin', 'Administrador'], ['editor', 'Editor'], ['reader', 'Lector']];

function loginForm({ title, submitLabel, onSubmit, hint }) {
  const username = input('', { placeholder: 'usuario', autocomplete: 'username' });
  const password = input('', { type: 'password', placeholder: 'contraseña', autocomplete: 'current-password' });
  const submit = async () => {
    try {
      await onSubmit(username.value.trim(), password.value);
    } catch (error) {
      toast(error.message, true);
    }
  };
  const body = el('div', {}, [
    field('Usuario', username),
    field('Contraseña', password),
    hint && el('p', { class: 'sub', text: hint }),
  ]);
  body.addEventListener('keydown', (event) => { if (event.key === 'Enter') submit(); });
  openModal(title, body, [el('button', { class: 'button', text: submitLabel, onclick: submit })]);
  username.focus();
}

/** Blocking login screen: no library data is requested until it succeeds. */
export function requireLogin(onSuccess) {
  loginForm({
    title: 'Iniciar sesión',
    submitLabel: 'Entrar',
    onSubmit: async (username, password) => {
      state.user = await api.login(username, password);
      closeModal();
      await onSuccess();
    },
  });
}

/** First run with no accounts yet: whoever sets up the server becomes the admin. */
export function firstAdminSetup(onSuccess) {
  loginForm({
    title: 'Crear administrador',
    submitLabel: 'Crear cuenta',
    hint: 'Este servidor aún no tiene usuarios. La primera cuenta será el administrador y a partir de ahí se pedirá iniciar sesión.',
    onSubmit: async (username, password) => {
      await api.createUser({ username, password, role: 'admin' });
      state.authEnabled = true;
      state.user = await api.login(username, password);
      closeModal();
      await onSuccess();
    },
  });
}

export async function initSession() {
  const session = await api.me();
  state.authEnabled = session.auth_enabled;
  state.user = session.user;
  return session;
}

export function openUsersDialog() {
  if (!can.admin()) return;
  const list = el('div', { class: 'user-list' });
  const username = input('', { placeholder: 'usuario' });
  const password = input('', { type: 'password', placeholder: 'contraseña' });
  const role = el('select', {}, ROLES.map(([value, label]) => el('option', { value, text: label })));

  const refresh = async () => {
    const users = await api.users();
    list.innerHTML = '';
    users.forEach((user) => {
      const roleSelect = el('select', {
        onchange: async (event) => {
          try {
            await api.updateUser(user.id, { role: event.target.value });
            toast(`Rol de ${user.username} actualizado`);
          } catch (error) {
            toast(error.message, true);
            refresh();
          }
        },
      }, ROLES.map(([value, label]) => el('option', { value, text: label, selected: user.role === value })));
      list.appendChild(el('div', { class: 'user-row' }, [
        el('span', { text: user.username }),
        roleSelect,
        el('button', {
          class: 'button secondary',
          text: 'Contraseña',
          onclick: async () => {
            const value = window.prompt(`Nueva contraseña para ${user.username}`);
            if (!value) return;
            await api.updateUser(user.id, { password: value });
            toast('Contraseña actualizada');
          },
        }),
        el('button', {
          class: 'button danger',
          text: 'Eliminar',
          onclick: async () => {
            try {
              await api.deleteUser(user.id);
              await refresh();
            } catch (error) {
              toast(error.message, true);
            }
          },
        }),
      ]));
    });
  };

  openModal('Usuarios', el('div', {}, [
    list,
    el('h3', { text: 'Nuevo usuario' }),
    el('div', { class: 'form-grid' }, [field('Usuario', username), field('Contraseña', password), field('Rol', role)]),
    el('button', {
      class: 'button',
      text: 'Crear',
      onclick: async () => {
        try {
          await api.createUser({ username: username.value.trim(), password: password.value, role: role.value });
          username.value = '';
          password.value = '';
          await refresh();
        } catch (error) {
          toast(error.message, true);
        }
      },
    }),
  ]), [el('button', { class: 'button secondary', text: 'Cerrar', onclick: closeModal })]);
  refresh();
}
