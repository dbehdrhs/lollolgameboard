// 속도·이동거리 옵션(기본 꺼짐)을 실제 앱에서 확인한다(임시 프로필).
(async () => {
  const ARG = __CHECK_ARG__;
  const $ = id => document.getElementById(id), v = $('video'), out = {width: innerWidth};
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const wait = async (p, label, n = 400) => { for (let i = 0; i < n; i++) { if (p()) return true; await sleep(30); } throw Error('timeout ' + label); };
  await wait(() => v.readyState >= 2 && v.duration > 0, 'video');
  if ($('view-3d').getAttribute('aria-pressed') === 'true') { $('view-2d').click(); await sleep(200); }
  out.defaultOff = !$('field-speed').checked && $('speed-panel').hidden;
  const seek = async t => { $('time-input').value = t; $('seek').click(); await wait(() => !v.seeking && Math.abs(v.currentTime - t) < .06, 'seek ' + t); };
  await seek(ARG.t); await sleep(300);
  if (!($('field-enabled')?.checked ?? true)) $('field-enabled').click();
  await wait(() => $('pitch').classList.contains('field-on'), 'field on', 400).catch(() => {});
  $('field-speed').click();
  await wait(() => $('speed-panel').querySelector('table'), 'speed table', 400).catch(() => {});
  await seek(ARG.t + 0.04); await sleep(500);
  const titles = [...document.querySelectorAll('.field-marker.person')].map(e => e.title);
  out.markers = titles.length; out.withSpeed = titles.filter(t => /속도 약/.test(t)).length;
  out.sampleTitle = titles.find(t => /속도 약/.test(t)) || titles[0] || null;
  out.panelHead = $('speed-panel').querySelector('strong')?.textContent; out.rows = $('speed-panel').querySelectorAll('tr').length;
  out.heads = [...$('speed-panel').querySelectorAll('thead')].map(h => h.textContent);
  const det = $('speed-panel').querySelector('details.speed-max'); out.maxCollapsed = !!det && !det.open;
  out.farTitle = titles.find(t => /먼 쪽: 속도 생략/.test(t)) || null; out.farWithNumber = titles.filter(t => /먼 쪽/.test(t) && /km\/h/.test(t)).length;
  $('speed-panel').scrollIntoView({block: 'center'});
  return out;
})()
