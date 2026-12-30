// 志願用口袋名單的 id，二階資料只能用當年分則的 uid。
export const LIMIT = 6;
export function selectIds(saved, pocket, rows) {
  const available = new Set(pocket);
  return [...new Set(Array.isArray(saved) ? saved : [])]
    .filter(id => rows.has(id) && (available.has(id) || rows.get(id)?.dept?.only)).slice(0, LIMIT);
}

export function summarize(items) {
  const clashes = [];
  let total = 0, priced = 0, dated = 0;
  for (const [i, item] of items.entries()) {
    if (item.fee != null) { total += item.fee; priced++; }
    if (!item.dates?.length) continue;
    dated++;
    for (let j = 0; j < i; j++) {
      const other = items[j].dates;
      const common = item.dates.filter(day => other?.includes(day));
      if (common.length) clashes.push({ i: j, j: i, common, possible: item.dates.length > 1 || other.length > 1 });
    }
  }
  return { clashes, total, priced, dated };
}

export function dayList(dates) {
  if (!dates?.length) return "待核對";
  const short = iso => +iso.slice(5, 7) + "/" + +iso.slice(8);
  const groups = [];
  for (const d of dates) {
    const last = groups.at(-1);
    if (last && Date.parse(d) - Date.parse(last.at(-1)) === 86400000) last.push(d);
    else groups.push([d]);
  }
  return groups.map(range => range.length > 1 ? short(range[0]) + "–" + short(range.at(-1)) : short(range[0])).join("、");
}

export function events(items) {
  const all = [];
  items.forEach(({ dept, dates, deadline, result }, i) => {
    const add = (day, kind) => { if (day) all.push({ day, kind, dept, i }); };
    add(deadline, "繳件截止");
    for (const day of dates || []) add(day, dates.length > 1 ? "甄試候選日" : "甄試");
    add(result, "二階放榜");
  });
  return all.sort((a, b) => a.day.localeCompare(b.day) || a.i - b.i);
}

// CSV 保留中文與代碼前置零，不讓試算表解讀成指令。
export function csv(items, year, flags = []) {
  const cell = value => {
    const str = String(value ?? "待核對");
    return '"' + (/^\s*[=+\-@]/.test(str) ? "'" : "") + str.replaceAll('"', '""') + '"';
  };
  const rows = [["規劃順序", "學年度", "校系代碼", "學校", "系組", "一階預估", "招生名額", "繳件截止日",
    "甄試日期（多日請確認場次）", "二階甄試費（元）", "二階放榜日", "提醒", "落點連結", "整份清單填報提醒", "一階預估系組"]];
  items.forEach(({ dept: d, prediction, deadline, dates, fee, result, notes }, i) => {
    rows.push([i + 1, year, items[i].code ? year + "-" + items[i].code : null, d.school, items[i].name || d.name, prediction,
      d.quota ?? "無預測", deadline, dates?.join("、") || (dates ? "分則未列" : null), fee, result, notes.join("、"),
      d.only ? "https://admittracetw.com/placement/#plan" : "https://admittracetw.com/placement/?dept=" + encodeURIComponent(d.id),
      i === 0 ? flags.join(" ") : "", d.only ? "" : d.name]);
  });
  return "\ufeff" + rows.map(row => row.map(cell).join(",")).join("\r\n") + "\r\n";
}

export function warnings(items, rules) {
  if (!rules) return [];
  const codes = items.map(item => item.code);
  const warnings = [], schools = new Map();
  items.forEach(({ dept, code }, i) => {
    if (!code) {
      warnings.push("第 " + (i + 1) + " 項尚未對應當年分則，請先確認是否招生。");
      return;
    }
    const school = code.slice(0, 3);
    const count = (schools.get(school) || 0) + 1;
    schools.set(school, count);
    if (count === rules.limits[school] + 1) warnings.push(dept.school + " 最多選填 " + rules.limits[school] + " 個系組，超過將取消該校全部申請。");
    if (rules.special[code]) warnings.push("第 " + (i + 1) + " 項" + rules.special[code] + "。");
    if (codes.indexOf(code) < i) warnings.push("第 " + (codes.indexOf(code) + 1) + "、" + (i + 1) + " 項為同一個招生代碼，請擇一。");
  });
  for (const group of rules.exclusive) {
    const selected = codes.flatMap((code, i) => group.includes(code) ? [i + 1] : []);
    if (selected.length > 1) warnings.push("第 " + selected.join("、") + " 項限擇一組。");
  }
  return warnings;
}

export function calendar(items, year, now = new Date()) {
  const iso = t => t.toISOString().replace(/[-:]/g, "").split(".")[0];
  const escape = s => s.replace(/([,;\\])/g, "\\$1").replace(/\r?\n/g, "\\n");
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//AdmitTraceTW//Plan//ZH-TW", "CALSCALE:GREGORIAN"];
  for (const { day, kind, dept } of events(items)) {
    const ymd = day.replaceAll("-", "");
    lines.push("BEGIN:VEVENT", "UID:" + year + "-" + encodeURIComponent(dept.uid) + "-" + ymd + "-" + encodeURIComponent(kind) + "@admittracetw.com",
      "DTSTAMP:" + iso(now) + "Z", "DTSTART;VALUE=DATE:" + ymd,
      "DTEND;VALUE=DATE:" + iso(new Date(Date.parse(day) + 86400000)).slice(0, 8),
      "SUMMARY:" + escape(kind + "｜" + dept.school + " " + dept.name),
      "DESCRIPTION:請依校系最新公告確認截止時間、實際場次及地點。", "TRANSP:TRANSPARENT", "END:VEVENT");
  }
  lines.push("END:VCALENDAR");
  // RFC 5545 每行最多 75 bytes，換行後的空格也佔一個 byte。
  const encoder = new TextEncoder();
  return lines.map(line => {
    let out = "", size = 0;
    for (const char of line) {
      const n = encoder.encode(char).length;
      if (size + n > 75) { out += "\r\n "; size = 1; }
      out += char; size += n;
    }
    return out;
  }).join("\r\n") + "\r\n";
}
