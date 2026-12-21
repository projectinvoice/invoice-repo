/* Enregistrement du service worker + bouton "Installer l'application". */
(function () {
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(function () {});
    });
  }

  var standalone = window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true;
  if (standalone) return;                                  // déjà installée : rien à proposer

  var deferred = null;
  window.addEventListener('beforeinstallprompt', function (e) {
    e.preventDefault();
    deferred = e;
    try { if (localStorage.getItem('mb_install_dismissed') === '1') return; } catch (err) {}
    showButton();
  });
  window.addEventListener('appinstalled', function () { hideButton(); deferred = null; });

  var box;
  function showButton() {
    if (box || !document.body) { if (!box) document.addEventListener('DOMContentLoaded', showButton); return; }
    box = document.createElement('div');
    box.style.cssText = 'position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:99999;' +
      'display:flex;align-items:center;gap:8px;background:#08244B;color:#fff;padding:8px 8px 8px 16px;' +
      'border-radius:999px;box-shadow:0 6px 20px rgba(0,0,0,.25);font:600 14px system-ui,sans-serif;';
    var install = document.createElement('button');
    install.textContent = "Installer l'application";
    install.style.cssText = 'background:#F26722;color:#fff;border:0;border-radius:999px;padding:9px 16px;font:inherit;cursor:pointer';
    var close = document.createElement('button');
    close.textContent = '✕';
    close.setAttribute('aria-label', 'Fermer');
    close.style.cssText = 'background:transparent;color:#fff;border:0;padding:6px 10px;font:inherit;cursor:pointer;opacity:.8';
    install.onclick = function () {
      if (!deferred) return;
      deferred.prompt();
      deferred.userChoice.then(function () { deferred = null; hideButton(); });
    };
    close.onclick = function () {
      try { localStorage.setItem('mb_install_dismissed', '1'); } catch (err) {}
      hideButton();
    };
    box.appendChild(install); box.appendChild(close);
    document.body.appendChild(box);
  }
  function hideButton() { if (box && box.parentNode) box.parentNode.removeChild(box); box = null; }
})();
