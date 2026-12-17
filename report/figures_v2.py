"""Design drafts for the reframed project (one MCP server per department, role-guided tool choice).

Not wired into the report yet: these figures describe the target design and are reviewed before the
system and the report are changed to match. Numbers in them are illustrative.
"""
from report.i18n import tr

DEPT = {  # department → (colour, zh, en). Categorical slots from the dataviz reference palette.
    "ops": ("#00a37a", "營運部", "Operations"),
    "sales": ("#257de0", "銷售部", "Sales"),
    "fin": ("#6a4ce2", "財務部", "Finance"),
}

CSS = """
.v2{width:100%;height:auto}.v2 text{font-size:13px;fill:#1d2330;font-weight:600;text-anchor:middle}
.v2 text.l{text-anchor:start}.v2 text.r{text-anchor:end}.v2 text.s{font-size:12px;font-weight:400;fill:#5b6475}
.v2 text.ctx{font-size:14px;font-weight:500;fill:#5b6475}.v2 text.h{font-size:12px;fill:#5b6475;font-weight:600}
.v2 text.big{font-size:14px}.v2 text.code{font-family:ui-monospace,monospace;font-size:11.5px;font-weight:500}
.v2 .mcp{fill:#fff;stroke-width:2}.v2 .chip{fill:#fff;stroke:#c9cfda;stroke-width:1.2}
.v2 .ask{fill:#fff;stroke:#9aa3b2;stroke-width:1.3}.v2 .ans{fill:#f2f3f5;stroke:#c9cfda}
.v2 .need{fill:#f2faf3;stroke:#7cc48a;stroke-width:1.3}.v2 .agent{fill:#eef3ff;stroke:#2453d4;stroke-width:1.5}
.v2 .zone{fill:#f3f5f9;stroke:#c9cfda;stroke-width:1.5}.v2 .gate{fill:#fff;stroke:#c9cfda}
.v2 .gate.rb{stroke:#2453d4;stroke-width:2}.v2 .gate.new{stroke:#f47230;stroke-width:2;fill:#fff7f2}
.v2 .db{fill:#f2faf3;stroke:#7cc48a}.v2 .note{fill:#fff;stroke:#c9cfda;stroke-dasharray:5 4}
.v2 .gap rect{fill:#fff;stroke:#e1a3a3;stroke-width:1.5}.v2 .ln{fill:none;stroke:#5b6475;stroke-width:1.5}
.v2 .ln.thin{stroke:#9aa3b2;stroke-width:1.2}.v2 .dash{stroke-dasharray:5 4}
.v2 .p{fill:#e8eefc;stroke:#5b6475;stroke-width:1.3}.v2 text.bad{fill:#a61b1b}.v2 text.ok{fill:#006c10}
.v2 .brace{fill:none;stroke:#dc3c3d;stroke-width:1.5}.v2 .gap.okg rect{stroke:#7cc48a}
"""


def _person(cx, cy):
    return (f'<circle cx="{cx}" cy="{cy - 9}" r="8" class="p"/>'
            f'<path d="M{cx - 12},{cy + 14} Q{cx - 12},{cy + 1} {cx},{cy + 1} Q{cx + 12},{cy + 1} {cx + 12},{cy + 14} Z" class="p"/>')


def _marker(mid, color):
    return (f'<marker id="{mid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
            f'<path d="M0,0 L10,5 L0,10 z" fill="{color}"/></marker>')


