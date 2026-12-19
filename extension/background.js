/* Opens the side panel, and asks the local server each minute for price alerts that fired. */
const SERVER = 'http://127.0.0.1:8765';

chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});

function startAlarm() {
  chrome.alarms.create('alerts', { periodInMinutes: 1 });
}
chrome.runtime.onInstalled.addListener(startAlarm);
chrome.runtime.onStartup.addListener(startAlarm);

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name !== 'alerts') return;
  let fired = [];
  try {
    const response = await fetch(SERVER + '/alerts');
    if (response.ok) fired = (await response.json()).fired || [];
  } catch (e) {
    return; // the server is off: nothing to show
  }
  for (const a of fired) {
    chrome.notifications.create('alert-' + a.id, {
      type: 'basic',
      iconUrl: 'icons/128.png',
      title: 'Stock Sidekick price alert',
      message: String(a.ticker) + ' crossed ' + String(a.direction) + ' ' + String(a.level) + ' (now ' + String(a.price) + ')'
    });
  }
});
