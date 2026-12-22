BEGIN TRANSACTION;
CREATE TABLE about_bot_buttons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                btn_title TEXT,    
                btn_content TEXT,  
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE admin_dynamic_content (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content_type TEXT, 
                content_data TEXT, 
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE channels (
                channel_id TEXT PRIMARY KEY,
                url TEXT
            );
INSERT INTO "channels" VALUES('@news','https://t.me/news');
CREATE TABLE daily_answers_log (
                user_id INTEGER,
                q_id INTEGER,
                is_correct INTEGER,
                PRIMARY KEY (user_id, q_id)
            );
CREATE TABLE group_members (
                group_id INTEGER,
                user_id INTEGER,
                joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (group_id, user_id)
            );
INSERT INTO "group_members" VALUES(1,200,'2026-12-22 12:47:50');
CREATE TABLE staff (
                user_id INTEGER PRIMARY KEY,
                role TEXT, 
                added_by INTEGER,
                add_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
INSERT INTO "staff" VALUES(201,'admin',1,'2026-12-22 12:47:50');
CREATE TABLE student_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                task_text TEXT,
                is_completed INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            , completed_at TIMESTAMP);
INSERT INTO "student_tasks" VALUES(1,200,'task one',0,'2026-12-22 12:47:50',NULL);
CREATE TABLE study_groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_code TEXT UNIQUE, 
                name TEXT,              
                creator_id INTEGER,     
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
INSERT INTO "study_groups" VALUES(1,'GASAOT','G1',200,'2026-12-22 12:47:50');
CREATE TABLE study_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                minutes_studied INTEGER,
                session_date DATE DEFAULT CURRENT_DATE
            );
INSERT INTO "study_history" VALUES(1,200,50,'2026-12-22');
CREATE TABLE study_timers (
                user_id INTEGER PRIMARY KEY,
                study_minutes INTEGER,
                rest_minutes INTEGER,
                current_mode TEXT DEFAULT 'stopped',
                end_time TIMESTAMP
            );
INSERT INTO "study_timers" VALUES(1,25,5,'stopped',NULL);
INSERT INTO "study_timers" VALUES(200,25,5,'stopped',NULL);
INSERT INTO "study_timers" VALUES(201,25,5,'stopped',NULL);
CREATE TABLE time_capsules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                message_text TEXT,
                open_date DATE,
                is_opened INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
INSERT INTO "time_capsules" VALUES(1,200,'dear me','2026-08-15',0,'2026-12-22 12:47:50');
CREATE TABLE user_achievements (
                user_id INTEGER,
                achievement_id TEXT, 
                unlocked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, achievement_id)
            );
CREATE TABLE users (
                user_id INTEGER PRIMARY KEY,
                first_name TEXT,         
                full_name TEXT,          
                username TEXT,           
                age INTEGER,             
                is_registered INTEGER DEFAULT 0, 
                total_points INTEGER DEFAULT 0,  
                join_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            , dob TEXT, dream_college TEXT, tough_mode INTEGER DEFAULT 0, show_in_leaderboard INTEGER DEFAULT 1, daily_alerts INTEGER DEFAULT 1, current_streak INTEGER DEFAULT 0, longest_streak INTEGER DEFAULT 0, last_active_date DATE, study_buddy_id INTEGER);
INSERT INTO "users" VALUES(1,'Ali','Founder One','@boss',NULL,1,0,'2026-12-22 12:47:48','2008-08-15',NULL,0,1,1,0,0,NULL,NULL);
INSERT INTO "users" VALUES(200,'Ali','Victim Name','@victim',NULL,1,7,'2026-12-22 12:47:48','2008-08-15',NULL,0,1,1,0,0,NULL,NULL);
INSERT INTO "users" VALUES(201,'Ali','Sara Ali','لا يوجد',NULL,1,0,'2026-12-22 12:47:48','2008-08-15',NULL,0,1,1,0,0,NULL,NULL);
CREATE INDEX idx_users_registered ON users(is_registered);
CREATE INDEX idx_daily_answers_user ON daily_answers_log(user_id);
CREATE INDEX idx_student_tasks_user ON student_tasks(user_id);
CREATE INDEX idx_study_history_user ON study_history(user_id);
CREATE INDEX idx_admin_content_type ON admin_dynamic_content(content_type);
CREATE INDEX idx_study_groups_code ON study_groups(group_code);
CREATE INDEX idx_group_members_group ON group_members(group_id);
CREATE INDEX idx_group_members_user ON group_members(user_id);
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('study_groups',1);
INSERT INTO "sqlite_sequence" VALUES('time_capsules',1);
INSERT INTO "sqlite_sequence" VALUES('student_tasks',1);
INSERT INTO "sqlite_sequence" VALUES('study_history',1);
COMMIT;
