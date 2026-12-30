"""Synthetic content for a newly migrated, private database only."""
import asyncpg


async def populate(url, actors, profile):
    db = await asyncpg.connect(url.replace("+asyncpg", ""), ssl=False)
    try:
        async with db.transaction():
            for i, actor in enumerate(actors, 1):
                role = actor.lower() if i <= 4 else "user"
                uid = await db.fetchval("""
                    INSERT INTO users(twitch_user_id, role, is_streamer) VALUES($1,$2,$3) RETURNING id
                """, str(990000000 + i), role, i == 2)
                if uid != i:
                    raise RuntimeError("Expected a fresh database")
                await db.execute("""
                    INSERT INTO user_profiles(user_id, login, display_name, is_current, first_seen_at, last_seen_at)
                    VALUES($1,$2,$3,true,now()-interval '1 year',now())
                """, uid, "sandbox" + actor.lower(), "Sandbox" + actor)
            await db.execute("""
                INSERT INTO user_restrictions(user_id, kind, source, reason, created_at)
                VALUES(6,'service_ban','manual','Тестовое ограничение',now())
            """)
            if profile != "empty":
                size = 10000 if profile == "large" else 300
                await db.execute("SET TIME ZONE 'UTC'")
                await db.execute(CONTENT.replace("@games", str(size)))
    finally:
        await db.close()


CONTENT = """
INSERT INTO users(twitch_user_id,role) SELECT (990000000+i)::text,'user' FROM generate_series(7,100) i;
INSERT INTO user_profiles(user_id,login,display_name,is_current,first_seen_at,last_seen_at)
SELECT id,'viewer_'||id,'Зритель '||id,true,now()-interval '120 days',now()-id*interval '1 hour'
FROM users WHERE id>6;

INSERT INTO games(name,created_at)
SELECT (ARRAY['Тихая гавань','Лунный экспресс','Северный ветер','Город маяков',
              'Сады тумана','Последний рейс','За горизонтом','Механика снов'])[1+(i-1)%8]
       ||' · '||i, now() FROM generate_series(1,@games) i;
INSERT INTO tags(name,tag_type)
SELECT genre,'genre' FROM unnest(ARRAY['Приключения','Стратегия','Головоломка','Симулятор']) genre;
INSERT INTO game_tags(game_id,tag_id)
SELECT g.id,t.id FROM games g JOIN tags t ON t.name=
    (ARRAY['Приключения','Стратегия','Головоломка','Симулятор'])[1+g.id%4];
INSERT INTO game_metadata_igdb(game_id,igdb_id,igdb_name,description_ru,description_short,release_date,synced_at)
SELECT id,'sandbox-'||id,name,'Исследуйте мир игры «'||name||'» и найдите путь домой.',
       'Приключение в вымышленном мире',now()+(id-@games/2-21)*interval '1 day',now() FROM games;
INSERT INTO game_metadata_hltb(game_id,hltb_all_styles) SELECT id,3+id%50 FROM games;

INSERT INTO streams(external_id,title,started_at,ended_at,duration_minutes,avg_viewers,max_viewers,views_gained)
SELECT 'demo-'||i,'Вечерний эфир №'||i,now()-i*interval '1 day',
       now()-i*interval '1 day'+(60+i%180)*interval '1 minute',60+i%180,40+i%60,125+i%30,300+i
FROM generate_series(1,@games/2) i;
INSERT INTO stream_games(stream_id,game_id,position,started_at,ended_at,duration_minutes)
SELECT id,id,0,started_at,ended_at,duration_minutes FROM streams;
INSERT INTO game_stats(game_id,duration_minutes,streams_count,last_stream,avg_viewers,synced_at)
SELECT id,duration_minutes,1,started_at,avg_viewers,now() FROM streams;
INSERT INTO streamer_games(streamer_id,game_id,liked,completed,interested)
SELECT 2,id,id%3=0,id%4=0,true FROM streams;
INSERT INTO game_recommendations(user_id,game_id,recommendation_note,created_at)
SELECT i, @games/2+1+i%30,'Стоит попробовать',now()-i*interval '1 hour' FROM generate_series(7,100) i;
INSERT INTO chat_messages(user_id,streamer_id,message,stream_id,channel_login,is_command,created_at)
SELECT 7+i%94,2,CASE WHEN i%5=0 THEN '!игры' ELSE 'Всем привет! Как проходит игра?' END,
       s.id,'sandboxstreamer',i%5=0,s.started_at+i*interval '1 minute'
FROM streams s CROSS JOIN generate_series(1,20) i WHERE s.id<=30;
INSERT INTO chat_messages(user_id,streamer_id,message,channel_login,created_at)
VALUES (7,2,'Pog Pog KEKW','sandboxstreamer',now()-interval '2 hours'),
       (8,2,'KEKW KEKW','sandboxstreamer',now()-interval '3 days'),
       (9,2,'catJam','sandboxstreamer',now()-interval '12 days'),
       (9,2,'HappyCat HappyCat','sandboxstreamer',timestamp '2026-06-11 18:00'),
       (9,2,'catJam','sandboxstreamer',timestamp '2026-06-13 18:00'),
       (9,2,'KEKW KEKW','sandboxstreamer',timestamp '2020-01-15 18:00'),
       (9,2,'KEKW','sandboxstreamer',timestamp '2020-02-15 18:00');
INSERT INTO clips(external_id,stream_id,creator_user_id,title,url,created_at,views_count)
SELECT 'demo-clip-'||id,id,8+id%3,'Момент эфира №'||id,'/dev#clip-'||id,
       timestamp '2026-06-01' + id*interval '1 day',100+id*15
FROM streams WHERE id<=6;
INSERT INTO movies(viewed_at,title,kind,year)
SELECT now()-i*interval '3 days','Киносеанс '||i,'movie',2000+i FROM generate_series(1,12) i;
INSERT INTO movies(viewed_at,title,kind,series_title,season_number,episode_number)
SELECT now()-i*interval '1 day','Эпизод '||i,'series','Письма с орбиты',1,i FROM generate_series(1,5) i;
INSERT INTO telegram_announcements(chat_id,message_id,text_snapshot,posted_at,status,is_forward,manually_edited)
SELECT -1000000000001,id,title,started_at-interval '15 minutes','observed',false,false FROM streams WHERE id<=8;
INSERT INTO bot_commands(name,description,access_level,is_visible,is_active,bot_name,created_at)
VALUES ('игры','Статистика по игре','user',true,true,'self',now()),
       ('стримы','Найти стрим по дате','user',true,true,'self',now()),
       ('gpt','Задать вопрос','admin',true,true,'self',now()) ON CONFLICT DO NOTHING;
INSERT INTO media_assets(storage_kind,url,source,source_ref,created_at,updated_at)
SELECT 'url','/api/sandbox/art/'||i,'sandbox',i::text,now(),now() FROM generate_series(0,11) i;
INSERT INTO game_media_assets(game_id,asset_id,role,source,created_at)
SELECT g.id,a.id,'cover','sandbox',now() FROM games g JOIN media_assets a
ON a.source='sandbox' AND a.source_ref=(g.id%12)::text;
"""
