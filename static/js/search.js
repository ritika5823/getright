document.querySelectorAll('[data-search-clear]').forEach(button => button.addEventListener('click', () => {
  const form = button.closest('form');
  form?.querySelectorAll('input,select').forEach(field => field.value = '');
  form?.submit();
}));
