"""Sandbox-only entry point. Never imported by backend.main."""
import asyncio
import os
from pathlib import Path
import re
import secrets
import socket
import sys
from urllib.parse import urlsplit

ORIGIN = "http://127.0.0.1:15174"
ACTORS = ("Owner", "Streamer", "Admin", "Editor", "Viewer", "Banned")


def guard(port):
    def audit(event, args):
        if event in ("subprocess.Popen", "os.system", "os.startfile", "os.exec", "os.spawn"):
            raise PermissionError("Sandbox: process launch disabled")
        if event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
            # Windows implements socketpair via a temporary local TCP listener.
            pair = getattr(socket, "_fallback_socketpair", None)
            if (pair and event == "socket.connect" and args[-1][0] == "127.0.0.1"
                    and sys._getframe(1).f_code is pair.__code__):
                return
            if args[-1] != ("127.0.0.1", port):
                raise PermissionError("Sandbox: external connection disabled")
        if event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr",
                     "socket.getnameinfo") and args[0] != "127.0.0.1":
            raise PermissionError("Sandbox: external DNS disabled")
        if event == "socket.bind" and args[1][0] != "127.0.0.1":
            raise PermissionError("Sandbox: only loopback is allowed")

    sys.addaudithook(audit)
    if sys.platform == "win32":
        # ConnectEx bypasses the regular socket.connect audit event.
        from asyncio.windows_events import IocpProactor
        original = IocpProactor.connect

        def checked(self, conn, address):
            audit("socket.connect", (conn, address))
            return original(self, conn, address)

        IocpProactor.connect = checked


def validate(url):
    target = urlsplit(url)
    if (target.scheme != "postgresql+asyncpg" or target.hostname != "127.0.0.1"
            or target.port != 15439 or target.username != "sf_sandbox"
            or not re.fullmatch(r"/sandbox_[a-f0-9]{16}", target.path)
            or target.query or target.fragment):
        raise RuntimeError("Unexpected Sandbox database")
    return target


async def verify(target, create):
    import asyncpg

    conn = await asyncpg.connect(host=target.hostname, port=target.port, user=target.username,
                                 password=target.password, database="postgres", ssl=False)
    try:
        directory = Path(await conn.fetchval("SHOW data_directory")).resolve()
        if directory != Path(os.environ["SANDBOX_DATA"]).resolve() or directory.name != "pgdata":
            raise RuntimeError("Unexpected PostgreSQL data directory")
        if create:
            await conn.execute("CREATE DATABASE " + target.path[1:])
    finally:
        await conn.close()


