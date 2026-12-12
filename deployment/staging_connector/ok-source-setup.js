chrome.runtime.sendMessage({action:'ok-show-enrollment-key'}).then(response => {
  document.getElementById('public-key').textContent = response?.key || 'Key unavailable';
}).catch(() => { document.getElementById('public-key').textContent = 'Connector unavailable'; });
