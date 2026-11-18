// 2번 방식 spike 결과 요약(node): 확인 페이지가 저장한 결과 JSON(dump)을 읽어 문서용 표 수치를 다시 계산한다.
// 사용: node analysis/yt-sync/report.mjs <결과.json> [고정 오프셋 초]
import {readFileSync} from 'node:fs';
import * as ST from './stats.mjs';
import {PLAN_SEEKS} from './plan.mjs';

const d = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const fixed = process.argv[3] != null ? Number(process.argv[3]) : null;
const rows = d.caps.map(r => ({...r}));
const corr = ST.captureCorrect(rows);
const sum = ST.summarize(rows, {offset: fixed});
const out = {offset: sum.offset, fixedOffset: fixed, baseFrames: sum.baseFrames, captureCorrection: corr, phases: sum.phases,
  settle: ST.settle(rows, d.events, sum.offset, PLAN_SEEKS), buffering: ST.bufferingMs(d.events),
  update: Object.fromEntries([...new Set(d.samples.map(s => s.phase))].map(p => [p, ST.updateStats(d.samples.filter(s => s.phase === p))]))};
console.log(JSON.stringify(out, null, 1));
