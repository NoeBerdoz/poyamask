// The light and dark switch. A classic script in <head>, loaded before the body: it applies the
// saved choice before the first paint, so the page never flashes the other theme. It is a file
// and not an inline script because the page's CSP allows only scripts from its own origin.
// Until the first click the page follows the system setting (app.css, prefers-color-scheme).
(() => {
  const KEY = 'poyamask-theme';
  const root = document.documentElement;
  const systemDark = matchMedia('(prefers-color-scheme: dark)');
  let saved = null;
  try { saved = localStorage.getItem(KEY); } catch { /* storage blocked: follow the system */ }
  if (saved === 'light' || saved === 'dark') root.dataset.theme = saved;

  const isDark = () => (root.dataset.theme ? root.dataset.theme === 'dark' : systemDark.matches);

  document.addEventListener('DOMContentLoaded', () => {
    const button = document.getElementById('theme');
    if (!button) return;
    const show = () => {
      const dark = isDark();
      button.setAttribute('aria-pressed', String(dark));
      button.title = dark ? 'Switch to the light theme' : 'Switch to the dark theme';
    };
    show();
    systemDark.addEventListener('change', show);
    button.addEventListener('click', () => {
      const next = isDark() ? 'light' : 'dark';
      root.dataset.theme = next;
      try { localStorage.setItem(KEY, next); } catch { /* the choice lasts until the page closes */ }
      show();
    });
  });
})();
