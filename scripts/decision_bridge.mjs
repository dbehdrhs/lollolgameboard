// 대시보드 "결정 사항" 기록을 rig 큐 행으로 옮긴다.
// 입력: analysis/work/decisions/inbox.json (대시보드 decisions 컬렉션을 Claude가 내보낸 파일)
//   형식: [{ "key": "pitch-width", "choice": "56m 유지", "note": "", "at": "2026-11-20T03:31:06.181Z" }, ...]
// 기본은 드라이런(명령만 출력). --send 를 붙여야 rig queue create 를 실제로 실행한다.
// 같은 (key, at) 은 한 번만 보낸다. 보낸 기록은 analysis/work/decisions/sent.json 에 남긴다.
// 사용: node scripts/decision_bridge.mjs [--send] [--inbox <path>]

import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const args = process.argv.slice(2);
const send = args.includes("--send");
const inboxArg = args.indexOf("--inbox");
const inboxPath = inboxArg >= 0 ? resolve(args[inboxArg + 1]) : join(root, "analysis", "work", "decisions", "inbox.json");
const workDir = join(root, "analysis", "work", "decisions");
const statePath = join(workDir, "sent.json");

// 결정 키 → 담당 seat. manual 은 큐를 만들지 않고 사람에게 남긴다.
const ROUTES = {
  "pitch-width":            { dest: "pm-lead@lollolfc", priority: "routine", title: "경기장 세로 폭 결정", task: "작전판 세로 폭을 사용자 선택대로 반영할지 검토하고 결과를 사용자에게 보고" },
  "second-rater":           { dest: "pm-lead@lollolfc", priority: "routine", title: "채점 두 번째 판정자 결정", task: "채점 화면 일치율 판정자를 사용자 선택대로 지정" },
  "dev-start-label-tool":   { dest: "dev-developer@lollolfc", priority: "urgent", title: "채점 화면 착수 결정", task: "행 qitem-20261120011335-59ea3fd8 을 claim 하고 analysis/work/req-label-tool.md 기준으로 착수. 착수 불가면 이유를 PM에게 보고" },
  "reviewer-compact":       { dest: "pm-lead@lollolfc", priority: "routine", title: "reviewer /compact 결정", task: "choice 가 '보내기'면 product-reviewer 에 /compact 를 rig send --raw 로 보내고 완료를 확인. '보류'면 아무것도 하지 않음" },
  "board-q34-check":        { dest: "pm-lead@lollolfc", priority: "routine", title: "3·4Q 작전판 확인 결과", task: "사용자 확인 결과를 3·4Q 판정 행에 반영. '수정 필요'면 수정 항목을 요청으로 정리" },
  "commit-scope":           { dest: "pm-lead@lollolfc", priority: "routine", title: "커밋 범위 결정", task: "사용자 선택 범위만 lollolgameboard 에 커밋 (푸시 금지, README 복사 금지)" },
  "cleanup-delete":         { dest: "pm-lead@lollolfc", priority: "routine", title: "삭제 여부 확인", task: "사용자 선택 기록만 남김. 삭제는 사용자가 직접 한다" },
  "lollol-site-access":     { dest: "pm-lead@lollolfc", priority: "routine", title: "롤롤 사이트 접근 방식", task: "choice 에 따라 파일 또는 설명 전달 방식을 정리하고 사용자에게 요청" },
  "discopangpang-stop":     { manual: true, title: "discopangpang rig 중지 결정" },
};

function loadJson(p, fallback) {
  return existsSync(p) ? JSON.parse(readFileSync(p, "utf8")) : fallback;
}

function idFor(key, at) {
  const h = createHash("sha256").update(`${key}|${at}`).digest("hex").slice(0, 12);
  return `qitem-decision-${key}-${h}`;
}

const inbox = loadJson(inboxPath, []);
const sent = loadJson(statePath, {});
const plan = [];

for (const d of inbox) {
  const route = ROUTES[d.key];
  if (!route) { plan.push({ key: d.key, skip: "알 수 없는 결정 키" }); continue; }
  if (!d.choice) { plan.push({ key: d.key, skip: "아직 선택 없음" }); continue; }
  if (route.manual) { plan.push({ key: d.key, skip: `수동 처리 필요(다른 프로젝트): ${d.choice}` }); continue; }
  const id = idFor(d.key, d.at);
  if (sent[id]) { plan.push({ key: d.key, skip: "이미 보냄" }); continue; }
  plan.push({ key: d.key, id, route, d });
}

const runDir = join(workDir, "bodies");
mkdirSync(runDir, { recursive: true });

for (const p of plan) {
  if (p.skip) { console.log(`- ${p.key}: 건너뜀 (${p.skip})`); continue; }
  const { route, d, id } = p;
  const body = [
    `# ${route.title}`,
    "",
    `결정 키: ${d.key}`,
    `선택: ${d.choice}`,
    `메모: ${d.note || "(없음)"}`,
    `기록 시각: ${d.at}`,
    "",
    `할 일: ${route.task}`,
    "",
    "대시보드 버튼으로 기록된 답입니다. 사람 대상 알림은 보내지 않습니다.",
  ].join("\n");
  const bodyFile = join(runDir, `${id}.md`);
  writeFileSync(bodyFile, body, "utf8");

  const cmdArgs = [
    "queue", "create",
    "--source", "external-lollolfc-user-request",
    "--destination", route.dest,
    "--priority", route.priority,
    "--summary", `${route.title}: ${d.choice}`,
    "--body-file", bodyFile,
    "--tags", `project:lollolfc,mission:vision-first,decision:${d.key}`,
    "--id", id,
  ];
  const wslBody = bodyFile.replace(/\\/g, "/").replace(/^([A-Za-z]):/, (_, c) => `/mnt/${c.toLowerCase()}`);
  const shown = cmdArgs.map((a) => (a === bodyFile ? wslBody : a));
  console.log(`- ${p.key} → ${route.dest}: rig ${shown.map((a) => (/\s/.test(a) ? `"${a}"` : a)).join(" ")}`);

  if (send) {
    // 이 스크립트는 WSL 안에서 실행한다고 가정한다. rig 는 로그인 셸 PATH 에 있어야 한다.
    const quoted = cmdArgs.map((a) => (a === bodyFile ? wslBody : a)).map((a) => `'${a.replace(/'/g, "'\\''")}'`);
    execFileSync("bash", ["-lc", `rig ${quoted.join(" ")}`], { stdio: "inherit" });
    sent[id] = { at: new Date().toISOString(), key: d.key };
    writeFileSync(statePath, JSON.stringify(sent, null, 2), "utf8");
  }
}

console.log(send ? "\n보냄 완료 (sent.json 갱신)" : "\n드라이런입니다. 실제로 보내려면 --send 를 붙이세요.");
