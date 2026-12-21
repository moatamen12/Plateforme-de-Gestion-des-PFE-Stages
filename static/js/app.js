// Scripts communs de PFE-Connect (JavaScript vanilla).
window.PFE = window.PFE || {};

/** Jeton CSRF pour les appels fetch() vers les endpoints JSON de Django. */
window.PFE.csrfToken = function () {
  const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
};
