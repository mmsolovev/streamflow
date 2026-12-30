from unittest.mock import AsyncMock

from services import nickname_styles as styles


async def test_public_paints_are_batched_and_sanitized(monkeypatch):
    gradient = dict(__typename="PaintLayerTypeLinearGradient", angle=90, repeating=False,
                    stops=[dict(at=0, color=dict(hex="#ABCDEFff")), dict(at=1, color=dict(hex="#FFFFFF"))])
    layers = [dict(opacity=1, ty=gradient)]
    paint = dict(data=dict(layers=layers, shadows=[]))
    request = AsyncMock(return_value={"users": {"u0": {"style": {"activePaint": paint}}, "u1": None}})
    monkeypatch.setattr(styles.SevenTvApi, "_request", request)
    results = await styles.fetch_paints(["100", "200"])
    assert request.await_args.args[1] == {"u0": "100", "u1": "200"}
    assert results["200"] is None
    assert results["100"]["background"] == "linear-gradient(90deg,#ABCDEFff 0%,#FFFFFFff 100%)"
    image = dict(__typename="PaintLayerTypeImage", images=[
        dict(frameCount=1, url="https://example.org/test.webp", scale=1),
        dict(frameCount=20, url="https://cdn.7tv.app/paint/a/layer/b/1x.webp", scale=1),
    ])
    assert styles.paint_style(dict(layers=[dict(opacity=1, ty=image)], shadows=[])) is None


def test_queue_is_bounded_and_deduplicated():
    worker = styles.StyleWorker()
    worker.request(["100", "100", "demo", None])
    assert list(worker.pending) == ["100"]
    worker.request(str(i) for i in range(3000))
    assert len(worker.pending) == 2048
