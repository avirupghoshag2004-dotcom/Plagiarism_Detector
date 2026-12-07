
CREATE DATABASE IF NOT EXISTS writeguard_db;

USE writeguard_db;

-- Documents Table
CREATE TABLE IF NOT EXISTS documents (
    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_id INT NULL,
    filename VARCHAR(255) NOT NULL,
    file_path VARCHAR(500) NULL,
    total_words INT DEFAULT 0,
    uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Scans Table
CREATE TABLE IF NOT EXISTS scans (
    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    document_id INT NOT NULL,
    scan_status VARCHAR(50) DEFAULT 'pending',
    plagiarism_score DECIMAL(5,2) NULL,
    grammar_errors INT DEFAULT 0,
    writing_score DECIMAL(5,2) NULL,
    scan_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    scan_uuid VARCHAR(36) NULL UNIQUE,
    INDEX idx_scans_document_id (document_id)
);

-- Grammar Issues Table
CREATE TABLE IF NOT EXISTS grammar_issues (
    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    document_id INT NOT NULL,
    original_text TEXT NULL,
    suggested_text TEXT NULL,
    issue_type VARCHAR(100) NULL,
    explanation TEXT NULL,
    INDEX idx_grammar_document_id (document_id)
);

-- Writing Suggestions Table
CREATE TABLE IF NOT EXISTS writing_suggestions (
    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    document_id INT NOT NULL,
    original_text TEXT NULL,
    suggestion TEXT NULL,
    suggestion_type VARCHAR(100) NULL,
    INDEX idx_writing_document_id (document_id)
);
