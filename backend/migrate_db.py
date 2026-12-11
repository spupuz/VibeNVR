from database import engine
from sqlalchemy import text
import models
import logging
import re

# Configure logging explicitly
logger = logging.getLogger("VibeMigrate")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    handler.setFormatter(formatter)
    logger.addHandler(handler)
logger.propagate = False

def add_column_if_not_exists(engine, table_name, column_name, column_type, default_val=None):
    from sqlalchemy import inspect
    with engine.connect() as conn:
        if not re.match(r'^[a-zA-Z0-9_]+$', table_name) or not re.match(r'^[a-zA-Z0-9_]+$', column_name):
            raise ValueError(f"Invalid table or column name: {table_name}, {column_name}")
            
        # Check if column exists
        inspector = inspect(engine)
        columns = [col['name'] for col in inspector.get_columns(table_name)]
        
        if column_name not in columns:
            logger.info(f"Adding column {column_name} to {table_name}...")
            
            if engine.dialect.name == "sqlite" and "TIMESTAMP WITH TIME ZONE" in column_type:
                column_type = column_type.replace("TIMESTAMP WITH TIME ZONE", "DATETIME")
                
            alter_query = f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}"
            if default_val is not None:
                # Handle string defaults with quotes
                if isinstance(default_val, str):
                    alter_query += f" DEFAULT '{default_val}'"
                elif isinstance(default_val, bool):
                    if engine.dialect.name == "sqlite":
                        alter_query += f" DEFAULT {1 if default_val else 0}"
                    else:
                        alter_query += f" DEFAULT {'TRUE' if default_val else 'FALSE'}"
                else:
                    alter_query += f" DEFAULT {default_val}"
            
            conn.execute(text(alter_query))
            conn.commit()
            logger.info(f"Added {column_name}.")
        else:
            logger.info(f"Column {column_name} already exists.")

def drop_column_if_exists(engine, table_name, column_name):
    from sqlalchemy import inspect
    with engine.connect() as conn:
        if not re.match(r'^[a-zA-Z0-9_]+$', table_name) or not re.match(r'^[a-zA-Z0-9_]+$', column_name):
            raise ValueError(f"Invalid table or column name: {table_name}, {column_name}")
            
        # Check if column exists
        inspector = inspect(engine)
        columns = [col['name'] for col in inspector.get_columns(table_name)]
        
        if column_name in columns:
            logger.info(f"Dropping obsolete column {column_name} from {table_name}...")
            conn.execute(text(f"ALTER TABLE {table_name} DROP COLUMN {column_name}"))
            conn.commit()
            logger.info(f"Dropped {column_name}.")

