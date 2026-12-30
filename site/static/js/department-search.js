// 劃卡試算與落點分析共用的校系搜尋。先找連續的全名或簡稱，再放寬到間隔字詞。
import { matches, normalizeText } from "./core.js";

export function departmentTerms(data, school, name) {
  const local = school.replace(/^國立/, "");
  const shortSchool = data.school_short?.[school] || local.replace("大學", "大");
  const schools = [school, local, shortSchool];
  if (local.endsWith("大學") && !shortSchool.endsWith("大")) schools.push(shortSchool + "大");
  // 「中山醫」比「中山」更明確，查「中山醫護理」時應優先看中山醫學大學。
  if (local.endsWith("醫學大學")) {
    const medical = local.replace(/醫學大學$/, "醫");
    schools.push(medical, medical + "大");
  }
  const prefix = Object.keys(data.dept_short || {}).find(full => name.startsWith(full));
  const shortName = prefix ? name.replace(prefix, data.dept_short[prefix]) : name;
  return {
    schools: schools.map(normalizeText),
    names: [name, shortName].map(normalizeText),
    combined: [school + name, shortSchool + shortName, shortSchool + name, school + shortName].map(normalizeText),
  };
}

export function matchDepartments(rows, query, codeOf = row => row.dept.code) {
  if (!query) return rows;
  if (/^\d+$/.test(query)) return rows.filter(row => codeOf(row).startsWith(query));
  // 在分類之前比對，避免「臺大法律」在同分頁找到了，其他分頁卻出現臺北大學。
  const exact = rows.filter(({ dept }) => dept.terms.combined.some(t => t.includes(query)));
  if (exact.length) return exact;
  // 「臺大電機系」少了「學」仍能找到電機學系，但略字比對不能把臺大變成臺北大學。
  let prefix = "";
  for (const { dept } of rows) {
    for (const school of dept.terms.schools) {
      if (school.length > prefix.length && query.startsWith(school)) prefix = school;
    }
  }
  if (prefix) {
    const name = query.slice(prefix.length);
    const schoolRows = rows.filter(({ dept }) => dept.terms.schools.includes(prefix));
    const direct = schoolRows.filter(({ dept }) => dept.terms.names.some(t => t.includes(name)));
    return direct.length ? direct : schoolRows.filter(({ dept }) => dept.terms.names.some(t => matches(name, t)));
  }
  return rows.filter(({ dept }) => dept.terms.combined.some(t => matches(query, t)));
}
