from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from database.db import Base


# =====================================================
# CORE DOMAIN
# =====================================================


class Game(Base):
    __tablename__ = "games"

    id = Column(Integer, primary_key=True)
    name = Column(Text, nullable=False, unique=True)
    review_links = Column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    slug = Column(Text, unique=True)
    game_type = Column(String(20))
    # Twitch category id: переименование категории не должно создавать новую игру.
    twitch_category_id = Column(Text)
    parent_game_id = Column(Integer, ForeignKey("games.id"))
    franchise_id = Column(Integer, ForeignKey("games_franchises.id"))
    hltb_last_refresh_attempt_at = Column(DateTime)
    created_at = Column(DateTime)
    updated_at = Column(DateTime)

    __table_args__ = (
        Index("ix_games_twitch_category_id", "twitch_category_id"),
    )

    aliases = relationship("GameAlias", back_populates="game", cascade="all, delete-orphan")
    stream_games = relationship("StreamGame", back_populates="game", cascade="all, delete-orphan")
    igdb_metadata = relationship("GameMetadataIGDB", back_populates="game", uselist=False, cascade="all, delete-orphan")
    hltb_metadata = relationship("GameMetadataHLTB", back_populates="game", uselist=False, cascade="all, delete-orphan")
    twitchtracker_metadata = relationship(
        "GameMetadataTwitchTracker",
        back_populates="game",
        uselist=False,
        cascade="all, delete-orphan",
    )
    twitch_categories = relationship(
        "GameTwitchCategory",
        back_populates="game",
        cascade="all, delete-orphan",
    )
    game_stats = relationship("GameStats", back_populates="game", uselist=False, cascade="all, delete-orphan")


class Stream(Base):
    __tablename__ = "streams"

    id = Column(Integer, primary_key=True)
    external_id = Column(Text, unique=True)
    title = Column(Text)
    started_at = Column(DateTime, index=True)
    ended_at = Column(DateTime)
    duration_minutes = Column(Integer)
    avg_viewers = Column(Integer)
    max_viewers = Column(Integer)
    followers_gained = Column(Integer)
    views_gained = Column(Integer)
    created_at = Column(DateTime)
    updated_at = Column(DateTime)

    stream_games = relationship(
        "StreamGame",
        back_populates="stream",
        cascade="all, delete-orphan",
        order_by="StreamGame.position",
    )
    stream_recordings = relationship("StreamRecording", back_populates="stream", cascade="all, delete-orphan")
    streamers_on_stream = relationship("User", secondary="streamers_on_stream", backref="streams_on")
    titles = relationship("StreamTitle", back_populates="stream", cascade="all, delete-orphan",
                          order_by="StreamTitle.started_at")


class StreamTitle(Base):
    __tablename__ = "stream_titles"

    id = Column(BigInteger, primary_key=True)
    stream_id = Column(Integer, ForeignKey("streams.id"), nullable=False, index=True)
    title = Column(Text, nullable=False)
    started_at = Column(DateTime, nullable=False)
    is_initial = Column(Boolean, default=False)
    created_at = Column(DateTime)

    stream = relationship("Stream", back_populates="titles")


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    twitch_user_id = Column(Text, unique=True)
    birthday_calendar_day_id = Column(Integer, ForeignKey("calendar_days.id"))
    birthday_set_at = Column(DateTime)
    birthday_changed_at = Column(DateTime)
    # Twitch affiliation flag (partner/affiliate), NOT the project staff role.
    is_streamer = Column(Boolean, default=False, server_default="false")
    role = Column(String(20), nullable=False, server_default="user", default="user")
    duels_win = Column(Integer)
    duels_lose = Column(Integer)
    duels_draw = Column(Integer)
    created_at = Column(DateTime)

    profiles = relationship("UserProfile", back_populates="user")

    __table_args__ = (
        CheckConstraint(
            "role IN ('owner', 'streamer', 'admin', 'editor', 'user')",
            name="ck_users_role",
        ),
        Index("ix_users_role", "role"),
    )

    @property
    def current_profile(self):
        return next((p for p in self.profiles if p.is_current), None)


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    login = Column(Text)
    display_name = Column(Text)
    profile_image_url = Column(Text)
    twitch_url = Column(Text)
    first_seen_at = Column(DateTime)
    last_seen_at = Column(DateTime)
    is_current = Column(Boolean, default=True)
    updated_at = Column(DateTime)
    __table_args__ = (
        Index("ix_user_profiles_login", "login"),
        Index("ix_profiles_current_lower_login", func.lower(login), postgresql_where=text("is_current")),
        Index("ix_user_profiles_current_unique", "user_id", unique=True, postgresql_where=text("is_current")),
    )

    user = relationship("User", back_populates="profiles")


class Duels(Base):
    __tablename__ = "duels"

    id = Column(BigInteger, primary_key=True)
    challenger_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    target_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    winner_id = Column(Integer, ForeignKey("users.id"))
    is_draw = Column(Boolean, default=False, server_default="false")
    created_at = Column(DateTime, nullable=False)


class GamesFranchise(Base):
    __tablename__ = "games_franchises"

    id = Column(Integer, primary_key=True)
    name = Column(Text, nullable=False, unique=True)


class Tag(Base):
    """Unified taxonomy for game, platform, and stream tags."""

    __tablename__ = "tags"

    id = Column(Integer, primary_key=True)
    name = Column(Text, nullable=False)
    tag_type = Column(String(20), nullable=False)
    slug = Column(Text)
    abbreviation = Column(Text)
    created_at = Column(DateTime)
    __table_args__ = (
        CheckConstraint("tag_type IN ('genre', 'platform', 'stream')", name="ck_tags_type"),
        UniqueConstraint("name", "tag_type", name="uq_tags_name_type"),
        Index("ix_tags_type", "tag_type"),
    )


class Movie(Base):
    """A watched film or a single watched TV episode, independent of streams."""

    __tablename__ = "movies"

    id = Column(Integer, primary_key=True)
    viewed_at = Column(DateTime, nullable=False, index=True)
    title = Column(Text, nullable=False)
    original_title = Column(Text)
    year = Column(Integer)
    kind = Column(String(20), nullable=False, server_default="movie")
    series_title = Column(Text)
    series_original_title = Column(Text)
    season_number = Column(Integer)
    episode_number = Column(Integer)
    kinopoisk_rating = Column(Numeric(3, 1))
    imdb_rating = Column(Numeric(3, 2))
    url = Column(Text)
    created_at = Column(DateTime)
    updated_at = Column(DateTime)

    tags = relationship("MovieTag", back_populates="movie", cascade="all, delete-orphan")
    recordings = relationship("MovieRecording", back_populates="movie", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("kind IN ('movie', 'series')", name="ck_movies_kind"),
        Index("ix_movies_kind", "kind"),
    )


class MovieTag(Base):
    """Tags shown for movies (initially «Фильм» and «Сериал»)."""

    __tablename__ = "movie_tags"

    id = Column(Integer, primary_key=True)
    movie_id = Column(Integer, ForeignKey("movies.id", ondelete="CASCADE"), nullable=False)
    name = Column(Text, nullable=False)
    created_at = Column(DateTime)

    movie = relationship("Movie", back_populates="tags")

    __table_args__ = (
        UniqueConstraint("movie_id", "name", name="uq_movie_tags_movie_name"),
        Index("ix_movie_tags_name", "name"),
    )


