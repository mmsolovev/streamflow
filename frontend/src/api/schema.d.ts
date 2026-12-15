export interface paths {
    "/api/v1/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Health */
        get: operations["health_api_v1_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/games": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Games */
        get: operations["list_games_api_v1_games_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/games/current-stream": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Current Stream Games
         * @description Игры текущего стрима и завершённых сессий, ожидающих агрегации статистики.
         */
        get: operations["list_current_stream_games_api_v1_games_current_stream_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/games/{game_id}/refresh-igdb": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Refresh Game Igdb */
        post: operations["refresh_game_igdb_api_v1_games__game_id__refresh_igdb_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/games/{game_id}/refresh-hltb": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Refresh Game Hltb */
        post: operations["refresh_game_hltb_api_v1_games__game_id__refresh_hltb_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/games/{game_id}/cover/url": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Set Game Cover Url */
        put: operations["set_game_cover_url_api_v1_games__game_id__cover_url_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/games/{game_id}/cover/file": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Upload Game Cover */
        post: operations["upload_game_cover_api_v1_games__game_id__cover_file_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/games/{game_id}/cover": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Delete Game Cover */
        delete: operations["delete_game_cover_api_v1_games__game_id__cover_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/games/{game_id}/igdb-id": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Game Igdb Id */
        patch: operations["update_game_igdb_id_api_v1_games__game_id__igdb_id_patch"];
        trace?: never;
    };
    "/api/v1/games/{game_id}/hltb": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Delete Game Hltb */
        delete: operations["delete_game_hltb_api_v1_games__game_id__hltb_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/games/covers": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Games Covers
         * @description Имя → обложка игры (для полосы обложек в разделе «Стримы»).
         */
        get: operations["games_covers_api_v1_games_covers_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/games/{game_id}/tags": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Game Tags */
        get: operations["get_game_tags_api_v1_games__game_id__tags_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Game Tags */
        patch: operations["update_game_tags_api_v1_games__game_id__tags_patch"];
        trace?: never;
    };
    "/api/v1/games/{game_id}/description": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Game Description */
        get: operations["get_game_description_api_v1_games__game_id__description_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Game Description */
        patch: operations["update_game_description_api_v1_games__game_id__description_patch"];
        trace?: never;
    };
    "/api/v1/games/filters": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Games Filter Options
         * @description Доступные значения тегов — для меню фильтров раздела «Игры».
         */
        get: operations["games_filter_options_api_v1_games_filters_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/games/search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Search Games */
        get: operations["search_games_api_v1_games_search_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/games/{game_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Game */
        get: operations["get_game_api_v1_games__game_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/games/{game_id}/streams": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Game Streams
         * @description Стримы по игре — догрузка длинного списка на странице игры.
         */
        get: operations["list_game_streams_api_v1_games__game_id__streams_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/games/{game_id}/streamer-state": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Streamer State */
        patch: operations["update_streamer_state_api_v1_games__game_id__streamer_state_patch"];
        trace?: never;
    };
    "/api/v1/games/{game_id}/reviews": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Game Reviews */
        patch: operations["update_game_reviews_api_v1_games__game_id__reviews_patch"];
        trace?: never;
    };
    "/api/v1/hltb": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Hltb */
        get: operations["list_hltb_api_v1_hltb_get"];
        put?: never;
        /**
         * Add Hltb
         * @description Добавляет игру по ссылке HowLongToBeat: сохраняет HLTB и обновляет IGDB.
         */
        post: operations["add_hltb_api_v1_hltb_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/hltb/lookup": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Lookup Hltb
         * @description Ищет игру по ссылке HowLongToBeat — для предпросмотра перед добавлением.
         */
        post: operations["lookup_hltb_api_v1_hltb_lookup_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/hltb/{game_id}/manual": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Manual Hltb */
        patch: operations["update_manual_hltb_api_v1_hltb__game_id__manual_patch"];
        trace?: never;
    };
    "/api/v1/streams/filters": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Streams Filter Options
         * @description Доступные значения тегов — для меню фильтров раздела «Стримы».
         */
        get: operations["streams_filter_options_api_v1_streams_filters_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/streams": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Streams */
        get: operations["list_streams_api_v1_streams_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/streams/current": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Current Stream
         * @description Текущий эфир, если runtime-коллектор недавно сохранял его сэмплы.
         */
        get: operations["get_current_stream_api_v1_streams_current_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/streams/{stream_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Stream */
        get: operations["get_stream_api_v1_streams__stream_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/streams/{stream_id}/tags": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Stream Tags */
        get: operations["get_stream_tags_api_v1_streams__stream_id__tags_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Stream Tags */
        patch: operations["update_stream_tags_api_v1_streams__stream_id__tags_patch"];
        trace?: never;
    };
    "/api/v1/streams/{stream_id}/participants": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Add Stream Participant */
        post: operations["add_stream_participant_api_v1_streams__stream_id__participants_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/streams/{stream_id}/participants/{user_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Delete Stream Participant */
        delete: operations["delete_stream_participant_api_v1_streams__stream_id__participants__user_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/media/filters": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Media Filters */
        get: operations["list_media_filters_api_v1_media_filters_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/media/social-links": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Social Links */
        get: operations["social_links_api_v1_media_social_links_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/media/assets/{asset_id}/content": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Media Asset Content */
        get: operations["media_asset_content_api_v1_media_assets__asset_id__content_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/media/recordings/{recording_id}/preview/url": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Set Recording Preview Url */
        put: operations["set_recording_preview_url_api_v1_media_recordings__recording_id__preview_url_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/media/recordings/{recording_id}/preview/file": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Upload Recording Preview */
        post: operations["upload_recording_preview_api_v1_media_recordings__recording_id__preview_file_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/media/recordings/{recording_id}/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Delete Recording Preview */
        delete: operations["delete_recording_preview_api_v1_media_recordings__recording_id__preview_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/media/recordings/streams": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Recording Streams */
        get: operations["list_recording_streams_api_v1_media_recordings_streams_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/media/recordings": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Recordings */
        get: operations["list_recordings_api_v1_media_recordings_get"];
        put?: never;
        /** Create Manual Recording */
        post: operations["create_manual_recording_api_v1_media_recordings_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/media/recordings/{recording_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Delete Manual Recording */
        delete: operations["delete_manual_recording_api_v1_media_recordings__recording_id__delete"];
        options?: never;
        head?: never;
        /** Update Manual Recording */
        patch: operations["update_manual_recording_api_v1_media_recordings__recording_id__patch"];
        trace?: never;
    };
    "/api/v1/media/clips": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Clips */
        get: operations["list_clips_api_v1_media_clips_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/media/clips/tags/options": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Clip Tag Options */
        get: operations["list_clip_tag_options_api_v1_media_clips_tags_options_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/media/clips/{clip_id}/tags": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Clip Tags */
        get: operations["get_clip_tags_api_v1_media_clips__clip_id__tags_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Clip Tags */
        patch: operations["update_clip_tags_api_v1_media_clips__clip_id__tags_patch"];
        trace?: never;
    };
    "/api/v1/movies/filters": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Movie Filters */
        get: operations["movie_filters_api_v1_movies_filters_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/movies": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Movies */
        get: operations["list_movies_api_v1_movies_get"];
        put?: never;
        /** Create Movie */
        post: operations["create_movie_api_v1_movies_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/movies/{movie_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Delete Movie */
        delete: operations["delete_movie_api_v1_movies__movie_id__delete"];
        options?: never;
        head?: never;
        /** Update Movie */
        patch: operations["update_movie_api_v1_movies__movie_id__patch"];
        trace?: never;
    };
    "/api/v1/admin/links": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Admin Links */
        get: operations["list_admin_links_api_v1_admin_links_get"];
        put?: never;
        /** Create Link */
        post: operations["create_link_api_v1_admin_links_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/links/{link_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Delete Link */
        delete: operations["delete_link_api_v1_admin_links__link_id__delete"];
        options?: never;
        head?: never;
        /** Update Link */
        patch: operations["update_link_api_v1_admin_links__link_id__patch"];
        trace?: never;
    };
    "/api/v1/admin/links/{link_id}/icon/url": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Set Link Icon Url */
        put: operations["set_link_icon_url_api_v1_admin_links__link_id__icon_url_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/links/{link_id}/icon/file": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Upload Link Icon */
        post: operations["upload_link_icon_api_v1_admin_links__link_id__icon_file_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/links/{link_id}/icon": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Delete Link Icon */
        delete: operations["delete_link_icon_api_v1_admin_links__link_id__icon_delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/releases/filters": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Releases Filter Options
         * @description Доступные значения фильтров раздела «Релизы».
         */
        get: operations["releases_filter_options_api_v1_releases_filters_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/releases": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Releases */
        get: operations["list_releases_api_v1_releases_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/releases/{game_id}/interested": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Set Interested */
        patch: operations["set_interested_api_v1_releases__game_id__interested_patch"];
        trace?: never;
    };
    "/api/v1/recommendations/filters": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Recommendations Filter Options
         * @description Доступные значения фильтров раздела «Советы».
         */
        get: operations["recommendations_filter_options_api_v1_recommendations_filters_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/recommendations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Recommendations */
        get: operations["list_recommendations_api_v1_recommendations_get"];
        put?: never;
        /** Add Recommendation */
        post: operations["add_recommendation_api_v1_recommendations_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/recommendations/{game_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Delete Recommendation */
        delete: operations["delete_recommendation_api_v1_recommendations__game_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/recommendations/search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Search Recommendations
         * @description Поиск вариантов игр из IGDB для окна «Предложить игру».
         */
        get: operations["search_recommendations_api_v1_recommendations_search_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/bot-commands": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Bot Commands
         * @description Список команд из реестра `bot_commands`.
         */
        get: operations["list_bot_commands_api_v1_bot_commands_get"];
        put?: never;
        /**
         * Create Bot Command
         * @description Добавляет команду в реестр. Доступно только администраторам.
         */
        post: operations["create_bot_command_api_v1_bot_commands_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/bot-commands/{command_name}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Bot Command Detail
         * @description Detailed command help and aggregated usage, filtered by viewer role.
         */
        get: operations["get_bot_command_detail_api_v1_bot_commands__command_name__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/bot-commands/{command_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /**
         * Update Bot Command State
         * @description Переключает видимость/активность команды. Только для администраторов.
         */
        patch: operations["update_bot_command_state_api_v1_bot_commands__command_id__patch"];
        trace?: never;
    };
    "/api/v1/meta/channel": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Channel
         * @description Данные канала: логин, отображаемое имя, аватар и статус эфира.
         */
        get: operations["get_channel_api_v1_meta_channel_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/meta/genres": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Genres */
        get: operations["list_genres_api_v1_meta_genres_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/meta/platforms": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Platforms */
        get: operations["list_platforms_api_v1_meta_platforms_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/meta/stream-tags": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Stream Tags */
        get: operations["list_stream_tags_api_v1_meta_stream_tags_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/me": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Me */
        get: operations["me_api_v1_auth_me_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/login": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Login */
        get: operations["login_api_v1_auth_login_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/streamer/login": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Streamer Login
         * @description Вход стримера: тот же redirect_uri, но с расширенным набором scopes.
         *
         *     Завершается на общем `/auth/callback` (поток определяется префиксом state).
         */
        get: operations["streamer_login_api_v1_auth_streamer_login_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/callback": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Callback */
        get: operations["callback_api_v1_auth_callback_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/streamer/status": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Streamer Status
         * @description Статус «стримерских» токенов (только для админов).
         *
         *     Показывает запрашиваемые scopes и по каждому логину из STREAMER_LOGINS —
         *     подключён ли расширенный токен.
         */
        get: operations["streamer_status_api_v1_auth_streamer_status_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/auth/logout": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Logout */
        post: operations["logout_api_v1_auth_logout_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/users": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Users */
        get: operations["list_users_api_v1_admin_users_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/users/{user_id}/role": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Change Role */
        patch: operations["change_role_api_v1_admin_users__user_id__role_patch"];
        trace?: never;
    };
    "/api/v1/admin/users/{user_id}/restrictions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Create Service Ban */
        post: operations["create_service_ban_api_v1_admin_users__user_id__restrictions_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/users/{user_id}/restrictions/{restriction_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        /** Lift Service Ban */
        delete: operations["lift_service_ban_api_v1_admin_users__user_id__restrictions__restriction_id__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/audit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Audit */
        get: operations["list_audit_api_v1_admin_audit_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/users/search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Search Users */
        get: operations["search_users_api_v1_users_search_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/telegram/post-stream": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Post Stream */
        get: operations["get_post_stream_api_v1_admin_telegram_post_stream_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/telegram/post-stream/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Preview Post Template
         * @description Render a draft locally on the server without saving or calling Telegram.
         */
        post: operations["preview_post_template_api_v1_admin_telegram_post_stream_preview_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/telegram/post-stream/settings": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Settings */
        patch: operations["update_settings_api_v1_admin_telegram_post_stream_settings_patch"];
        trace?: never;
    };
    "/api/v1/admin/telegram/post-stream/settings/reset": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Reset Settings */
        post: operations["reset_settings_api_v1_admin_telegram_post_stream_settings_reset_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/telegram/post-stream/target": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Set Target */
        put: operations["set_target_api_v1_admin_telegram_post_stream_target_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/telegram/post-stream/publish": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Publish Now */
        post: operations["publish_now_api_v1_admin_telegram_post_stream_publish_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/telegram/post-stream/undo": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Undo */
        post: operations["undo_api_v1_admin_telegram_post_stream_undo_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/telegram/post-stream/restore": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Restore Original */
        post: operations["restore_original_api_v1_admin_telegram_post_stream_restore_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/admin/telegram/post-stream/check-vod": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Check Vod */
        post: operations["check_vod_api_v1_admin_telegram_post_stream_check_vod_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/vip/status": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Vip Status */
        get: operations["vip_status_api_v1_vip_status_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Vip Status */
        patch: operations["update_vip_status_api_v1_vip_status_patch"];
        trace?: never;
    };
    "/api/v1/vip/settings": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Vip Settings Route */
        patch: operations["update_vip_settings_route_api_v1_vip_settings_patch"];
        trace?: never;
    };
    "/api/v1/7tv/status": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Seventv Status */
        get: operations["seventv_status_api_v1_7tv_status_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Seventv Status */
        patch: operations["update_seventv_status_api_v1_7tv_status_patch"];
        trace?: never;
    };
    "/api/v1/7tv/settings": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        /** Update Seventv Settings Route */
        patch: operations["update_seventv_settings_route_api_v1_7tv_settings_patch"];
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** ActionAcceptedOut */
        ActionAcceptedOut: {
            /** Accepted */
            accepted: boolean;
            /** Message */
            message: string;
            /** Run Id */
            run_id?: number | null;
        };
        /** AdminUserPage */
        AdminUserPage: {
            /** Items */
            items: components["schemas"]["AdminUserView"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** AdminUserView */
        AdminUserView: {
            /** Id */
            id: number;
            /** Login */
            login?: string | null;
            /** Display Name */
            display_name?: string | null;
            /** Role */
            role: string;
            /** Display Role */
            display_role: string;
            /**
             * Is Twitch Banned
             * @default false
             */
            is_twitch_banned: boolean;
            /**
             * Is Service Banned
             * @default false
             */
            is_service_banned: boolean;
            /**
             * Restrictions
             * @default []
             */
            restrictions: components["schemas"]["RestrictionView"][];
            /** Created At */
            created_at?: string | null;
        };
        /** AnnouncementBindingView */
        AnnouncementBindingView: {
            /** Job Id */
            job_id: number;
            /** Stream Id */
            stream_id: string;
            /** Stream Db Id */
            stream_db_id?: number | null;
            /** Stream Title */
            stream_title?: string | null;
            /** Stream Started At */
            stream_started_at?: string | null;
            /** Stream Ended At */
            stream_ended_at?: string | null;
            /** Status */
            status: string;
            /** Recordings */
            recordings?: components["schemas"]["backend__schemas__telegram_post_edit__RecordingView"][];
        };
        /** AnnouncementOption */
        AnnouncementOption: {
            /** Id */
            id: number;
            /** Message Id */
            message_id: number;
            /**
             * Posted At
             * Format: date-time
             */
            posted_at: string;
            /** Media Kind */
            media_kind: string | null;
            /** Status */
            status: string;
            /** Manually Edited */
            manually_edited: boolean;
            /** Preview */
            preview: string;
            /** Link Urls */
            link_urls: string[];
            /** Original Text */
            original_text?: string | null;
            /** Current Text */
            current_text?: string | null;
            /** Original Html */
            original_html?: string | null;
            /** Current Html */
            current_html?: string | null;
            /** Image Url */
            image_url?: string | null;
            /**
             * Binding Count
             * @default 0
             */
            binding_count: number;
            /** Bindings */
            bindings?: components["schemas"]["AnnouncementBindingView"][];
        };
        /** AuditPage */
        AuditPage: {
            /** Items */
            items: components["schemas"]["AuditView"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
        };
        /** AuditView */
        AuditView: {
            /** Id */
            id: number;
            /** Actor User Id */
            actor_user_id?: number | null;
            /** Target User Id */
            target_user_id?: number | null;
            /** Action */
            action: string;
            /** Old Value */
            old_value?: string | null;
            /** New Value */
            new_value?: string | null;
            /** Reason */
            reason?: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
        };
        /** Body_upload_game_cover_api_v1_games__game_id__cover_file_post */
        Body_upload_game_cover_api_v1_games__game_id__cover_file_post: {
            /** File */
            file: string;
        };
        /** Body_upload_link_icon_api_v1_admin_links__link_id__icon_file_post */
        Body_upload_link_icon_api_v1_admin_links__link_id__icon_file_post: {
            /** File */
            file: string;
        };
        /** Body_upload_recording_preview_api_v1_media_recordings__recording_id__preview_file_post */
        Body_upload_recording_preview_api_v1_media_recordings__recording_id__preview_file_post: {
            /** File */
            file: string;
        };
        /**
         * BotCommandCreateIn
         * @description Новая команда другого бота (ручное добавление в реестр).
         */
        BotCommandCreateIn: {
            /** Name */
            name: string;
            /** Description */
            description: string;
            /**
             * Bot Name
             * @default self
             */
            bot_name: string;
            /**
             * Access Level
             * @default user
             */
            access_level: string;
            /** Details */
            details?: string | null;
            /** Examples */
            examples?: string[];
        };
        /** BotCommandDetailView */
        BotCommandDetailView: {
            /** Id */
            id: number;
            /** Name */
            name: string;
            /** Description */
            description: string;
            /** Bot Name */
            bot_name: string;
            /** Is Visible */
            is_visible: boolean;
            /** Is Active */
            is_active: boolean;
            /**
             * Access Level
             * @default user
             */
            access_level: string;
            /**
             * Usage Count
             * @default 0
             */
            usage_count: number;
            /**
             * Rank
             * @default 0
             */
            rank: number;
            /** Details */
            details: string;
            /** Aliases */
            aliases: string[];
            /** Examples */
            examples: string[];
            /** Usage Last 30 Days */
            usage_last_30_days: number;
            /** Unique Users */
            unique_users: number;
            /** Last Used At */
            last_used_at: string | null;
            /** Usage By Month */
            usage_by_month: components["schemas"]["BotCommandUsageMonth"][];
        };
        /**
         * BotCommandStateUpdateIn
         * @description Частичное обновление флагов команды (только администратор).
         */
        BotCommandStateUpdateIn: {
            /** Is Visible */
            is_visible?: boolean | null;
            /** Is Active */
            is_active?: boolean | null;
        };
        /** BotCommandUsageMonth */
        BotCommandUsageMonth: {
            /** Month */
            month: string;
            /** Count */
            count: number;
        };
        /**
         * BotCommandView
         * @description Команда Twitch-бота из реестра `bot_commands`.
         */
        BotCommandView: {
            /** Id */
            id: number;
            /** Name */
            name: string;
            /** Description */
            description: string;
            /** Bot Name */
            bot_name: string;
            /** Is Visible */
            is_visible: boolean;
            /** Is Active */
            is_active: boolean;
            /**
             * Access Level
             * @default user
             */
            access_level: string;
            /**
             * Usage Count
             * @default 0
             */
            usage_count: number;
            /**
             * Rank
             * @default 0
             */
            rank: number;
        };
        /**
         * ChannelInfo
         * @description Данные канала — для сайдбара (логин, имя, аватар).
         */
        ChannelInfo: {
            /** Login */
            login: string;
            /** Display Name */
            display_name: string;
            /** Profile Image Url */
            profile_image_url?: string | null;
            /** Twitch Url */
            twitch_url?: string | null;
            /**
             * Is Live
             * @default false
             */
            is_live: boolean;
        };
        /** ClipTagsUpdateIn */
        ClipTagsUpdateIn: {
            /** Tags */
            tags?: string[];
        };
        /** ClipTagsView */
        ClipTagsView: {
            /** Clip Id */
            clip_id: number;
            /** Tags */
            tags: string[];
        };
        /** ClipView */
        ClipView: {
            /** Id */
            id: number;
            /** External Id */
            external_id: string;
            /** Title */
            title: string;
            /** Url */
            url: string;
            /** Thumbnail Url */
            thumbnail_url: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Duration Seconds */
            duration_seconds: number | null;
            /** Views Count */
            views_count: number | null;
            /** Stream Id */
            stream_id: number;
            /** Stream Title */
            stream_title: string | null;
            /** Game Id */
            game_id: number | null;
            /** Game Name */
            game_name: string | null;
            /** Creator User Id */
            creator_user_id: number | null;
            /** Creator Login */
            creator_login: string | null;
            /** Creator Display Name */
            creator_display_name: string | null;
            /**
             * Tags
             * @default []
             */
            tags: string[];
        };
        /**
         * CurrentStreamGame
         * @description Игра из активного стрима либо ожидающей агрегации завершённой сессии.
         */
        CurrentStreamGame: {
            /** Key */
            key: string;
            /** Stream Id */
            stream_id: number;
            /** Game Id */
            game_id?: number | null;
            /** Name */
            name: string;
            /** Duration Minutes */
            duration_minutes: number;
            /** Steam Url */
            steam_url?: string | null;
            /** Cover Url */
            cover_url?: string | null;
            /** Is Live */
            is_live: boolean;
            /**
             * Started At
             * Format: date-time
             */
            started_at: string;
            /**
             * First Played At
             * Format: date-time
             */
            first_played_at: string;
            /** Ended At */
            ended_at?: string | null;
            game?: components["schemas"]["GameView"] | null;
        };
        /**
         * CurrentStreamView
         * @description Текущая трансляция, собранная из runtime-сессии и сэмплов.
         */
        CurrentStreamView: {
            /** Id */
            id: number;
            /**
             * Started At
             * Format: date-time
             */
            started_at: string;
            /** Title */
            title: string;
            /** Games */
            games: string[];
            /** Duration Minutes */
            duration_minutes: number;
            /** Channel Url */
            channel_url: string;
            /** Mentioned Logins */
            mentioned_logins: string[];
            /** Last Sample At */
            last_sample_at?: string | null;
        };
        /**
         * GameCandidate
         * @description Вариант игры из IGDB для окна «Предложить игру».
         */
        GameCandidate: {
            /** Igdb Id */
            igdb_id: string;
            /** Title */
            title: string;
            /** Release Year */
            release_year?: number | null;
            /** Platforms */
            platforms?: string | null;
            /** Genres */
            genres?: string | null;
        };
        /** GameDescriptionUpdateIn */
        GameDescriptionUpdateIn: {
            /** Description Ru */
            description_ru?: string | null;
            /** Description Short */
            description_short?: string | null;
        };
        /** GameDescriptionView */
        GameDescriptionView: {
            /** Game Id */
            game_id: number;
            /** Game Name */
            game_name: string;
            /** Description Ru */
            description_ru?: string | null;
            /** Description Short */
            description_short?: string | null;
        };
        /** GameDetail */
        GameDetail: {
            /** Id */
            id: number;
            /** Name */
            name: string;
            /** Rank */
            rank: number;
            /** Streams Count */
            streams_count: number;
            /** Hours */
            hours: number;
            /** Duration Minutes */
            duration_minutes: number | null;
            /** Last Stream */
            last_stream: string | null;
            /** Last Stream Id */
            last_stream_id?: number | null;
            /** Hltb All Styles */
            hltb_all_styles: number | null;
            /** Steam Url */
            steam_url: string | null;
            /** Cover Url */
            cover_url: string | null;
            /** Liked */
            liked: boolean;
            /** Completed */
            completed: boolean;
            /** Tags */
            tags: string;
            /** Review Links */
            review_links?: components["schemas"]["GameReviewLink"][];
            /** Genres */
            genres: string[];
            /** Platforms */
            platforms: string[];
            /** Igdb Id */
            igdb_id?: string | null;
            /** Slug */
            slug: string | null;
            /** Game Type */
            game_type: string | null;
            /** Release Date */
            release_date?: string | null;
            /** Release Delta Days */
            release_delta_days?: number | null;
            /** Description Ru */
            description_ru?: string | null;
            /** Description Short */
            description_short?: string | null;
            /** Description En */
            description_en?: string | null;
            /**
             * Recommenders List
             * @default []
             */
            recommenders_list: components["schemas"]["RecommenderEntry"][];
            /**
             * Recommenders Count
             * @default 0
             */
            recommenders_count: number;
            /**
             * Interested
             * @default false
             */
            interested: boolean;
            /** Hltb Id */
            hltb_id?: string | null;
            /** Hltb Main Story */
            hltb_main_story?: number | null;
            /** Hltb Main Extra */
            hltb_main_extra?: number | null;
            /** Hltb Completionist */
            hltb_completionist?: number | null;
            /** Hltb Coop */
            hltb_coop?: number | null;
            /** Hltb Multiplayer */
            hltb_multiplayer?: number | null;
            /**
             * Streams
             * @default []
             */
            streams: components["schemas"]["GameStream"][];
            /**
             * Streams Total
             * @default 0
             */
            streams_total: number;
            /**
             * In Games
             * @default true
             */
            in_games: boolean;
            /**
             * In Releases
             * @default false
             */
            in_releases: boolean;
            /**
             * In Recommendations
             * @default false
             */
            in_recommendations: boolean;
        };
        /** GameHLTBRefreshOut */
        GameHLTBRefreshOut: {
            /** Game Id */
            game_id: number;
            /** Hltb Id */
            hltb_id: string;
            /** Hltb Name */
            hltb_name?: string | null;
            /** Message */
            message: string;
        };
        /** GameIGDBIdUpdateIn */
        GameIGDBIdUpdateIn: {
            /** Igdb Id */
            igdb_id: string | null;
        };
        /** GameIGDBIdUpdateOut */
        GameIGDBIdUpdateOut: {
            /** Game Id */
            game_id: number;
            /** Igdb Id */
            igdb_id: string | null;
            /** Message */
            message: string;
        };
        /** GameIGDBRefreshIn */
        GameIGDBRefreshIn: {
            /** Igdb Id */
            igdb_id?: string | null;
            /** Igdb Url */
            igdb_url?: string | null;
        };
        /** GameIGDBRefreshOut */
        GameIGDBRefreshOut: {
            /** Game Id */
            game_id: number;
            /** Igdb Id */
            igdb_id: string;
            /** Igdb Name */
            igdb_name: string;
            /** Message */
            message: string;
        };
        /** GameReviewLink */
        GameReviewLink: {
            /** Title */
            title: string;
            /** Url */
            url: string;
        };
        /** GameReviewsUpdateIn */
        GameReviewsUpdateIn: {
            /** Links */
            links: components["schemas"]["GameReviewLink"][];
        };
        /** GameReviewsUpdateOut */
        GameReviewsUpdateOut: {
            /** Game Id */
            game_id: number;
            /** Links */
            links: components["schemas"]["GameReviewLink"][];
        };
        /** GameStateUpdateIn */
        GameStateUpdateIn: {
            /** Liked */
            liked: boolean;
            /** Completed */
            completed: boolean;
        };
        /** GameStateUpdateOut */
        GameStateUpdateOut: {
            /** Game Id */
            game_id: number;
            /** Liked */
            liked: boolean;
            /** Completed */
            completed: boolean;
        };
        /**
         * GameStream
         * @description Стрим, на котором играли в игру (для страницы игры).
         */
        GameStream: {
            /** Id */
            id: number;
            /** Started At */
            started_at?: string | null;
            /** Duration Minutes */
            duration_minutes?: number | null;
            /**
             * Title
             * @default
             */
            title: string;
            /** Vod Url */
            vod_url?: string | null;
        };
        /** GameTagsUpdateIn */
        GameTagsUpdateIn: {
            /** Genres */
            genres?: string[];
            /** Platforms */
            platforms?: string[];
        };
        /** GameTagsView */
        GameTagsView: {
            /** Game Id */
            game_id: number;
            /** Game Name */
            game_name: string;
            /** Genres */
            genres?: string[];
            /** Platforms */
            platforms?: string[];
        };
        /** GameView */
        GameView: {
            /** Id */
            id: number;
            /** Name */
            name: string;
            /** Rank */
            rank: number;
            /** Streams Count */
            streams_count: number;
            /** Hours */
            hours: number;
            /** Duration Minutes */
            duration_minutes: number | null;
            /** Last Stream */
            last_stream: string | null;
            /** Last Stream Id */
            last_stream_id?: number | null;
            /** Hltb All Styles */
            hltb_all_styles: number | null;
            /** Steam Url */
            steam_url: string | null;
            /** Cover Url */
            cover_url: string | null;
            /** Liked */
            liked: boolean;
            /** Completed */
            completed: boolean;
            /** Tags */
            tags: string;
            /** Review Links */
            review_links?: components["schemas"]["GameReviewLink"][];
        };
        /** HTTPValidationError */
        HTTPValidationError: {
            /** Detail */
            detail?: components["schemas"]["ValidationError"][];
        };
        /**
         * HltbAddIn
         * @description Добавление игры по ссылке HowLongToBeat.
         */
        HltbAddIn: {
            /** Url */
            url: string;
            /** Game Id */
            game_id?: number | null;
        };
        /** HltbAddOut */
        HltbAddOut: {
            /** Game Id */
            game_id: number;
            /** Game Name */
            game_name: string;
            /** Hltb Id */
            hltb_id: string;
            /** Hltb Name */
            hltb_name?: string | null;
            /** All Styles */
            all_styles?: number | null;
            /** Message */
            message: string;
        };
        /**
         * HltbLookupIn
         * @description Ссылка на HowLongToBeat (или голый id).
         */
        HltbLookupIn: {
            /** Url */
            url: string;
        };
        /**
         * HltbLookupOut
         * @description Предпросмотр найденной игры — до подтверждения добавления.
         */
        HltbLookupOut: {
            /** Hltb Id */
            hltb_id: string;
            /** Hltb Name */
            hltb_name: string;
            /** All Styles */
            all_styles?: number | null;
            /** Main Story */
            main_story?: number | null;
            /** Main Extra */
            main_extra?: number | null;
            /** Completionist */
            completionist?: number | null;
            /** Coop */
            coop?: number | null;
            /** Multiplayer */
            multiplayer?: number | null;
            /** Review Score */
            review_score?: number | null;
            /** Game Id */
            game_id?: number | null;
            /** Game Name */
            game_name?: string | null;
            /**
             * Already Added
             * @default false
             */
            already_added: boolean;
        };
        /**
         * HltbManualUpdateIn
         * @description Ручные значения времени прохождения в часах.
         */
        HltbManualUpdateIn: {
            /** All Styles */
            all_styles?: number | null;
            /** Main Story */
            main_story?: number | null;
            /** Main Extra */
            main_extra?: number | null;
            /** Completionist */
            completionist?: number | null;
            /** Coop */
            coop?: number | null;
            /** Multiplayer */
            multiplayer?: number | null;
        };
        /** HltbManualUpdateOut */
        HltbManualUpdateOut: {
            /** Game Id */
            game_id: number;
            /** Message */
            message: string;
        };
        /**
         * HltbView
         * @description Данные HowLongToBeat по игре (таблица `game_metadata_hltb`).
         */
        HltbView: {
            /** Id */
            id: number;
            /** Name */
            name: string;
            /** Hltb Id */
            hltb_id?: string | null;
            /** Hltb Name */
            hltb_name?: string | null;
            /** All Styles */
            all_styles?: number | null;
            /** Main Story */
            main_story?: number | null;
            /** Main Extra */
            main_extra?: number | null;
            /** Completionist */
            completionist?: number | null;
            /** Coop */
            coop?: number | null;
            /** Multiplayer */
            multiplayer?: number | null;
            /** Review Score */
            review_score?: number | null;
        };
        /** InterestUpdateIn */
        InterestUpdateIn: {
            /** Interested */
            interested: boolean;
        };
        /** InterestUpdateOut */
        InterestUpdateOut: {
            /** Game Id */
            game_id: number;
            /** Interested */
            interested: boolean;
        };
        /** MediaFilterOption */
        MediaFilterOption: {
            /** Key */
            key: string;
            /** Label */
            label: string;
        };
        /** MediaFilterOptions */
        MediaFilterOptions: {
            /** Games */
            games: components["schemas"]["MediaFilterOption"][];
            /** Creators */
            creators: components["schemas"]["MediaFilterOption"][];
            /** Streams */
            streams: components["schemas"]["MediaFilterOption"][];
        };
        /** MediaGameRef */
        MediaGameRef: {
            /** Id */
            id: number;
            /** Name */
            name: string;
        };
        /** MediaUrlIn */
        MediaUrlIn: {
            /** Url */
            url: string;
        };
        /**
         * MovieGroupView
         * @description A movie or a series grouped with all watched episodes.
         */
        MovieGroupView: {
            /** Id */
            id: number;
            /**
             * Viewed At
             * Format: date-time
             */
            viewed_at: string;
            /** Title */
            title: string;
            /** Original Title */
            original_title?: string | null;
            /** Year */
            year?: number | null;
            /** Kind */
            kind: string;
            /** Series Title */
            series_title?: string | null;
            /** Series Original Title */
            series_original_title?: string | null;
            /** Season Number */
            season_number?: number | null;
            /** Episode Number */
            episode_number?: number | null;
            /** Kinopoisk Rating */
            kinopoisk_rating?: number | null;
            /** Imdb Rating */
            imdb_rating?: number | null;
            /** Url */
            url?: string | null;
            /** Tags */
            tags?: string[];
            /** Recordings */
            recordings?: string[];
            /** Group Key */
            group_key: string;
            /** Episode Count */
            episode_count: number;
            /** Episodes */
            episodes?: components["schemas"]["MovieView"][];
        };
        /** MovieIn */
        MovieIn: {
            /**
             * Viewed At
             * Format: date-time
             */
            viewed_at: string;
            /** Title */
            title: string;
            /** Original Title */
            original_title?: string | null;
            /** Year */
            year?: number | null;
            /**
             * Kind
             * @default movie
             */
            kind: string;
            /** Series Title */
            series_title?: string | null;
            /** Series Original Title */
            series_original_title?: string | null;
            /** Season Number */
            season_number?: number | null;
            /** Episode Number */
            episode_number?: number | null;
            /** Kinopoisk Rating */
            kinopoisk_rating?: number | null;
            /** Imdb Rating */
            imdb_rating?: number | null;
            /** Url */
            url?: string | null;
            /** Recordings */
            recordings?: string[];
            /** Tags */
            tags?: string[];
        };
        /** MovieUpdate */
        MovieUpdate: {
            /**
             * Viewed At
             * Format: date-time
             */
            viewed_at: string;
            /** Title */
            title: string;
            /** Original Title */
            original_title?: string | null;
            /** Year */
            year?: number | null;
            /**
             * Kind
             * @default movie
             */
            kind: string;
            /** Series Title */
            series_title?: string | null;
            /** Series Original Title */
            series_original_title?: string | null;
            /** Season Number */
            season_number?: number | null;
            /** Episode Number */
            episode_number?: number | null;
            /** Kinopoisk Rating */
            kinopoisk_rating?: number | null;
            /** Imdb Rating */
            imdb_rating?: number | null;
            /** Url */
            url?: string | null;
            /** Recordings */
            recordings?: string[];
            /** Tags */
            tags?: string[];
        };
        /** MovieView */
        MovieView: {
            /** Id */
            id: number;
            /**
             * Viewed At
             * Format: date-time
             */
            viewed_at: string;
            /** Title */
            title: string;
            /** Original Title */
            original_title?: string | null;
            /** Year */
            year?: number | null;
            /** Kind */
            kind: string;
            /** Series Title */
            series_title?: string | null;
            /** Series Original Title */
            series_original_title?: string | null;
            /** Season Number */
            season_number?: number | null;
            /** Episode Number */
            episode_number?: number | null;
            /** Kinopoisk Rating */
            kinopoisk_rating?: number | null;
            /** Imdb Rating */
            imdb_rating?: number | null;
            /** Url */
            url?: string | null;
            /** Tags */
            tags?: string[];
            /** Recordings */
            recordings?: string[];
        };
        /** OperationView */
        OperationView: {
            /** Id */
            id: number;
            /** Job Id */
            job_id: number;
            /** Announcement Id */
            announcement_id: number;
            /** Kind */
            kind: string;
            /** Status */
            status: string;
            /** Before Text */
            before_text?: string | null;
            /** After Text */
            after_text?: string | null;
            /** Error */
            error?: string | null;
            /** Created At */
            created_at?: string | null;
            /** Applied At */
            applied_at?: string | null;
        };
        /** Page[BotCommandView] */
        Page_BotCommandView_: {
            /** Items */
            items: components["schemas"]["BotCommandView"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total All */
            total_all?: number | null;
            /** Aggregates */
            aggregates?: {
                [key: string]: number;
            } | null;
        };
        /** Page[ClipView] */
        Page_ClipView_: {
            /** Items */
            items: components["schemas"]["ClipView"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total All */
            total_all?: number | null;
            /** Aggregates */
            aggregates?: {
                [key: string]: number;
            } | null;
        };
        /** Page[GameStream] */
        Page_GameStream_: {
            /** Items */
            items: components["schemas"]["GameStream"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total All */
            total_all?: number | null;
            /** Aggregates */
            aggregates?: {
                [key: string]: number;
            } | null;
        };
        /** Page[GameView] */
        Page_GameView_: {
            /** Items */
            items: components["schemas"]["GameView"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total All */
            total_all?: number | null;
            /** Aggregates */
            aggregates?: {
                [key: string]: number;
            } | null;
        };
        /** Page[HltbView] */
        Page_HltbView_: {
            /** Items */
            items: components["schemas"]["HltbView"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total All */
            total_all?: number | null;
            /** Aggregates */
            aggregates?: {
                [key: string]: number;
            } | null;
        };
        /** Page[MovieGroupView] */
        Page_MovieGroupView_: {
            /** Items */
            items: components["schemas"]["MovieGroupView"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total All */
            total_all?: number | null;
            /** Aggregates */
            aggregates?: {
                [key: string]: number;
            } | null;
        };
        /** Page[RecommendationView] */
        Page_RecommendationView_: {
            /** Items */
            items: components["schemas"]["RecommendationView"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total All */
            total_all?: number | null;
            /** Aggregates */
            aggregates?: {
                [key: string]: number;
            } | null;
        };
        /** Page[RecordingView] */
        Page_RecordingView_: {
            /** Items */
            items: components["schemas"]["backend__schemas__media__RecordingView"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total All */
            total_all?: number | null;
            /** Aggregates */
            aggregates?: {
                [key: string]: number;
            } | null;
        };
        /** Page[ReleaseView] */
        Page_ReleaseView_: {
            /** Items */
            items: components["schemas"]["ReleaseView"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total All */
            total_all?: number | null;
            /** Aggregates */
            aggregates?: {
                [key: string]: number;
            } | null;
        };
        /** Page[StreamView] */
        Page_StreamView_: {
            /** Items */
            items: components["schemas"]["StreamView"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total All */
            total_all?: number | null;
            /** Aggregates */
            aggregates?: {
                [key: string]: number;
            } | null;
        };
        /** Page[UserSuggestion] */
        Page_UserSuggestion_: {
            /** Items */
            items: components["schemas"]["UserSuggestion"][];
            /** Total */
            total: number;
            /** Limit */
            limit: number;
            /** Offset */
            offset: number;
            /** Total All */
            total_all?: number | null;
            /** Aggregates */
            aggregates?: {
                [key: string]: number;
            } | null;
        };
        /** PostEditRunView */
        PostEditRunView: {
            /** Id */
            id: number;
            /** Stream Id */
            stream_id: string;
            /** Stream Title */
            stream_title: string | null;
            /** Stream Started At */
            stream_started_at: string | null;
            /** Stream Ended At */
            stream_ended_at: string | null;
            /** Announcement Id */
            announcement_id: number | null;
            /** Recording Id */
            recording_id: number | null;
            /** Twitch Video Id */
            twitch_video_id: string | null;
            /** Recordings */
            recordings?: components["schemas"]["backend__schemas__telegram_post_edit__RecordingView"][];
            /** Status */
            status: string;
            /** Vod Url */
            vod_url: string | null;
            /** Last Error */
            last_error: string | null;
            /** Selected By Admin */
            selected_by_admin: boolean;
            /** Check At */
            check_at: string | null;
            /** Applied At */
            applied_at: string | null;
            /** Undone At */
            undone_at: string | null;
        };
        /** PostEditSettingsPatch */
        PostEditSettingsPatch: {
            /** Enabled */
            enabled?: boolean | null;
            /** Delay Seconds */
            delay_seconds?: number | null;
            /** Header */
            header?: string | null;
            /** Item */
            item?: string | null;
            /** Separator */
            separator?: string | null;
            /** Footer */
            footer?: string | null;
            /** Link Label */
            link_label?: string | null;
        };
        /** PostEditSettingsView */
        PostEditSettingsView: {
            /** Enabled */
            enabled: boolean;
            /** Delay Seconds */
            delay_seconds: number;
            /** Header */
            header: string;
            /** Item */
            item: string;
            /** Separator */
            separator: string;
            /** Footer */
            footer: string;
            /** Link Label */
            link_label: string;
            /** Updated At */
            updated_at?: string | null;
        };
        /** PostStreamView */
        PostStreamView: {
            settings: components["schemas"]["PostEditSettingsView"];
            target: components["schemas"]["PostEditRunView"] | null;
            /** Runs */
            runs: components["schemas"]["PostEditRunView"][];
            /** Announcements */
            announcements: components["schemas"]["AnnouncementOption"][];
            preview: components["schemas"]["PreviewView"];
            /** Operations */
            operations?: components["schemas"]["OperationView"][];
            /**
             * Runs Total
             * @default 0
             */
            runs_total: number;
            /**
             * Announcements Total
             * @default 0
             */
            announcements_total: number;
            /**
             * Runs Offset
             * @default 0
             */
            runs_offset: number;
            /**
             * Runs Limit
             * @default 30
             */
            runs_limit: number;
            /**
             * Announcements Offset
             * @default 0
             */
            announcements_offset: number;
            /**
             * Announcements Limit
             * @default 50
             */
            announcements_limit: number;
            /** Announcement Search */
            announcement_search?: string | null;
        };
        /** PreviewView */
        PreviewView: {
            /** Text */
            text: string;
            /** Html */
            html: string;
            /** Media Kind */
            media_kind: string | null;
            /** Image Url */
            image_url?: string | null;
            /**
             * Character Count
             * @default 0
             */
            character_count: number;
            /**
             * Character Limit
             * @default 0
             */
            character_limit: number;
            /**
             * Is Sample
             * @default false
             */
            is_sample: boolean;
            /** Vod Urls */
            vod_urls?: string[];
        };
        /** RecommendationActionOut */
        RecommendationActionOut: {
            /** Outcome */
            outcome: string;
            /** Message */
            message: string;
            recommendation?: components["schemas"]["RecommendationView"] | null;
            /** Target List */
            target_list?: string | null;
        };
        /** RecommendationAddBody */
        RecommendationAddBody: {
            /** Query */
            query: string;
            /** Igdb Id */
            igdb_id?: string | null;
            /** Note */
            note?: string | null;
            /** User Login */
            user_login?: string | null;
        };
        /** RecommendationDeleteOut */
        RecommendationDeleteOut: {
            /** Outcome */
            outcome: string;
            /** Message */
            message: string;
        };
        /** RecommendationSearchOut */
        RecommendationSearchOut: {
            /** Query */
            query: string;
            /**
             * Candidates
             * @default []
             */
            candidates: components["schemas"]["GameCandidate"][];
        };
        /** RecommendationView */
        RecommendationView: {
            /** Id */
            id: number;
            /** Title */
            title: string;
            /** Status */
            status: string;
            /** Release Date */
            release_date: string | null;
            /** Steam Url */
            steam_url: string | null;
            /** Igdb Score */
            igdb_score: number | null;
            /** Cover Url */
            cover_url: string | null;
            /** Description Ru */
            description_ru: string | null;
            /** Description Short */
            description_short?: string | null;
            /** Description En */
            description_en: string | null;
            /** Votes Count */
            votes_count: number;
            /** Recommenders */
            recommenders: string;
            /** Recommenders Tooltip */
            recommenders_tooltip?: string | null;
            /**
             * Recommenders List
             * @default []
             */
            recommenders_list: components["schemas"]["RecommenderEntry"][];
            /** Tags */
            tags: string;
            /** Release Delta Days */
            release_delta_days: number | null;
        };
        /** Recommender */
        Recommender: {
            /** User Login */
            user_login?: string | null;
            /** Display Name */
            display_name?: string | null;
            /** Recommendation Note */
            recommendation_note?: string | null;
        };
        /** RecommenderEntry */
        RecommenderEntry: {
            /** User Login */
            user_login?: string | null;
            /** Display Name */
            display_name?: string | null;
            /** Recommendation Note */
            recommendation_note?: string | null;
        };
        /** RecordingCreateIn */
        RecordingCreateIn: {
            /** Stream Id */
            stream_id: number;
            /** Url */
            url: string;
        };
        /** RecordingCreateOut */
        RecordingCreateOut: {
            /** Id */
            id: number;
            /** Source */
            source: string;
            /** Url */
            url: string;
            /** Stream Id */
            stream_id: number;
        };
        /** RecordingPreviewOut */
        RecordingPreviewOut: {
            /** Recording Id */
            recording_id: number;
            /** Thumbnail Url */
            thumbnail_url: string | null;
            /** Message */
            message: string;
        };
        /** RecordingStreamOption */
        RecordingStreamOption: {
            /** Id */
            id: number;
            /** Title */
            title: string;
            /**
             * Started At
             * Format: date-time
             */
            started_at: string;
        };
        /** RecordingUpdateIn */
        RecordingUpdateIn: {
            /** Stream Id */
            stream_id: number;
            /** Url */
            url: string;
        };
        /** ReleaseView */
        ReleaseView: {
            /** Id */
            id: number;
            /** Name */
            name: string;
            /** Release Date */
            release_date: string | null;
            /** Release Delta Days */
            release_delta_days: number | null;
            /** Steam Url */
            steam_url: string | null;
            /** Description Ru */
            description_ru: string | null;
            /** Description Short */
            description_short?: string | null;
            /** Description En */
            description_en: string | null;
            /** Cover Url */
            cover_url: string | null;
            /** Interested */
            interested: boolean;
            /** Tags */
            tags: string;
            /** Recommenders */
            recommenders: string;
            /** Recommenders Tooltip */
            recommenders_tooltip?: string | null;
            /**
             * Recommenders List
             * @default []
             */
            recommenders_list: components["schemas"]["Recommender"][];
            /** Recommenders Count */
            recommenders_count: number;
        };
        /** RestrictionView */
        RestrictionView: {
            /** Id */
            id: number;
            /** Kind */
            kind: string;
            /** Channel */
            channel?: string | null;
            /** Reason */
            reason?: string | null;
            /** Source */
            source: string;
            /** Expires At */
            expires_at?: string | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Created By User Id */
            created_by_user_id?: number | null;
        };
        /** RoleChangeBody */
        RoleChangeBody: {
            /** Role */
            role: string;
            /** Reason */
            reason?: string | null;
        };
        /** RunActionIn */
        RunActionIn: {
            /** Run Id */
            run_id: number;
        };
        /** ServiceBanBody */
        ServiceBanBody: {
            /** Reason */
            reason?: string | null;
            /** Expires At */
            expires_at?: string | null;
        };
        /** SetTargetIn */
        SetTargetIn: {
            /** Run Id */
            run_id: number;
            /** Announcement Id */
            announcement_id: number;
        };
        /** SevenTvSettingsUpdate */
        SevenTvSettingsUpdate: {
            /** Emote Set Id */
            emote_set_id?: string | null;
            /** Pool Size */
            pool_size?: number | null;
            /** Reward Cost */
            reward_cost?: number | null;
        };
        /** SevenTvStateUpdate */
        SevenTvStateUpdate: {
            /** Enabled */
            enabled: boolean;
        };
        /** SevenTvStatus */
        SevenTvStatus: {
            /** Enabled */
            enabled: boolean;
            /** Seventv Token Connected */
            seventv_token_connected: boolean;
            /** Streamer Token Connected */
            streamer_token_connected: boolean;
            /** Emote Set Id */
            emote_set_id?: string | null;
            /** Pool Size */
            pool_size: number;
            /** Pool Active */
            pool_active: number;
            /** Reward Cost */
            reward_cost: number;
            /** Reward Configured */
            reward_configured: boolean;
        };
        /** SocialLinkCreateIn */
        SocialLinkCreateIn: {
            /** Service Key */
            service_key: string;
            /** Name */
            name: string;
            /**
             * Url
             * @default #
             */
            url: string;
            /**
             * Description
             * @default
             */
            description: string;
            /**
             * Sort Order
             * @default 0
             */
            sort_order: number;
            /**
             * Is Active
             * @default true
             */
            is_active: boolean;
        };
        /** SocialLinkUpdateIn */
        SocialLinkUpdateIn: {
            /** Name */
            name?: string | null;
            /** Url */
            url?: string | null;
            /** Description */
            description?: string | null;
            /** Sort Order */
            sort_order?: number | null;
            /** Is Active */
            is_active?: boolean | null;
        };
        /** SocialLinkView */
        SocialLinkView: {
            /** Id */
            id: number;
            /** Service Key */
            service_key: string;
            /** Name */
            name: string;
            /** Url */
            url: string;
            /** Description */
            description: string;
            /** Icon Url */
            icon_url: string | null;
            /** Sort Order */
            sort_order: number;
            /** Is Active */
            is_active: boolean;
        };
        /**
         * StreamParticipant
         * @description Участник стрима со ссылкой на профиль Twitch.
         */
        StreamParticipant: {
            /** User Id */
            user_id: number;
            /** Login */
            login?: string | null;
            /** Display Name */
            display_name?: string | null;
            /** Twitch Url */
            twitch_url?: string | null;
        };
        /** StreamParticipantActionOut */
        StreamParticipantActionOut: {
            /** Outcome */
            outcome: string;
            /** Message */
            message: string;
            participant?: components["schemas"]["StreamParticipant"] | null;
        };
        /**
         * StreamParticipantAddIn
         * @description Добавление участника на стрим по логину Twitch.
         */
        StreamParticipantAddIn: {
            /** User Login */
            user_login: string;
        };
        /** StreamParticipantDeleteOut */
        StreamParticipantDeleteOut: {
            /** Outcome */
            outcome: string;
            /** Message */
            message: string;
        };
        /** StreamTagsUpdateIn */
        StreamTagsUpdateIn: {
            /** Tags */
            tags: string[];
        };
        /** StreamTagsView */
        StreamTagsView: {
            /** Stream Id */
            stream_id: number;
            /** Stream Title */
            stream_title: string;
            /** Tags */
            tags: string[];
        };
        /** StreamView */
        StreamView: {
            /** Id */
            id: number;
            /**
             * Started At
             * Format: date-time
             */
            started_at: string;
            /** Ended At */
            ended_at: string | null;
            /** Duration Minutes */
            duration_minutes: number | null;
            /** Duration Hours */
            duration_hours: number;
            /** Title */
            title: string;
            /** Games */
            games: string[];
            /** Tags */
            tags: string[];
            /** Participants */
            participants: components["schemas"]["StreamParticipant"][];
            /** Vod Url */
            vod_url: string | null;
            /**
             * Vod Urls
             * @default []
             */
            vod_urls: string[];
            /** Avg Viewers */
            avg_viewers: number | null;
            /** Max Viewers */
            max_viewers: number | null;
        };
        /**
         * StreamerAuthStatus
         * @description Ответ `/auth/streamer/status`: что запрашиваем и что уже подключено.
         */
        StreamerAuthStatus: {
            /**
             * Requested Scopes
             * @default []
             */
            requested_scopes: string[];
            /**
             * Streamers
             * @default []
             */
            streamers: components["schemas"]["StreamerAuthorizationView"][];
        };
        /**
         * StreamerAuthorizationView
         * @description Статус «стримерского» токена для одного логина.
         */
        StreamerAuthorizationView: {
            /** Login */
            login: string;
            /**
             * Connected
             * @default false
             */
            connected: boolean;
            /** Scopes */
            scopes?: string | null;
            /** Expires At */
            expires_at?: string | null;
        };
        /** TemplatePreviewIn */
        TemplatePreviewIn: {
            /** Run Id */
            run_id: number;
            /** Header */
            header: string;
            /** Item */
            item: string;
            /** Separator */
            separator: string;
            /** Footer */
            footer: string;
            /** Link Label */
            link_label: string;
        };
        /** UserSuggestion */
        UserSuggestion: {
            /** Login */
            login?: string | null;
            /** Display Name */
            display_name?: string | null;
        };
        /** UserView */
        UserView: {
            /** Id */
            id: number;
            /** Login */
            login?: string | null;
            /** Display Name */
            display_name?: string | null;
            /**
             * Role
             * @default user
             */
            role: string;
            /**
             * Display Role
             * @default user
             */
            display_role: string;
            /**
             * Capabilities
             * @default []
             */
            capabilities: string[];
            /**
             * Is Twitch Banned
             * @default false
             */
            is_twitch_banned: boolean;
            /**
             * Is Service Banned
             * @default false
             */
            is_service_banned: boolean;
            /**
             * Can Write
             * @default false
             */
            can_write: boolean;
            /**
             * Is Streamer
             * @default false
             */
            is_streamer: boolean;
            /**
             * Is Admin
             * @default false
             */
            is_admin: boolean;
        };
        /** ValidationError */
        ValidationError: {
            /** Location */
            loc: (string | number)[];
            /** Message */
            msg: string;
            /** Error Type */
            type: string;
            /** Input */
            input?: unknown;
            /** Context */
            ctx?: Record<string, never>;
        };
        /** VipStealSettingsUpdate */
        VipStealSettingsUpdate: {
            /** Pool Size */
            pool_size?: number | null;
            /** Base Reward Cost */
            base_reward_cost?: number | null;
            /** Steal 20 Cost */
            steal_20_cost?: number | null;
            /** Steal 40 Cost */
            steal_40_cost?: number | null;
            /** Steal 60 Cost */
            steal_60_cost?: number | null;
            /** Steal 80 Cost */
            steal_80_cost?: number | null;
            /** Timeout 20 Seconds */
            timeout_20_seconds?: number | null;
            /** Timeout 40 Seconds */
            timeout_40_seconds?: number | null;
            /** Timeout 60 Seconds */
            timeout_60_seconds?: number | null;
            /** Timeout 80 Seconds */
            timeout_80_seconds?: number | null;
        };
        /** VipStealStateUpdate */
        VipStealStateUpdate: {
            /**
             * Enabled
             * @description Включить или выключить механику
             */
            enabled: boolean;
        };
        /** VipStealStatus */
        VipStealStatus: {
            /** Enabled */
            enabled: boolean;
            /** Token Connected */
            token_connected: boolean;
            /** Pool Size */
            pool_size: number;
            /** Pool Active */
            pool_active: number;
            /** Mode */
            mode: string;
            /** Base Reward Cost */
            base_reward_cost: number;
            /** Steal Costs */
            steal_costs: {
                [key: string]: number;
            };
            /** Timeouts */
            timeouts: {
                [key: string]: number;
            };
        };
        /** VodCheckOut */
        VodCheckOut: {
            /** Available */
            available: boolean;
            /** Run Id */
            run_id?: number | null;
            /** Stream Id */
            stream_id?: string | null;
            /** Recording Id */
            recording_id?: number | null;
            /** Twitch Video Id */
            twitch_video_id?: string | null;
            /** Vod Url */
            vod_url?: string | null;
            /** Duration Minutes */
            duration_minutes?: number | null;
            /** Error */
            error?: string | null;
            /**
             * Checked At
             * Format: date-time
             */
            checked_at: string;
        };
        /** RecordingView */
        backend__schemas__media__RecordingView: {
            /** Id */
            id: number;
            /**
             * Source
             * @default twitch
             */
            source: string;
            /** Twitch Video Id */
            twitch_video_id: string | null;
            /** Title */
            title: string;
            /** Url */
            url: string;
            /** Thumbnail Url */
            thumbnail_url: string | null;
            /** Recorded At */
            recorded_at: string | null;
            /** Duration Minutes */
            duration_minutes: number | null;
            /** Views Count */
            views_count: number | null;
            /** Stream Id */
            stream_id: number;
            /** Stream Title */
            stream_title: string | null;
            /** Games */
            games: string[];
            /** Game Refs */
            game_refs: components["schemas"]["MediaGameRef"][];
        };
        /** RecordingView */
        backend__schemas__telegram_post_edit__RecordingView: {
            /** Id */
            id: number;
            /** Url */
            url: string;
            /** Twitch Video Id */
            twitch_video_id?: string | null;
            /** Twitch Stream Id */
            twitch_stream_id?: string | null;
            /** Title */
            title?: string | null;
            /** Duration Minutes */
            duration_minutes?: number | null;
            /** Recorded At */
            recorded_at?: string | null;
            /** Is Available */
            is_available: boolean;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    health_api_v1_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    list_games_api_v1_games_get: {
        parameters: {
            query?: {
                search?: string | null;
                sort?: string | null;
                direction?: string | null;
                filters?: string[];
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_GameView_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_current_stream_games_api_v1_games_current_stream_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CurrentStreamGame"][];
                };
            };
        };
    };
    refresh_game_igdb_api_v1_games__game_id__refresh_igdb_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["GameIGDBRefreshIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GameIGDBRefreshOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    refresh_game_hltb_api_v1_games__game_id__refresh_hltb_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GameHLTBRefreshOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    set_game_cover_url_api_v1_games__game_id__cover_url_put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MediaUrlIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    upload_game_cover_api_v1_games__game_id__cover_file_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_upload_game_cover_api_v1_games__game_id__cover_file_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_game_cover_api_v1_games__game_id__cover_delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_game_igdb_id_api_v1_games__game_id__igdb_id_patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["GameIGDBIdUpdateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GameIGDBIdUpdateOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_game_hltb_api_v1_games__game_id__hltb_delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    games_covers_api_v1_games_covers_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    }[];
                };
            };
        };
    };
    get_game_tags_api_v1_games__game_id__tags_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GameTagsView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_game_tags_api_v1_games__game_id__tags_patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["GameTagsUpdateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GameTagsView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_game_description_api_v1_games__game_id__description_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GameDescriptionView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_game_description_api_v1_games__game_id__description_patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["GameDescriptionUpdateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GameDescriptionView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    games_filter_options_api_v1_games_filters_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    search_games_api_v1_games_search_get: {
        parameters: {
            query: {
                q: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_game_api_v1_games__game_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GameDetail"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_game_streams_api_v1_games__game_id__streams_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_GameStream_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_streamer_state_api_v1_games__game_id__streamer_state_patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["GameStateUpdateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GameStateUpdateOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_game_reviews_api_v1_games__game_id__reviews_patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["GameReviewsUpdateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GameReviewsUpdateOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_hltb_api_v1_hltb_get: {
        parameters: {
            query?: {
                search?: string | null;
                sort?: string | null;
                direction?: string | null;
                filters?: string[];
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_HltbView_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    add_hltb_api_v1_hltb_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["HltbAddIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HltbAddOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    lookup_hltb_api_v1_hltb_lookup_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["HltbLookupIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HltbLookupOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_manual_hltb_api_v1_hltb__game_id__manual_patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["HltbManualUpdateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HltbManualUpdateOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    streams_filter_options_api_v1_streams_filters_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    list_streams_api_v1_streams_get: {
        parameters: {
            query?: {
                search?: string | null;
                sort?: string | null;
                direction?: string | null;
                filters?: string[];
                limit?: number;
                offset?: number;
                stream_id?: number | null;
                /** @description Фильтр по конкретному дню (ISO) */
                date?: string | null;
                /** @description Начало окна (ISO) */
                from?: string | null;
                /** @description Конец окна (ISO, включительно) */
                to?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_StreamView_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_current_stream_api_v1_streams_current_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CurrentStreamView"] | null;
                };
            };
        };
    };
    get_stream_api_v1_streams__stream_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                stream_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StreamView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_stream_tags_api_v1_streams__stream_id__tags_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                stream_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StreamTagsView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_stream_tags_api_v1_streams__stream_id__tags_patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                stream_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["StreamTagsUpdateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StreamTagsView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    add_stream_participant_api_v1_streams__stream_id__participants_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                stream_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["StreamParticipantAddIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StreamParticipantActionOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_stream_participant_api_v1_streams__stream_id__participants__user_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                stream_id: number;
                user_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StreamParticipantDeleteOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_media_filters_api_v1_media_filters_get: {
        parameters: {
            query: {
                section: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MediaFilterOptions"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    social_links_api_v1_media_social_links_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SocialLinkView"][];
                };
            };
        };
    };
    media_asset_content_api_v1_media_assets__asset_id__content_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                asset_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": unknown;
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    set_recording_preview_url_api_v1_media_recordings__recording_id__preview_url_put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                recording_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MediaUrlIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RecordingPreviewOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    upload_recording_preview_api_v1_media_recordings__recording_id__preview_file_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                recording_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_upload_recording_preview_api_v1_media_recordings__recording_id__preview_file_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RecordingPreviewOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_recording_preview_api_v1_media_recordings__recording_id__preview_delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                recording_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_recording_streams_api_v1_media_recordings_streams_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RecordingStreamOption"][];
                };
            };
        };
    };
    list_recordings_api_v1_media_recordings_get: {
        parameters: {
            query?: {
                search?: string | null;
                sort?: string;
                direction?: string;
                filters?: string[];
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_RecordingView_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_manual_recording_api_v1_media_recordings_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RecordingCreateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RecordingCreateOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_manual_recording_api_v1_media_recordings__recording_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                recording_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_manual_recording_api_v1_media_recordings__recording_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                recording_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RecordingUpdateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RecordingCreateOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_clips_api_v1_media_clips_get: {
        parameters: {
            query?: {
                period?: string;
                search?: string | null;
                sort?: string;
                direction?: string;
                filters?: string[];
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_ClipView_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_clip_tag_options_api_v1_media_clips_tags_options_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MediaFilterOption"][];
                };
            };
        };
    };
    get_clip_tags_api_v1_media_clips__clip_id__tags_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                clip_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ClipTagsView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_clip_tags_api_v1_media_clips__clip_id__tags_patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                clip_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ClipTagsUpdateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ClipTagsView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    movie_filters_api_v1_movies_filters_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    list_movies_api_v1_movies_get: {
        parameters: {
            query?: {
                search?: string | null;
                kind?: string | null;
                tag?: string | null;
                sort?: string | null;
                direction?: string | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_MovieGroupView_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_movie_api_v1_movies_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MovieIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MovieView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_movie_api_v1_movies__movie_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                movie_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: string;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_movie_api_v1_movies__movie_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                movie_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MovieUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MovieView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_admin_links_api_v1_admin_links_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SocialLinkView"][];
                };
            };
        };
    };
    create_link_api_v1_admin_links_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SocialLinkCreateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SocialLinkView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_link_api_v1_admin_links__link_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                link_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_link_api_v1_admin_links__link_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                link_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SocialLinkUpdateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SocialLinkView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    set_link_icon_url_api_v1_admin_links__link_id__icon_url_put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                link_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MediaUrlIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    upload_link_icon_api_v1_admin_links__link_id__icon_file_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                link_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_upload_link_icon_api_v1_admin_links__link_id__icon_file_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_link_icon_api_v1_admin_links__link_id__icon_delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                link_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    releases_filter_options_api_v1_releases_filters_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    list_releases_api_v1_releases_get: {
        parameters: {
            query?: {
                search?: string | null;
                sort?: string | null;
                direction?: string | null;
                filters?: string[];
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_ReleaseView_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    set_interested_api_v1_releases__game_id__interested_patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["InterestUpdateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["InterestUpdateOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    recommendations_filter_options_api_v1_recommendations_filters_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    list_recommendations_api_v1_recommendations_get: {
        parameters: {
            query?: {
                search?: string | null;
                sort?: string | null;
                direction?: string | null;
                filters?: string[];
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_RecommendationView_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    add_recommendation_api_v1_recommendations_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RecommendationAddBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RecommendationActionOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    delete_recommendation_api_v1_recommendations__game_id__delete: {
        parameters: {
            query?: {
                /** @description Логин рекомендовавшего (для админов; без параметра — своя рекомендация). */
                user_login?: string | null;
            };
            header?: never;
            path: {
                game_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RecommendationDeleteOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    search_recommendations_api_v1_recommendations_search_get: {
        parameters: {
            query: {
                query: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RecommendationSearchOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_bot_commands_api_v1_bot_commands_get: {
        parameters: {
            query?: {
                search?: string | null;
                sort?: string | null;
                direction?: string | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_BotCommandView_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_bot_command_api_v1_bot_commands_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["BotCommandCreateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BotCommandView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_bot_command_detail_api_v1_bot_commands__command_name__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                command_name: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BotCommandDetailView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_bot_command_state_api_v1_bot_commands__command_id__patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                command_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["BotCommandStateUpdateIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BotCommandView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_channel_api_v1_meta_channel_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ChannelInfo"];
                };
            };
        };
    };
    list_genres_api_v1_meta_genres_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    list_platforms_api_v1_meta_platforms_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    list_stream_tags_api_v1_meta_stream_tags_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        [key: string]: unknown;
                    };
                };
            };
        };
    };
    me_api_v1_auth_me_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UserView"];
                };
            };
        };
    };
    login_api_v1_auth_login_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            307: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
        };
    };
    streamer_login_api_v1_auth_streamer_login_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            307: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
        };
    };
    callback_api_v1_auth_callback_get: {
        parameters: {
            query?: {
                code?: string | null;
                state?: string | null;
                error?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["UserView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    streamer_status_api_v1_auth_streamer_status_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StreamerAuthStatus"];
                };
            };
        };
    };
    logout_api_v1_auth_logout_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
        };
    };
    list_users_api_v1_admin_users_get: {
        parameters: {
            query?: {
                q?: string | null;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AdminUserPage"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    change_role_api_v1_admin_users__user_id__role_patch: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RoleChangeBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AdminUserView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    create_service_ban_api_v1_admin_users__user_id__restrictions_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: number;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ServiceBanBody"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RestrictionView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    lift_service_ban_api_v1_admin_users__user_id__restrictions__restriction_id__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                user_id: number;
                restriction_id: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    list_audit_api_v1_admin_audit_get: {
        parameters: {
            query?: {
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AuditPage"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    search_users_api_v1_users_search_get: {
        parameters: {
            query: {
                q: string;
                limit?: number;
                offset?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Page_UserSuggestion_"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    get_post_stream_api_v1_admin_telegram_post_stream_get: {
        parameters: {
            query?: {
                run_id?: number | null;
                runs_offset?: number;
                runs_limit?: number;
                announcements_offset?: number;
                announcements_limit?: number;
                announcement_search?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PostStreamView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    preview_post_template_api_v1_admin_telegram_post_stream_preview_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TemplatePreviewIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PreviewView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_settings_api_v1_admin_telegram_post_stream_settings_patch: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PostEditSettingsPatch"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PostEditSettingsView"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    reset_settings_api_v1_admin_telegram_post_stream_settings_reset_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PostEditSettingsView"];
                };
            };
        };
    };
    set_target_api_v1_admin_telegram_post_stream_target_put: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SetTargetIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ActionAcceptedOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    publish_now_api_v1_admin_telegram_post_stream_publish_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RunActionIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ActionAcceptedOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    undo_api_v1_admin_telegram_post_stream_undo_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RunActionIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ActionAcceptedOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    restore_original_api_v1_admin_telegram_post_stream_restore_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RunActionIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ActionAcceptedOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    check_vod_api_v1_admin_telegram_post_stream_check_vod_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["RunActionIn"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["VodCheckOut"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    vip_status_api_v1_vip_status_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["VipStealStatus"];
                };
            };
        };
    };
    update_vip_status_api_v1_vip_status_patch: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["VipStealStateUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["VipStealStatus"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_vip_settings_route_api_v1_vip_settings_patch: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["VipStealSettingsUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["VipStealStatus"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    seventv_status_api_v1_7tv_status_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SevenTvStatus"];
                };
            };
        };
    };
    update_seventv_status_api_v1_7tv_status_patch: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SevenTvStateUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SevenTvStatus"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
    update_seventv_settings_route_api_v1_7tv_settings_patch: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SevenTvSettingsUpdate"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SevenTvStatus"];
                };
            };
            /** @description Validation Error */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HTTPValidationError"];
                };
            };
        };
    };
}
