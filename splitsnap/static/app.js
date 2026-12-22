document.documentElement.classList.add('js');
const splitType = document.querySelector('#split-type');
function updateShares() {
  if (!splitType) return;
  document.querySelectorAll('.participant').forEach(row => {
    const label = row.querySelector('.share');
    const selected = row.querySelector('[type=checkbox]').checked;
    label.hidden = splitType.value !== 'custom' || !selected;
    label.querySelector('input').required = !label.hidden;
  });
}
if (splitType) {
  splitType.addEventListener('change', updateShares);
  document.querySelectorAll('[name=participants]').forEach(input => input.addEventListener('change', updateShares));
  updateShares();
}
document.querySelectorAll('[data-confirm]').forEach(button => {
  button.addEventListener('click', event => {
    if (!window.confirm(button.dataset.confirm)) event.preventDefault();
  });
});
const transfer = document.querySelector('#transfer');
if (transfer) {
  transfer.addEventListener('change', () => {
    document.querySelector('#payment-amount').value = transfer.selectedOptions[0].dataset.amount;
  });
}

// The invitation token sits after "#", which browsers never send to the server.
const inviteForm = document.querySelector('[data-invite-form]');
function submitInvite() {
  if (!inviteForm || location.hash.length < 2) return;
  inviteForm.elements.token.value = location.hash.slice(1);
  history.replaceState(null, '', location.pathname);
  inviteForm.requestSubmit();
}
window.addEventListener('hashchange', submitInvite);
submitInvite();

// Without JavaScript or clipboard access the link can still be selected by hand.
document.querySelectorAll('[data-copy]').forEach(button => {
  if (!navigator.clipboard) return;
  button.hidden = false;
  button.addEventListener('click', () => {
    navigator.clipboard.writeText(document.querySelector(button.dataset.copy).value)
      .then(() => { button.textContent = 'Copied'; })
      .catch(() => { button.textContent = 'Copy failed: select the link'; });
  });
});