class MovieRecording(Base):
    """A recording link that may be shared by several watched entries."""

    __tablename__ = "movie_recordings"

    id = Column(Integer, primary_key=True)
    movie_id = Column(Integer, ForeignKey("movies.id", ondelete="CASCADE"), nullable=False)
    url = Column(Text, nullable=False)
    created_at = Column(DateTime)

    movie = relationship("Movie", back_populates="recordings")

    __table_args__ = (
        UniqueConstraint("movie_id", "url", name="uq_movie_recordings_movie_url"),
        Index("ix_movie_recordings_url", "url"),
    )


class EventVideo(Base):
    __tablename__ = "event_videos"

    year = Column(Integer, primary_key=True, autoincrement=False)
    youtube_id = Column(String(11), nullable=False)


class Clip(Base):
    __tablename__ = "clips"
    __table_args__ = (
        Index("ix_clips_twitch_video_id", "twitch_video_id"),
        Index("ix_clips_deleted_at", "deleted_at"),
    )

    id = Column(BigInteger, primary_key=True)
    external_id = Column(Text, unique=True, nullable=False)
    stream_id = Column(Integer, ForeignKey("streams.id"), nullable=False)
    game_id = Column(Integer, ForeignKey("games.id"))
    creator_user_id = Column(Integer, ForeignKey("users.id"))
    title = Column(Text, nullable=False)
    url = Column(Text, nullable=False)
    thumbnail_url = Column(Text)
    notes = Column(Text)
    twitch_video_id = Column(Text)
    created_at = Column(DateTime, nullable=False)
    clip_offset_seconds = Column(Integer)
    duration_seconds = Column(Integer)
    views_count = Column(Integer)
    synced_at = Column(DateTime)
    last_checked_at = Column(DateTime)
    missing_checks = Column(Integer, nullable=False, default=0, server_default="0")
    deleted_at = Column(DateTime)


class MediaAsset(Base):
    """An external media URL or a file stored in the persistent media volume."""

    __tablename__ = "media_assets"

    id = Column(BigInteger, primary_key=True)
    storage_kind = Column(String(10), nullable=False)
    url = Column(Text)
    storage_key = Column(Text, unique=True)
    original_filename = Column(Text)
    mime_type = Column(String(100))
    size_bytes = Column(BigInteger)
    sha256 = Column(String(64))
    source = Column(String(30), nullable=False, default="manual", server_default="manual")
    source_ref = Column(Text)
    created_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, nullable=False)
    __table_args__ = (
        CheckConstraint(
            "(storage_kind = 'url' AND url IS NOT NULL) OR "
            "(storage_kind = 'file' AND storage_key IS NOT NULL)",
            name="ck_media_assets_storage_reference",
        ),
        CheckConstraint(
            "storage_kind IN ('url', 'file')",
            name="ck_media_assets_storage_kind",
        ),
        Index("ix_media_assets_source", "source"),
        Index("ix_media_assets_sha256", "sha256"),
    )


class GameMediaAsset(Base):
    """Game artwork links. Different sources can coexist for one role."""

    __tablename__ = "game_media_assets"

    id = Column(BigInteger, primary_key=True)
    game_id = Column(Integer, ForeignKey("games.id", ondelete="CASCADE"), nullable=False)
    asset_id = Column(BigInteger, ForeignKey("media_assets.id"), nullable=False)
    role = Column(String(30), nullable=False, default="cover", server_default="cover")
    source = Column(String(30), nullable=False)
    created_at = Column(DateTime, nullable=False)
    __table_args__ = (
        UniqueConstraint("game_id", "role", "source", name="uq_game_media_role_source"),
        Index("ix_game_media_assets_asset_id", "asset_id"),
    )


class StreamRecordingMedia(Base):
    """Recording preview links from Twitch, Telegram, or manual overrides."""

    __tablename__ = "stream_recording_media"

    id = Column(BigInteger, primary_key=True)
    recording_id = Column(
        BigInteger,
        ForeignKey("stream_recordings.id", ondelete="CASCADE"),
        nullable=False,
    )
    asset_id = Column(BigInteger, ForeignKey("media_assets.id"), nullable=False)
    role = Column(String(30), nullable=False)
    created_at = Column(DateTime, nullable=False)
    __table_args__ = (
        UniqueConstraint("recording_id", "role", name="uq_recording_media_role"),
        Index("ix_stream_recording_media_asset_id", "asset_id"),
    )


class SocialLink(Base):
    """Editable social destination shown in the channel dropdown."""

    __tablename__ = "social_links"

    id = Column(Integer, primary_key=True)
    service_key = Column(String(40), nullable=False, unique=True)
    name = Column(Text, nullable=False)
    url = Column(Text, nullable=False, default="#", server_default="#")
    description = Column(Text, nullable=False, default="", server_default="")
    icon_asset_id = Column(BigInteger, ForeignKey("media_assets.id"))
    sort_order = Column(Integer, nullable=False, default=0, server_default="0")
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, nullable=False)
    __table_args__ = (Index("ix_social_links_active_order", "is_active", "sort_order"),)


class ClipSyncState(Base):
    """Durable checkpoints for bounded Twitch clip synchronization."""

    __tablename__ = "clip_sync_state"

    state_key = Column(String(64), primary_key=True)
    cursor_at = Column(DateTime)
    last_completed_at = Column(DateTime)
    updated_at = Column(DateTime, nullable=False)


class ClipSyncJob(Base):
    """Delayed per-stream clip refresh, scheduled after stream finalization."""

    __tablename__ = "clip_sync_jobs"

    id = Column(BigInteger, primary_key=True)
    stream_id = Column(Integer, ForeignKey("streams.id"), nullable=False, unique=True)
    check_at = Column(DateTime, nullable=False)
    status = Column(String(20), nullable=False, default="pending", server_default="pending")
    attempts = Column(Integer, nullable=False, default=0, server_default="0")
    last_error = Column(Text)
    completed_at = Column(DateTime)
    created_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, nullable=False)
    __table_args__ = (
        Index("ix_clip_sync_jobs_status_check_at", "status", "check_at"),
    )


clip_tags = Table(
    "clip_tags",
    Base.metadata,
    Column("clip_id", BigInteger, ForeignKey("clips.id"), nullable=False, primary_key=True),
    Column("tag", Text, nullable=False, primary_key=True),
    Column("normalized_tag", Text, nullable=False),
    Index("ix_clip_tags_normalized_tag", "normalized_tag"),
    UniqueConstraint("clip_id", "normalized_tag", name="uq_clip_tags_clip_normalized"),
)


class CalendarDay(Base):
    __tablename__ = "calendar_days"

    id = Column(Integer, primary_key=True)
    day = Column(SmallInteger, nullable=False)
    month = Column(SmallInteger, nullable=False)
    day_of_year = Column(SmallInteger)
    __table_args__ = (
        UniqueConstraint("month", "day", name="uq_calendar_days_month_day"),
    )


class Holiday(Base):
    __tablename__ = "holidays"

    id = Column(Integer, primary_key=True)
    calendar_day_id = Column(Integer, ForeignKey("calendar_days.id"), nullable=False)
    name = Column(Text, nullable=False)
    description = Column(Text)
    created_at = Column(DateTime)
    __table_args__ = (
        Index("ix_holidays_calendar_day_id", "calendar_day_id"),
    )


class FamousPerson(Base):
    __tablename__ = "famous_persons"

    id = Column(Integer, primary_key=True)
    calendar_day_id = Column(Integer, ForeignKey("calendar_days.id"), nullable=False)
    full_name = Column(Text, nullable=False)
    profession = Column(String(50))
    description = Column(Text)
    wiki_url = Column(Text)
    image_url = Column(Text)
    created_at = Column(DateTime)
    __table_args__ = (
        Index("ix_famous_persons_calendar_day_id", "calendar_day_id"),
    )


