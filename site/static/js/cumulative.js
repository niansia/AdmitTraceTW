// 大考中心累計人數的查表與換算。資料是官方公布的人數，這裡只做加總，不推估任何數字。
// 組合的寫法固定照官方順序，例如「國+英+數A+自」。

const ORDER = ["國", "英", "數A", "數B", "社", "自"];
export const comboKey = subjects => ORDER.filter(k => subjects.includes(k)).join("+");

const cache = new WeakMap();

/** above[g] 是 g 級分以上的人數，above[滿級分 + 1] = 0。查不到這個組合或年度時回傳 null。 */
export function rankTable(data, year, subjects) {
  const count = data?.counts[subjects]?.[data.years.indexOf(year)];
  if (!count) return null;
  if (!cache.has(count)) {
    const above = Array(count.length + 1).fill(0);
    for (let g = count.length - 1; g >= 0; g--) above[g] = above[g + 1] + count[g];
    cache.set(count, { count, above, top: count.length - 1, total: above[0] });
  }
  return cache.get(count);
}

/** 某個級分排在第幾名到第幾名。同級分的人名次相同，所以是一段區間。 */
export function standing(data, year, subjects, grade) {
  const t = rankTable(data, year, subjects);
  if (!t || !Number.isInteger(grade) || grade < 0 || grade > t.top) return null;
  const ahead = t.above[grade + 1], last = t.above[grade];
  return { ahead, first: ahead + 1, last, same: last - ahead, behind: t.total - last, total: t.total,
    from: ahead / t.total, to: last / t.total };
}

/** 累計人數相同時，source 年的級分大約是 target 年的幾級分。和 tools/placement/ceec.py 的 convert() 相同。 */
export function convert(data, subjects, grade, source, target) {
  const a = rankTable(data, source, subjects), b = rankTable(data, target, subjects);
  if (!a || !b || !Number.isInteger(grade) || grade < 0 || grade > a.top) return null;
  const rank = (a.above[grade] + a.above[grade + 1]) / 2;
  for (let g = b.top; g >= 0; g--) if (b.above[g] >= rank) return g;
  return 0;
}

/** 0.1234 → 12.3%。極小的比例不寫成 0.0%。 */
export const share = p => p < 0.0005 ? "<0.1%" : (100 * p).toFixed(1) + "%";
export const people = n => n.toLocaleString("zh-TW");
export const places = r => !r.same ? people(r.ahead) + " 名之後" : r.same === 1 ? people(r.last) : people(r.first) + "–" + people(r.last);
