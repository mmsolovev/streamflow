from services.seventv_service import extract_emote_id


def test_extracts_emote_id_from_7tv_links() -> None:
    assert extract_emote_id("https://7tv.app/emotes/01F6R78CX0000B4N55W5NM7498/Example") == (
        "01F6R78CX0000B4N55W5NM7498"
    )
    assert extract_emote_id("https://7tv.io/emotes/603caa69fccf9c40e807ab87?x=1") == (
        "603caa69fccf9c40e807ab87"
    )


def test_rejects_non_7tv_or_malformed_links() -> None:
    assert extract_emote_id("https://example.com/emotes/603caa69fccf9c40e807ab87") is None
    assert extract_emote_id("https://7tv.app/emotes/not-an-id") is None
    assert extract_emote_id("603caa69fccf9c40e807ab87") is None