class BotCommand(Base):
    __tablename__ = "bot_commands"

    id = Column(Integer, primary_key=True)
    name = Column(String(50), nullable=False, unique=True)
    description = Column(Text, nullable=False)
    details = Column(Text)
    examples = Column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    # user | editor | admin — minimum site role allowed to view the command.
    access_level = Column(String(20), nullable=False, default="user", server_default="user")
    created_at = Column(DateTime)
    is_visible = Column(Boolean, nullable=False, default=True, server_default="true")
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    bot_name = Column(String(50), nullable=False, default="self", server_default="self")
    __table_args__ = (
        CheckConstraint(
            "access_level IN ('user', 'editor', 'admin')",
            name="ck_bot_commands_access_level",
        ),
        Index("ix_bot_commands_access_level", "access_level"),
    )


class BotCommandAlias(Base):
    __tablename__ = "bot_command_aliases"

    id = Column(Integer, primary_key=True)
    command_id = Column(Integer, ForeignKey("bot_commands.id"), nullable=False)
    alias = Column(String(50), nullable=False, unique=True)


class CommandUsageLog(Base):
    __tablename__ = "command_usage_logs"

    id = Column(BigInteger, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    streamer_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    command_id = Column(Integer, ForeignKey("bot_commands.id"), nullable=False)
    # Стрим, во время которого вызвана команда; NULL для вызовов вне стрима.
    stream_id = Column(Integer, ForeignKey("streams.id"))
    # Алиас, которым фактически вызвали команду (может отличаться от name).
    invoked_name = Column(Text)
    # Twitch message id — связь с chat_messages.twitch_message_id.
    twitch_message_id = Column(Text)
    created_at = Column(DateTime, nullable=False)
    __table_args__ = (
        Index("ix_command_usage_logs_user_id", "user_id"),
        Index("ix_command_usage_logs_command_id", "command_id"),
        Index("ix_command_usage_logs_streamer_id", "streamer_id"),
        Index("ix_command_usage_logs_created_at", "created_at"),
        Index("ix_command_usage_logs_stream_id", "stream_id"),
        Index("ix_command_usage_logs_twitch_message_id", "twitch_message_id"),
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(BigInteger, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    streamer_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    message = Column(Text, nullable=False)
    # Twitch message id: дедуп повторных доставок EventSub.
    twitch_message_id = Column(Text)
    # streams.id; NULL, если сообщение пришло вне активного стрима.
    stream_id = Column(Integer, ForeignKey("streams.id"))
    # Логируется только основной канал; колонка — для диагностики.
    channel_login = Column(Text)
    is_command = Column(Boolean, nullable=False, default=False, server_default="false")
    reply_parent_message_id = Column(Text)
    # Точечное удаление по запросу (переписка с пользователем, chat clear).
    deleted_at = Column(DateTime)
    created_at = Column(DateTime, nullable=False)
    __table_args__ = (
        Index("ix_chat_messages_user_id", "user_id"),
        Index("ix_chat_messages_streamer_id", "streamer_id"),
        Index("ix_chat_messages_created_at", "created_at"),
        Index("ix_chat_messages_stream_created", "stream_id", "created_at"),
        Index("ix_chat_messages_user_created", "user_id", "created_at"),
        UniqueConstraint(
            "twitch_message_id", name="uq_chat_messages_twitch_message_id"
        ),
    )


class StreamChatParticipant(Base):
    """Присутствие пользователя на конкретном стриме (по сообщениям чата)."""

    __tablename__ = "stream_chat_participants"

    id = Column(BigInteger, primary_key=True)
    stream_id = Column(Integer, ForeignKey("streams.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    first_message_at = Column(DateTime)
    last_message_at = Column(DateTime)
    messages_count = Column(Integer, default=0, nullable=False, server_default="0")
    __table_args__ = (
        UniqueConstraint("stream_id", "user_id", name="uq_stream_chat_participants_stream_user"),
        Index("ix_stream_chat_participants_user_last", "user_id", "last_message_at"),
    )


class ChannelChatterPresence(Base):
    """Последнее присутствие пользователя в чате конкретного Twitch-канала."""

    __tablename__ = "channel_chatter_presence"

    id = Column(BigInteger, primary_key=True)
    broadcaster_twitch_id = Column(Text, nullable=False)
    broadcaster_login = Column(Text, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    first_seen_at = Column(DateTime, nullable=False)
    last_seen_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "broadcaster_twitch_id",
            "user_id",
            name="uq_channel_chatter_presence_broadcaster_user",
        ),
        Index(
            "ix_channel_chatter_presence_broadcaster_last_seen",
            "broadcaster_twitch_id",
            "last_seen_at",
        ),
        Index(
            "ix_channel_chatter_presence_user",
            "user_id",
        ),
    )


class VipHistory(Base):
    __tablename__ = "vip_history"

    id = Column(BigInteger, primary_key=True)
    streamer_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    granted_by_user_id = Column(Integer, ForeignKey("users.id"))
    granted_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime)
    reason = Column(Text)
    __table_args__ = (
        Index("ix_vip_history_streamer_id", "streamer_id"),
        Index("ix_vip_history_user_id", "user_id"),
    )


class TwitchAuthorization(Base):
    __tablename__ = "twitch_authorizations"

    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    access_token_encrypted = Column(Text)
    refresh_token_encrypted = Column(Text)
    key_version = Column(Integer, nullable=False, server_default="1", default=1)
    scopes = Column(Text)
    expires_at = Column(DateTime)
    last_refresh_at = Column(DateTime)
    created_at = Column(DateTime)
    updated_at = Column(DateTime)


class TwitchStreamerAuthorization(Base):
    """«Стримерский» токен с расширенными scopes (отдельно от обычного логина).

    Токен обычного веб-логина живёт в `twitch_authorizations` (ключ = user_id) и
    перезаписывается при каждом входе. Стримерский токен нужен с другими
    scopes, поэтому хранится в отдельной таблице, чтобы вход не затирал его.
    """

    __tablename__ = "twitch_streamer_authorizations"

    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    twitch_login = Column(Text, nullable=False)
    access_token_encrypted = Column(Text)
    refresh_token_encrypted = Column(Text)
    key_version = Column(Integer, nullable=False, server_default="1", default=1)
    scopes = Column(Text)
    expires_at = Column(DateTime)
    last_refresh_at = Column(DateTime)
    created_at = Column(DateTime)
    updated_at = Column(DateTime)


class WebSession(Base):
    __tablename__ = "web_sessions"
    __table_args__ = (Index("ux_web_sessions_token_hash", "token_hash", unique=True),)

    id = Column(UUID(as_uuid=True), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    token_hash = Column(String(64), nullable=False)
    csrf_hash = Column(String(64), nullable=False)
    expires_at = Column(DateTime, nullable=False)
    absolute_expires_at = Column(DateTime)
    created_at = Column(DateTime, nullable=False)
    last_activity_at = Column(DateTime)


class UserRestriction(Base):
    """Активное ограничение пользователя (Twitch-бан или service-бан)."""

    __tablename__ = "user_restrictions"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(20), nullable=False)
    channel = Column(Text)
    reason = Column(Text)
    source = Column(String(20), nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(DateTime, nullable=False)
    checked_at = Column(DateTime)
    expires_at = Column(DateTime)
    lifted_at = Column(DateTime)

    __table_args__ = (
        CheckConstraint("kind IN ('twitch_ban', 'service_ban')", name="ck_user_restrictions_kind"),
        CheckConstraint("source IN ('twitch_api', 'manual')", name="ck_user_restrictions_source"),
        Index(
            "ux_user_restrictions_active",
            "user_id",
            "kind",
            text("COALESCE(channel, '')"),
            unique=True,
            postgresql_where=text("lifted_at IS NULL"),
        ),
    )


class ModerationAudit(Base):
    """Журнал изменений ролей и ограничений."""

    __tablename__ = "moderation_audit"

    id = Column(BigInteger, primary_key=True)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    target_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action = Column(String(40), nullable=False)
    old_value = Column(Text)
    new_value = Column(Text)
    reason = Column(Text)
    ip = Column(Text)
    user_agent = Column(Text)
    created_at = Column(DateTime, nullable=False)


class TwitchReward(Base):
    __tablename__ = "twitch_rewards"

    id = Column(BigInteger, primary_key=True)
    streamer_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    twitch_reward_id = Column(String(100), nullable=False, unique=True)
    title = Column(Text, nullable=False)
    prompt = Column(Text)
    cost = Column(Integer, nullable=False)
    is_enabled = Column(Boolean, nullable=False)
    background_color = Column(String(20))
    is_paused = Column(Boolean)
    synced_at = Column(DateTime)
    created_at = Column(DateTime)
    __table_args__ = (
        Index("ix_twitch_rewards_streamer_id", "streamer_id"),
    )


class TwitchRewardRedemption(Base):
    __tablename__ = "twitch_reward_redemptions"

    id = Column(BigInteger, primary_key=True)
    reward_id = Column(BigInteger, ForeignKey("twitch_rewards.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    streamer_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    twitch_redemption_id = Column(String(100))
    user_input = Column(Text)
    redeemed_at = Column(DateTime, nullable=False)
    fulfilled_at = Column(DateTime)
    status = Column(String(20))
    __table_args__ = (
        Index("ix_twitch_reward_redemptions_reward_id", "reward_id"),
        Index("ix_twitch_reward_redemptions_user_id", "user_id"),
        Index("ix_twitch_reward_redemptions_streamer_id", "streamer_id"),
    )


class VipStealSettings(Base):
    """Настройки и состояние механики «Воровство випок» для канала."""

    __tablename__ = "vip_steal_settings"

    id = Column(Integer, primary_key=True)
    streamer_id = Column(Integer, ForeignKey("users.id"), nullable=False, unique=True)
    enabled = Column(Boolean, nullable=False, server_default="false", default=False)
    pool_size = Column(Integer, nullable=False, server_default="10", default=10)
    base_reward_cost = Column(Integer, nullable=False, server_default="10000", default=10000)
    steal_20_cost = Column(Integer, nullable=False, server_default="1000", default=1000)
    steal_40_cost = Column(Integer, nullable=False, server_default="2000", default=2000)
    steal_60_cost = Column(Integer, nullable=False, server_default="3000", default=3000)
    steal_80_cost = Column(Integer, nullable=False, server_default="4000", default=4000)
    timeout_20_seconds = Column(Integer, nullable=False, server_default="60", default=60)
    timeout_40_seconds = Column(Integer, nullable=False, server_default="120", default=120)
    timeout_60_seconds = Column(Integer, nullable=False, server_default="180", default=180)
    timeout_80_seconds = Column(Integer, nullable=False, server_default="240", default=240)
    created_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, nullable=False)


class VipStealPoolEntry(Base):
    """VIP, выданный именно пулом механики, а не любой VIP канала."""

    __tablename__ = "vip_steal_pool_entries"

    id = Column(BigInteger, primary_key=True)
    settings_id = Column(Integer, ForeignKey("vip_steal_settings.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    source_redemption_id = Column(BigInteger, ForeignKey("twitch_reward_redemptions.id"))
    granted_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime)
    revoke_reason = Column(Text)
    __table_args__ = (
        Index("ix_vip_steal_pool_entries_settings_active", "settings_id", "revoked_at"),
        Index("ix_vip_steal_pool_entries_user_active", "user_id", "revoked_at"),
    )


class VipStealAttempt(Base):
    """Долговечная очередь обработки одной награды воровства."""

    __tablename__ = "vip_steal_attempts"

    id = Column(BigInteger, primary_key=True)
    settings_id = Column(Integer, ForeignKey("vip_steal_settings.id"), nullable=False)
    redemption_id = Column(BigInteger, ForeignKey("twitch_reward_redemptions.id"), nullable=False, unique=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    chance_percent = Column(Integer, nullable=False)
    timeout_seconds = Column(Integer, nullable=False)
    status = Column(String(24), nullable=False, server_default="queued", default="queued")
    pool_entry_id = Column(BigInteger, ForeignKey("vip_steal_pool_entries.id"))
    error_message = Column(Text)
    queued_at = Column(DateTime, nullable=False)
    processing_started_at = Column(DateTime)
    processed_at = Column(DateTime)
    __table_args__ = (
        Index("ix_vip_steal_attempts_queue", "settings_id", "status", "queued_at"),
    )


class SevenTvSettings(Base):
    """Настройки механики добавления смайликов 7TV через Channel Points."""

    __tablename__ = "seventv_settings"

    id = Column(Integer, primary_key=True)
    streamer_id = Column(Integer, ForeignKey("users.id"), nullable=False, unique=True)
    enabled = Column(Boolean, nullable=False, server_default="false", default=False)
    emote_set_id = Column(String(64))
    pool_size = Column(Integer, nullable=False, server_default="20", default=20)
    reward_cost = Column(Integer, nullable=False, server_default="5000", default=5000)
    twitch_reward_id = Column(String(100))
    created_at = Column(DateTime, nullable=False)
    updated_at = Column(DateTime, nullable=False)


class SevenTvPoolEntry(Base):
    """Смайлик, добавленный именно этой механикой, а не вручную в 7TV."""

    __tablename__ = "seventv_pool_entries"

    id = Column(BigInteger, primary_key=True)
    settings_id = Column(Integer, ForeignKey("seventv_settings.id"), nullable=False)
    emote_id = Column(String(64), nullable=False)
    alias = Column(String(100), nullable=False)
    source_redemption_id = Column(BigInteger, ForeignKey("seventv_redemptions.id"))
    added_at = Column(DateTime, nullable=False)
    removed_at = Column(DateTime)
    __table_args__ = (
        Index("ix_seventv_pool_entries_active", "settings_id", "removed_at"),
        Index("ix_seventv_pool_entries_emote", "settings_id", "emote_id"),
    )


class SevenTvRedemption(Base):
    """Долговечная очередь обработанных/ожидающих Channel Points-наград 7TV."""

    __tablename__ = "seventv_redemptions"

    id = Column(BigInteger, primary_key=True)
    settings_id = Column(Integer, ForeignKey("seventv_settings.id"), nullable=False)
    twitch_redemption_id = Column(String(100), nullable=False, unique=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    user_input = Column(Text)
    emote_id = Column(String(64))
    alias = Column(String(100))
    status = Column(String(24), nullable=False, server_default="queued", default="queued")
    error_message = Column(Text)
    redeemed_at = Column(DateTime, nullable=False)
    processing_started_at = Column(DateTime)
    processed_at = Column(DateTime)
    __table_args__ = (
        Index("ix_seventv_redemptions_queue", "settings_id", "status", "redeemed_at"),
    )


# =====================================================
# DUELS
# =====================================================


class DuelsFranchise(Base):
    __tablename__ = "duels_franchises"

    id = Column(Integer, primary_key=True)
    name = Column(Text, nullable=False, unique=True)
    description = Column(Text)
    created_at = Column(DateTime)


class DuelsCharacter(Base):
    __tablename__ = "duels_characters"

    id = Column(Integer, primary_key=True)
    franchise_id = Column(Integer, ForeignKey("duels_franchises.id"), nullable=False)
    name = Column(Text, nullable=False)
    created_at = Column(DateTime)
    __table_args__ = (
        Index("ix_duels_characters_franchise_id", "franchise_id"),
    )


class DuelsCharacterVersion(Base):
    __tablename__ = "duels_character_versions"

    id = Column(Integer, primary_key=True)
    character_id = Column(Integer, ForeignKey("duels_characters.id"), nullable=False)
    version_name = Column(Text, nullable=False)
    description = Column(Text)
    power_tier = Column(SmallInteger)
    created_at = Column(DateTime)
    __table_args__ = (
        Index("ix_duels_character_versions_character_id", "character_id"),
    )


class DuelsAbility(Base):
    __tablename__ = "duels_abilities"

    id = Column(Integer, primary_key=True)
    name = Column(Text, nullable=False)
    description = Column(Text)
    created_at = Column(DateTime)


duels_version_abilities = Table(
    "duels_version_abilities",
    Base.metadata,
    Column("version_id", Integer, ForeignKey("duels_character_versions.id"), nullable=False, primary_key=True),
    Column("ability_id", Integer, ForeignKey("duels_abilities.id"), nullable=False, primary_key=True),
)


class DuelsScenario(Base):
    __tablename__ = "duels_scenarios"

    id = Column(BigInteger, primary_key=True)
    franchise_id = Column(Integer, ForeignKey("duels_franchises.id"), nullable=False)
    challenger_version_id = Column(Integer, ForeignKey("duels_character_versions.id"), nullable=False)
    target_version_id = Column(Integer, ForeignKey("duels_character_versions.id"), nullable=False)
    step1 = Column(String(250))
    step2 = Column(String(250))
    step3 = Column(String(250))
    step4 = Column(String(250))
    is_draw = Column(Boolean, default=False, server_default="false")
    winner_version_id = Column(Integer, ForeignKey("duels_character_versions.id"))
    created_at = Column(DateTime)
    __table_args__ = (
        Index("ix_duels_scenarios_franchise_id", "franchise_id"),
        Index("ix_duels_scenarios_challenger_version_id", "challenger_version_id"),
        Index("ix_duels_scenarios_target_version_id", "target_version_id"),
    )


class DuelsScenarioUsage(Base):
    __tablename__ = "duels_scenario_usage"

    id = Column(BigInteger, primary_key=True)
    streamer_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    scenario_id = Column(BigInteger, ForeignKey("duels_scenarios.id"), nullable=False)
    used_at = Column(DateTime, nullable=False)
    __table_args__ = (
        UniqueConstraint("streamer_id", "scenario_id", name="uq_duels_scenario_usage"),
        Index("ix_duels_scenario_usage_streamer_id", "streamer_id"),
    )


# =====================================================
# RELATIONS
# =====================================================


class StreamGame(Base):
    __tablename__ = "stream_games"

    id = Column(BigInteger, primary_key=True)
    stream_id = Column(Integer, ForeignKey("streams.id"), nullable=False)
    game_id = Column(Integer, ForeignKey("games.id"), nullable=False)
    position = Column(Integer, nullable=False)
    started_at = Column(DateTime)
    ended_at = Column(DateTime)
    duration_minutes = Column(Integer)
    avg_viewers = Column(Integer)
    peak_viewers = Column(Integer)
    followers_gained = Column(Integer)
    __table_args__ = (
        UniqueConstraint("stream_id", "position", name="uq_stream_games_stream_position"),
        Index("ix_stream_games_stream_id", "stream_id"),
        Index("ix_stream_games_game_id", "game_id"),
    )

    stream = relationship("Stream", back_populates="stream_games")
    game = relationship("Game", back_populates="stream_games")


class StreamRecording(Base):
    __tablename__ = "stream_recordings"

    id = Column(BigInteger, primary_key=True)
    stream_id = Column(Integer, ForeignKey("streams.id"), nullable=False)
    source = Column(String(20), nullable=False)
    url = Column(Text, nullable=False)
    # Twitch broadcast id: у одного стрима может быть несколько записей,
    # если трансляция рвалась и стример перезапускал broadcast.
    twitch_stream_id = Column(Text)
    twitch_video_id = Column(Text)
    title = Column(Text)
    duration_minutes = Column(Integer)
    views_count = Column(Integer)
    recorded_at = Column(DateTime)
    # Для доступности сайта/Sheets; записи, на которые ссылается Telegram,
    # сохраняются как tombstone при исчезновении из архива.
    is_available = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = Column(DateTime)
    updated_at = Column(DateTime)
    __table_args__ = (
        Index("ix_stream_recordings_stream_id", "stream_id"),
        Index("ix_stream_recordings_source", "source"),
        Index("ix_stream_recordings_twitch_video_id", "twitch_video_id"),
        Index("ix_stream_recordings_twitch_stream_id", "twitch_stream_id"),
    )

    stream = relationship("Stream", back_populates="stream_recordings")


streamers_on_stream = Table(
    "streamers_on_stream",
    Base.metadata,
    Column("stream_id", Integer, ForeignKey("streams.id"), nullable=False, primary_key=True),
    Column("streamer_id", Integer, ForeignKey("users.id"), nullable=False, primary_key=True),
    Column("role", String(20)),
    Column("created_at", DateTime),
)


streamer_games = Table(
    "streamer_games",
    Base.metadata,
    Column("streamer_id", Integer, ForeignKey("users.id"), nullable=False, primary_key=True),
    Column("game_id", Integer, ForeignKey("games.id"), nullable=False, primary_key=True),
    Column("interested", Boolean, default=False, server_default="false"),
    Column("liked", Boolean, default=False, server_default="false"),
    Column("completed", Boolean, default=False, server_default="false"),
    Column("updated_at", DateTime),
)


game_recommendations = Table(
    "game_recommendations",
    Base.metadata,
    Column("user_id", Integer, ForeignKey("users.id"), nullable=False, primary_key=True),
    Column("game_id", Integer, ForeignKey("games.id"), nullable=False, primary_key=True),
    Column("recommendation_note", Text),
    Column("created_at", DateTime),
    Index("ix_game_recommendations_game_id", "game_id"),
)


game_tags = Table(
    "game_tags",
    Base.metadata,
    Column("game_id", Integer, ForeignKey("games.id", ondelete="CASCADE"), nullable=False, primary_key=True),
    Column("tag_id", Integer, ForeignKey("tags.id", ondelete="CASCADE"), nullable=False, primary_key=True),
    Index("ix_game_tags_tag_id", "tag_id"),
)


stream_tag_overrides = Table(
    "stream_tag_overrides",
    Base.metadata,
    Column("stream_id", Integer, ForeignKey("streams.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", Integer, ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
    Column("decision", String(10), nullable=False),
    CheckConstraint("decision IN ('legacy', 'include', 'exclude')", name="ck_stream_tag_decision"),
    Index("ix_stream_tag_overrides_tag_id", "tag_id"),
)


stream_tags = Table(
    "stream_tags",
    Base.metadata,
    Column("stream_id", Integer, ForeignKey("streams.id", ondelete="CASCADE"), nullable=False, primary_key=True),
    Column("tag_id", Integer, ForeignKey("tags.id", ondelete="CASCADE"), nullable=False, primary_key=True),
    Index("ix_stream_tags_tag_id", "tag_id"),
)


# =====================================================
# EXTERNAL METADATA
# =====================================================


class GameMetadataIGDB(Base):
    __tablename__ = "game_metadata_igdb"

    game_id = Column(Integer, ForeignKey("games.id"), primary_key=True)
    igdb_id = Column(Text, nullable=False, unique=True)
    is_primary = Column(Boolean, default=False, server_default="false")
    release_date = Column(DateTime)
    igdb_name = Column(Text)
    steam_url = Column(Text)
    igdb_score = Column(Float)
    steam_score = Column(Float)
    steam_release_label = Column(Text)
    steam_release_date = Column(Date)
    steam_release_at = Column(DateTime(timezone=True))
    steam_review_count = Column(Integer)
    steam_synced_at = Column(DateTime)
    description_en = Column(Text)
    description_ru = Column(Text)
    description_short = Column(Text)
    raw_payload = Column(JSONB)
    synced_at = Column(DateTime)

    game = relationship("Game", back_populates="igdb_metadata")


class GameMetadataHLTB(Base):
    __tablename__ = "game_metadata_hltb"

    game_id = Column(Integer, ForeignKey("games.id"), primary_key=True)
    hltb_id = Column(Text, unique=True)
    hltb_name = Column(Text)
    hltb_main_story = Column(Float)
    hltb_main_extra = Column(Float)
    hltb_completionist = Column(Float)
    hltb_all_styles = Column(Float)
    hltb_coop = Column(Float)
    hltb_multiplayer = Column(Float)
    hltb_review_score = Column(Integer)
    review_count = Column(Integer)
    synced_at = Column(DateTime)

    game = relationship("Game", back_populates="hltb_metadata")


class GameMetadataTwitchTracker(Base):
    """Последняя сводная строка игры со страницы игр TwitchTracker."""

    __tablename__ = "game_metadata_twitchtracker"

    game_id = Column(Integer, ForeignKey("games.id"), primary_key=True)
    rank = Column(Integer)
    hours_streamed = Column(Float)
    avg_viewers = Column(Integer)
    max_viewers = Column(Integer)
    followers_per_hour = Column(Float)
    # TT передаёт только календарную дату; часовой пояс здесь не применяется.
    last_stream = Column(DateTime)
    synced_at = Column(DateTime, nullable=False)

    game = relationship("Game", back_populates="twitchtracker_metadata")


class GameStats(Base):
    __tablename__ = "game_stats"

    game_id = Column(Integer, ForeignKey("games.id"), primary_key=True)
    duration_minutes = Column(Integer)
    avg_viewers = Column(Integer)
    max_viewers = Column(Integer)
    followers_per_hour = Column(Float)
    streams_count = Column(Integer)
    last_stream = Column(DateTime)
    synced_at = Column(DateTime, nullable=False)
    # Провенанс: когда поле в последний раз писал TwitchTracker / runtime.
    tt_synced_at = Column(DateTime)
    runtime_synced_at = Column(DateTime)
    # Последний батч изменений (stats_change_batches), применивший строку.
    last_change_batch_id = Column(BigInteger, ForeignKey("stats_change_batches.id"))

    game = relationship("Game", back_populates="game_stats")


class GameAlias(Base):
    __tablename__ = "game_aliases"

    id = Column(Integer, primary_key=True)
    game_id = Column(Integer, ForeignKey("games.id"), nullable=False)
    alias = Column(Text, nullable=False)
    normalized_alias = Column(Text, nullable=False)
    is_primary = Column(Boolean)
    source = Column(Text)
    created_at = Column(DateTime)
    updated_at = Column(DateTime)
    __table_args__ = (
        UniqueConstraint("game_id", "normalized_alias", name="uq_game_aliases_game_normalized"),
        Index("ix_game_aliases_normalized_alias", "normalized_alias"),
    )

    game = relationship("Game", back_populates="aliases")


class GameTwitchCategory(Base):
    """Twitch category IDs associated with a canonical game.

    A category can be renamed or replaced with another category ID, so IDs
    observed over time are kept separately from the game's primary ID.
    """

    __tablename__ = "game_twitch_categories"

    twitch_category_id = Column(Text, primary_key=True)
    game_id = Column(Integer, ForeignKey("games.id"), nullable=False)
    category_name = Column(Text, nullable=False)
    source = Column(String(20), nullable=False)
    first_seen_at = Column(DateTime, nullable=False)
    last_seen_at = Column(DateTime, nullable=False)
    __table_args__ = (
        Index("ix_game_twitch_categories_game_id", "game_id"),
    )

    game = relationship("Game", back_populates="twitch_categories")


# =====================================================
# RUNTIME ANALYTICS
# =====================================================


class StreamRuntimeSession(Base):
    """Одна коллекторская сессия на строку `streams`.

    Reconnect не создаёт вторую сессию: при новом Twitch stream_id в пределах
    окна обновляется `twitch_stream_id`, а сессия продолжает тот же эфир.
    """

    __tablename__ = "stream_runtime_sessions"

    id = Column(BigInteger, primary_key=True)
    stream_id = Column(Integer, ForeignKey("streams.id"), nullable=False, unique=True)
    twitch_stream_id = Column(Text, nullable=False)
    broadcaster_id = Column(BigInteger)
    # collecting | finalized | aggregating | aggregated | failed | cancelled | skipped
    status = Column(String(20), nullable=False, default="collecting", server_default="collecting")
    started_at = Column(DateTime, nullable=False)
    ended_at = Column(DateTime)
    finalized_at = Column(DateTime)
    finalize_reason = Column(Text)
    last_sample_at = Column(DateTime)
    samples_count = Column(Integer, nullable=False, default=0, server_default="0")
    collector_version = Column(Integer, nullable=False, default=3, server_default="3")
    created_at = Column(DateTime)
    updated_at = Column(DateTime)
    __table_args__ = (
        Index("ix_stream_runtime_sessions_status", "status"),
        Index("ix_stream_runtime_sessions_twitch_stream_id", "twitch_stream_id"),
        Index("ix_stream_runtime_sessions_status_started", "status", "started_at"),
    )

    stream = relationship("Stream")


class StreamRuntimeSample(Base):
    __tablename__ = "stream_runtime_samples"

    id = Column(Integer, primary_key=True)
    stream_id = Column(Integer, ForeignKey("streams.id"), nullable=False)
    stream_session_id = Column(BigInteger, ForeignKey("stream_runtime_sessions.id"))
    sampled_at = Column(DateTime, nullable=False)
    viewers = Column(Integer)
    followers = Column(Integer)
    title = Column(Text)
    category_name = Column(Text)
    category_id = Column(Text)
    # sampling.loop / bootstrap / stream.online / channel.update / stream.finalize
    viewers_source = Column(String(30))
    __table_args__ = (
        Index("ix_stream_runtime_samples_stream_sampled", "stream_id", "sampled_at"),
        UniqueConstraint(
            "stream_id", "sampled_at", name="uq_stream_runtime_samples_stream_sampled"
        ),
    )


class StreamRuntimeBucket(Base):
    __tablename__ = "stream_runtime_buckets"

    id = Column(Integer, primary_key=True)
    stream_id = Column(Integer, ForeignKey("streams.id"), nullable=False)
    stream_session_id = Column(BigInteger, ForeignKey("stream_runtime_sessions.id"))
    bucket_start = Column(DateTime, nullable=False)
    bucket_end = Column(DateTime)
    avg_viewers = Column(Integer)
    max_viewers = Column(Integer)
    followers_gained = Column(Integer)
    duration_hours = Column(Numeric(6, 4))
    hours_watched = Column(Numeric(10, 2))
    # Инкрементальный upsert: avg = viewers_sum / sample_count.
    viewers_sum = Column(BigInteger, nullable=False, default=0, server_default="0")
    sample_count = Column(Integer, nullable=False, default=0, server_default="0")
    # Фолловеры на границах бакета: followers_gained = last - first.
    followers_first = Column(Integer)
    followers_last = Column(Integer)
    __table_args__ = (
        Index("ix_stream_runtime_buckets_stream_start", "stream_id", "bucket_start"),
        UniqueConstraint(
            "stream_id", "bucket_start", name="uq_stream_runtime_buckets_stream_start"
        ),
    )


class DataSyncSchedule(Base):
    __tablename__ = "data_sync_schedules"

    name = Column(Text, primary_key=True)
    next_run_at = Column(DateTime, nullable=False)
    started_at = Column(DateTime)
    finished_at = Column(DateTime)
    last_success_at = Column(DateTime)
    failure_count = Column(Integer, nullable=False, server_default="0")
    last_error = Column(Text)
    lease_until = Column(DateTime)
    run_id = Column(UUID(as_uuid=True))
    published_through = Column(DateTime)


class CatalogImportLease(Base):
    """Singleton reservation for CLI imports while external data is being fetched."""

    __tablename__ = "catalog_import_lease"

    id = Column(SmallInteger, primary_key=True, autoincrement=False)
    token = Column(UUID(as_uuid=True), nullable=False)
    expires_at = Column(DateTime, nullable=False)
    __table_args__ = (CheckConstraint("id = 1", name="ck_catalog_import_singleton"),)


class StreamStatsJob(Base):
    """Очередь отложенной агрегации game_stats после конца стрима."""

    __tablename__ = "stream_stats_jobs"

    id = Column(BigInteger, primary_key=True)
    stream_session_id = Column(
        BigInteger,
        ForeignKey("stream_runtime_sessions.id"),
        nullable=False,
        unique=True,
    )
    stream_id = Column(Integer, ForeignKey("streams.id"), nullable=False)
    check_at = Column(DateTime, nullable=False)
    # pending | processing | done | failed | cancelled
    status = Column(String(20), nullable=False, default="pending", server_default="pending")
    attempts = Column(Integer, nullable=False, default=0, server_default="0")
    last_error = Column(Text)
    locked_at = Column(DateTime)
    locked_by = Column(Text)
    created_at = Column(DateTime)
    updated_at = Column(DateTime)
    __table_args__ = (
        Index("ix_stream_stats_jobs_status_check_at", "status", "check_at"),
        Index("ix_stream_stats_jobs_stream_id", "stream_id"),
    )

    session = relationship("StreamRuntimeSession")


# =====================================================
# STATS CHANGE HISTORY
# =====================================================


class StatsChangeBatch(Base):
    """Один прогон записи статистики: TT-страница, runtime-агрегация, откат."""

    __tablename__ = "stats_change_batches"

    id = Column(BigInteger, primary_key=True)
    # runtime | twitchtracker | manual | rollback
    source = Column(String(20), nullable=False)
    # apply | rollback
    action = Column(String(20), nullable=False, default="apply", server_default="apply")
    reason = Column(Text)
    stream_id = Column(Integer, ForeignKey("streams.id"))
    stream_session_id = Column(BigInteger)
    # applied | partially_reverted | reverted
    status = Column(String(20), nullable=False, default="applied", server_default="applied")
    changes_count = Column(Integer, nullable=False, default=0, server_default="0")
    reverted_by_batch_id = Column(BigInteger, ForeignKey("stats_change_batches.id"))
    created_at = Column(DateTime)
    applied_at = Column(DateTime)
    meta = Column(JSONB)
    __table_args__ = (
        Index("ix_stats_change_batches_source_created", "source", "created_at"),
        Index("ix_stats_change_batches_stream_id", "stream_id"),
    )


class StatsChangeLog(Base):
    """Построчное изменение поля статистики для истории и отката."""

    __tablename__ = "stats_change_log"

    id = Column(BigInteger, primary_key=True)
    batch_id = Column(BigInteger, ForeignKey("stats_change_batches.id"), nullable=False)
    # game_stats | stream | stream_game
    entity = Column(String(30), nullable=False)
    entity_id = Column(BigInteger, nullable=False)
    field = Column(String(40), nullable=False)
    old_value = Column(Text)
    new_value = Column(Text)
    changed_at = Column(DateTime)
    __table_args__ = (
        Index("ix_stats_change_log_batch_id", "batch_id"),
        Index(
            "ix_stats_change_log_entity_changed",
            "entity",
            "entity_id",
            "changed_at",
        ),
    )


# =====================================================
# TELEGRAM ANNOUNCEMENTS
# =====================================================
# Анонс стрима в Telegram-канале + задачи «найти VOD для стрима».
# Один пост может получить несколько VOD: после краша трансляции стример
# перезапускает broadcast, это новый Twitch stream_id со своим VOD,
# а новый анонс он не публикует.


class TelegramAnnouncement(Base):
    __tablename__ = "telegram_announcements"

    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, nullable=False)
    message_id = Column(Integer, nullable=False)
    # 'photo' или NULL — определяет метод правки: editMessageCaption или editMessageText
    media_kind = Column(String(20))
    media_group_id = Column(Text)
    is_forward = Column(Boolean, default=False)
    # Текст/подпись на момент получения апдейта: нужны для разбора и диагностики
    text_snapshot = Column(Text)
    caption_snapshot = Column(Text)
    posted_at = Column(DateTime, nullable=False)
    # observed | edited | skipped
    status = Column(String(20), nullable=False, default="observed")
    # Текст, который записал бот: защита от обработки эха собственной правки
    edited_text = Column(Text)
    # Пост правили не мы — бот больше не трогает
    manually_edited = Column(Boolean, default=False)
    # Адреса ссылок из entities поста, JSON-массивом. Стример пишет ссылку на
    # канал скрытой подписью («💬TWITCH~»), и в тексте URL нет вообще — без
    # этой колонки разбор текста не нашёл бы канал и анонс не привязался бы
    # к стриму. Nullable: у постов без ссылок значения нет.
    link_urls = Column(Text)
    original_text = Column(Text)
    original_caption = Column(Text)
    original_entities = Column(Text)
    text_entities_snapshot = Column(Text)
    caption_entities_snapshot = Column(Text)
    created_at = Column(DateTime)
    updated_at = Column(DateTime)
    __table_args__ = (
        UniqueConstraint("chat_id", "message_id", name="uq_telegram_announcements_chat_message"),
        Index("ix_telegram_announcements_status", "status"),
        Index("ix_telegram_announcements_posted_at", "posted_at"),
    )

    vods = relationship(
        "TelegramAnnouncementVod",
        back_populates="announcement",
        cascade="all, delete-orphan",
        order_by="TelegramAnnouncementVod.stream_started_at",
    )
    media_assets = relationship(
        "TelegramAnnouncementMedia",
        back_populates="announcement",
        cascade="all, delete-orphan",
    )


class TelegramAnnouncementVod(Base):
    __tablename__ = "telegram_announcement_vods"

    id = Column(Integer, primary_key=True)
    announcement_id = Column(Integer, ForeignKey("telegram_announcements.id"), nullable=True)
    # Twitch stream_id, а не streams.id: строки streams может ещё не быть
    stream_id = Column(Text, nullable=False)
    stream_started_at = Column(DateTime, nullable=False)
    stream_ended_at = Column(DateTime)
    # pending_selection | waiting | resolved | no_vod | ready | applying | edited | edit_failed | failed | undone
    status = Column(String(20), nullable=False, default="waiting")
    # Связь с записью: единственное хранилище URL — stream_recordings.
    # Один стрим может иметь несколько записей (реконнекты), задача хранит
    # ту, которую нашла для своего broadcast.
    stream_db_id = Column(Integer, ForeignKey("streams.id"), nullable=True)
    recording_id = Column(BigInteger, ForeignKey("stream_recordings.id"), nullable=True)
    check_at = Column(DateTime)
    attempts = Column(Integer, default=0)
    last_error = Column(Text)
    selected_by_admin = Column(Boolean, default=False, server_default="false")
    last_checked_at = Column(DateTime)
    publish_now_requested_at = Column(DateTime)
    undo_requested_at = Column(DateTime)
    restore_requested_at = Column(DateTime)
    requested_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    claim_id = Column(UUID(as_uuid=True))
    claimed_at = Column(DateTime)
    applied_at = Column(DateTime)
    applied_text = Column(Text)
    applied_entities = Column(Text)
    undone_at = Column(DateTime)
    created_at = Column(DateTime)
    updated_at = Column(DateTime)
    __table_args__ = (
        UniqueConstraint(
            "announcement_id", "stream_id",
            name="uq_telegram_announcement_vods_announcement_stream",
        ),
        UniqueConstraint("stream_id", name="uq_telegram_announcement_vods_stream_id"),
        Index("ix_telegram_announcement_vods_status_check_at", "status", "check_at"),
        Index("ix_telegram_vods_latest", stream_ended_at.desc().nulls_last(), id.desc()),
        Index("uq_telegram_claimed_post", "announcement_id", unique=True,
              postgresql_where=text("claim_id IS NOT NULL")),
        Index("ix_telegram_announcement_vods_stream_id", "stream_id"),
        Index("ix_telegram_announcement_vods_stream_db_id", "stream_db_id"),
        Index("ix_telegram_announcement_vods_recording_id", "recording_id"),
    )

    announcement = relationship("TelegramAnnouncement", back_populates="vods")
    recording = relationship("StreamRecording", foreign_keys=[recording_id])


class TelegramAnnouncementMedia(Base):
    """Media assets attached to an announcement (e.g. its original photo)."""

    __tablename__ = "telegram_announcement_media"

    id = Column(BigInteger, primary_key=True)
    announcement_id = Column(
        Integer,
        ForeignKey("telegram_announcements.id", ondelete="CASCADE"),
        nullable=False,
    )
    asset_id = Column(BigInteger, ForeignKey("media_assets.id"), nullable=False)
    role = Column(String(30), nullable=False, default="photo", server_default="photo")
    position = Column(Integer, nullable=False, default=0, server_default="0")
    created_at = Column(DateTime, nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "announcement_id", "role", "position",
            name="uq_telegram_announcement_media_role_position",
        ),
        Index("ix_telegram_announcement_media_asset_id", "asset_id"),
    )
    announcement = relationship("TelegramAnnouncement", back_populates="media_assets")


class TelegramPostEditSettings(Base):
    __tablename__ = "telegram_post_edit_settings"

    id = Column(Integer, primary_key=True)
    enabled = Column(Boolean, nullable=False, default=True, server_default="true")
    delay_seconds = Column(Integer, nullable=False, default=660, server_default="660")
    header = Column(Text, nullable=False, default="Запись стрима:\n\n", server_default="Запись стрима:\n\n")
    item = Column(Text, nullable=False, default="🎥{{link}}~", server_default="🎥{{link}}~")
    separator = Column(Text, nullable=False, default="\n", server_default="\n")
    footer = Column(Text, nullable=False, default="", server_default="")
    link_label = Column(Text, nullable=False, default="TWITCH", server_default="TWITCH")
    updated_at = Column(DateTime)
    updated_by_user_id = Column(Integer, ForeignKey("users.id"))


class TelegramPostEditOperation(Base):
    __tablename__ = "telegram_post_edit_operations"

    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey("telegram_announcement_vods.id"), nullable=False)
    announcement_id = Column(Integer, ForeignKey("telegram_announcements.id"), nullable=False)
    kind = Column(String(20), nullable=False, default="publish", server_default="publish")
    status = Column(String(20), nullable=False, default="queued", server_default="queued")
    before_text = Column(Text)
    before_entities = Column(Text)
    after_text = Column(Text)
    after_entities = Column(Text)
    error = Column(Text)
    requested_by_user_id = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime)
    applied_at = Column(DateTime)
    __table_args__ = (
        Index("ix_telegram_post_edit_operations_job_id", "job_id", "id"),
    )


class LottoRound(Base):
    __tablename__ = "lotto_rounds"

    id = Column(Integer, primary_key=True)
    status = Column(Text, nullable=False)
    draws = Column(JSONB, nullable=False, default=list)
    opened_at = Column(DateTime, nullable=False)
    finished_at = Column(DateTime)
    __table_args__ = (
        Index("uq_lotto_active", text("(1)"), unique=True,
              postgresql_where=text("status IN ('open', 'playing')")),
    )


class LottoTicket(Base):
    __tablename__ = "lotto_tickets"

    id = Column(Integer, primary_key=True)
    round_id = Column(Integer, ForeignKey("lotto_rounds.id"), nullable=False)
    twitch_id = Column(Text, nullable=False)
    name = Column(Text, nullable=False)
    numbers = Column(JSONB, nullable=False)
    won = Column(Boolean, nullable=False, default=False)
    vip_requested_at = Column(DateTime)
    vip_revision = Column(Integer, nullable=False, server_default="0")
    vip_failures = Column(Integer, nullable=False, server_default="0")
    vip_next_at = Column(DateTime)
    vip_until = Column(DateTime)
    vip_status = Column(Text)
    broadcaster_id = Column(Text)
    __table_args__ = (
        UniqueConstraint("round_id", "twitch_id", name="uq_lotto_player"),
        Index("ix_lotto_winners", "round_id", "id", postgresql_include=["vip_revision"],
              postgresql_where=text("won IS TRUE")),
        Index("ix_lotto_due", "vip_next_at", "id", postgresql_where=text("vip_next_at IS NOT NULL")),
        Index("uq_lotto_vip_account", "twitch_id", unique=True, postgresql_where=text(
            "vip_status IN ('checking', 'pending', 'active', 'removing', 'review')"
        )),
    )


class VipOwnership(Base):
    """Exclusive authority over a channel VIP, including in-flight changes."""

    __tablename__ = "vip_ownership"
    broadcaster_id = Column(Text, primary_key=True)
    twitch_id = Column(Text, primary_key=True)
    source = Column(Text, nullable=False)
    reference = Column(Text, nullable=False)


class SevenTvEvent(Base):
    __tablename__ = "seventv_events"

    channel = Column(Text, primary_key=True)
    id = Column(Text, primary_key=True)
    set_id = Column(Text, nullable=False)
    emote_id = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False)
    kind = Column(Text, nullable=False)
    old_alias = Column(Text)
    alias = Column(Text)

    __table_args__ = (
        Index("ix_seventv_events_time", "channel", "created_at", "id"),
        Index("ix_seventv_events_emote", "channel", "emote_id"),
    )


class SevenTvSync(Base):
    __tablename__ = "seventv_sync"

    channel = Column(Text, primary_key=True)
    next_attempt = Column(DateTime, nullable=False)
    synced_at = Column(DateTime)
    scanned_at = Column(DateTime)
    head_ids = Column(JSONB)
    failed = Column(Boolean, nullable=False, server_default="false")


class SevenTvSwitch(Base):
    __tablename__ = "seventv_switches"

    channel = Column(Text, primary_key=True)
    id = Column(Text, primary_key=True)
    created_at = Column(DateTime, nullable=False)
    old_set_id = Column(Text)
    new_set_id = Column(Text)


class NicknameStyle(Base):
    __tablename__ = "nickname_styles"

    twitch_id = Column(Text, primary_key=True)
    color = Column(Text)
    color_at = Column(DateTime)
    paint = Column(JSONB)
    refresh_at = Column(DateTime)
