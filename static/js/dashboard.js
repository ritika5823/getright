const dataElement = document.getElementById('dashboard-data');
if (dataElement) {
  const data = JSON.parse(dataElement.textContent);
  const sections = [
    ['categories', 'Inventory by category'],
    ['priorities', 'Requests by priority'],
    ['statuses', 'Request status'],
    ['monthly', 'Monthly request trend'],
  ];
  const host = document.querySelector('.columns');
  if (host) {
    const panel = document.createElement('section');
    panel.className = 'panel';
    panel.innerHTML = '<h2>Live database charts</h2>' + sections.map(([key, title]) => {
      const chart = data[key] || { labels: [], values: [] };
      const max = Math.max(...chart.values, 1);
      const bars = chart.labels.map((label, index) => `<div style="display:grid;grid-template-columns:120px 1fr 24px;gap:8px;align-items:center;margin:7px 0;font-size:12px"><span>${label}</span><span style="height:8px;background:#edf2f6;border-radius:4px"><span style="display:block;width:${chart.values[index] / max * 100}%;height:8px;background:#1677ff;border-radius:4px"></span></span><strong>${chart.values[index]}</strong></div>`).join('');
      return `<h3>${title}</h3>${bars || '<p class="muted">No data</p>'}`;
    }).join('');
    host.append(panel);
  }
}
