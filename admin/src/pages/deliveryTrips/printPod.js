import template from './pod-form.html?raw';

export function printDeliveryPod(values) {
  const sheet = new DOMParser().parseFromString(template, 'text/html');
  sheet.querySelectorAll('[data-value]').forEach((field) => {
    field.textContent = values[field.dataset.value] ?? '';
  });
  if (values.time) sheet.querySelector('[data-time-label]').textContent = 'Ngày giờ ghi nhận';
  if (values.reason) {
    sheet.querySelector('[data-value="reason"]').hidden = false;
    sheet.querySelectorAll('[data-empty-line]').forEach((line) => line.remove());
  }

  document.getElementById('delivery-pod-print-frame')?.remove();
  const frame = document.createElement('iframe');
  frame.id = 'delivery-pod-print-frame';
  frame.title = sheet.title;
  frame.setAttribute('aria-hidden', 'true');
  frame.tabIndex = -1;
  frame.style.cssText = 'position: fixed; width: 0; height: 0; border: 0;';
  frame.onload = () => {
    const printWindow = frame.contentWindow;
    printWindow.addEventListener('afterprint', () => frame.remove(), { once: true });
    printWindow.print();
  };
  frame.srcdoc = `<!doctype html>${sheet.documentElement.outerHTML}`;
  document.body.appendChild(frame);
}
