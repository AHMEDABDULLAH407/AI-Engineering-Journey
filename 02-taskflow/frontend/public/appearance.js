(() => {
  try {
    const settings = JSON.parse(localStorage.getItem('taskflow.appearance.v1') || '{}');
    document.documentElement.dataset.mode = ['light', 'dark', 'system'].includes(settings.mode) ? settings.mode : 'system';
    document.documentElement.dataset.accent = ['purple', 'indigo', 'teal', 'green', 'rose', 'amber'].includes(settings.accent) ? settings.accent : 'purple';
  } catch {
    document.documentElement.dataset.mode = 'system';
  }
})();
