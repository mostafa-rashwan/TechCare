// Shows the price of what is chosen: ticked services, or medicines with a number.
const priced = document.querySelectorAll('[data-price]');
const output = document.getElementById('total');

function showTotal() {
  let total = 0;
  for (const input of priced) {
    const count = input.type === 'checkbox' ? Number(input.checked) : Number(input.value);
    total += Number(input.dataset.price) * count;
  }
  output.value = total.toFixed(2);
}

document.addEventListener('input', showTotal);
showTotal();
