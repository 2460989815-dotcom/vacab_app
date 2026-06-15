-- 老用户增量升级脚本(若已经创建过旧表,执行此脚本即可补全字段,不会丢数据)
-- 兼容 MySQL 5.7+ / 8.x (不依赖 ADD COLUMN IF NOT EXISTS)
-- 使用方法: mysql 客户端中执行 source d:/codehub/vacb/migrate.sql;

USE vacb;

DELIMITER $$

-- 判断字段是否存在,不存在则添加
DROP PROCEDURE IF EXISTS add_col_if_not_exists $$
CREATE PROCEDURE add_col_if_not_exists(
    IN tbl_name VARCHAR(64),
    IN col_name VARCHAR(64),
    IN col_def VARCHAR(255)
)
BEGIN
    DECLARE col_exists INT DEFAULT 0;
    SELECT COUNT(*) INTO col_exists
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = tbl_name
          AND COLUMN_NAME = col_name;
    IF col_exists = 0 THEN
        SET @sql = CONCAT('ALTER TABLE `', tbl_name, '` ADD COLUMN `', col_name, '` ', col_def);
        PREPARE stmt FROM @sql;
        EXECUTE stmt;
        DEALLOCATE PREPARE stmt;
    END IF;
END $$

DELIMITER ;

-- 给 notebooks 加每日限额字段
CALL add_col_if_not_exists('notebooks', 'daily_new', 'INT DEFAULT 20');
CALL add_col_if_not_exists('notebooks', 'daily_review', 'INT DEFAULT 100');

-- 给 notebook_words 加背诵字段
CALL add_col_if_not_exists('notebook_words', 'status',          "VARCHAR(16) DEFAULT 'NEW'");
CALL add_col_if_not_exists('notebook_words', 'proficiency',     'TINYINT DEFAULT 0');
CALL add_col_if_not_exists('notebook_words', 'correct_count',   'INT DEFAULT 0');
CALL add_col_if_not_exists('notebook_words', 'wrong_count',     'INT DEFAULT 0');
CALL add_col_if_not_exists('notebook_words', 'consecutive_correct', 'INT DEFAULT 0');
CALL add_col_if_not_exists('notebook_words', 'context', 'TEXT DEFAULT NULL');
CALL add_col_if_not_exists('notebook_words', 'note', 'TEXT DEFAULT NULL');
CALL add_col_if_not_exists('notebook_words', 'next_review_at',  'DATETIME DEFAULT NULL');
CALL add_col_if_not_exists('notebook_words', 'last_review_at',  'DATETIME DEFAULT NULL');

DROP PROCEDURE IF EXISTS add_col_if_not_exists;

-- 同步旧 mastered 数据 (字段已存在后再执行)
UPDATE notebook_words
   SET status = 'MASTERED', proficiency = 5
 WHERE mastered = 1
   AND (status IS NULL OR status = 'NEW');

-- 学习日志表
CREATE TABLE IF NOT EXISTS study_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    notebook_id INT NOT NULL,
    study_date DATE NOT NULL,
    new_count INT DEFAULT 0,
    review_count INT DEFAULT 0,
    correct_count INT DEFAULT 0,
    wrong_count INT DEFAULT 0,
    UNIQUE KEY uniq_nb_date (notebook_id, study_date),
    FOREIGN KEY (notebook_id) REFERENCES notebooks(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
