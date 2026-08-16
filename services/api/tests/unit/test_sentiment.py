from app.modules.chat.sentiment import analyze_sentiment


def test_negative_detected():
    assert analyze_sentiment("这个系统太糟糕了，一直报错！").label == "negative"


def test_urgent_detected():
    r = analyze_sentiment("请立刻马上帮我处理这个故障！")
    assert r.label == "negative" and r.urgent


def test_neutral():
    assert analyze_sentiment("你好，请介绍一下自己。").label == "neutral"
