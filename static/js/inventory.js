document.querySelectorAll('[data-confirm]').forEach(button => button.addEventListener('click', event => {
  if (!confirmAction(button.dataset.confirm)) event.preventDefault();
}));
