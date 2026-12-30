"""依當年度官方表比對校系。縮寫只展開白名單，不依字串距離或分數猜系。"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict

from common import DATA, read_csv

# 每列第一個名稱是校名去掉「國立」與「大學」；別稱只能在當年有該校時使用。
_SCHOOLS = """
臺灣 臺大 NTU
臺灣師範 師大 臺師大 師範 臺灣師範學校 NTNU
中興 興大 中興大
成功 成大 NCKU
政治 政大 NCCU
高雄醫學 高醫 高醫大 高醫醫學 高雄醫 高雄醫藥 高學醫學 高雄醫學院
清華 清大 清清大 清大華 NTHU
中國醫藥 中國醫 中國醫學 中國醫大
陽明交通 交大 陽明交大 陽明 陽交 陽交大 交通 交通陽明 NYCU
中國文化 文化
輔仁 輔大
臺灣海洋 海洋 海大 臺海大
高雄師範 高師 高師大
彰化師範 彰師 彰師大
中山醫學 中山醫 中山醫藥 中山醫大
臺北藝術 北藝 北藝大
長庚 長庚醫學
臺中教育 中教大
臺北教育 國北教大 國北教 北教大 臺北師範
臺南 南大
東華 東華大雪
臺北市立 北市大
屏東 屏大
暨南國際 暨南 暨大 國際暨南國際
臺灣藝術 臺藝大
臺北 北大
嘉義 嘉大
高雄 高大
臺北醫學 北醫 北醫大 臺北醫藥
馬偕醫學 馬偕 馬偕醫學院 馬偕學醫院 馬偕醫藥
逢甲 逢甲逢甲
"""

# 以正式系名為索引，分組、校區等限定詞另外比對。別名重複時累積所有候選。
_DEPTS = """
中國文學 中文
中國語文 中文
國語文 中文 國文 國文學系
臺灣語文 臺語 臺灣文學系
外國語文 外文 外國語 外語文學系 外國語言學系
應用外國語文 應用外語語文
應用外國語言 應用外文
應用外語 應用外文 應用外文學系
日本語文 日文 日語
日本語言文化 日文 日語
應用日語 應用日文
英國語文 英文 英語 英文學系
英美語文 英美 英文 英美語
法國語文 法文 法語
德國語文 德文 德語
德語語文 德文 德語
西班牙語文 西文 西班牙文
歐洲語文 歐語 歐文 歐語文 歐語文學系
東亞語文 東語
東南亞語文 東南亞語言學系
阿拉伯語文 阿語 阿拉伯語
斯拉夫語文 斯語 斯拉夫 斯拉夫語
韓國語文 韓文 韓語
英語 英文
英語教學 英教 英語教育 英語教育學系
圖文傳播 圖傳
資訊科學 資科
資訊工程 資工
資訊管理 資管
電機工程 電機
電子工程 電子
機械工程 機械
動力機械工程 動力機械 動機
機械與機電工程 機械 機電 機械與機電 機械工程學系 機電工程
通訊工程 通訊
光電工程 光電
光電科學與工程 光電 光電工程學系
材料科學與工程 材料 材料工程 材料科學 材料科學工程 材料工程學系
材料科學工程 材料 材料工程 材料科學 材料科學與工程 材料工程學系 材料科學與工程學系 材料工程科學
材料科學 材料
材料與光電科學 材料 材光 材料與光電 材料光電 材料光電科學學系
化學工程 化工
化學工程與材料工程 化材 化工材料 化工與材料工程 化學工程材料工程 化學工程與材料學系
化學工程與材料科學 化材
環境工程 環工
環境工程與科學 環工 環境工程
環境科學與工程 環工 環境工程
土木工程 土木 土木學系
工業工程與管理 工工 工管 工業工程 工業工程管理
工業工程與工程管理 工工 工管 工業工程 工業工程與管理學系 工業工程管理 工業工程管理學系
工業與資訊管理 工資管 工業工程與資訊管理學系
系統與船舶機電工程 系統與船舶機電 系統系 系統與船舶 系統船舶 系統與船舶機電學系
系統工程與造船 造船 系統造船 系統工程造船
航空太空工程 航太 航空太空 航太工程
航太與系統工程 航太 航太系統工程學系
通訊與導航工程 通訊 通訊工程
海洋環境與工程 海工 海洋環境工程
電子物理 電物
半導體工程 半導體
運輸與物流管理 運管
運輸科學 運輸
測量與空間資訊 測量 測量與空間資訊管理學系
都市計劃 都市計畫
都市計畫與景觀 都景
機械與自動化工程 機械自動化
工程與系統科學 工科 工程系統
工程科學 工科
工程科學與海洋工程 工海 工程科學與海洋學系
地理環境資源 地理
地質科學 地質學系
地球科學 地科
地球與環境科學 地球科學 地科
地球環境與生物資源 地生
大氣科學 大氣
應用數學 應數
應用化學 應化
企業管理 企管
工商管理 工管 工商管 工商
管理科學 管科
應用經濟 應經
財務金融 財金 財務經融學系 財務金融係
財務管理 財管
計量財務金融 計財 記量財務金融
財經法律 財法 財經法 財金法 財金法律 財經法律係
財金法律 財法 財金法 財經法律學系
國際企業 國企
國際貿易 國貿
國際經營與貿易 國貿 國際貿易 國際貿易學系
資訊管理與財務金融 資財
金融與國際企業 金企
金融與合作經營 金融 金合 金融合作
會計與資訊科技 會計資訊 會資
統計與資料科學 統計 統計學系
風險管理與保險 風管 風保 風險保險
公共行政 公行
公共行政與政策 公行 公共行政 公共行政學系
政治經濟 政經
土耳其語文 土耳其語 土文 土耳其
不動產與城鄉環境 不動產 不動產城鄉
社會工作 社工
社會福利 社福
廣播電視 廣電
大眾傳播 大傳
廣告傳播 廣告
公共關係與廣告 公廣
教育政策與行政 教育政策
圖書資訊 圖資
特殊教育 特教
公民教育與活動領導 公領 公民與活動領導學系 公民與領導學系
教育心理與輔導 心輔 心理與輔導學系
教育心理與諮商 教育心諮
臨床心理 臨心
諮商與輔導 諮商輔導 諮商輔導學系
幼兒教育 幼教
表演藝術 表藝
運動科學 運科
職業安全衛生 職安
保健營養 營養 營養保健
食品營養與保健生技 食營生技
醫學社會學與社會工作 醫學社會與社會工作學系
公共衛生 公衛
物理治療 物治
物理治療與輔助科技 物治 物理治療 物理治療學系
職能治療 職治 職能
語言治療與聽力 語聽
聽力與語言治療 語言與聽力 語言與聽力治療學系
呼吸治療 呼治 呼吸
生物醫學工程 醫工 生醫工程 醫學工程學系
生醫科學與工程 醫工
生物醫學科學 生物醫學
醫學工程 醫工
牙醫學 牙
藥學 藥
醫學影像與放射科學 放射 醫學影像與放射學系
生物醫學影像與放射科學 生物影像放射 影像放射 醫學影像與放射科學系 醫學與影像放射科學系
醫學檢驗與生物技術 醫檢 醫技 醫學檢驗 醫學檢驗生物技術 醫學檢驗與生物科技學系
醫學檢驗生物技術 醫檢 醫技 醫學檢驗 醫學檢驗與生物技術 醫學檢驗與生物技術學系 醫學檢驗與生物科技
醫學生物技術與檢驗 醫檢 醫技 醫學生物技術檢驗學系 醫學技術與檢驗學系 生物技術與醫學檢驗
醫學檢驗技術 醫檢 醫技 醫學檢驗 醫事檢驗技術學系
醫學檢驗與再生醫學 醫檢 醫技 醫學檢驗
生命科學 生科
生物科技 生技
生化科技 生化科 生化
生物機電工程 生機 生物機電
生物產業機電工程 生物機電工程
生物產業傳播與發展 生傳 生物產業傳播 生物產業傳播發展學系 生物產業發展與傳播學系 生物產業與傳播發展學系
生物環境系統工程 生物環境工程學系 生物系統環境工程
動物科學技術 動科 動物科學系 動物科技
農業化學 農化
農業經濟 農經
食品與應用生物科技 食生
生物科技與產業科學 生物科技與產業學系 生物科技和產業科學
化粧品科學 化妝品科學
香粧品 香妝品
生活應用科學 生活應用
紡織工程 紡織
休閒遊憩管理 休憩管理
微生物免疫與生物藥學 微生物與生物藥學系
人文與科技跨領域學士學位學程 人文科技跨領域
國際經營管理全英語學士學位學程 國際經營管理全英文學士學位學程
植物病理與微生物 植微
園藝與景觀 園藝 園藝景觀學系
森林環境與資源 森林 森林環境資源
森林與自然資源 森林
傳播與科技 傳播科技 傳科 科技與傳播
資訊經營 資經
事業經營 事經
事業與資訊經營 資訊經營
電機資訊學院學士班 電資學士班 電機資訊學士班 電資 電資學院學士班 電機資訊院學士班 電資學院 電機資工學院學士班
資訊電機學院學士班 資電學士班 資訊電機學士班 資電學院學士班 資訊電機學院 資訊電機
公共衛生學院大一不分系 公衛大一不分系 公共衛生大一不分系 公衛
全校不分系學士學位學程 不分系 全校大一大二不分系
紫荊不分系學士學位學程 紫荊不分系 不分系
人文社會學院學士班 人文社會學士班 人社
科技管理學院學士班 科管院學士班
創新國際學院學士班 創新國際學院 創新國際學院學士 創新國際學士班
生命科學與醫學院學士班 生命與醫
能源工程國際學士學位學程 能源工程 能源
能源國際學士學位學程 能源
臺灣人文創新學士學位學程 臺灣人文創新學士學程 臺灣人文創意學士學位學程
理學院科學學士學位學程 理學院學士班
建築專業學院學士班 建築專業
教育領導與科技發展學士學位學程 教育領導與科技發展學位學士學程 領科學程
財務工程與精算學士學位學程 財務工程與精算學位學士學程
國文 國文係
文化資源與休閒產業 文化資源與休閒管理學系 文化資源與休閒學系
高齡健康與長期照護 高齡健康管理學系
醫療資訊與管理 醫療資訊管理
醫療資訊 醫學資訊學系
華語文教學 華語文教育學系
心理 心裡
"""

# 僅當年表內存在完整指定名稱才套用，避免把不同年度的同一代碼當成相同學系。
_GROUP_NAMES = """
政治學系政治理論組 政治政治政論組
生物產業傳播與發展學系 生物傳播
系統與船舶機電工程學系 系統與船舶機電學習
資訊管理學系資訊科技組 資訊管理學習資訊科技組
醫學生物技術與檢驗學系 醫師檢驗學系
材料科學與工程學系 材料與工程學系 材料科學和工程 材料與科學工程學系
教育政策與行政學系 教育管理與行政學系
不動產與城鄉環境學系乙組 不動產與城鄉關係學系乙組
文化創意產業設計與營運學系 文創學系
教育科技學系 教育科系學系
社會工作與兒童少年福利學系 社會工作學系
牙醫學系 牙醫學習
工商管理學系科技管理組 工館科館組
化學工程與材料科學學系 化學工程與材料料學系
光電科學與工程學系 光電科學與工程學習
測量與空間資訊學系 測量與空間資源
醫學檢驗與生物技術學系 醫技醫檢
電機工程學系乙組電機工程組 電幾乙
特殊教育學系 特教教育糸
國際企業學系 國際企業管理
醫學系 醫學系自費 醫學自費 醫學系自費生 自費醫學系 自費醫
醫學系公費生 公費醫學系 公費醫 公費醫學 醫學系公費 醫學系公
醫學系醫師工程師組 醫師工程師 醫師工程師組 醫學系工程師組
醫學系醫師科學家組 醫師科學家 醫師科學家組 醫學系科學家組 醫學系醫學科學家組
藥學系臨床藥學組 臨床藥學 臨床藥學系 臨床藥學組 臨藥 藥學系臨藥組 藥學系臨床藥 藥學系臨床組
藥學系藥學組英語組 藥學系英語組 藥學系英文組 藥學英文組 藥學英語組 藥學系藥學組英文組
中醫學系甲組 中甲
中醫學系乙組 中乙
輔導與諮商學系學校輔導與諮商組 輔諮學校組 輔導與諮商學系學校組 心諮學校組
輔導與諮商學系社區輔導與諮商組 輔諮社區組 輔導與諮商學系社區組 諮商與輔導學系社區組 輔導與諮商學系社區輔導組
屯蒙電機資訊組 屯蒙電資
語文與創作學系文學創作組 語創創作組 語文與創作學系創作組
財務金融學系全球財務管理全英語學士班 財金系全英學士班
表演藝術學系 表演藝術學士學位學程
資訊工程學系 資訊工程學系資工 資訊工程學系一般組
希望組戊組工電資 希望組工電資
希望組己組商管 希望組己組
希望組己組經管 希望組己組
晨光招生企業管理學系 企管晨光組
興翼招生B組文史法律 興翼B組文史法律
政星招生甲組 政星甲組
歐洲語文學系西班牙文組 歐語西班牙組 西班牙語文學系
歐洲語文學系德文組 德文
東南亞語文學系泰文組 東南學泰文組 泰文組 泰文
東南亞語文學系越文組 越南語
東南亞語言與文化學士學位學程泰文組 泰文組 泰文
傳播學院大一大二不分系社會組 傳播社 傳播大一二不分系社會組 傳播學院社會組
地政學系土地資源規劃組 地政學系土地規劃組 土地資源規劃組
醫藥與應用化學系醫藥化學組 醫藥化學
薪火招生A1組醫學系 醫學系薪火招生
薪火招生醫學系 醫學系薪火招生
薪火招生C組運醫、醫化與香粧品學系 薪火招生C組
財經法律學系科技法組 法律科技法組
企業管理學系服務業管理組 企業管理學院服務業管理組
物理學系物理組甲組一般組 物理系甲組 物理甲 物理系一般組 物理學系甲組 物理學系物理組甲組
物理學系物理組乙組天文物理組 物理系乙組 物理乙 物理學系乙組
物理學系光電物理組 物理光電組
中國文學系乙組華語文教學組 中國文學系乙組華語文教育組
工程與系統科學系乙組智慧奈米系統組 工程與系統科學學系乙組智慧奈米系統組
藝術與設計學系設計組 設計學系設計組
藝術學院學士班科技藝術組 藝術學院學士班藝術科技組
藝術與造形設計學系設計組 藝術與造型設計學系設計組
旋坤揚帆招生甲組電機資訊 旋坤揚帆甲組
屯蒙工程組 屯蒙工程
屯蒙醫學組 屯盟醫學組
醫學生物技術與檢驗學系生技與檢驗醫學組 醫檢生技檢驗組 醫學檢驗生技檢驗組
醫學生物技術與檢驗學系資訊與精準醫學組 醫技精準醫學與資訊組
土木工程學系乙組科技與基礎建設永續發展國際組 土木工程學系乙組國際組
光電工程學系乙組半導體光電組 光電工程半導體組
電機工程學系電機資訊組 電機資訊組 電機工程學資訊組
電機工程學系電機與系統組 電機系統
數學系計算與資料科學組 計算與資料科學組
資訊傳播工程學系元宇宙應用創作組 資訊傳播工程元宇宙
織品服裝學系織品服飾行銷組 織品行銷
語言治療與聽力學系語言治療組 語言治療組
生命科學系與基因體科學研究所生物醫學科學組 生科研究所生物醫學組 生命科學基因醫學科學組
體育學系運動專長組 體育學系運動專長組需2階術科專長測驗
機械工程學系機械工程組 機械工程機工組
西灣南星F組社會科學院 西灣南星F組社科院
生物科學系英語組 生科全英
數學與資訊教育學系數學組 數學與資訊學系數學組
管理學院學士班主修:國際企業管理 管理學院學士班國際企業管理
管理學院學士班主修:數位行銷與人力資源 管理學院人資 管理學院學士班人力資源
嘉星招生丙組法 嘉星丙組
觀光學系旅遊與休閒事業管理組 觀光休閒事業管理組
會計與稅務學系財富管理組 會計財富管理組
法律學系財經法組 法律系財經法學組 財法
醫學檢驗與生物技術學系醫事檢驗組 醫學檢驗醫檢組
聽力與語言治療學系語言組 語言治療語言組
"""

_GROUP_SHORT = """
企業管理組 企管組 企管
科技管理組 科管組 科技組
政治理論組 政論組 政論
國際關係組 國關組 國關
公共行政組 公行組 公行
財經法學組 財法組
木材科學組 木材組
普渡雙聯組 普渡組 普渡雙連
材料化學組 材料組
材料工程組 材料組
綠能製程組 綠能 綠能製成組
工商管理組 工商組
光電與材料科學組 光電與材料
生物醫學組 生醫組
化學生物組 生物組
公共事務組 公事組
數位內容科技與管理組 數科組
光機電整合工程組 光機電組
國際雙聯學位組 國際雙聯組
日語組 日文組
全英語學士班 全英組 英語組
英語組 英文組 全英語組 全英 全英組 全英文組
全英語組 全英 全英組 全英文組 英文組
財務金融組 財金組 財金 金融組
資訊管理組 資管組 資管
"""


def _aliases(table):
    return {name: variants for name, *variants in (line.split() for line in table.splitlines() if line)}


_SCHOOL_ALIASES = _aliases(_SCHOOLS)
_DEPT_ALIASES = _aliases(_DEPTS)
_FULL_ALIASES = _aliases(_GROUP_NAMES)
_GROUP_ALIASES = _aliases(_GROUP_SHORT)
_GROUP = re.compile(r"([甲乙丙丁戊己庚辛壬癸A-F])組(?:\(.+\))?$")
_SPECIAL = re.compile(r"APCS|公費|資安|青年儲蓄|雙聯|願景|飛鳶|璞玉|薪傳|展翅")
_CAMPUS = re.compile(r"\((臺北|桃園|高雄|新竹|臺中|臺南|宜蘭|金門)校區\)$")
_GENDER = re.compile(r"\(?([男女])\)?$")
_SUBJECT = re.compile(r"數A|數B|國|英|自|社")
_STEP = re.compile(r"(?:數[AB]|[國英自社])(?:\+(?:數[AB]|[國英自社]))*=\d{1,2}")


def _clean(text):
    t = unicodedata.normalize("NFKC", text or "").upper().replace("台", "臺").replace("専", "專")
    return re.sub(r"[\s・·‐‑–—-]+", "", t).rstrip(".。")


def _school(text):
    return re.sub(r"^(國立|私立)", "", _clean(text)).removesuffix("大學")


def _key(name):
    return name.replace("(", "").replace(")", "").replace("暨", "與").replace("及", "與")


def _dept_labels(name):
    """列舉官方完整名稱與可安全省略系尾的寫法。"""
    base = _key(name)
    keys = {base}
    if base.endswith("系"):
        bare = base[:-1]
        if len(bare) >= 2:
            keys.add(bare)
        if bare.endswith("學") and len(bare) >= 3:
            keys.add(bare[:-1])
    elif base.endswith("學士學位學程"):
        keys.add(base.removesuffix("學士學位學程"))
    for form in keys.copy():
        keys.update(_DEPT_ALIASES.get(form, ()))
    return keys | {k + "系" for k in keys if not k.endswith(("系", "學士班", "學程"))}


def _group_labels(group):
    labels = {_key(group), *_GROUP_ALIASES.get(_key(group), ())}
    code = _GROUP.fullmatch(group)
    if code and not _SPECIAL.search(group):
        labels.update({code[1], code[1] + "組"})
        if "(" in group:
            labels.add(_key(group.split("(", 1)[1]))
    if len(group) > 1 and group.endswith("組"):
        labels.add(group[:-1])
    if group == "公費生":
        labels.add("公費")
    return labels


def _subjects(text):
    t = _clean(text).replace("國文", "國").replace("英文", "英").replace("數學", "數")
    t = t.replace("自然", "自").replace("社會", "社")
    if re.sub(r"數A|數B|國|英|自|社|[+,、]", "", t):
        return set()
    return set(_SUBJECT.findall(t))


class DeptMatcher:
    def __init__(self, year, official_rows):
        self.year = int(year)
        self.schools = defaultdict(set)
        self.full = defaultdict(set)
        self.names = defaultdict(set)
        self.groups = defaultdict(set)
        self.steps = defaultdict(set)
        self.explicit = set()
        self.codes = set()
        self.manual = defaultdict(set)
        for row in official_rows:
            if row.get("year") and int(row["year"]) != self.year:
                continue
            code, school, name = row["code"], _school(row["school"]), _clean(row["name"])
            if not school or not name or name in {"系", "學系"} or not re.fullmatch(r"\d{6}", code):
                continue
            if row.get("school_code") and row["school_code"] != code[:3]:
                continue
            self.codes.add(code)
            aliases = _SCHOOL_ALIASES.get(school, ())
            if school == "馬偕醫學院":
                aliases = ("馬偕醫學", *_SCHOOL_ALIASES["馬偕醫學"])
            for alias in (school, *aliases):
                self.schools[alias].add(code[:3])
            self.full[code[:3], _key(name)].add(code)
            gender = row.get("gender")
            if gender in ("男", "女"):
                self.names[code[:3], _key(name) + gender].add(code)
            if _SPECIAL.search(name):
                self.explicit.add(code)
            self._index(code, name)
            if name.startswith("傳播學院大一大二不分系("):
                for label in ("傳播", "傳播學院大一二不分系", "大眾傳播不分系", "傳播學院大一大二不分系"):
                    self.groups[code[:3], label].add(code)
            steps = row.get("steps") or ""
            valid = all(_STEP.fullmatch(step.strip()) for step in steps.split(";"))
            self.steps[code].add(frozenset(_SUBJECT.findall(steps)) if valid else frozenset())
        aliases = DATA / "mappings" / "dept_aliases.csv"
        if aliases.exists():
            for row in read_csv(aliases):
                if row.get("year") not in ("*", str(self.year)):
                    continue
                ids = self.schools.get(_school(row["school_raw"]), set())
                code = row["code"].strip()
                # 保留舊四欄格式；新增對照同時鎖定正式系名與當年系碼。
                target = _key(_clean(row.get("official_name")))
                if target and self.full.get((code[:3], target)) != {code}:
                    continue
                if len(ids) == 1:
                    self.manual[next(iter(ids)), _key(_clean(row["dept_raw"]))].add(code)

    def _index(self, code, name):
        # 只省略純校區標註，不可連括號內的招生資格一起刪掉。
        campus = _CAMPUS.search(name)
        if campus:
            name = name[: campus.start()]
            for key in _dept_labels(name):
                self.names[code[:3], key + campus[1] + "校區"].add(code)
        for alias in _FULL_ALIASES.get(_key(name), ()):
            self.names[code[:3], alias].add(code)
        group = re.match(r"^(.+?(?:學系|學士班|學士學位學程))(.+)$", name)
        if not group:
            for key in _dept_labels(name):
                self.names[code[:3], key].add(code)
            return
        base, suffix = group.groups()
        if re.fullmatch(r"\([^()]+\)", suffix):
            suffix = suffix[1:-1]
        for key in _dept_labels(base):
            self.groups[code[:3], key].add(code)
            for label in _group_labels(suffix):
                self.names[code[:3], key + label].add(code)

    @staticmethod
    def match_gender(dept):
        """僅使用系名尾端明載的性別，供同碼分列比對。"""
        name = _clean(dept)
        found = _GENDER.search(name)
        if found and not re.search("[男女]", name[: found.start()]):
            return found[1]
        return ""

    def school_id(self, school):
        text = _clean(school)
        prefix = re.match(r"^\(?(\d{3})\)?", text)
        ids = self.schools.get(_school(text[prefix.end() :] if prefix else text), set())
        if len(ids) != 1 or (prefix and prefix[1] not in ids):
            return ""
        return next(iter(ids))

    def alternatives(self, school, dept):
        """向複核者列出同系候選，不用級分反推組別。"""
        sid = self.school_id(school)
        key = sid, _key(_clean(dept))
        direct = self.full.get(key) or self.names.get(key) or self.groups.get(key)
        if direct:
            return sorted(direct)
        # 舊表常在一格列出同系數組。只在複核頁列出當年同校各組，不分配票數。
        choices = set()
        name = key[1]
        for (prefix, alias), codes in self.groups.items():
            if prefix == sid and len(alias) >= 2 and name.startswith(alias):
                choices.update(codes)
        for part in re.split(r"[/+、,與跟]", name):
            if len(part) < 2:
                continue
            for index in (self.full, self.names, self.groups):
                choices.update(index.get((sid, part), ()))
        return sorted(choices)

    def _group_hint(self, sid, name, subjects, score):
        """只讀欄位明示的分組，沒有數值條件。提及多組或語意不明時留待複核。"""
        field = _clean(subjects)
        claim = _clean(score)
        text = field + " " + claim
        hints = re.findall(r"(?:[甲乙丙丁戊ABC]|APCS|司法|臨床藥學|臨藥|藥學|財經法|資安)組|公費|自費", text)
        if "APCS" in text and "APCS" not in name and "APCS組" not in hints and "資安" not in name:
            return "", "提及 APCS，缺確切組名"
        if len(set(hints)) > 1:
            return "", "同筆涉及多個組別"
        if not hints:
            return None
        hint = hints[0]
        if hint in name:
            return None
        # 只接受「司法組 國英數B社」、「《APCS組》自」、「國英數A自（我是公費）」等註記，
        # 以及「但我是丙組」、「超篩…（甲組）」。不把別組的門檻當成填表人的身分。
        label = re.escape(hint)
        explicit = (
            re.fullmatch(rf"[《(]?{label}[》)]?[國英數AB自社、,+/]+", field)
            or re.fullmatch(rf"[國英數AB自社、,+/]+\(我是{label}\)", field)
            or re.fullmatch(rf"[國英數AB自社、,+/]+\({re.escape(name.removesuffix('學系'))}{label}\)", field)
            or re.fullmatch(rf"[國英數AB自社誒逼0-9、,+/]+但我是{label}", claim)
            or re.fullmatch(rf"超篩[0-9]+\({label}\)", claim)
        )
        if not explicit:
            return None
        # 舊表單的學制名稱可能已過時，須以同一筆明示的分組核對。
        if self.year == 115 and sid == "012" and name == "中醫學系八年制" and hint == "甲組":
            name = "中醫學系"
        choices = self.groups.get((sid, name), set())
        key = sid, name + hint
        candidates = choices & (self.full.get(key) or self.names.get(key, set()))
        if len(candidates) == 1:
            return next(iter(candidates)), "回報另欄明示組別"
        return "", "回報組別與系名不符"

    def match(self, school, dept, subjects="", score=""):
        """回傳 (當年度六碼代號或空字串, 判定理由)。"""
        school = _clean(school)
        number = re.match(r"^\(?(\d{3})\)?", school)
        key = _school(school[number.end() :] if number else school)
        schools = self.schools.get(key, set())
        # 校名欄誤填高中時，只接受系名欄明確填上大學簡稱及唯一系名。
        if not number and not schools and re.search(r"(?:高級中學|高中|附中|一中)$", school):
            raw = _clean(dept)
            hits = set()
            for label, ids in self.schools.items():
                if len(ids) == 1 and label.endswith("大") and raw.startswith(label):
                    item = next(iter(ids)), _key(raw[len(label) :])
                    hits.update(self.full.get(item) or self.names.get(item, ()))
            if len(hits) == 1:
                return next(iter(hits)), "系名欄明列大學及科系"
        if not number and not schools and school == "中央化學" and _clean(dept) == "化學":
            return self.match("國立中央大學", dept, subjects, score)
        if len(schools) != 1:
            return "", "查無當年學校" if not schools else "校名不唯一"
        sid = next(iter(schools))
        if number and number[1] != sid:
            return "", "學校代號與校名衝突"
        name = _key(_clean(dept))
        if not name:
            return "", "缺少系名"
        if re.fullmatch(r"\d{6}", name):
            if name.startswith(sid) and name in self.codes:
                return name, "校名與當年系碼一致"
            return "", "當年該校無此系碼"
        hint = self._group_hint(sid, name, subjects, score)
        if hint is not None:
            return hint
        manual = self.manual.get((sid, name))
        if manual:
            if len(manual) != 1:
                return "", "人工對照多個代號"
            code = next(iter(manual))
            if not code.startswith(sid) or code not in self.codes:
                return "", "人工對照非當年該校代號"
            if (sid, name) in self.full and code not in self.full[sid, name]:
                return "", "人工對照與官方全名衝突"
            return code, "人工校系對照"
        for index, reason in ((self.full, "校系全名"), (self.names, "校系別名")):
            candidates = index.get((sid, name))
            if candidates:
                if len(candidates) == 1:
                    return next(iter(candidates)), reason
                return "", "同校同名多個代號"
        # 如「台大法律系司法組」，只接受與指定學校一致的校名前綴。
        prefixed = set()
        for label, ids in self.schools.items():
            if ids != {sid}:
                continue
            for prefix in (label, label + "大學", "國立" + label + "大學"):
                if name.startswith(prefix) and len(name) > len(prefix):
                    rest = (sid, name[len(prefix) :])
                    prefixed.update(self.full.get(rest) or self.names.get(rest, ()))
        if prefixed:
            if len(prefixed) == 1:
                return next(iter(prefixed)), "系名前綴與校名一致"
            return "", "同校同名多個代號"
        groups = self.groups.get((sid, name))
        if not groups:
            return "", "查無當年系名"
        # 111、112 填的是超篩項目，非倍率科目。其餘年僅採明寫的完整科目、
        # 且其他組必須至少有一個不在該組合內的科目才可用來消歧。
        given = _subjects(subjects)
        if self.year >= 113 and given and len(groups) > 1:
            possible = [c for c in groups if any(s <= given for s in self.steps[c])]
            if (
                len(possible) == 1
                and possible[0] not in self.explicit
                and self.steps[possible[0]] == {frozenset(given)}
            ):
                return possible[0], "分組採計科目唯一相符"
        return "", "分組不明"
