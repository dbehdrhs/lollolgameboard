// 판정 도구 브라우저 점검(시험용 판정 폴더에서만 실행). 결과는 상태 값과 화면 캡처.
(async () => {
  const out = {bundles: {}};
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const frame = document.createElement('iframe'); frame.style.cssText = 'width:1400px;height:900px'; document.body.append(frame);
  async function open(bundle) {
    frame.src = `/analysis/judge/?bundle=${bundle}`;   // 설명서에 안내하는 실제 주소
    await new Promise(r => frame.onload = r);
    const w = frame.contentWindow;
    for (let i = 0; i < 200; i++) { const S = w.judgeTool; if (S && S.items && S.shown === S.items.items[S.idx].frame_index) break; await sleep(50); }
    return w;
  }
  const key = (w, k, opts = {}) => w.document.body.dispatchEvent(new w.KeyboardEvent('keydown', {key: k, bubbles: true, ...opts}));
  async function waitFrame(w) { for (let i = 0; i < 100; i++) { if (w.judgeTool.shown === w.judgeTool.frame) return; await sleep(30); } }
  for (const b of ['A', 'B', 'C']) {
    const w = await open(b), S = w.judgeTool, it = S.items.items[S.idx];
    const text = JSON.stringify(S.items);
    out.bundles[b] = {items: S.items.items.length, first_item: it.id, frame: S.frame, ptsOk: S.ptsOk,
      hiddenMetaAbsent: !/score|flag|selection_source|torso|rules/.test(text), question: w.document.getElementById('question').textContent,
      choices: [...w.document.querySelectorAll('#choices button')].map(x => x.textContent), status: w.document.getElementById('status').textContent};
    const shot = w.document.getElementById('frame').toDataURL('image/jpeg', .8); out.bundles[b].shot = shot.slice(shot.indexOf(',') + 1);
    if (b === 'A') {
      key(w, 'ArrowRight'); await waitFrame(w); out.bundles[b].afterRight = {frame: S.frame, ptsOk: S.ptsOk};
      for (let i = 0; i < 7; i++) { key(w, 'ArrowRight', {shiftKey: true}); await waitFrame(w); }
      out.bundles[b].clampedFrame = S.frame; out.bundles[b].base = it.frame_index;
      key(w, 'Home'); await waitFrame(w);
      key(w, '1'); await sleep(50); key(w, 'q'); await sleep(800);
      out.bundles[b].judgment = S.doc.judgments[it.id]; out.bundles[b].statusAfterJudge = w.document.getElementById('status').textContent;
      const back = await (await fetch('/api/judgments?bundle=A')).json();
      out.bundles[b].serverDoc = back.doc && {annotator_kind: back.doc.annotator_kind, human_verified: back.doc.human_verified, judged: Object.keys(back.doc.judgments).length, item: back.doc.judgments[it.id]};
      // 메모 입력 중 키는 가로채지 않는다
      const note = w.document.getElementById('note'); note.focus(); note.dispatchEvent(new w.KeyboardEvent('keydown', {key: '2', bubbles: true}));
      out.bundles[b].choiceAfterTypingInNote = S.doc.judgments[it.id]?.choice ?? null;
      // 새로고침 후 이어 하기
      const w2 = await open('A'); out.bundles[b].afterReload = {judged: Object.keys(w2.judgeTool.doc.judgments).length, nextIdx: w2.judgeTool.idx, firstIdxWas: S.idx};
    }
    if (b === 'C') {
      const btn = w.document.getElementById('toggleBoxes');
      key(w, 'b'); out.bundles[b].boxesAfterB = S.boxes; out.bundles[b].toggleLabel = btn.textContent;
      const s3 = w.document.getElementById('frame').toDataURL('image/jpeg', .8); out.bundles[b].shotNoBoxes = s3.slice(s3.indexOf(',') + 1);
      btn.click(); out.bundles[b].boxesAfterButton = S.boxes;
      out.bundles[b].stateNoteOptional = w.document.getElementById('stateBox').textContent.includes('선택 사항');
    }
    if (b === 'B') {
      w.document.getElementById('jumpBefore').click(); await waitFrame(w); out.bundles[b].before = {frame: S.frame, want: it.before.frame_index, ptsOk: S.ptsOk};
      const s2 = w.document.getElementById('frame').toDataURL('image/jpeg', .8); out.bundles[b].shotBefore = s2.slice(s2.indexOf(',') + 1);
    }
  }
  return out;
})()
