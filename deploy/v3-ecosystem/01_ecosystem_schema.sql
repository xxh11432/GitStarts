-- V3 生态。已有库先执行本脚本，再执行 02_seed_interview_bank.sql。
CREATE TABLE IF NOT EXISTS interview_banks (
    id VARCHAR(64) PRIMARY KEY,
    name VARCHAR(128) NOT NULL,
    category VARCHAR(64) NOT NULL,
    tags JSON NOT NULL,
    tab_group VARCHAR(16) NOT NULL,
    icon_key VARCHAR(32) NOT NULL,
    color_key VARCHAR(24) NOT NULL,
    description VARCHAR(500) NOT NULL,
    sort_order INT NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_ib_sort (sort_order, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS interview_questions (
    id VARCHAR(64) PRIMARY KEY,
    bank_id VARCHAR(64) NOT NULL,
    seq INT NOT NULL,
    title VARCHAR(255) NOT NULL,
    difficulty VARCHAR(16) NOT NULL,
    is_featured TINYINT(1) NOT NULL DEFAULT 0,
    source_kind VARCHAR(16) NOT NULL COMMENT 'bagu 面试八股 / scenario 场景练习',
    tags JSON NOT NULL,
    quick_answer VARCHAR(1000) NOT NULL,
    bullets JSON NOT NULL,
    code_snippet TEXT NOT NULL,
    follow_up VARCHAR(1000) NOT NULL,
    oral_checklist JSON NOT NULL,
    repo_full_name VARCHAR(255) NOT NULL DEFAULT '',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_iq_bank_seq (bank_id, seq),
    CONSTRAINT fk_iq_bank FOREIGN KEY (bank_id) REFERENCES interview_banks(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS user_question_progress (
    user_id BIGINT NOT NULL,
    question_id VARCHAR(64) NOT NULL,
    bank_id VARCHAR(64) NOT NULL,
    favorite TINYINT(1) NOT NULL DEFAULT 0,
    flagged TINYINT(1) NOT NULL DEFAULT 0,
    mastery VARCHAR(16) NOT NULL DEFAULT 'NONE',
    checked_points JSON NOT NULL,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, question_id),
    KEY idx_uqp_user_bank (user_id, bank_id),
    KEY idx_uqp_question (question_id),
    CONSTRAINT fk_uqp_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_uqp_question FOREIGN KEY (question_id) REFERENCES interview_questions(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS user_interview_state (
    user_id BIGINT PRIMARY KEY,
    last_bank_id VARCHAR(64),
    last_question_id VARCHAR(64),
    resume_dismissed TINYINT(1) NOT NULL DEFAULT 0,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_uis_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_uis_bank FOREIGN KEY (last_bank_id) REFERENCES interview_banks(id) ON DELETE SET NULL,
    CONSTRAINT fk_uis_question FOREIGN KEY (last_question_id) REFERENCES interview_questions(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS user_skill_bookmarks (
    user_id BIGINT NOT NULL,
    full_name VARCHAR(255) NOT NULL,
    repo_id BIGINT NULL,
    saved_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, full_name),
    KEY idx_usb_user_saved (user_id, saved_at),
    KEY idx_usb_repo (repo_id),
    CONSTRAINT fk_usb_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_usb_repo FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