def _mcp_band(lang: str, guided: bool = False) -> list[str]:
    """The three department MCP servers along the top of the motivation and method figures."""
    t = tr(lang)
    dn = lambda k: DEPT[k][1] if lang != "en" else DEPT[k][2]  # noqa: E731
    mcps = [("ops", 40, t("Inventory DB", "庫存 DB"), ["get_stock_level", "list_low_stock"]),
            ("sales", 420, t("Sales DB", "銷售 DB"), ["get_daily_sales_total · " + t("total", "總額"),
                                                      "get_sales_statistics · " + t("mean / median", "平均／中位數")]),
            ("fin", 800, t("Cost DB", "成本 DB"), ["get_gross_margin · " + t("margin", "毛利"), "get_store_opex"])]
    top = []
    for k, x, db, tools in mcps:
        c = DEPT[k][0]
        top.append(f'<rect x="{x}" y="50" width="360" height="96" rx="10" class="mcp" style="stroke:{c}"/>'
                   f'<text x="{x + 16}" y="74" class="l big" style="fill:{c}">{dn(k)} MCP</text>')
        if guided:
            top.append(f'<rect x="{x + 172}" y="59" width="176" height="22" rx="11" class="gate new"/>'
                       f'<text x="{x + 260}" y="75" style="font-size:11px;font-weight:600">'
                       f'{t("tools/list guided by role", "依角色改寫工具說明")}</text>')
        else:
            top.append(f'<text x="{x + 344}" y="74" class="r s">{db}</text>')
        for i, tool in enumerate(tools):
            top.append(f'<rect x="{x + 16}" y="{86 + i * 28}" width="328" height="22" rx="5" class="chip"/>'
                       f'<text x="{x + 26}" y="{101 + i * 28}" class="l code">{tool}</text>')
    return top


