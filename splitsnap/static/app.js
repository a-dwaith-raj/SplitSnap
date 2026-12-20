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
