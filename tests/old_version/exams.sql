BEGIN TRANSACTION;
CREATE TABLE buttons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                parent_id INTEGER DEFAULT 0, 
                name TEXT,
                color TEXT, 
                action_type TEXT, 
                row_idx INTEGER, 
                col_idx INTEGER  
            );
INSERT INTO "buttons" VALUES(1,0,'Channel','primary','url',1,1);
INSERT INTO "buttons" VALUES(2,0,'Files','success','multiple',2,1);
CREATE TABLE chapters (id INTEGER PRIMARY KEY AUTOINCREMENT, subject_id INTEGER, name TEXT);
CREATE TABLE contents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                button_id INTEGER,
                msg_type TEXT, 
                file_id TEXT, 
                text_data TEXT, 
                seq_order INTEGER
            );
INSERT INTO "contents" VALUES(1,2,'text',NULL,'a < b *x*',1);
CREATE TABLE daily_challenge (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                q_text TEXT,
                correct TEXT,
                w1 TEXT, 
                w2 TEXT, 
                w3 TEXT,
                points INTEGER DEFAULT 5, 
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
CREATE TABLE questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                quiz_id INTEGER, 
                question_text TEXT,
                correct_answer TEXT,
                wrong1 TEXT,
                wrong2 TEXT,
                wrong3 TEXT
            );
INSERT INTO "questions" VALUES(1,1,'Q0','R','a','b','c');
INSERT INTO "questions" VALUES(2,1,'Q1','R','a','b','c');
INSERT INTO "questions" VALUES(3,1,'Q2','R','a','b','c');
CREATE TABLE quizzes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER, 
                chapter_id INTEGER, 
                topic_id INTEGER,   
                name TEXT           
            );
INSERT INTO "quizzes" VALUES(1,1,NULL,NULL,'Quiz');
CREATE TABLE scores_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                exam_type TEXT, 
                target_id INTEGER, 
                score INTEGER,
                total_questions INTEGER,
                attempt_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
INSERT INTO "scores_history" VALUES(1,200,'Quiz',NULL,1,3,'2026-12-22 12:47:49');
INSERT INTO "scores_history" VALUES(2,200,'Quiz',NULL,2,3,'2026-12-22 12:47:50');
CREATE TABLE subjects (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT);
INSERT INTO "subjects" VALUES(1,'Physics');
CREATE TABLE topics (id INTEGER PRIMARY KEY AUTOINCREMENT, chapter_id INTEGER, name TEXT);
CREATE INDEX idx_scores_user ON scores_history(user_id);
CREATE INDEX idx_questions_quiz ON questions(quiz_id);
CREATE INDEX idx_quizzes_subject ON quizzes(subject_id);
CREATE INDEX idx_chapters_subject ON chapters(subject_id);
CREATE INDEX idx_topics_chapter ON topics(chapter_id);
CREATE INDEX idx_buttons_parent ON buttons(parent_id);
CREATE INDEX idx_contents_button ON contents(button_id);
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('subjects',1);
INSERT INTO "sqlite_sequence" VALUES('quizzes',1);
INSERT INTO "sqlite_sequence" VALUES('questions',3);
INSERT INTO "sqlite_sequence" VALUES('scores_history',2);
INSERT INTO "sqlite_sequence" VALUES('buttons',2);
INSERT INTO "sqlite_sequence" VALUES('contents',1);
COMMIT;
