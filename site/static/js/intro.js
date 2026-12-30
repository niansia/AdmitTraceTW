// 校系介紹的標籤與連結，給落點分析等清單使用。資料由 tools/intro/index.py 產生。
import { h, icon, loadJSON } from "./core.js";

// 讀不到介紹時只少了標籤，不影響原本頁面。
export const loadIntro = () => loadJSON("/static/data/intro.json").catch(() => null);

// dept.page 是校系頁網址；116 新設或改名的系組沒有校系頁，改連學類介紹。
export function introLine(intro, dept) {
  const [major, tags] = (dept.page ? intro?.d[dept.page] : intro?.new[dept.code]) || [0, []];
  const href = dept.page ? "/d/" + dept.page + "/#intro" : major ? "/m/" + major + "/" : null;
  const marks = tags.map(i => intro.tags[i]).filter(([kind]) => kind !== "style");
  // 跨系招生沒有單一學類，改名的系組沒有同名校系頁，列出查得到的系讓考生接著看。
  const [label, depts] = (!dept.page && intro?.related?.[dept.code]) || [];
  if (!href && !marks.length && !depts) return null;
  return h("div", { class: "pl-intro" },
    marks.map(([kind, title, lead]) => h("p", null,
      h("b", { class: "kind k-" + kind }, intro.kinds[kind]), h("span", null, h("b", null, title), "　", lead))),
    depts ? h("div", { class: "pl-covers" }, h("b", null, label),
      h("ul", null, depts.map(([name, page]) => h("li", null, h("a", { href: "/d/" + page + "/#intro" }, name))))) : null,
    href ? h("a", { href }, dept.page ? "在學什麼、學長姐怎麼說" : intro.majors[major] + "在學什麼",
      icon("arrow", "ic ic-xs")) : null);
}
