-- 背单词应用数据库 schema
-- 使用方法:进入 mysql 客户端后执行 source d:/codehub/vacb/schema.sql;

CREATE DATABASE IF NOT EXISTS vacb DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE vacb;

-- 生词本表(用户自定义命名,可创建多个)
CREATE TABLE IF NOT EXISTS notebooks (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    description VARCHAR(255) DEFAULT '',
    daily_new INT DEFAULT 20,                -- 每日新词上限
    daily_review INT DEFAULT 100,            -- 每日复习上限
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 生词条目(单词数据来自有道云,直接保存到该表中)
CREATE TABLE IF NOT EXISTS notebook_words (
    id INT AUTO_INCREMENT PRIMARY KEY,
    notebook_id INT NOT NULL,
    word VARCHAR(100) NOT NULL,
    phonetic VARCHAR(100) DEFAULT '',
    uk_phonetic VARCHAR(100) DEFAULT '',
    us_phonetic VARCHAR(100) DEFAULT '',
    meaning TEXT NOT NULL,
    example TEXT DEFAULT NULL,
    context TEXT DEFAULT NULL,               -- 原文上下文(真题原句)
    note TEXT DEFAULT NULL,                  -- 个人笔记/记忆方法/词根

    -- 背诵相关字段
    status VARCHAR(16) DEFAULT 'NEW',        -- NEW / LEARNING / REVIEW / MASTERED
    proficiency TINYINT DEFAULT 0,           -- 熟练度 0-5
    review_count INT DEFAULT 0,              -- 累计复习次数
    correct_count INT DEFAULT 0,             -- 答对次数(认识)
    wrong_count INT DEFAULT 0,               -- 答错次数(不认识)
    consecutive_correct INT DEFAULT 0,       -- 连续答对次数 (达到 REQUIRED_CORRECT 才算掌握)
    next_review_at DATETIME DEFAULT NULL,    -- 下次该复习时间
    last_review_at DATETIME DEFAULT NULL,    -- 上一次复习时间

    -- 兼容旧字段
    mastered TINYINT(1) DEFAULT 0,           -- proficiency>=5 视为掌握
    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uniq_nb_word (notebook_id, word),
    KEY idx_review (notebook_id, status, next_review_at),
    FOREIGN KEY (notebook_id) REFERENCES notebooks(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 每日学习日志(记录每个生词本每天新词数与复习次数,便于统计/限流)
CREATE TABLE IF NOT EXISTS study_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    notebook_id INT NOT NULL,
    study_date DATE NOT NULL,
    new_count INT DEFAULT 0,                 -- 当日新学的单词数
    review_count INT DEFAULT 0,              -- 当日复习次数
    correct_count INT DEFAULT 0,
    wrong_count INT DEFAULT 0,
    UNIQUE KEY uniq_nb_date (notebook_id, study_date),
    FOREIGN KEY (notebook_id) REFERENCES notebooks(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 默认生词本
INSERT IGNORE INTO notebooks (name, description) VALUES ('我的生词本', '默认生词本');
