# -*- coding: utf-8 -*-
"""產業分類：關鍵字比對 + 股票代號比對。

公司與產業的關係全部寫在 data/industries.json 與 data/stocks.json，
程式碼裡不硬編任何一家公司——要加產業、加股票都只改 JSON。
"""
import re


# IP 也可能是角色、作品或網路位址，單靠搜尋來源不能判為 IC 設計。
_IP = re.compile(r"(?<![a-z0-9_])IP(?![a-z0-9_])", re.I)
_CHIP = re.compile(
    r"半導體|晶片|芯片|晶圓|製程節點|矽智財|矽驗證|處理器核心|"
    r"(?<![a-z0-9_])(?:ASIC|FPGA|SoC|EDA|RISC-V|SerDes|DDR[345]?|PCIe|"
    r"semiconductor|silicon|chip|foundry|RTL)(?![a-z0-9_])", re.I)
_OTHER_IP = re.compile(r"氣球|巡遊|卡通|公仔|動漫|漫畫|影視|遊戲聯動|"
                       r"IP\s*(?:位址|地址|封鎖|存取)|封IP|IP address", re.I)


def _chip_ip(text):
    # 不讓摘要裡另一段不相干的半導體新聞替娛樂 IP 背書。
    for fragment in re.split(r"[。！？!?；;\n]", text):
        if _IP.search(fragment) and _CHIP.search(fragment) and not _OTHER_IP.search(fragment):
            return True
    return False


def build_matchers(industries, stocks):
    """先把每個產業的關鍵字編成一條 regex，比一則一則字串比對快得多。"""
    matchers = []
    excluders = {}
    for ind in industries:
        ex = [k for k in ind.get("exclude", []) if k]
        if ex:
            excluders[ind["id"]] = re.compile("|".join(re.escape(k) for k in ex), re.I)
        kws = [k for k in ind.get("keywords", []) if k]
        if ind["id"] == "ic-design":
            kws = [k for k in kws if k.lower() != "ip"]
        if not kws:
            continue
        # 英文關鍵字要求詞邊界，中文不需要（中文沒有空白分詞）
        parts = []
        for k in sorted(kws, key=len, reverse=True):
            if ind["id"] == "ic-design":
                if k.lower() == "ic設計":
                    parts.append(r"(?<![a-z0-9_])IC\s*設計")
                    continue
                if k.isascii():
                    parts.append(r"(?<![a-z0-9_])%s(?![a-z0-9_])" % re.escape(k))
                    continue
            e = re.escape(k)
            parts.append(r"\b%s\b" % e if re.match(r"^[\x00-\x7f]+$", k) else e)
        matchers.append((ind["id"], re.compile("|".join(parts), re.I)))
    code2ind = {}
    for s in stocks:
        code2ind[s["code"]] = s.get("industries", [])
    return matchers, code2ind, excluders


def classify(items, industries, stocks):
    """替每一則標上 industries（可能多個，也可能空）。"""
    matchers, code2ind, excluders = build_matchers(industries, stocks)
    valid = {i["id"] for i in industries}
    check_ip = any(i["id"] == "ic-design" and
                   any(k and k.lower() == "ip" for k in i.get("keywords", []))
                   for i in industries)
    for it in items:
        hits = set()
        text = it["title"] + " " + it.get("summary", "")
        for iid, rx in matchers:
            if not rx.search(text):
                continue
            # 排除字：例如「機器人」會吃到「聊天機器人」，那不是這個產業的新聞
            ex = excluders.get(iid)
            if ex and ex.search(text):
                continue
            hits.add(iid)
        if check_ip and (_chip_ip(it["title"]) or _chip_ip(it.get("summary", ""))):
            ex = excluders.get("ic-design")
            if not ex or not ex.search(text):
                hits.add("ic-design")
        # 重大訊息／月營收帶著股票代號，直接查表對應到產業
        if it.get("code") and it["code"] in code2ind:
            hits.update(code2ind[it["code"]])
        # 保留其他產業搜尋提示，但排除字優先；IC 設計必須有內文或代號佐證。
        hint = it.get("hint")
        if hint in valid and hint != "ic-design":
            ex = excluders.get(hint)
            if not ex or not ex.search(text):
                hits.add(hint)
        it["industries"] = sorted(hits)
    return items


def industry_stocks(ind, stocks):
    """產業對應的股票：industries.json 寫的 + stocks.json 反查，兩邊聯集。"""
    codes = list(ind.get("stocks", []))
    for s in stocks:
        if ind["id"] in s.get("industries", []) and s["code"] not in codes:
            codes.append(s["code"])
    name = {s["code"]: s["name"] for s in stocks}
    return [{"code": c, "name": name.get(c, "")} for c in codes if c in name]