def make_app():
    from fastapi import HTTPException, Request, Response
    from fastapi.responses import JSONResponse, RedirectResponse
    from sqlalchemy import delete, select
    from backend.app import create_app
    from backend.security import sessions
    from database.db import AsyncSessionLocal
    from database.models import User, WebSession
    from services import twitch_ban_service

    # No real Twitch refresh or lifespan background workers.
    twitch_ban_service.needs_ban_check = lambda user_id: False
    app = create_app()
    key = os.environ["SANDBOX_KEY"]
    nonce = secrets.token_hex(24)
    revision = secrets.token_hex(8)

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if (request.headers.get("host") != ORIGIN.split("//")[1]
                or request.headers.get("x-sandbox-key") != key
                or request.headers.get("origin", ORIGIN) != ORIGIN
                or (request.method not in ("GET", "HEAD") and request.headers.get("origin") != ORIGIN)):
            return JSONResponse({"detail": "Sandbox proxy required"}, status_code=403)
        path = request.url.path.rstrip("/")
        if path in ("/api/v1/auth/login", "/api/v1/auth/streamer/login", "/api/v1/auth/callback"):
            return RedirectResponse("/?sandboxLogin=1")
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/sandbox/art/{index}")
    async def cover(index: int):
        # Local illustrations keep the catalog usable with external media blocked.
        hue = index * 137 % 360
        offset = 40 + index * 31 % 100
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 180 240">
          <defs><linearGradient id="sky" x2="0" y2="1">
          <stop stop-color="hsl({hue},68%,20%)"/>
          <stop offset="1" stop-color="hsl({(hue+70)%360},80%,74%)"/></linearGradient></defs>
          <path fill="url(#sky)" d="M0 0h180v240H0z"/>
          <circle cx="{offset}" cy="92" r="36" fill="#ffedbc"/>
          <path fill="#242440" opacity=".7" d="M0 145L55 90L122 154L180 120V240H0Z"/>
          <path fill="#15162a" d="M0 120L60 180L145 113L180 145V240H0Z"/>
          <text x="14" y="219" font-family="monospace" font-size="14" fill="white">ORBIT / {index+1:02d}</text>
        </svg>"""
        return Response(svg, media_type="image/svg+xml")

    @app.get("/api/sandbox/revision")
    async def api_revision():
        return {"revision": revision}

    @app.get("/api/sandbox")
    async def status(request: Request):
        current = 0
        cookie = request.cookies.get("sf_sandbox_session")
        if cookie:
            from utils.time_utils import utc_now_naive
            async with AsyncSessionLocal() as db:
                current = await db.scalar(select(WebSession.user_id).where(
                    WebSession.token_hash == sessions.hash_secret(cookie),
                    WebSession.expires_at > utc_now_naive(),
                )) or 0
        return {"csrf": nonce, "profile": os.environ["SANDBOX_PROFILE"], "current": current}

    @app.post("/api/sandbox/session/{actor_id}")
    async def switch(actor_id: int, request: Request, response: Response):
        if request.headers.get("x-csrf-token") != nonce:
            raise HTTPException(403, "Reload Sandbox")
        if not 0 <= actor_id <= len(ACTORS):
            raise HTTPException(404)
        async with AsyncSessionLocal.begin() as db:
            cookie = request.cookies.get("sf_sandbox_session")
            if cookie:
                await db.execute(delete(WebSession).where(WebSession.token_hash == sessions.hash_secret(cookie)))
            if actor_id:
                user = await db.get(User, actor_id)
                if not user or user.twitch_user_id != str(990000000 + actor_id):
                    raise HTTPException(404)
                issued = await sessions.create_session(db, user.id)
                sessions.attach_session_cookie(response, issued)
                sessions.attach_csrf_cookie(response, issued)
            else:
                sessions.clear_session_cookie(response)
                sessions.clear_csrf_cookie(response)
        return {"ok": True}

    from sandbox import lotto, seventv, nickname_styles
    nickname_styles.mount(app)
    lotto.mount(app)
    seventv.mount(app)
    return app


async def serve():
    import uvicorn
    from database.db import async_engine
    from sandbox.seventv import populate_history
    from sandbox.chat import prepare_chat
    from sandbox.channel import Channel
    from sandbox.dashboard import Dashboard
    from services.lotto_vip import prize_loop
    from sandbox.sources import Sources
    from sandbox.stream import StreamSimulator

    app = make_app()
    await populate_history()
    sources = Sources()
    sources.mount(app)
    simulator = StreamSimulator(await prepare_chat(app, sources))
    simulator.mount(app)
    channel = Channel(simulator, sources.vod)
    channel.mount(app)
    Dashboard(simulator, channel, sources).mount(app)
    await simulator.restore()
    timer = asyncio.create_task(simulator.sample_loop())
    queue = asyncio.create_task(channel.run())
    await app.state.vip.restore()
    prizes = asyncio.create_task(prize_loop(client_factory=app.state.vip.client))
    try:
        config = uvicorn.Config(app, host="127.0.0.1", port=18091, lifespan="off",
                                proxy_headers=False, access_log=False, ws="none")
        await uvicorn.Server(config).serve()
    finally:
        timer.cancel()
        queue.cancel()
        prizes.cancel()
        await asyncio.gather(timer, queue, prizes, return_exceptions=True)
        await async_engine.dispose()


def main(mode):
    url = os.environ["DATABASE_URL"]
    target = validate(url)
    if (Path.cwd() != Path(__file__).resolve().parents[1]
            or Path.cwd().parent != Path(os.environ["SANDBOX_DATA"]).parent
            or (Path.cwd() / ".env").exists()
            or not os.environ.get("SANDBOX_KEY")
            or os.environ.get("TELEGRAM_ENABLED") != "false"
            or os.environ.get("TELEGRAM_BOT_TOKEN")):
        raise RuntimeError("Run via dev.ps1")
    guard(target.port)
    sys.path.insert(0, str(Path.cwd()))
    asyncio.run(verify(target, mode == "create"))
    if mode == "serve":
        # Include short manual broadcasts, even after a hot restart of the worker.
        os.environ["STREAM_MIN_AGGREGATE_SECONDS"] = "0"
        asyncio.run(serve())
    else:
        from alembic import command
        from alembic.config import Config
        command.upgrade(Config("alembic.ini"), "head")
        if mode == "create":
            from sandbox.seed import populate
            asyncio.run(populate(url, ACTORS, os.environ["SANDBOX_PROFILE"]))


if __name__ == "__main__":
    main(sys.argv[1])
