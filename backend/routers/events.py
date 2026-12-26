import asyncio
import re
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, HTTPException

from backend.deps import EditorDep, SessionDep, StreamerIdDep
from backend.repositories.events import clip_candidates, get_recap, save_video
from backend.schemas.events import ClipAwards, Video, VideoInput, YearRecap
from services.recap_service import LOOKUP_ERRORS, clip_awards, fill_avatars

router = APIRouter(prefix="/events/ng2027", tags=["events"])


def youtube_id(url: str) -> str:
    try:
        parsed = urlsplit(url.strip())
        path = parsed.path.strip("/")
        video = ""
        if parsed.netloc.lower() == "youtu.be":
            video = path
        elif parsed.netloc.lower() in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
            if path == "watch":
                video = parse_qs(parsed.query).get("v", [""])[0]
            elif path.startswith(("shorts/", "embed/", "live/")):
                video = path.split("/", 1)[1]
        if parsed.scheme in {"https", "http"} and re.fullmatch(r"[a-zA-Z0-9_-]{11}", video):
            return video
    except ValueError:
        pass
    raise HTTPException(422, detail={"code": "invalid_video", "message": "Укажите ссылку на видео YouTube."})


@router.get("")
async def recap(session: SessionDep, streamer_id: StreamerIdDep) -> YearRecap:
    data = await get_recap(session, streamer_id)
    await session.close()
    await fill_avatars(data["chatters"])
    return YearRecap(**data)


@router.get("/clips")
async def clips(session: SessionDep) -> ClipAwards:
    candidates = await clip_candidates(session)
    await session.close()
    try:
        async with asyncio.timeout(15):
            return ClipAwards(**await clip_awards(candidates))
    except LOOKUP_ERRORS as exc:
        raise HTTPException(503, detail={"code": "clips_unavailable",
                                         "message": "Не удалось проверить клипы на Twitch."}) from exc


@router.patch("/video")
async def update_video(body: VideoInput, session: SessionDep, _editor: EditorDep) -> Video:
    video_id = youtube_id(body.url) if body.url is not None else None
    await save_video(session, video_id)
    return Video(youtube_id=video_id)