def motivation_v2_svg(lang: str) -> str:
    """The same question from five people. The agent cannot tell who is asking, so it picks among the tools of
    three department MCP servers; each row sets what they got against what they needed."""
    t = tr(lang)
    zh = lang != "en"
    dn = lambda k: DEPT[k][1] if zh else DEPT[k][2]  # noqa: E731
    top = _mcp_band(lang)

    # rows: (role, picked dept, picked tool, answer, need line 1, need line 2, verdict ok?)
    rows = [
        (t("Regional manager A · north", "區域經理 A · 北區"), "sales", t("statistics · mean", "統計 · 平均"),
         t("“Sales: 71,800”", "「業績 71,800 元」"),
         t("median daily sales, to compare stores", "各店比較用的日營收中位數"),
         t("Sales MCP · same DB, other statistic", "銷售部 · 同資料庫，不同統計量"), False),
        (t("Regional manager B · north", "區域經理 B · 北區"), "sales", t("statistics · median", "統計 · 中位數"),
         t("“Sales: 62,300”", "「業績 62,300 元」"),
         t("matches only by chance", "碰巧符合"),
         t("A and B: same role and question, two numbers", "A、B 同角色同問題，卻是兩個數字"), True),
        (t("Store manager · S3", "店長 · S3"), "sales", t("statistics · 7-day mean", "統計 · 近 7 日平均"),
         t("“Sales: 60,001”", "「業績 60,001 元」"),
         t("S3 total so far today", "S3 今天截至目前的營收總額"),
         t("Sales MCP · same DB, other period", "銷售部 · 同資料庫，不同期間與算法"), False),
        (t("Accountant · company", "會計 · 全公司"), "sales", t("daily total · today", "每日總額 · 今天"),
         t("“Sales: 177,900”", "「業績 177,900 元」"),
         t("month-to-date revenue and margin", "本月至今的營收與毛利"),
         t("+ Finance MCP · a different DB", "＋ 財務部 MCP · 不同資料庫"), False),
        (t("Store manager · N1 + N2", "店長 · 兼任 N1、N2"), "sales", t("daily total · N1 only", "每日總額 · 只查 N1"),
         t("“Sales: 28,510”", "「業績 28,510 元」"),
         t("“N1 or N2?” — ask first", "「要看 N1 還是 N2？」先反問"),
         t("the question is ambiguous for this person", "對這個人而言問題不明確，不該替他選"), False),
    ]
    y0, rh = 318, 68
    body = [f'<text x="20" y="28" class="l ctx">{t(
        "Five people ask the same AI agent “How are sales doing?”. It cannot tell who is asking, so it picks among "
        "the tools of three department MCP servers.",
        "五個人問同一個 AI agent「業績如何？」。agent 不知道是誰在問，只能在三個部門 MCP 的工具中自行挑選。")}</text>']
    body += top
    # agent between the servers and the rows: it reaches every server, and every row goes through it
    body.append(f'<rect x="320" y="186" width="240" height="62" rx="10" class="agent"/>'
                f'<text x="440" y="211">AI agent</text>'
                f'<text x="440" y="232" class="s">{t("does not know who is asking", "不知道是誰在問")}</text>'
                f'<path d="M400,186 C400,166 220,166 220,146" class="ln thin dash"/>'
                f'<path d="M440,186 C440,166 600,166 600,146" class="ln thin dash"/>'
                f'<path d="M480,186 C480,170 980,170 980,146" class="ln thin dash"/>'
                f'<path d="M440,248 V{y0 - 34}" class="ln thin"/>')
    heads = [(20, t("Who asks “How are sales doing?”", "誰在問「業績如何？」")),
             (320, t("Tool the agent picked", "agent 挑的工具")),
             (590, t("Answer (number only)", "回答（只有數字）")),
             (800, t("What they actually needed", "其實需要的答案"))]
    for x, label in heads:
        body.append(f'<text x="{x}" y="{y0 - 12}" class="l h">{label}</text>')
    for i, (role, dept, tool, ans, n1, n2, ok) in enumerate(rows):
        y = y0 + i * rh
        c = DEPT[dept][0]
        body.append(_person(36, y + 26))
        body.append(f'<rect x="56" y="{y}" width="242" height="54" rx="8" class="ask"/>'
                    f'<text x="68" y="{y + 22}" class="l">{role}</text>'
                    f'<text x="68" y="{y + 42}" class="l s">{t("“How are sales doing?”", "「業績如何？」")}</text>'
                    f'<path d="M298,{y + 27} H318" class="ln thin" marker-end="url(#ga)"/>')
        body.append(f'<rect x="320" y="{y}" width="240" height="54" rx="8" class="chip" style="stroke:{c};stroke-width:2"/>'
                    f'<text x="332" y="{y + 22}" class="l" style="fill:{c}">{dn(dept)} MCP</text>'
                    f'<text x="332" y="{y + 42}" class="l s">{tool}</text>'
                    f'<path d="M560,{y + 27} H588" class="ln thin" marker-end="url(#ga)"/>')
        body.append(f'<rect x="590" y="{y}" width="180" height="54" rx="18" class="ans"/>'
                    f'<text x="680" y="{y + 33}">{ans}</text>')
        mark = (f'<text x="{1170}" y="{y + 33}" class="r ok">✓</text>' if ok
                else f'<text x="{1170}" y="{y + 33}" class="r bad">✗</text>')
        body.append(f'<rect x="800" y="{y}" width="380" height="54" rx="8" class="need"/>'
                    f'<text x="814" y="{y + 22}" class="l">{n1}</text>'
                    f'<text x="814" y="{y + 42}" class="l s">{n2}</text>{mark}')
    # bracket the original incident (rows A and B)
    yb = y0 + rh + 54
    body.append(f'<path d="M780,{y0 + 6} h8 V{yb - 6} h-8" class="brace"/>')
    gy = y0 + 5 * rh + 14
    gaps = [("①", t("“Sales” means different things per role", "同一句「業績」，對不同角色意義不同"),
             t("different DBs, statistics and periods", "可能是不同資料庫、統計量或期間")),
            ("②", t("The agent cannot tell who is asking", "agent 不知道是誰在問"),
             t("so it picks any tool of any department MCP", "只能在各部門 MCP 的工具中任意挑選")),
            ("③", t("The answer explains nothing", "回答沒有任何說明"),
             t("no tool, no source, no meaning of the number", "沒說用了哪個工具、資料從哪來、數字代表什麼"))]
    for j, (n, a, b) in enumerate(gaps):
        x = 20 + j * 390
        body.append(f'<g class="gap"><rect x="{x}" y="{gy}" width="370" height="72" rx="8"/>'
                    f'<text x="{x + 14}" y="{gy + 28}" class="l big">{n} {a}</text>'
                    f'<text x="{x + 14}" y="{gy + 52}" class="l s">{b}</text></g>')
    h = gy + 72 + 34
    body.append(f'<text x="1180" y="{h - 12}" class="r s">{t("Numbers are illustrative.", "數字為示意。")}</text>')
    return (f'<svg viewBox="0 0 1200 {h}" class="v2" role="img" aria-label="'
            f'{t("Motivation: five people, one question, tools picked without knowing the asker", "動機：五個人、同一個問題，agent 不知道提問者就挑工具")}">'
            f'<defs>{_marker("ga", "#9aa3b2")}</defs>{"".join(body)}</svg>')


