// 只讀預測檔的離散機率，檢定及級分輸入與歷年試算共用。
import { checkMarks, missingFor, sumFor } from "./core.js";

// hermegauss(15) 的正半軸與中心點，權重已除以總和。
const half = [
  [0.799129068324548, 0.23246229360973225],
  [1.6067100690287297, 0.08941779539984437],
  [2.432436827009758, 0.017365774492137616],
  [3.2890824243987664, 0.001567357503549956],
  [4.1962077112690155, 0.00005642146405189029],
  [5.190093591304781, 5.975419597920599e-7],
  [6.363947888829839, 8.589649899633252e-10],
];
const quadrature = [...half.map(([t, w]) => [-t, w]).reverse(), [0, 0.31825951825951815], ...half];

// 標準常態 CDF。將密度函數提出後，剩餘積分的級數各項同號，避免相減誤差。
function phi(x) {
  if (Math.abs(x) >= 8.3) return x > 0 ? 1 : 0;
  const square = x * x;
  let sum = x, term = x;
  for (let i = 3; i <= 255; i += 2) {
    term *= square / i;
    if (sum + term === sum) break;
    sum += term;
  }
  return Math.min(1, Math.max(0, 0.5 + sum * Math.exp(-square / 2) / Math.sqrt(2 * Math.PI)));
}

// 檔案中的機率取至小數第三位，同一次計算多個系組時可重用常態分位數。
const quantiles = new Map();
function inverse(p) {
  p = Math.max(1e-6, Math.min(1 - 1e-6, p));
  if (quantiles.has(p)) return quantiles.get(p);
  let lo = -5, hi = 5;
  for (let i = 0; i < 48; i++) {
    const mid = (lo + hi) / 2;
    if (phi(mid) < p) lo = mid;
    else hi = mid;
  }
  const q = (lo + hi) / 2;
  quantiles.set(p, q);
  return q;
}

export function combine(ps, rho = 0.27) {
  const q = ps.map(inverse);
  const common = Math.sqrt(rho), independent = Math.sqrt(1 - rho);
  let sum = 0;
  for (const [t, weight] of quadrature) {
    let product = 1;
    for (const v of q) product *= phi((v - common * t) / independent);
    sum += weight * product;
  }
  return Math.min(1, Math.max(0, sum));
}

export function through(stage, grade) {
  const i = grade - stage.from;
  return i < 0 ? 0 : i >= stage.pass.length ? 1 : stage.pass[i];
}

function stageScores(dept, scores) {
  return dept.stages.map(stage => ({
    ...stage, you: sumFor(scores, stage.subjects), probability: null,
  }));
}

// 對應 predict.chance()，單獨核對倍率公式用。頁面一律先經過 evaluatePlacement。
export function chance(dept, scores, rho) {
  const stages = stageScores(dept, scores);
  if (!stages.length || stages.some(s => s.you == null)) return null;
  return combine(stages.map(s => through(s, s.you)), rho);
}

export function bandIndex(p) {
  // 積分誤差可能讓單關 0.4 變成 0.39999999999993。只消除浮點尾差，不按顯示值分級。
  p += 1e-12;
  return p >= 0.9 ? 0 : p >= 0.7 ? 1 : p >= 0.4 ? 2 : p >= 0.15 ? 3 : 4;
}

export function evaluatePlacement(dept, scores, rho) {
  const marks = checkMarks(dept.marks || {}, scores);
  const stages = stageScores(dept, scores);
  const result = { status: "failed", failed: marks.failed, missing: [], probability: null,
    stages, tie: null, bottleneck: null };
  if (marks.failed) return result;
  const missing = new Set(marks.missing);
  for (const s of stages) {
    for (const key of missingFor(scores, s.subjects)) missing.add(key);
  }
  if (missing.has("數A") || missing.has("數B")) missing.delete("數A/B");
  if (missing.size || !stages.length) return { ...result, status: "missing", missing: [...missing] };

  for (const stage of stages) stage.probability = through(stage, stage.you);
  // 部分校系最後一關是 APCS 或術科，不能將前一關當成末關。
  const last = stages.find(s => s.last);
  const tie = last ? last.probability - through(last, last.you - 1) : null;
  const ps = stages.map(s => s.probability);
  const bottleneck = ps.indexOf(Math.min(...ps));
  return { ...result, status: "ok", tie, bottleneck, probability: combine(ps, rho) };
}
