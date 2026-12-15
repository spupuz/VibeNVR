from sqlalchemy.orm import Session
from typing import Optional
from fastapi import HTTPException
import models

def get_setting(db: Session, key: str) -> Optional[str]:
    """Get a setting value by key"""
    setting = db.query(models.SystemSettings).filter(models.SystemSettings.key == key).first()
    return setting.value if setting else None

VALID_FFMPEG_PRESETS = {
    "ultrafast", "superfast", "veryfast", "faster", "fast", 
    "medium", "slow", "slower", "veryslow"
}

def _validate_webhook_url(value: str):
    import socket
    from urllib.parse import urlparse
    import ipaddress
    try:
        parsed = urlparse(value)
        if not parsed.netloc:
            raise ValueError('Invalid URL format')
        host = parsed.hostname
        try:
            ip_addrs = [ipaddress.ip_address(host)]
        except ValueError:
            try:
                addr_info = socket.getaddrinfo(host, None)
                ip_addrs = [ipaddress.ip_address(res[4][0]) for res in addr_info]
            except Exception:
                raise ValueError('Invalid or unreachable URL')
        for ip_addr in ip_addrs:
            if ip_addr.is_loopback or ip_addr.is_unspecified or ip_addr.is_link_local or ip_addr.is_multicast:
                raise ValueError(f'Webhook cannot target internal/restricted IP ranges ({ip_addr})')
    except Exception as e:
        if isinstance(e, ValueError): raise e
        raise ValueError(f'Invalid or unreachable URL: {str(e)}')


def validate_setting(key: str, value: str):
    """Validate setting values to prevent invalid configuration"""
    try:
        if key == "opt_ffmpeg_preset":
            if value not in VALID_FFMPEG_PRESETS:
                raise ValueError(f"Invalid preset. Must be one of: {', '.join(VALID_FFMPEG_PRESETS)}")
        
        elif key in ["opt_live_view_fps_throttle", "opt_motion_fps_throttle"]:
            v = int(value)
            if v < 1: raise ValueError("Throttle must be >= 1")
            
        elif key == "opt_live_view_height_limit":
            v = int(value)
            if v < 144: raise ValueError("Height limit must be >= 144")
            
        elif key == "opt_motion_analysis_height":
            v = int(value)
            if v < 64: raise ValueError("Motion analysis height must be >= 64")
            
        elif key in ["opt_live_view_quality", "opt_snapshot_quality"]:
            v = int(value)
            if v < 1 or v > 100: raise ValueError("Quality must be between 1 and 100")
            
        elif key == "default_live_view_mode":
            if value not in ["auto", "webcodecs", "mse", "mjpeg"]:
                raise ValueError("Invalid mode. Must be 'auto', 'webcodecs', 'mse', or 'mjpeg'")
        
        elif key in ["opt_verbose_engine_logs", "telemetry_enabled", "mqtt_enabled", "cleanup_enabled", "archival_enabled", "orphan_sync_enabled", "ai_enabled", "go2rtc_enabled", "backup_auto_enabled", "llm_enricher_enabled"]:
            if value.lower() not in ["true", "false"]:
                raise ValueError("Must be 'true' or 'false'")
        
        elif key == "mqtt_port":
            v = int(value)
            if v < 1 or v > 65535:
                raise ValueError("Port must be between 1 and 65535")
        
        elif key == "notify_webhook_url" and value:
            _validate_webhook_url(value)
            
        elif key == "telegram_proxy_url" and value:
            _validate_webhook_url(value)

        elif key == "llm_enricher_base_url" and value:
            _validate_webhook_url(value)

    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid value for {key}: {str(e)}")

def set_bulk_settings(db: Session, settings: dict):
    """Set multiple settings at once, resolving N+1 DB operations."""
    for key, value in settings.items():
        validate_setting(key, value)

    keys = list(settings.keys())
    existing = db.query(models.SystemSettings).filter(models.SystemSettings.key.in_(keys)).all()
    existing_map = {s.key: s for s in existing}

    for key, value in settings.items():
        if key in existing_map:
            existing_map[key].value = value
        else:
            db.add(models.SystemSettings(key=key, value=value))

    db.commit()


def set_setting(db: Session, key: str, value: str, description: str = None):
    """Set a setting value, create if doesn't exist"""
    validate_setting(key, value)
    
    setting = db.query(models.SystemSettings).filter(models.SystemSettings.key == key).first()
    if setting:
        setting.value = value
        if description:
            setting.description = description
    else:
        new_setting = models.SystemSettings(key=key, value=value, description=description)
        db.add(new_setting)
    db.commit()