def method_v2_svg(lang: str) -> str:
    """The same five people as the motivation figure. Each sees tool descriptions written for their role, the
    agent still chooses the tool (or asks back), and every answer names the tool, the source and the meaning."""
    t = tr(lang)
    zh = lang != "en"
    dn = lambda k: DEPT[k][1] if zh else DEPT[k][2]  # noqa: E731
    body = [f'<text x="20" y="28" class="l ctx">{t(
        "The same five people. Each server describes its tools for the asker’s role; the agent chooses or asks "
        "back, and explains every number.",
        "同樣五個人。各伺服器依提問者的角色說明工具；agent 自行選擇（或反問），每個回答都說明用了哪個工具、資料來源與數字意義。")}</text>']
    body += _mcp_band(lang, guided=True)
    y0, rh = 330, 76
    body.append(f'<rect x="300" y="186" width="470" height="70" rx="10" class="agent"/>'
                f'<text x="535" y="210">AI agent</text>'
                f'<text x="535" y="230" class="s">{t("chooses tools from the role-guided descriptions;", "依角色引導的工具說明自行選擇；")}</text>'
                f'<text x="535" y="247" class="s">{t("asks back when unclear · explains tool, source, meaning", "不清楚就反問 · 說明工具、來源、意義")}</text>'
                f'<path d="M400,186 C400,166 220,166 220,146" class="ln thin dash"/>'
                f'<path d="M535,186 C535,166 600,166 600,146" class="ln thin dash"/>'
                f'<path d="M670,186 C670,170 980,170 980,146" class="ln thin dash"/>'
                f'<path d="M535,256 V{y0 - 34}" class="ln thin"/>')
    heads = [(20, t("Who asks “How are sales doing?”", "誰在問「業績如何？」")),
             (300, t("Role guidance they get (tools/list)", "看到的角色引導（tools/list）")),
             (545, t("Tool the agent chose", "agent 選的工具")),
             (780, t("Answer: number and meaning + tool + source", "回答：數字與意義 ＋ 工具 ＋ 來源"))]
    for x, label in heads:
        body.append(f'<text x="{x}" y="{y0 - 12}" class="l h">{label}</text>')
    # (role, guidance l1, guidance l2, [depts], tool line, answer, tool/source line, ok-note)
    rows = [
        (t("Regional manager A · north", "區域經理 A · 北區"),
         t("“sales” = median daily total", "「業績」＝日營收中位數"), t("per store, last 7 full days", "各店、最近 7 個完整日"),
         ["sales"], "get_sales_statistics · " + t("median", "中位數"),
         t("Median daily sales 206,215 TWD", "日營收中位數 206,215 元"),
         t("Sales MCP · sales DB, N1–N3, 12-10 to 12-16", "銷售部 MCP · 銷售 DB，N1–N3，12-10 至 12-16")),
        (t("Regional manager B · north", "區域經理 B · 北區"),
         t("“sales” = median daily total", "「業績」＝日營收中位數"), t("per store, last 7 full days", "各店、最近 7 個完整日"),
         ["sales"], "get_sales_statistics · " + t("median", "中位數"),
         t("Median daily sales 206,215 TWD", "日營收中位數 206,215 元"),
         t("same tool, same source: same answer as A", "同工具、同來源：與 A 相同")),
        (t("Store manager · S3", "店長 · S3"),
         t("“sales” = own store, total", "「業績」＝自己門市的營收總額"), t("today so far", "今天截至目前"),
         ["sales"], "get_daily_sales_total · " + t("today", "今天"),
         t("S3 total so far today 31,831 TWD", "S3 今天截至 14:20 營收 31,831 元"),
         t("Sales MCP · sales DB, S3, today (not over)", "銷售部 MCP · 銷售 DB，S3，今天（未結束）")),
        (t("Accountant · company", "會計 · 全公司"),
         t("“sales” = month-to-date", "「業績」＝本月至今"), t("revenue and gross margin", "營收與毛利"),
         ["sales", "fin"], t("statistics + gross margin", "統計 ＋ 毛利"),
         t("MTD revenue 6,142,348 · margin 32.0%", "本月營收 6,142,348 元 · 毛利率 32.0%"),
         t("Sales MCP + Finance MCP · sales DB + cost DB", "銷售部＋財務部 MCP · 銷售 DB＋成本 DB")),
        (t("Store manager · N1 + N2", "店長 · 兼任 N1、N2"),
         t("“sales” = own store, total today;", "「業績」＝自己門市今天的總額；"),
         t("manages 2 stores: confirm which", "管理 2 家門市：先確認是哪一家"),
         [], t("no tool called yet", "先不呼叫工具"),
         t("“You manage N1 and N2 — which one?”", "「你管理 N1、N2，要看哪一家？」"),
         t("asks back instead of picking a store for them", "反問，而不是替他挑一家門市")),
    ]
    for i, (role, g1, g2, depts, tool, ans, src) in enumerate(rows):
        y = y0 + i * rh
        h = rh - 12
        body.append(_person(36, y + h // 2))
        body.append(f'<rect x="56" y="{y}" width="230" height="{h}" rx="8" class="ask"/>'
                    f'<text x="68" y="{y + 24}" class="l">{role}</text>'
                    f'<text x="68" y="{y + 45}" class="l s">{t("“How are sales doing?”", "「業績如何？」")}</text>'
                    f'<path d="M286,{y + h // 2} H298" class="ln thin" marker-end="url(#ga)"/>')
        body.append(f'<rect x="300" y="{y}" width="230" height="{h}" rx="8" class="gate new"/>'
                    f'<text x="312" y="{y + 24}" class="l s" style="fill:#1d2330">{g1}</text>'
                    f'<text x="312" y="{y + 44}" class="l s">{g2}</text>'
                    f'<path d="M530,{y + h // 2} H543" class="ln thin" marker-end="url(#ga)"/>')
        if depts:
            c = DEPT[depts[0]][0]
            label = '<tspan fill="#5b6475"> + </tspan>'.join(
                f'<tspan fill="{DEPT[k][0]}">{dn(k)}</tspan>' for k in depts) + f'<tspan fill="{c}"> MCP</tspan>'
            body.append(f'<rect x="545" y="{y}" width="220" height="{h}" rx="8" class="chip" style="stroke:{c};stroke-width:2"/>'
                        f'<text x="557" y="{y + 24}" class="l">{label}</text>'
                        f'<text x="557" y="{y + 45}" class="l s">{tool}</text>')
        else:
            body.append(f'<rect x="545" y="{y}" width="220" height="{h}" rx="8" class="note"/>'
                        f'<text x="557" y="{y + 24}" class="l">{t("Asks back", "反問")}</text>'
                        f'<text x="557" y="{y + 45}" class="l s">{tool}</text>')
        body.append(f'<path d="M765,{y + h // 2} H778" class="ln thin" marker-end="url(#ga)"/>'
                    f'<rect x="780" y="{y}" width="400" height="{h}" rx="8" class="need"/>'
                    f'<text x="794" y="{y + 24}" class="l">{ans}</text>'
                    f'<text x="794" y="{y + 45}" class="l s">{src}</text>'
                    f'<text x="1168" y="{y + 24}" class="r ok">✓</text>')
    # A and B: same role, same question, same answer
    body.append(f'<path d="M1186,{y0 + 6} h6 V{y0 + rh + rh - 18} h-6" class="brace" style="stroke:#0aac23"/>')
    gy = y0 + 5 * rh + 10
    gaps = [("①", t("“Sales” has a meaning for each role", "同一句「業績」，依角色有對應的意義"),
             t("each server rewrites tool descriptions per role", "各伺服器依角色改寫工具說明（tools/list）")),
            ("②", t("Agent knows what fits, still chooses", "agent 知道該用什麼，仍由它選擇"),
             t("it asks back when the role or question is unclear", "角色或問題不清楚時改為反問")),
            ("③", t("Every answer explains itself", "每個回答都說明自己"),
             t("tool, source and meaning come with the number", "數字附上工具、來源與意義"))]
    for j, (n, a, b) in enumerate(gaps):
        x = 20 + j * 390
        body.append(f'<g class="gap okg"><rect x="{x}" y="{gy}" width="370" height="72" rx="8"/>'
                    f'<text x="{x + 14}" y="{gy + 28}" class="l big">{n} ✓ {a}</text>'
                    f'<text x="{x + 14}" y="{gy + 52}" class="l s">{b}</text></g>')
    hgt = gy + 72 + 34
    body.append(f'<text x="1180" y="{hgt - 12}" class="r s">{t("Numbers are illustrative.", "數字為示意。")}</text>')
    return (f'<svg viewBox="0 0 1200 {hgt}" class="v2" role="img" aria-label="'
            f'{t("Method: the same five people, role-guided tool choice, answers that explain themselves", "方法：同樣五個人，依角色引導選工具，回答說明自己")}">'
            f'<defs>{_marker("ga", "#9aa3b2")}</defs>{"".join(body)}</svg>')


def architecture_v2_svg(lang: str) -> str:
    """Target architecture: one MCP server per department; each server filters tools by role, rewrites their
    descriptions for that role, and returns source and definition with every number. The agent still chooses."""
    t = tr(lang)
    zh = lang != "en"
    dn = lambda k: DEPT[k][1] if zh else DEPT[k][2]  # noqa: E731
    o = [f'<defs>{_marker("aa", "#5b6475")}</defs>']
    # client side
    o.append(f'<rect x="20" y="258" width="130" height="74" rx="8" class="ask"/>'
             f'<text x="85" y="290">{t("User", "使用者")}</text><text x="85" y="310" class="s">{t("asks a question", "提問")}</text>'
             f'<rect x="180" y="258" width="150" height="74" rx="8" class="ask"/>'
             f'<text x="255" y="284">{t("Chat backend", "Chat 後端")}</text>'
             f'<text x="255" y="303" class="s">{t("issues JWT", "簽發 JWT")}</text>'
             f'<text x="255" y="320" class="s">{t("role · stores · region", "角色 · 門市 · 區域")}</text>'
             f'<path d="M150,295 H178" class="ln" marker-end="url(#aa)"/><path d="M330,295 H358" class="ln" marker-end="url(#aa)"/>')
    o.append(f'<rect x="360" y="176" width="240" height="238" rx="10" class="agent"/>'
             f'<text x="480" y="204" class="big">AI agent</text>'
             f'<text x="480" y="224" class="s">{t("Claude Haiku · client of 3 MCPs", "Claude Haiku · 3 個 MCP 的 client")}</text>'
             f'<text x="480" y="242" class="s">{t("sends the user’s JWT to each", "每次呼叫都帶上使用者的 JWT")}</text>'
             f'<text x="378" y="278" class="l">{t("• chooses tools itself,", "• 自行選擇工具，")}</text>'
             f'<text x="390" y="297" class="l s">{t("guided by the role-specific", "依伺服器針對角色")}</text>'
             f'<text x="390" y="314" class="l s">{t("descriptions from the servers", "改寫的工具說明")}</text>'
             f'<text x="378" y="344" class="l">{t("• asks back when unclear", "• 不清楚就反問")}</text>'
             f'<text x="378" y="372" class="l">{t("• answer states:", "• 回答說明：")}</text>'
             f'<text x="390" y="391" class="l s">{t("tool · source · meaning", "工具 · 來源 · 意義")}</text>')
    # department MCP servers: operations and finance collapsed, sales expanded
    c_ops, c_sal, c_fin = DEPT["ops"][0], DEPT["sales"][0], DEPT["fin"][0]
    o.append(f'<rect x="660" y="30" width="320" height="64" rx="10" class="mcp" style="stroke:{c_ops}"/>'
             f'<text x="676" y="56" class="l big" style="fill:{c_ops}">{dn("ops")} MCP</text>'
             f'<text x="676" y="78" class="l s">{t("same gates as the sales server", "與銷售部 MCP 相同的關卡")}</text>')
    o.append(f'<rect x="660" y="112" width="320" height="372" rx="10" class="zone" style="stroke:{c_sal};stroke-width:2"/>'
             f'<text x="676" y="138" class="l big" style="fill:{c_sal}">{dn("sales")} MCP</text>')
    gates = [("", t("① Authenticate the JWT (else 401)", "① 驗證 JWT（失敗 401）")),
             ("rb", t("② RBAC: tools/list = allowed tools only", "② RBAC：tools/list 只列出可用工具")),
             ("new", t("③ Role guidance: per-role tool descriptions", "③ 角色引導：依角色改寫工具說明")),
             ("rb", t("④ Authorize call · row scope · masking", "④ 授權 · 列範圍 · 欄位遮蔽")),
             ("new", t("⑤ Result carries source and definition", "⑤ 回傳附上資料來源與定義")),
             ("", t("⑥ Audit log", "⑥ 稽核 log"))]
    for i, (cls, label) in enumerate(gates):
        y = 152 + i * 52
        o.append(f'<rect x="676" y="{y}" width="288" height="40" rx="6" class="gate {cls}"/>'
                 f'<text x="820" y="{y + 25}" style="font-weight:500">{label}</text>')
    o.append(f'<rect x="660" y="502" width="320" height="64" rx="10" class="mcp" style="stroke:{c_fin}"/>'
             f'<text x="676" y="528" class="l big" style="fill:{c_fin}">{dn("fin")} MCP</text>'
             f'<text x="676" y="550" class="l s">{t("same gates as the sales server", "與銷售部 MCP 相同的關卡")}</text>')
    # agent → each server
    for y in (62, 298, 534):
        o.append(f'<path d="M600,295 C630,295 630,{y} 658,{y}" class="ln" marker-end="url(#aa)"/>')
    # databases
    for y, label, c in ((40, t("Inventory DB", "庫存 DB"), c_ops), (268, t("Sales DB", "銷售 DB"), c_sal),
                        (512, t("Cost DB", "成本 DB"), c_fin)):
        o.append(f'<rect x="1030" y="{y}" width="150" height="44" rx="8" class="db"/>'
                 f'<text x="1105" y="{y + 27}">{label}</text>')
    o.append(f'<path d="M980,62 H1028" class="ln" marker-end="url(#aa)"/><path d="M980,290 H1028" class="ln" marker-end="url(#aa)"/>'
             f'<path d="M980,534 H1028" class="ln" marker-end="url(#aa)"/>'
             f'<text x="1105" y="344" class="s">{t("each server: its own", "各伺服器使用自己的")}</text>'
             f'<text x="1105" y="362" class="s">{t("SELECT-only account", "唯讀（SELECT）帳號")}</text>')
    # worked examples
    o.append(f'<rect x="20" y="600" width="560" height="106" rx="8" class="note"/>'
             f'<text x="34" y="624" class="l h">{t("③ What a regional manager sees in tools/list", "③ 區域經理在 tools/list 看到的說明")}</text>'
             f'<text x="34" y="648" class="l code">get_sales_statistics</text>'
             f'<text x="34" y="670" class="l s">{t("“For your role, sales performance usually means the median of daily", "「對你的角色，『業績』通常指北區各店近 7 個完整日的")}</text>'
             f'<text x="34" y="688" class="l s">{t("totals per store, last 7 full days. Ask if the user means otherwise.”", "日營收中位數；若使用者另有所指，請先反問。」")}</text>')
    o.append(f'<rect x="600" y="600" width="580" height="106" rx="8" class="note"/>'
             f'<text x="614" y="624" class="l h">{t("Answer format", "回答格式")}</text>'
             f'<text x="614" y="648" class="l s">{t("Tool: Sales MCP · get_sales_statistics", "工具：銷售部 MCP · get_sales_statistics")}</text>'
             f'<text x="614" y="668" class="l s">{t("Source: sales DB, north stores, 2026-12-10 to 12-16", "來源：銷售 DB，北區門市，2026-12-10 至 12-16")}</text>'
             f'<text x="614" y="688" class="l s">{t("Meaning: median of daily totals = 206,215 TWD", "意義：每日營收的中位數 ＝ 206,215 元")}</text>')
    o.append(f'<text x="1180" y="730" class="r s">{t("Blue: RBAC (existing) · orange: new · numbers are illustrative.", "藍框：RBAC（既有）· 橘框：新增 · 數字為示意。")}</text>')
    return (f'<svg viewBox="0 0 1200 742" class="v2" role="img" aria-label="'
            f'{t("Target architecture with one MCP server per department", "目標架構：一個部門一個 MCP 伺服器")}">{"".join(o)}</svg>')
