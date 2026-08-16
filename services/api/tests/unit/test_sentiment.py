from app.modules.chat.sentiment import analyze_sentiment


def test_negative_detected():
    assert analyze_sentiment("这个系统太糟糕了，一直报错！").label == "negative"


def test_urgent_detected():
    r = analyze_sentiment("请立刻马上帮我处理这个故障！")
    assert r.label == "negative" and r.urgent


def test_neutral():
    assert analyze_sentiment("你好，请介绍一下自己。").label == "neutral"


def test_negated_negative_words_not_negative():
    for text in ["没问题", "系统运行没问题", "我的问题解决了"]:
        assert analyze_sentiment(text).label != "negative"


def test_urgent_positive_kept_positive():
    r = analyze_sentiment("太好了，请马上处理")
    assert r.urgent and r.label == "positive"


def test_now_precision():
    assert analyze_sentiment("现在就要").urgent
    assert not analyze_sentiment("现在是几点").urgent


def test_positive_without_urgent_uses_enthusiastic_tone():
    r = analyze_sentiment("系统做得太好了，非常满意！")
    assert r.label == "positive"
    assert not r.urgent
    assert r.tone == "enthusiastic"


def test_negative_uses_calm_tone():
    r = analyze_sentiment("系统一直报错，太糟糕了")
    assert r.label == "negative"
    assert not r.urgent
    assert r.tone == "calm"


def test_urgent_english_words():
    r = analyze_sentiment("this is urgent, please fix it asap immediately")
    assert r.urgent
    assert r.tone == "urgent"


def test_negated_repeated_negative_words_counted_once_each():
    # 「没问题」被否定不计；「报错」重复出现应计数为负面
    r = analyze_sentiment("没问题，但报错报错")
    assert r.label == "negative"
