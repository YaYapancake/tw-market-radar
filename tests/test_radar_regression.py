"""離線回歸。與既有 tests/test_pipeline.py 共用相同呼叫順序。"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import classify as C
import normalize as N
import dedupe as D
import score as S

T = datetime(2026, 12, 28, 8, 30, 22, 959526, tzinfo=timezone(timedelta(hours=8)))
IC = "ic-design"
IND = [{"id": IC, "keywords": ["IC設計", "IP", "矽智財", "EDA", "fabless", "晶片設計", "SoC"]},
       {"id": "robotics", "keywords": ["機器人"], "exclude": ["聊天機器人"]},
       {"id": "asic", "keywords": ["ASIC"]}]
STOCKS = [{"code": c, "industries": [IC]} for c in ("2454", "2379", "3034")]


def item(title, num=1, age=1, kind="news", **kwargs):
    t = T - timedelta(hours=age)
    row = dict(title=title, source="測試", url="https://offline.invalid/%s" % num,
               source_type=kind, _dt=t, published_at=t.isoformat(), summary="")
    row.update(kwargs)
    return row


def prepare(rows):
    with patch.object(N, "now", return_value=T):
        return C.classify(N.normalize(rows), IND, STOCKS)


def events(rows):
    return D.cluster(D.dedupe(prepare(rows)))


def scores(evs):
    with patch.object(S, "now", return_value=T):
        return S.compute(IND, evs, {})[0]


def test_ip_actual_balloon_both_versions_with_hint():
    for section in ("港聞", "圖片看世界"):
        t = "【Emily】人氣IP氣球啟德出巡 Q版城城騎師壓軸 - 20261228 - %s - 明報新聞網" % section
        assert IC not in prepare([item(t, _hint=IC, _broad=False)])[0]["industries"]


def test_ip_keyword_and_hint_are_independent_risks():
    for title in ("動漫 IP 授權", "IP address 存取限制", "角色IP氣球", "IP", "Merry Balloon Parade", "VIP 新聞", "IPC 工業電腦"):
        for hint in (None, IC):
            assert IC not in prepare([item(title, _hint=hint)])[0]["industries"], title


def test_ip_positive_context_and_spacing():
    for t in ("矽智財業者", "高價 IC 設計五虎", "IC設計", "半導體IP授權", "晶片 IP 授權",
              "新款SoC量產", "強化EDA合作", "Silicon IP licensing", "ASIC IP 授權"):
        assert IC in prepare([item(t)])[0]["industries"], t


def test_ip_summary_and_ambiguous_acronyms():
    assert IC in prepare([item("授權大單", summary="晶片IP授權簽約")])[0]["industries"]
    assert IC not in prepare([item("IP 氣球", summary="半導體展望")])[0]["industries"]
    assert IC not in prepare([item("半導體廠贊助人氣 IP 氣球")])[0]["industries"]
    assert IC not in prepare([item("半導體市場。動漫 IP 大展")])[0]["industries"]


def test_exclusion_applies_to_hint_and_code_remains_authoritative():
    assert prepare([item("聊天機器人", _hint="robotics")])[0]["industries"] == []
    assert prepare([item("公告", kind="official", _code="2454")])[0]["industries"] == [IC]
    assert prepare([item("產業訊息", _hint="asic")])[0]["industries"] == ["asic"]


def test_ten_quote_pages_and_real_article():
    # 前六個名稱來自快照的 members，後四個是合成對照。
    names = "勤美 信大 力肯 明泰 立德 統一 樣本甲 樣本乙 樣本丙 樣本丁".split()
    rows = [item(n+" - 分時圖 - MoneyDJ理財網", i, source="MoneyDJ",
                 summary="MoneyDJ理財網 分時圖 即時走勢 成交量 股價 走勢圖") for i,n in enumerate(names)]
    real = "IC設計股盤中急漲，從分時圖看量價變化 - MoneyDJ理財網"
    ev = events(rows+[item(real, 99, source="MoneyDJ")])
    assert [(e["title"], e["count"]) for e in ev] == [(real, 1)]


def test_etf_templates_and_ordinary_price_headlines():
    rows = [item("甲 - 分時圖"), item("乙 - 分時圖 - ETF - MoneyDJ理財網"),
            item("丙 - 價格 - ETF - MoneyDJ理財網"), item("丁 - 績效 - ETF - MoneyDJ理財網")]
    assert prepare(rows) == []
    assert len(prepare([item("ETF 價格與績效如何解讀"), item("投資人如何看分時圖")])) == 2


def rev(code, name, month="11511", yoy="+55.1%", num=1):
    return item(f"{code} {name}｜月營收年增 {yoy}",num,age=260,kind="official",
                _code=code, _snapshot=True, source="證交所·月營收", summary="資料月份 "+month)


def test_different_issuers_same_industry_and_month():
    rows = [rev(c,n,num=i) for i,(c,n) in enumerate([("2379","瑞昱"),("2454","聯發科"),("3034","聯詠")])]
    assert len(events(rows)) == 3
    assert len(D.cluster(prepare(rows),threshold=0)) == 3


def test_same_issuer_distinct_months_and_exact_duplicate():
    one = rev("2454","聯發科")
    two = rev("2454","聯發科",month="11510")
    ev = events([one,dict(one),two])
    assert len(ev)==2 and all(e["count"]==1 for e in ev)
    assert len({e["id"] for e in ev})==2


def test_different_codes_same_url_and_title():
    rows = [item("月營收年增 +55.1%",kind="official",_code=c) for c in ("2454","2379")]
    ev = events(rows)
    assert len(ev)==2 and len({e["id"] for e in ev})==2


def test_official_negative_ky_and_fallback():
    row=rev("2454","公司-KY",yoy="-44.4%")
    del row["_code"]
    x = prepare([row])[0]
    assert x["title_key"]==row["title"] and x["code"]=="2454" and x["industries"]==[IC]


def test_unknown_issuers_and_mixed_official_kinds():
    rows = [item(n+"｜月營收年增 +38.8%",i,kind="official") for i,n in enumerate(("甲","乙"))]
    rows += [rev("2454","聯發科",num=4),item("2454 聯發科｜重大訊息",5,kind="official",_code="2454")]
    assert len(D.cluster(prepare(rows), threshold=0))==4


def test_cross_day_cluster_keeps_member_clock():
    ev = D.cluster(prepare([item("IC設計 法說會",1,age=24),item("IC設計 法說會",2,age=24.01)]))
    assert len(ev)==1
    s = scores(ev)[IC]
    assert (s["news_all"],s["event_count"],s["acceleration"]) == (2,1,100.0)
    ev = D.cluster(prepare([item("IC設計 法說會",1,age=1),item("IC設計 法說會",2,age=26),
                            item("IC設計 法說會",3,age=48)]))
    assert scores(ev)[IC]["acceleration"]==0.0


def test_industry_and_source_do_not_leak():
    rows = prepare([item("ASIC 大單",1),item("ASIC 大單",2,kind="social"),
                    item("ASIC 大單",3,age=30,_broad=False)])
    rows[2]["industries"]=["asic", IC]
    ev=D.cluster(rows)
    assert len(ev)==1
    s=scores(ev)
    assert (s["asic"]["news_count"],s["asic"]["news_all"],s["asic"]["social_mentions"])==(1,2,1)
    assert (s[IC]["news_count"],s[IC]["news_all"],s[IC]["social_mentions"],s[IC]["acceleration"])==(0,1,0,-100.0)


def test_display_cap_does_not_truncate_score():
    ev=D.cluster(prepare([item("IC設計 大單", i, age=1 if i<4 else 40) for i in range(10)]))
    assert len(ev)==1 and len(ev[0]["members"])==6
    s=scores(ev)[IC]
    assert s["news_all"]==10 and s["acceleration"]==33.3


def test_legacy_event_without_private_fields():
    s = scores([dict(industries=[IC],source_types=["news"],count=3,broad_count=1,_dt=T)])[IC]
    assert (s["news_count"],s["news_all"],s["acceleration"])==(1,3,100.0)
