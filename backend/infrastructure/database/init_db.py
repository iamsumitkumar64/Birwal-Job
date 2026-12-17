import asyncio
from sqlalchemy import text
from infrastructure.database.config.config import Base, sync_engine, async_engine
import infrastructure.repository.models  # Ensure all models are registered

USER_COLUMNS_MIGRATION = [
    "CREATE EXTENSION IF NOT EXISTS vector;",
    "CREATE INDEX IF NOT EXISTS ix_vector_chunks_embedding_hnsw ON vector_chunks USING hnsw (embedding vector_cosine_ops);",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS resume_path VARCHAR(500);",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS resume_filename VARCHAR(255);",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS phone VARCHAR(50);",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS portfolio_url VARCHAR(300);",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS github_url VARCHAR(300);",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS linkedin_url VARCHAR(300);",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS smtp_host VARCHAR(150) DEFAULT 'smtp.gmail.com';",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS smtp_port INTEGER DEFAULT 587;",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS smtp_email VARCHAR(255);",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS smtp_password VARCHAR(255);",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS daily_limit INTEGER DEFAULT 250;",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS min_delay_seconds INTEGER DEFAULT 35;",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS max_delay_seconds INTEGER DEFAULT 75;",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS consecutive_failures INTEGER DEFAULT 0;",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS cooldown_until TIMESTAMPTZ;",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS circuit_breaker_reason VARCHAR(255);",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS job_portals TEXT DEFAULT 'getclera.com, wellfound.com, naukri.com';",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS discovery_roles TEXT DEFAULT 'Full Stack Developer, Node.js Developer, MERN Developer';",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS discovery_cities TEXT DEFAULT 'Bengaluru, Noida, Gurugram, Remote';",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS discovery_target_leads INTEGER DEFAULT 50;",
    "ALTER TABLE hr_contacts ADD COLUMN IF NOT EXISTS verification_status VARCHAR(40) DEFAULT 'EXTRACTED_MX_ONLY';",
    "ALTER TABLE hr_contacts ADD COLUMN IF NOT EXISTS confidence_score INTEGER DEFAULT 75;",
    "ALTER TABLE hr_contacts ADD COLUMN IF NOT EXISTS extraction_context VARCHAR(255);",
    "ALTER TABLE crawler_jobs ADD COLUMN IF NOT EXISTS days_old INTEGER DEFAULT 7;",
    "ALTER TABLE crawler_jobs ADD COLUMN IF NOT EXISTS export_excel_after BOOLEAN DEFAULT TRUE;",
    """
    DO $$
    BEGIN
        IF EXISTS (
            SELECT 1 FROM pg_constraint WHERE conname = 'email_send_logs_contact_id_key'
        ) THEN
            ALTER TABLE email_send_logs DROP CONSTRAINT email_send_logs_contact_id_key;
        END IF;
    END $$;
    """,
    """
    DO $$
    BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint WHERE conname = 'uq_email_send_logs_user_contact'
        ) THEN
            ALTER TABLE email_send_logs
                ADD CONSTRAINT uq_email_send_logs_user_contact UNIQUE (user_id, contact_id);
        END IF;
    END $$;
    """,
]

FALSE_PROBE_CLEANUP = [
    """
    DELETE FROM suppressed_emails
    WHERE source = 'pre_send'
      AND (
        reason ILIKE '%spamhaus%'
        OR reason ILIKE '%client host%'
        OR reason ILIKE '%5.7.1%'
        OR reason ILIKE '%service unavailable%'
        OR reason ILIKE '%localdomain%'
      );
    """,
    """
    DELETE FROM email_send_logs
    WHERE status = 'FAILED'
      AND (
        error_message ILIKE '%spamhaus%'
        OR error_message ILIKE '%client host%'
        OR error_message ILIKE '%5.7.1%'
        OR error_message ILIKE '%service unavailable%'
        OR error_message ILIKE '%localdomain%'
      );
    """,
]

def init_db_sync():
    """Create all tables synchronously (useful for setup scripts)."""
    print("Creating all tables in database...")
    with sync_engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
        conn.commit()
    Base.metadata.create_all(bind=sync_engine)
    with sync_engine.connect() as conn:
        for stmt in USER_COLUMNS_MIGRATION:
            conn.execute(text(stmt))
        for stmt in FALSE_PROBE_CLEANUP:
            conn.execute(text(stmt))
        conn.commit()
    print("Tables created successfully!")

async def init_db_async():
    """Create all tables asynchronously."""
    async with async_engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
        await conn.run_sync(Base.metadata.create_all)
        for stmt in USER_COLUMNS_MIGRATION:
            await conn.execute(text(stmt))
        for stmt in FALSE_PROBE_CLEANUP:
            await conn.execute(text(stmt))
    print("Async tables created successfully!")

if __name__ == "__main__":
    init_db_sync()