def migrate():
    # Storage Profiles
    add_column_if_not_exists(engine, "storage_profiles", "storage_type", "VARCHAR", "local")
    add_column_if_not_exists(engine, "storage_profiles", "sftp_host", "VARCHAR")
    add_column_if_not_exists(engine, "storage_profiles", "sftp_port", "INTEGER", 22)
    add_column_if_not_exists(engine, "storage_profiles", "sftp_username", "VARCHAR")
    add_column_if_not_exists(engine, "storage_profiles", "sftp_password", "VARCHAR")
    add_column_if_not_exists(engine, "storage_profiles", "sftp_remote_path", "VARCHAR")

    # Video Device
    add_column_if_not_exists(engine, "cameras", "resolution_width", "INTEGER", 800)
    add_column_if_not_exists(engine, "cameras", "resolution_height", "INTEGER", 600)
    add_column_if_not_exists(engine, "cameras", "framerate", "INTEGER", 15)
    add_column_if_not_exists(engine, "cameras", "rotation", "INTEGER", 0)
    add_column_if_not_exists(engine, "cameras", "auto_resolution", "BOOLEAN", True)
    add_column_if_not_exists(engine, "cameras", "sub_rtsp_url", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "rtsp_transport", "VARCHAR", "tcp")
    add_column_if_not_exists(engine, "cameras", "sub_rtsp_transport", "VARCHAR", "tcp")
    add_column_if_not_exists(engine, "cameras", "live_view_mode", "VARCHAR", "auto")
    add_column_if_not_exists(engine, "cameras", "status", "VARCHAR", "STARTING")
    add_column_if_not_exists(engine, "cameras", "last_seen", "TIMESTAMP WITH TIME ZONE")
    add_column_if_not_exists(engine, "cameras", "sort_order", "INTEGER", 0)
    
    # Audio Capabilities
    add_column_if_not_exists(engine, "cameras", "audio_enabled", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "enable_audio", "BOOLEAN", False)

    # ONVIF Management
    add_column_if_not_exists(engine, "cameras", "onvif_host", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "onvif_port", "INTEGER", 80)
    add_column_if_not_exists(engine, "cameras", "onvif_username", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "onvif_password", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "event_provider", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "isapi_port", "INTEGER")
    add_column_if_not_exists(engine, "cameras", "isapi_username", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "isapi_password", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "isapi_trim_quiet_tail", "BOOLEAN", True)
    add_column_if_not_exists(engine, "cameras", "onvif_profile_token", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "onvif_manufacturer", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "onvif_model", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "onvif_firmware", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "onvif_serial", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "onvif_hw_id", "VARCHAR")
    
    # PTZ Capabilities
    add_column_if_not_exists(engine, "cameras", "ptz_can_pan_tilt", "BOOLEAN", True)
    add_column_if_not_exists(engine, "cameras", "ptz_can_zoom", "BOOLEAN", True)
    add_column_if_not_exists(engine, "cameras", "ptz_can_home", "BOOLEAN", True)
    add_column_if_not_exists(engine, "cameras", "onvif_can_events", "BOOLEAN", False)

    # Text Overlay
    add_column_if_not_exists(engine, "cameras", "text_left", "VARCHAR", "Camera Name")
    add_column_if_not_exists(engine, "cameras", "text_right", "VARCHAR", "%Y-%m-%d %H:%M:%S")
    add_column_if_not_exists(engine, "cameras", "text_scale", "FLOAT", 1.0)
    
    # File Storage
    add_column_if_not_exists(engine, "cameras", "storage_path", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "root_directory", "VARCHAR")

    # Streaming
    add_column_if_not_exists(engine, "cameras", "stream_quality", "INTEGER", 75)
    add_column_if_not_exists(engine, "cameras", "stream_max_rate", "INTEGER", 15)
    add_column_if_not_exists(engine, "cameras", "stream_port", "INTEGER")

    # Movies
    add_column_if_not_exists(engine, "cameras", "movie_file_name", "VARCHAR", "%Y-%m-%d/%H-%M-%S")
    add_column_if_not_exists(engine, "cameras", "movie_passthrough", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "movie_quality", "INTEGER", 75)
    add_column_if_not_exists(engine, "cameras", "recording_mode", "VARCHAR", "Motion Triggered")
    add_column_if_not_exists(engine, "cameras", "previous_recording_mode", "VARCHAR")  # For toggle state memory
    add_column_if_not_exists(engine, "cameras", "max_movie_length", "INTEGER", 0)
    add_column_if_not_exists(engine, "cameras", "record_audio", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "preserve_movies", "VARCHAR", "For One Week")
    add_column_if_not_exists(engine, "cameras", "max_storage_gb", "FLOAT", 0)

    # Still Images
    add_column_if_not_exists(engine, "cameras", "picture_file_name", "VARCHAR", "%Y-%m-%d/%H-%M-%S-%q")
    add_column_if_not_exists(engine, "cameras", "picture_quality", "INTEGER", 75)
    add_column_if_not_exists(engine, "cameras", "picture_recording_mode", "VARCHAR", "Manual")
    add_column_if_not_exists(engine, "cameras", "preserve_pictures", "VARCHAR", "Forever")
    add_column_if_not_exists(engine, "cameras", "enable_manual_snapshots", "BOOLEAN", True)
    add_column_if_not_exists(engine, "cameras", "max_pictures_storage_gb", "FLOAT", 0)

    # Motion Detection
    add_column_if_not_exists(engine, "cameras", "threshold", "INTEGER", 1500)
    add_column_if_not_exists(engine, "cameras", "auto_threshold_tuning", "BOOLEAN", True)
    add_column_if_not_exists(engine, "cameras", "auto_noise_detection", "BOOLEAN", True)
    add_column_if_not_exists(engine, "cameras", "light_switch_detection", "INTEGER", 0)
    add_column_if_not_exists(engine, "cameras", "despeckle_filter", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "detect_motion_mode", "VARCHAR", "Always")
    add_column_if_not_exists(engine, "cameras", "detect_engine", "VARCHAR", "OpenCV")
    add_column_if_not_exists(engine, "cameras", "motion_gap", "INTEGER", 10)
    add_column_if_not_exists(engine, "cameras", "captured_before", "INTEGER", 2)
    add_column_if_not_exists(engine, "cameras", "captured_after", "INTEGER", 2)
    add_column_if_not_exists(engine, "cameras", "min_motion_frames", "INTEGER", 2)
    add_column_if_not_exists(engine, "cameras", "mask", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "show_frame_changes", "BOOLEAN", True)
    add_column_if_not_exists(engine, "cameras", "create_debug_media", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "privacy_masks", "TEXT")
    add_column_if_not_exists(engine, "cameras", "motion_masks", "TEXT")

    # Notification Destinations
    add_column_if_not_exists(engine, "cameras", "notify_webhook_url", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "notify_telegram_token", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "notify_telegram_chat_id", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "notify_email_address", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "notify_apprise_urls", "VARCHAR")

    # Health Notification Destinations
    add_column_if_not_exists(engine, "cameras", "notify_health_webhook_url", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "notify_health_telegram_token", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "notify_health_telegram_chat_id", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "notify_health_email_recipient", "VARCHAR")
    add_column_if_not_exists(engine, "cameras", "notify_health_apprise_urls", "VARCHAR")

    # Notifications
    add_column_if_not_exists(engine, "cameras", "notify_start_email", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "notify_start_telegram", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "notify_start_webhook", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "notify_start_command", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "notify_start_apprise", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "notify_end_webhook", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "notify_end_command", "BOOLEAN", False)
    
    add_column_if_not_exists(engine, "cameras", "notify_attach_image_email", "BOOLEAN", True)
    add_column_if_not_exists(engine, "cameras", "notify_attach_image_telegram", "BOOLEAN", True)
    add_column_if_not_exists(engine, "cameras", "notify_attach_image_apprise", "BOOLEAN", True)

    # Health Notifications
    add_column_if_not_exists(engine, "cameras", "notify_health_email", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "notify_health_telegram", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "notify_health_webhook", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "notify_health_apprise", "BOOLEAN", False)

    # Schedule
    days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    for day in days:
        add_column_if_not_exists(engine, "cameras", f"schedule_{day}", "BOOLEAN", True)
        add_column_if_not_exists(engine, "cameras", f"schedule_{day}_start", "VARCHAR", "00:00")
        add_column_if_not_exists(engine, "cameras", f"schedule_{day}_end", "VARCHAR", "23:59")

    # AI & Tracking
    add_column_if_not_exists(engine, "cameras", "ai_enabled", "BOOLEAN", False)
    add_column_if_not_exists(engine, "cameras", "ai_object_types", "VARCHAR", '["person", "vehicle"]')
    add_column_if_not_exists(engine, "cameras", "ai_threshold", "FLOAT", 0.5)
    add_column_if_not_exists(engine, "cameras", "ai_min_size", "FLOAT", 0.0)
    add_column_if_not_exists(engine, "cameras", "ai_tracking_enabled", "BOOLEAN", False)
    
    # Cleanup moved AI settings (Moved to global)
    drop_column_if_exists(engine, "cameras", "ai_hardware")
    drop_column_if_exists(engine, "cameras", "ai_model")
    add_column_if_not_exists(engine, "cameras", "created_at", "TIMESTAMP WITH TIME ZONE", "CURRENT_TIMESTAMP")

    # Events Table Improvements
    add_column_if_not_exists(engine, "events", "event_type", "VARCHAR")
    add_column_if_not_exists(engine, "events", "file_size", "INTEGER", 0)
    add_column_if_not_exists(engine, "events", "width", "INTEGER")
    add_column_if_not_exists(engine, "events", "height", "INTEGER")
    add_column_if_not_exists(engine, "events", "motion_score", "FLOAT")
    add_column_if_not_exists(engine, "events", "thumbnail_path", "VARCHAR")
    add_column_if_not_exists(engine, "events", "ai_metadata", "TEXT")
    add_column_if_not_exists(engine, "events", "event_source", "VARCHAR")
    add_column_if_not_exists(engine, "events", "event_metadata", "TEXT")
    add_column_if_not_exists(engine, "events", "ai_description", "TEXT")

    # Users
    add_column_if_not_exists(engine, "users", "avatar_path", "VARCHAR")
    add_column_if_not_exists(engine, "users", "totp_secret", "VARCHAR")
    add_column_if_not_exists(engine, "users", "is_2fa_enabled", "BOOLEAN", False)
    add_column_if_not_exists(engine, "users", "restrict_camera_access", "BOOLEAN", False)
    add_column_if_not_exists(engine, "users", "language", "VARCHAR", "en")
    
    add_column_if_not_exists(engine, "users", "auth_source", "VARCHAR", "local")
    add_column_if_not_exists(engine, "users", "oauth_subject_id", "VARCHAR")
    add_column_if_not_exists(engine, "users", "oauth_enabled", "BOOLEAN", True)
    
    # Granular User Access associations
    add_column_if_not_exists(engine, "user_camera_access", "can_view", "BOOLEAN", True)
    add_column_if_not_exists(engine, "user_camera_access", "can_replay", "BOOLEAN", True)
    add_column_if_not_exists(engine, "user_camera_access", "can_control", "BOOLEAN", False)

    add_column_if_not_exists(engine, "user_group_access", "can_view", "BOOLEAN", True)
    add_column_if_not_exists(engine, "user_group_access", "can_replay", "BOOLEAN", True)
    add_column_if_not_exists(engine, "user_group_access", "can_control", "BOOLEAN", False)
    
    with engine.connect() as conn:
        try:
            conn.execute(text("SELECT 1 FROM user_camera_access LIMIT 1"))
        except:
            logger.info("Creating user_camera_access table via migration...")
            models.user_camera_access.create(engine)
            conn.commit()
            logger.info("user_camera_access table created.")

    with engine.connect() as conn:
        try:
            conn.execute(text("SELECT 1 FROM user_group_access LIMIT 1"))
        except:
            logger.info("Creating user_group_access table via migration...")
            models.user_group_access.create(engine)
            conn.commit()
            logger.info("user_group_access table created.")

    # API Tokens (New Security Features)
    add_column_if_not_exists(engine, "api_tokens", "name", "VARCHAR", "Unnamed Token")
    add_column_if_not_exists(engine, "api_tokens", "expires_at", "TIMESTAMP WITH TIME ZONE")
    add_column_if_not_exists(engine, "api_tokens", "last_used_at", "TIMESTAMP WITH TIME ZONE")
    add_column_if_not_exists(engine, "api_tokens", "is_active", "BOOLEAN", True)

    # API Tokens (Fallback creation if create_all missed it)
    with engine.connect() as conn:
        try:
            # Simple check if table exists
            conn.execute(text("SELECT 1 FROM api_tokens LIMIT 1"))
        except:
            logger.info("Creating api_tokens table via migration...")
            models.ApiToken.__table__.create(engine)
            conn.commit()
            logger.info("api_tokens table created.")

    # Trusted Devices (Fallback creation)
    with engine.connect() as conn:
        try:
            conn.execute(text("SELECT 1 FROM trusted_devices LIMIT 1"))
        except:
            logger.info("Creating trusted_devices table via migration...")
            models.TrustedDevice.__table__.create(engine)
            conn.commit()
            logger.info("trusted_devices table created.")

    # Recovery Codes (Fallback creation)
    with engine.connect() as conn:
        try:
            conn.execute(text("SELECT 1 FROM recovery_codes LIMIT 1"))
        except:
            logger.info("Creating recovery_codes table via migration...")
            models.RecoveryCode.__table__.create(engine)
            conn.commit()
            logger.info("recovery_codes table created.")

    # Camera Group Improvements
    add_column_if_not_exists(engine, "camera_groups", "description", "VARCHAR")

    # Storage Profiles (New Feature)
    with engine.connect() as conn:
        try:
            conn.execute(text("SELECT 1 FROM storage_profiles LIMIT 1"))
        except:
            logger.info("Creating storage_profiles table via migration...")
            models.StorageProfile.__table__.create(engine)
            conn.commit()
            logger.info("storage_profiles table created.")
            
    # Add storage_profile_id to cameras
    add_column_if_not_exists(engine, "cameras", "storage_profile_id", "INTEGER")
    add_column_if_not_exists(engine, "cameras", "motion_storage_profile_id", "INTEGER")
    add_column_if_not_exists(engine, "cameras", "continuous_storage_profile_id", "INTEGER")
    add_column_if_not_exists(engine, "cameras", "snapshot_storage_profile_id", "INTEGER")
    add_column_if_not_exists(engine, "cameras", "archive_storage_profile_id", "INTEGER")
    add_column_if_not_exists(engine, "cameras", "archive_after_hours", "INTEGER")

    # [v1.28.0] Global AI Activation
    # Ensure ai_enabled setting exists in system_settings if any camera has it enabled
    with engine.connect() as conn:
        logger.info("Checking for existing AI usage to set global default (v1.28.0)...")
        try:
            # 1. Check if global setting already exists
            exists = conn.execute(text("SELECT 1 FROM system_settings WHERE key = 'ai_enabled'")).fetchone()
            if not exists:
                # 2. If any camera has ai_enabled = True, we should enable global AI by default to not break setups
                res = conn.execute(text("SELECT COUNT(*) FROM cameras WHERE ai_enabled = TRUE")).fetchone()
                if res and res[0] > 0:
                    logger.info(f"Found {res[0]} active AI cameras. Enabling global AI setting by default.")
                    conn.execute(text("INSERT INTO system_settings (key, value, description) VALUES ('ai_enabled', 'true', 'Enable Global AI Detection Engine')"))
                    conn.commit()
                else:
                    logger.info("No active AI cameras found. Global AI will default to OFF.")
                    # We don't necessarily need to insert 'false' here as init_default_settings will handle it,
                    # but being explicit in migration is cleaner.
                    conn.execute(text("INSERT INTO system_settings (key, value, description) VALUES ('ai_enabled', 'false', 'Enable Global AI Detection Engine')"))
                    conn.commit()
            else:
                logger.info("Global AI setting 'ai_enabled' already exists. Skipping.")
        except Exception as e:
            logger.warning(f"Migration v1.28.0 warning: {e}")
            conn.rollback()

    # Multi-window & overnight schedule support
    add_column_if_not_exists(engine, "cameras", "schedule_windows", "VARCHAR")

if __name__ == "__main__":
    logger.info("Starting migration...")
    migrate()
    logger.info("Migration complete!")
