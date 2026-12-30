from pydantic import BaseModel, field_validator, model_validator, ConfigDict
from typing import Optional, List, Dict, Any
from datetime import datetime
import json
import utils

class TestNotificationConfig(BaseModel):
    channel: str # 'email', 'telegram', 'webhook'
    settings: dict

    @model_validator(mode='after')
    def validate_webhook_settings(self) -> 'TestNotificationConfig':
        if self.channel == 'webhook':
            url = self.settings.get('notify_webhook_url')
            if url and not utils.is_safe_webhook_url(url):
                raise ValueError(f'Invalid or unsafe URL: {url}')
        elif self.channel == 'telegram':
            proxy_url = self.settings.get('telegram_proxy_url')
            if proxy_url:
                from urllib.parse import urlparse
                parsed = urlparse(proxy_url)
                if not utils.is_safe_host(parsed.hostname):
                    raise ValueError(f'Invalid or unsafe proxy URL: {proxy_url}')
        return self

class TestVisionLLMConfig(BaseModel):
    base_url: str
    api_key: Optional[str] = ""
    model: str
    prompt: Optional[str] = None

    @model_validator(mode='after')
    def validate_url(self) -> 'TestVisionLLMConfig':
        from urllib.parse import urlparse
        import utils
        parsed = urlparse(self.base_url)
        if not utils.is_safe_host(parsed.hostname):
            raise ValueError(f'Invalid or unsafe URL: {self.base_url}')
        return self

class CameraBase(BaseModel):
    name: str
    rtsp_url: str
    sub_rtsp_url: Optional[str] = None
    location: Optional[str] = None
    is_active: bool = True
    rtsp_transport: Optional[str] = "tcp" # tcp | udp
    sub_rtsp_transport: Optional[str] = "tcp" # tcp | udp
    live_view_mode: Optional[str] = "auto" # auto | webcodecs | mse | mjpeg
    storage_profile_id: Optional[int] = None
    motion_storage_profile_id: Optional[int] = None
    continuous_storage_profile_id: Optional[int] = None
    snapshot_storage_profile_id: Optional[int] = None
    archive_storage_profile_id: Optional[int] = None
    archive_after_hours: Optional[int] = None
    status: Optional[str] = "STARTING"
    last_seen: Optional[datetime] = None
    sort_order: Optional[int] = 0

    # Audio Capabilities
    audio_enabled: bool = False
    enable_audio: bool = False

    # ONVIF Management
    onvif_host: Optional[str] = None
    onvif_port: Optional[int] = 80

    @field_validator('onvif_host')
    @classmethod
    def validate_onvif_host(cls, value: Optional[str]) -> Optional[str]:
        """Validate ONVIF host to prevent SSRF - block loopback/internal IPs."""
        if not value:
            return value
        from urllib.parse import urlparse
        import socket
        import ipaddress
        
        # Extract hostname from URL if full URL provided
        if '://' in value:
            parsed = urlparse(value)
            hostname = parsed.hostname
        else:
            hostname = value
            
        if not hostname:
            return value
            
        # Block localhost explicitly
        if hostname.lower() in ('localhost', 'loopback', '::1', '127.0.0.1', '0.0.0.0'):
            raise ValueError('ONVIF host cannot target localhost')
            
        # Resolve and check IP ranges
        try:
            addr_info = socket.getaddrinfo(hostname, None)
            for res in addr_info:
                ip_str = res[4][0]
                ip = ipaddress.ip_address(ip_str)
                if ip.is_loopback or ip.is_unspecified or ip.is_link_local or ip.is_multicast or ip.is_reserved:
                    raise ValueError(f'ONVIF host cannot target internal or restricted IP ranges ({ip_str})')
        except socket.gaierror:
            # DNS resolution failed - allow but validation will happen at connection time
            pass
            
        return value

    onvif_username: Optional[str] = None
    onvif_password: Optional[str] = None
    event_provider: Optional[str] = None
    isapi_port: Optional[int] = None
    isapi_username: Optional[str] = None
    isapi_password: Optional[str] = None
    isapi_trim_quiet_tail: bool = True

    @field_validator('event_provider')
    @classmethod
    def validate_event_provider(cls, value):
        if value not in (None, 'server', 'onvif', 'hikvision_isapi'):
            raise ValueError('Unsupported camera event provider')
        return value

    @field_validator('isapi_port')
    @classmethod
    def validate_isapi_port(cls, value):
        if value is not None and not 1 <= value <= 65535:
            raise ValueError('ISAPI port must be between 1 and 65535')
        return value

    onvif_profile_token: Optional[str] = None
    onvif_manufacturer: Optional[str] = None
    onvif_model: Optional[str] = None
    onvif_firmware: Optional[str] = None
    onvif_serial: Optional[str] = None
    onvif_hw_id: Optional[str] = None
    
    # PTZ Capabilities
    ptz_can_pan_tilt: bool = True
    ptz_can_zoom: bool = True
    ptz_can_home: bool = True
    onvif_can_events: bool = False

    # Video Device
    resolution_width: Optional[int] = 800
    resolution_height: Optional[int] = 600
    auto_resolution: Optional[bool] = True
    framerate: Optional[int] = 15
    rotation: Optional[int] = 0

    # Text Overlay
    text_left: Optional[str] = "Camera Name"
    text_right: Optional[str] = "%Y-%m-%d %H:%M:%S"
    text_scale: Optional[float] = 1.0





    # Movies
    movie_file_name: Optional[str] = "%Y-%m-%d/%H-%M-%S"
    movie_quality: Optional[int] = 75
    movie_passthrough: Optional[bool] = False
    recording_mode: Optional[str] = "Motion Triggered"
    previous_recording_mode: Optional[str] = None
    max_movie_length: Optional[int] = 300  # Default 5 minutes, recommended range 60-900
    record_audio: bool = False
    preserve_movies: Optional[str] = "For One Week"
    max_storage_gb: Optional[float] = 0  # 0 = unlimited

    # Still Images
    picture_file_name: Optional[str] = "%Y-%m-%d/%H-%M-%S-%q"
    picture_quality: Optional[int] = 75
    picture_recording_mode: Optional[str] = "Manual"
    preserve_pictures: Optional[str] = "Forever"
    enable_manual_snapshots: Optional[bool] = True
    max_pictures_storage_gb: Optional[float] = 0

    # Motion Detection
    threshold: Optional[int] = 1500
    despeckle_filter: Optional[bool] = False
    motion_gap: Optional[int] = 10
    captured_before: Optional[int] = 30
    captured_after: Optional[int] = 30
    min_motion_frames: Optional[int] = 2
    show_frame_changes: Optional[bool] = True
    
    # Advanced Motion Detection
    auto_threshold_tuning: Optional[bool] = True
    auto_noise_detection: Optional[bool] = True
    light_switch_detection: Optional[int] = 0
    mask: Optional[bool] = False
    privacy_masks: Optional[str] = None # JSON array of polygons
    motion_masks: Optional[str] = None  # JSON array of polygons (exclusion zones)
    create_debug_media: Optional[bool] = False

    @field_validator('privacy_masks', 'motion_masks')
    @classmethod
    def validate_masks_json(cls, v: str) -> str:
        if not v or v == "[]":
            return "[]"
        
        try:
            data = json.loads(v)
            if not isinstance(data, list):
                raise ValueError('Masks must be a JSON array')
            
            for item in data:
                if not isinstance(item, dict) or 'points' not in item:
                    raise ValueError('Each mask must be an object with a "points" array')
                
                points = item['points']
                if not isinstance(points, list):
                    raise ValueError('"points" must be an array')
                
                for pt in points:
                    if not isinstance(pt, list) or len(pt) != 2:
                        raise ValueError('Each point must be an [x, y] array')
                    if not all(isinstance(coord, (int, float)) for coord in pt):
                        raise ValueError('Coordinates must be numbers')
                    # Validate normalized coordinates (0.0 to 1.0)
                    if not all(0 <= coord <= 1.0 for coord in pt):
                         # We allow slightly outside (e.g. 1.001) but not crazy values
                         if not all(-0.1 <= coord <= 1.1 for coord in pt):
                             raise ValueError('Coordinates must be normalized (0.0 to 1.0)')
            
            return v
        except json.JSONDecodeError:
            raise ValueError('Invalid JSON format for masks')
        except Exception as e:
            if isinstance(e, ValueError): raise e
            raise ValueError(f'Mask validation error: {str(e)}')

    # Notification Destinations
    notify_webhook_url: Optional[str] = None
    notify_telegram_token: Optional[str] = None
    notify_telegram_chat_id: Optional[str] = None
    notify_email_address: Optional[str] = None
    notify_apprise_urls: Optional[str] = None

    # Health Notification Destinations
    notify_health_webhook_url: Optional[str] = None
    notify_health_telegram_token: Optional[str] = None
    notify_health_telegram_chat_id: Optional[str] = None
    notify_health_email_recipient: Optional[str] = None
    notify_health_apprise_urls: Optional[str] = None

    # Notifications
    notify_start_email: Optional[bool] = False
    notify_start_telegram: Optional[bool] = False
    notify_start_webhook: Optional[bool] = False
    notify_start_command: Optional[bool] = False
    notify_start_apprise: Optional[bool] = False
    notify_end_webhook: Optional[bool] = False
    notify_end_command: Optional[bool] = False
    
    # Health Notifications
    notify_health_email: Optional[bool] = False
    notify_health_telegram: Optional[bool] = False
    notify_health_webhook: Optional[bool] = False
    notify_health_apprise: Optional[bool] = False
    
    notify_attach_image_email: Optional[bool] = True
    notify_attach_image_telegram: Optional[bool] = True
    notify_attach_image_apprise: Optional[bool] = True




    # Schedule
    detect_motion_mode: Optional[str] = "Always"
    detect_engine: Optional[str] = "OpenCV" # OpenCV | ONVIF Edge

    
    schedule_monday: Optional[bool] = True
    schedule_monday_start: Optional[str] = "00:00"
    schedule_monday_end: Optional[str] = "23:59"
    
    schedule_tuesday: Optional[bool] = True
    schedule_tuesday_start: Optional[str] = "00:00"
    schedule_tuesday_end: Optional[str] = "23:59"
    
    schedule_wednesday: Optional[bool] = True
    schedule_wednesday_start: Optional[str] = "00:00"
    schedule_wednesday_end: Optional[str] = "23:59"
    
    schedule_thursday: Optional[bool] = True
    schedule_thursday_start: Optional[str] = "00:00"
    schedule_thursday_end: Optional[str] = "23:59"
    
    schedule_friday: Optional[bool] = True
    schedule_friday_start: Optional[str] = "00:00"
    schedule_friday_end: Optional[str] = "23:59"
    
    schedule_saturday: Optional[bool] = True
    schedule_saturday_start: Optional[str] = "00:00"
    schedule_saturday_end: Optional[str] = "23:59"
    
    schedule_sunday: Optional[bool] = True
    schedule_sunday_start: Optional[str] = "00:00"
    schedule_sunday_end: Optional[str] = "23:59"
    schedule_windows: Optional[str] = None

    @field_validator('schedule_windows')
    @classmethod
    def validate_schedule_windows(cls, v: Optional[str]) -> Optional[str]:
        if v is None or v == "":
            return None
        try:
            data = json.loads(v)
        except json.JSONDecodeError:
            raise ValueError('Invalid JSON format for schedule_windows')
        if not isinstance(data, dict):
            raise ValueError('schedule_windows must be a JSON object')
        valid_days = {'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'}
        for day, windows in data.items():
            if day not in valid_days:
                raise ValueError(f'Invalid day in schedule_windows: {day}')
            if not isinstance(windows, list):
                raise ValueError(f'Windows for {day} must be a list')
            for win in windows:
                if not isinstance(win, dict) or 'start' not in win or 'end' not in win:
                    raise ValueError(f'Each window for {day} must have start and end')
                for field in ('start', 'end'):
                    val = win[field]
                    if not isinstance(val, str) or len(val) != 5 or val[2] != ':':
                        raise ValueError(f'Invalid time format {val} in {day}; expected HH:MM')
                    hh, mm = val.split(':')
                    if not (hh.isdigit() and mm.isdigit()):
                        raise ValueError(f'Invalid time format {val} in {day}')
                    h, m = int(hh), int(mm)
                    if not ((0 <= h <= 23 and 0 <= m <= 59) or (h == 24 and m == 0)):
                        raise ValueError(f'Time out of range {val} in {day}')
        return v

    @staticmethod
    def _check_schedule_windows_overlap(v: Optional[str]) -> Optional[str]:
        if not v:
            return v
        data = json.loads(v)
        day_order = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
        intervals = []
        for day_idx, day_name in enumerate(day_order):
            for win in data.get(day_name, []):
                sh, sm = map(int, win['start'].split(':'))
                eh, em = map(int, win['end'].split(':'))
                s_min = sh * 60 + sm
                e_min = eh * 60 + em
                base = day_idx * 1440
                if s_min <= e_min:
                    intervals.append((base + s_min, base + e_min))
                else:
                    intervals.append((base + s_min, base + 1440))
                    next_base = ((day_idx + 1) % 7) * 1440
                    intervals.append((next_base, next_base + e_min))
        intervals.sort()
        for i in range(1, len(intervals)):
            if intervals[i][0] < intervals[i - 1][1]:
                raise ValueError('Schedule windows cannot overlap (including overnight carry-over)')
        return v

    # AI & Tracking
    ai_enabled: bool = False
    ai_object_types: List[str] = ["person", "vehicle"]
    ai_threshold: float = 0.5
    ai_min_size: float = 0.0
    ai_tracking_enabled: bool = False

    @field_validator('ai_object_types', mode='before')
    @classmethod
    def validate_ai_object_types(cls, v: Any) -> List[str]:
        if v is None:
            return ["person", "vehicle"]
        
        def unwrap_item(item: Any) -> str:
            """Recursively unwrap a single item if it's a JSON-encoded string."""
            if not isinstance(item, str):
                return str(item)
            
            curr = item.strip()
            # If it's not a JSON-looking string, return as is (but sanitized)
            if not curr.startswith(('[', '"', '{')):
                return curr
                
            for _ in range(5):
                try:
                    import json
                    decoded = json.loads(curr)
                    if isinstance(decoded, str):
                        curr = decoded.strip()
                        if not curr.startswith(('[', '"', '{')):
                            return curr
                    elif isinstance(decoded, list) and len(decoded) > 0:
                        # If it decoded into a list, take the first valid-looking item
                        # or just return the first string
                        for sub in decoded:
                            res = unwrap_item(sub)
                            if res and not res.startswith(('[', '"', '{')):
                                return res
                        return str(decoded[0])
                    else:
                        break
                except Exception:
                    break
            return curr

        # 1. Handle if the whole value is a string (double-encoded list)
        if isinstance(v, str):
            import json
            curr_v = v.strip()            # Loop up to 5 times to unwrap nested JSON strings
            for _ in range(5):
                if not curr_v.startswith(('[', '"', '{')):
                    break
                
                # Special case: PostgreSQL native array format {val1,val2}
                if curr_v.startswith('{') and not curr_v.startswith('{"'):
                    # Convert {a,b,c} to [a,b,c] for easier handling or just parse it
                    items = curr_v.strip('{}').split(',')
                    v = [i.strip().strip('"\'') for i in items if i.strip()]
                    break

                try:
                    import json
                    data = json.loads(curr_v)
                    if isinstance(data, list):
                        v = data # Move to list handling below
                        break
                    if isinstance(data, str):
                        curr_v = data.strip()
                        continue
                    break
                except Exception:
                    break
            else:
                # If it didn't decode to a list, try comma separated
                if "," in curr_v:
                    v = [i.strip().strip('{}\"\'') for i in curr_v.split(",") if i.strip()]
                else:
                    v = [curr_v.strip('{}\"\'')]

        # 2. Clean the list items
        if isinstance(v, list):
            clean_list = []
            for item in v:
                cleaned = unwrap_item(item)
                # Final check: skip empty or obviously corrupted remaining strings
                if cleaned and not cleaned.startswith(('[', '{', '\\')):
                    if cleaned not in clean_list:
                        clean_list.append(cleaned)
            
            if not clean_list:
                return ["person", "vehicle"]
            return clean_list[:50]
            
        return ["person", "vehicle"]



    @field_validator('ai_threshold', mode='before')
    @classmethod
    def validate_ai_threshold(cls, v: Any) -> float:
        try:
            val = float(v)
        except (TypeError, ValueError):
            return 0.5
        # Clamp to a sane range: 0.1 to 0.99
        return max(0.1, min(0.99, val))

    @field_validator('ai_min_size', mode='before')
    @classmethod
    def validate_ai_min_size(cls, v: Any) -> float:
        try:
            val = float(v)
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, min(1.0, val))



    @field_validator('max_movie_length')
    @classmethod
    def validate_max_movie_length(cls, v: Optional[int]) -> Optional[int]:
        if v is None or v == 0 or v > 300:
            return 300  # Cap at 5 minutes max
        if v < 60:
            return 60   # Minimum 1 minute
        return v

    @field_validator('movie_file_name', 'picture_file_name')
    @classmethod
    def prevent_path_traversal(cls, v: Optional[str]) -> Optional[str]:
        if v and ('..' in v or v.strip().startswith('/') or v.strip().startswith('\\')):
            raise ValueError('Path traversal characters (.., /) are not allowed')
        return v

    @field_validator('rtsp_url', 'sub_rtsp_url')
    @classmethod
    def validate_rtsp_url(cls, v: Optional[str]) -> Optional[str]:
        if v:
            v_lower = v.strip().lower()
            if not v_lower.startswith(('rtsp://', 'rtsps://', 'http://', 'https://')):
                raise ValueError('URL must start with rtsp://, rtsps://, http://, or https://')
            if 'localhost' in v_lower or '127.0.0.1' in v_lower or '::1' in v_lower:
                raise ValueError('Localhost access is not allowed')

            # Full SSRF validation: resolve hostname and block internal/reserved IPs
            from urllib.parse import urlparse
            import utils
            parsed = urlparse(v)
            if not parsed.hostname:
                raise ValueError('Invalid URL format: missing host')
            if not utils.is_safe_camera_host(parsed.hostname):
                raise ValueError('URL cannot target internal or restricted IP ranges')
        return v

    @field_validator('notify_webhook_url')
    @classmethod
    def validate_webhook_url(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return v
            
        import socket
        from urllib.parse import urlparse
        import ipaddress

        try:
            parsed = urlparse(v)
            if parsed.scheme not in ('http', 'https'):
                raise ValueError('Webhook must be http or https')
            
            hostname = parsed.hostname
            if not hostname:
                raise ValueError('Invalid webhook hostname')

            # Block localhost strings
            if hostname.lower() in ['localhost', 'loopback', '::1', '127.0.0.1']:
                 raise ValueError('Webhook cannot target localhost')

            # Resolve IP to check for private networks (Basic SSRF protection)
            # Note: This has race conditions (DNS rebinding) but good for "Vibe Coding" level
            try:
                addr_info = socket.getaddrinfo(hostname, None)
                for res in addr_info:
                    ip_str = res[4][0]
                    ip = ipaddress.ip_address(ip_str)
                    if ip.is_loopback or ip.is_unspecified or ip.is_link_local or ip.is_multicast:
                        # SSRF Protection: Block access to loopback and other restricted networks
                        # Note: We allow private IPs for local integrations (e.g., Home Assistant)
                        raise ValueError(f'Webhook cannot target restricted IP ranges ({ip_str})')
            except socket.gaierror:
                pass # DNS fail - might be unreachable, but let requests handle it?
                
        except ValueError as e:
            raise e
        except Exception:
             # If parsing fails, it's likely invalid
             pass
        return v

    model_config = ConfigDict(from_attributes=True)

class CameraCreate(CameraBase):
    @field_validator('schedule_windows')
    @classmethod
    def validate_no_schedule_overlap(cls, v: Optional[str]) -> Optional[str]:
        return CameraBase._check_schedule_windows_overlap(v)

    @model_validator(mode='after')
    def validate_ai_passthrough(self) -> 'CameraCreate':
        if self.detect_engine == "AI" and not self.movie_passthrough:
            raise ValueError('AI Object Detection requires movie_passthrough to be True.')
        if self.event_provider in ('onvif', 'hikvision_isapi') and self.detect_engine != 'ONVIF Edge':
            raise ValueError('Camera-native providers require camera-side detection')
        if self.event_provider == 'server' and self.detect_engine == 'ONVIF Edge':
            raise ValueError('Server provider requires OpenCV or AI detection')
        if self.event_provider == 'hikvision_isapi':
            import re
            host = self.onvif_host or ''
            if (not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{0,252}', host)
                    or host.lower() in ('localhost', '0.0.0.0', '127.0.0.1')  # nosec B104
                    or host.startswith('127.')):
                raise ValueError('ISAPI requires a valid camera host')
            if bool(self.isapi_username) != bool(self.isapi_password):
                raise ValueError('ISAPI username and password must both be set or both be empty')
        return self

# Groups
class CameraGroupBase(BaseModel):
    name: str
    description: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class CameraGroupCreate(CameraGroupBase):
    pass

class Camera(CameraBase):
    id: int
    created_at: datetime
    groups: list[CameraGroupBase] = []
    storage_profile: Optional["StorageProfile"] = None

class CameraReorderRequest(BaseModel):
    camera_ids: List[int]

class CameraUpdate(BaseModel):
    schedule_windows: Optional[str] = None

    @field_validator('schedule_windows')
    @classmethod
    def validate_no_schedule_overlap(cls, v: Optional[str]) -> Optional[str]:
        return CameraBase._check_schedule_windows_overlap(v)

    name: Optional[str] = None
    rtsp_url: Optional[str] = None
    sub_rtsp_url: Optional[str] = None
    location: Optional[str] = None
    is_active: Optional[bool] = None
    sort_order: Optional[int] = None
    status: Optional[str] = None
    recording_mode: Optional[str] = None
    movie_quality: Optional[str] = None
    movie_passthrough: Optional[bool] = None
    max_movie_length: Optional[int] = None
    preserve_movies: Optional[int] = None
    max_storage_gb: Optional[float] = None
    picture_quality: Optional[str] = None
    picture_recording_mode: Optional[str] = None
    preserve_pictures: Optional[int] = None
    max_pictures_storage_gb: Optional[float] = None
    enable_manual_snapshots: Optional[bool] = None
    threshold: Optional[int] = None
    despeckle_filter: Optional[str] = None
    motion_gap: Optional[int] = None
    captured_before: Optional[int] = None
    captured_after: Optional[int] = None
    min_motion_frames: Optional[int] = None
    mask: Optional[str] = None
    privacy_masks: Optional[str] = None
    motion_masks: Optional[str] = None
    show_frame_changes: Optional[bool] = None
    text_left: Optional[str] = None
    text_right: Optional[str] = None
    text_scale: Optional[int] = None
    notify_webhook_url: Optional[str] = None
    notify_telegram_token: Optional[str] = None
    notify_telegram_chat_id: Optional[str] = None
    notify_email_address: Optional[str] = None
    notify_apprise_urls: Optional[str] = None
    notify_start_email: Optional[bool] = None
    notify_start_telegram: Optional[bool] = None
    notify_start_webhook: Optional[bool] = None
    notify_start_command: Optional[str] = None
    notify_start_apprise: Optional[bool] = None
    notify_end_webhook: Optional[bool] = None
    notify_end_command: Optional[str] = None
    notify_attach_image_email: Optional[bool] = None
    notify_attach_image_telegram: Optional[bool] = None
    notify_attach_image_apprise: Optional[bool] = None
    notify_health_webhook_url: Optional[str] = None
    notify_health_telegram_token: Optional[str] = None
    notify_health_telegram_chat_id: Optional[str] = None
    notify_health_email_recipient: Optional[str] = None
    notify_health_apprise_urls: Optional[str] = None
    notify_health_email: Optional[bool] = None
    notify_health_telegram: Optional[bool] = None
    notify_health_webhook: Optional[bool] = None
    notify_health_apprise: Optional[bool] = None
    auto_threshold_tuning: Optional[bool] = None
    auto_noise_detection: Optional[bool] = None
    light_switch_detection: Optional[int] = None
    live_view_mode: Optional[str] = None
    rtsp_transport: Optional[str] = None
    sub_rtsp_transport: Optional[str] = None
    detect_motion_mode: Optional[str] = None
    detect_engine: Optional[str] = None
    framerate: Optional[int] = None
    rotation: Optional[int] = None
    onvif_host: Optional[str] = None

    @field_validator('onvif_host')
    @classmethod
    def validate_onvif_host(cls, value: Optional[str]) -> Optional[str]:
        """Validate ONVIF host to prevent SSRF - block loopback/internal IPs."""
        if not value:
            return value
        from urllib.parse import urlparse
        import socket
        import ipaddress
        
        # Extract hostname from URL if full URL provided
        if '://' in value:
            parsed = urlparse(value)
            hostname = parsed.hostname
        else:
            hostname = value
            
        if not hostname:
            return value
            
        # Block localhost explicitly
        if hostname.lower() in ('localhost', 'loopback', '::1', '127.0.0.1', '0.0.0.0'):
            raise ValueError('ONVIF host cannot target localhost')
            
        # Resolve and check IP ranges
        try:
            addr_info = socket.getaddrinfo(hostname, None)
            for res in addr_info:
                ip_str = res[4][0]
                ip = ipaddress.ip_address(ip_str)
                if ip.is_loopback or ip.is_unspecified or ip.is_link_local or ip.is_multicast or ip.is_reserved:
                    raise ValueError(f'ONVIF host cannot target internal or restricted IP ranges ({ip_str})')
        except socket.gaierror:
            # DNS resolution failed - allow but validation will happen at connection time
            pass
            
        return value

    onvif_port: Optional[int] = None
    onvif_username: Optional[str] = None
    onvif_password: Optional[str] = None
    onvif_profile_token: Optional[str] = None
    ptz_can_pan_tilt: Optional[bool] = None
    ptz_can_zoom: Optional[bool] = None
    onvif_can_events: Optional[bool] = None
    event_provider: Optional[str] = None
    isapi_port: Optional[int] = None
    isapi_username: Optional[str] = None
    isapi_password: Optional[str] = None
    isapi_trim_quiet_tail: Optional[bool] = None
    record_audio: Optional[bool] = None
    schedule_monday: Optional[bool] = None
    schedule_monday_start: Optional[str] = None
    schedule_monday_end: Optional[str] = None
    schedule_tuesday: Optional[bool] = None
    schedule_tuesday_start: Optional[str] = None
    schedule_tuesday_end: Optional[str] = None
    schedule_wednesday: Optional[bool] = None
    schedule_wednesday_start: Optional[str] = None
    schedule_wednesday_end: Optional[str] = None
    schedule_thursday: Optional[bool] = None
    schedule_thursday_start: Optional[str] = None
    schedule_thursday_end: Optional[str] = None
    schedule_friday: Optional[bool] = None
    schedule_friday_start: Optional[str] = None
    schedule_friday_end: Optional[str] = None
    schedule_saturday: Optional[bool] = None
    schedule_saturday_start: Optional[str] = None
    schedule_saturday_end: Optional[str] = None
    schedule_sunday: Optional[bool] = None
    schedule_sunday_start: Optional[str] = None
    schedule_sunday_end: Optional[str] = None
    ai_enabled: Optional[bool] = None
    ai_object_types: Optional[List[str]] = None
    ai_threshold: Optional[float] = None
    ai_min_size: Optional[float] = None
    ai_tracking_enabled: Optional[bool] = None

class CameraBulkUpdateRequest(BaseModel):
    camera_ids: List[int]
    update_data: CameraUpdate

class EventBase(BaseModel):
    camera_id: int
    timestamp_start: datetime
    timestamp_end: Optional[datetime] = None
    type: str
    event_type: str
    file_path: str
    file_size: Optional[int] = 0
    thumbnail_path: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    motion_score: Optional[float] = None
    ai_metadata: Optional[str] = None
    event_source: Optional[str] = None
    event_metadata: Optional[str] = None
    ai_description: Optional[str] = None

class EventCreate(EventBase):
    pass

class Event(EventBase):
    id: int

    model_config = ConfigDict(from_attributes=True)

class BulkDeleteRequest(BaseModel):
    event_ids: List[int]

class UserBase(BaseModel):
    username: str
    email: Optional[str] = None
    role: Optional[str] = "viewer"
    is_2fa_enabled: Optional[bool] = False
    restrict_camera_access: Optional[bool] = False
    language: Optional[str] = "en"
    auth_source: Optional[str] = "local"
    oauth_subject_id: Optional[str] = None
    oauth_enabled: Optional[bool] = True

class TOTPSetupResponse(BaseModel):
    secret: str
    otpauth_url: str
    recovery_codes: Optional[List[str]] = None

class TOTPVerify(BaseModel):
    code: str

class AccessConfig(BaseModel):
    id: int
    can_view: bool = True
    can_replay: bool = True
    can_control: bool = False

class UserCreate(UserBase):
    password: str
    allowed_camera_ids: Optional[List[int]] = [] # Deprecated
    allowed_group_ids: Optional[List[int]] = [] # Deprecated
    camera_accesses: Optional[List[AccessConfig]] = []
    group_accesses: Optional[List[AccessConfig]] = []

class UserUpdate(UserBase):
    password: Optional[str] = None
    allowed_camera_ids: Optional[List[int]] = None # Deprecated
    allowed_group_ids: Optional[List[int]] = None # Deprecated
    camera_accesses: Optional[List[AccessConfig]] = None
    group_accesses: Optional[List[AccessConfig]] = None

class AllowedResource(BaseModel):
    id: int
    name: str
    can_view: bool = True
    can_replay: bool = True
    can_control: bool = False
    model_config = ConfigDict(from_attributes=True)

class User(UserBase):
    id: int
    is_active: bool = True # inherited logic? No model has active.
    avatar_path: Optional[str] = None
    created_at: datetime
    camera_accesses: List[AllowedResource] = []
    group_accesses: List[AllowedResource] = []
    is_weak_key: Optional[bool] = False

    model_config = ConfigDict(from_attributes=True)

class Token(BaseModel):
    access_token: str
    token_type: str
    device_token: Optional[str] = None

class TokenData(BaseModel):
    username: Optional[str] = None

class UserPasswordUpdate(BaseModel):
    old_password: Optional[str] = None
    new_password: str

class Disable2FARequest(BaseModel):
    password: str



class CameraGroup(CameraGroupBase):
    id: int
    cameras: list[Camera] = []

# Storage Profiles

class SFTPTestRequest(BaseModel):
    sftp_host: str
    sftp_port: int = 22
    sftp_username: str
    sftp_password: str
    sftp_remote_path: str = "/"
    profile_id: Optional[int] = None

    @field_validator('sftp_host')
    @classmethod
    def validate_sftp_host(cls, v: str) -> str:
        if v:
            import socket
            import ipaddress
            hostname = v.strip().lower()
            if hostname in ['localhost', 'loopback', '::1', '127.0.0.1']:
                raise ValueError('Host cannot target localhost')
            try:
                addr_info = socket.getaddrinfo(hostname, None)
                for res in addr_info:
                    ip_str = res[4][0]
                    ip = ipaddress.ip_address(ip_str)
                    if ip.is_loopback or ip.is_unspecified or ip.is_link_local or ip.is_multicast:
                        raise ValueError('Host cannot target internal reserved IPs')
            except socket.gaierror:
                pass
        return v


class StorageProfileBase(BaseModel):
    name: str
    path: str
    description: Optional[str] = None
    max_size_gb: Optional[float] = 0
    storage_type: Optional[str] = "local"
    sftp_host: Optional[str] = None
    sftp_port: Optional[int] = 22
    sftp_username: Optional[str] = None
    sftp_password: Optional[str] = None
    sftp_remote_path: Optional[str] = None

    @field_validator('sftp_host')
    @classmethod
    def validate_sftp_host(cls, v: str) -> str:
        if v:
            import socket
            import ipaddress
            hostname = v.strip().lower()
            if hostname in ['localhost', 'loopback', '::1', '127.0.0.1']:
                raise ValueError('Host cannot target localhost')
            try:
                addr_info = socket.getaddrinfo(hostname, None)
                for res in addr_info:
                    ip_str = res[4][0]
                    ip = ipaddress.ip_address(ip_str)
                    if ip.is_loopback or ip.is_unspecified or ip.is_link_local or ip.is_multicast:
                        raise ValueError('Host cannot target internal reserved IPs')
            except socket.gaierror:
                pass
        return v


    @field_validator('path')
    @classmethod
    def prevent_path_traversal(cls, v: str) -> str:
        if '..' in v:
            raise ValueError('Path traversal characters (..) are not allowed')
        if not v.startswith('/'):
            raise ValueError('Path must be an absolute path starting with /')
        return v

    model_config = ConfigDict(from_attributes=True)

class StorageProfileCreate(StorageProfileBase):
    pass

class StorageProfile(StorageProfileBase):
    @field_validator("sftp_password")
    @classmethod
    def obscure_password(cls, v: Optional[str]) -> Optional[str]:
        return "********" if v else v
    id: int

class CameraSummary(BaseModel):
    """Sanitized camera schema for public API access (no sensitive URLs/tokens)"""
    id: int
    name: str
    location: Optional[str] = None
    is_active: bool
    resolution_width: int
    resolution_height: int
    framerate: int
    recording_mode: str
    rtsp_transport: str
    live_view_mode: str
    status: Optional[str] = "STARTING"
    last_seen: Optional[datetime] = None
    privacy_masks: Optional[str] = None
    motion_masks: Optional[str] = None
    
    # Audio Capabilities
    audio_enabled: bool
    enable_audio: bool
    record_audio: bool
    # PTZ Capabilities
    ptz_can_pan_tilt: bool = True
    ptz_can_zoom: bool = True
    ptz_can_home: bool = True
    detect_engine: str = "OpenCV"
    
    # AI & Tracking
    ai_enabled: bool
    ai_object_types: List[str]
    ai_threshold: float
    ai_min_size: float = 0.0
    ai_hardware: Optional[str] = None
    ai_model: Optional[str] = None
    ai_tracking_enabled: bool
    
    created_at: Optional[datetime] = None
    
    @field_validator('ai_object_types', mode='before')
    @classmethod
    def parse_ai_object_types(cls, v):
        if isinstance(v, str):
            import json
            try:
                return json.loads(v)
            except Exception:
                return []
        return v
    
    model_config = ConfigDict(from_attributes=True)

class CameraGroupSummary(CameraGroupBase):
    """Sanitized group schema (contains sanitized camera summaries)"""
    id: int
    cameras: list[CameraSummary] = []

class GroupAction(BaseModel):
    action: str  # enable_motion, disable_motion, copy_settings
    source_camera_id: Optional[int] = None
    target_camera_ids: Optional[list[int]] = None
    categories: Optional[List[str]] = None

# API Tokens
class ApiTokenCreate(BaseModel):
    name: str
    expires_in_days: Optional[int] = None

class ApiTokenResponse(BaseModel):
    id: int
    name: str
    token: Optional[str] = None  # Present only on creation
    created_at: datetime
    expires_at: Optional[datetime] = None
    last_used_at: Optional[datetime] = None
    is_active: bool
    
    model_config = ConfigDict(from_attributes=True)

class HomepageStats(BaseModel):
    """Schema for Homepage integration statistics"""
    cameras_total: int
    cameras_online: int
    cameras_recording: int
    events_today: int
    events_this_week: int
    events_this_month: int
    last_event_time: Optional[str] = None
    last_event_camera: Optional[str] = None
    storage_used_gb: float
    storage_total_gb: float
    storage_percent: int
    uptime: str

class TrustedDevice(BaseModel):
    id: int
    name: Optional[str] = None
    last_used: datetime
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)




# ONVIF Discovery
class OnvifScanRequest(BaseModel):
    ip_range: str # e.g. "192.168.1.0/24" or "192.168.1.1-100"
    user: Optional[str] = ""
    password: Optional[str] = ""

    @field_validator('ip_range')
    @classmethod
    def validate_ip_range(cls, v: str) -> str:
        if v:
            # Allow CIDR or Range format, basic sanitization
            import re
            if not re.match(r'^[\d\.\-\/ ]+$', v):
                raise ValueError('Invalid IP range format')
        return v

class OnvifDeepScanRequest(BaseModel):
    ip: str
    user: Optional[str] = ""
    password: Optional[str] = ""

    @field_validator('ip')
    @classmethod
    def validate_ip(cls, v: str) -> str:
        if not v:
            raise ValueError('IP address is required')
        v = v.strip()
        import ipaddress
        import socket
        try:
            ipaddress.ip_address(v)
        except ValueError:
            # Check if it's a valid hostname
            try:
                socket.getaddrinfo(v, None)
            except socket.gaierror:
                raise ValueError('Invalid IP address or unreachable hostname')
        return v

class StreamProbeRequest(BaseModel):
    rtsp_url: str
    rtsp_transport: str = "tcp"

    @field_validator('rtsp_url')
    @classmethod
    def validate_rtsp_url(cls, v: str) -> str:
        if v:
            v_lower = v.strip().lower()
            if not v_lower.startswith(('rtsp://', 'rtsps://', 'http://', 'https://')):
                raise ValueError('URL must start with valid protocols')
            if 'localhost' in v_lower or '127.0.0.1' in v_lower or '::1' in v_lower:
                raise ValueError('Localhost access is not allowed')

            # Full SSRF validation: resolve hostname and block internal/reserved IPs
            from urllib.parse import urlparse
            import utils
            parsed = urlparse(v)
            if not parsed.hostname:
                raise ValueError('Invalid URL format: missing host')
            if not utils.is_safe_camera_host(parsed.hostname):
                raise ValueError('URL cannot target internal or restricted IP ranges')
        return v

class StreamProbeResponse(BaseModel):
    success: bool
    width: Optional[int] = None
    height: Optional[int] = None
    error: Optional[str] = None

class OnvifProbeRequest(BaseModel):
    ip: str
    port: int
    user: Optional[str] = ""
    password: Optional[str] = ""

    @field_validator('port')
    @classmethod
    def validate_port(cls, v: int) -> int:
        if v <= 0:
            raise ValueError('Port must be a positive integer')
        return v

    @field_validator('ip')
    @classmethod
    def validate_ip(cls, v: str) -> str:
        if not v:
            raise ValueError('IP address is required')
        v = v.strip()
        import ipaddress
        import socket
        try:
            ipaddress.ip_address(v)
        except ValueError:
            # Check if it's a valid hostname
            try:
                socket.getaddrinfo(v, None)
            except socket.gaierror:
                raise ValueError('Invalid IP address or unreachable hostname')
        return v

class OnvifProfile(BaseModel):
    name: str
    token: str
    url: str

class OnvifDeviceDetails(BaseModel):
    ip: str
    port: int
    manufacturer: Optional[str] = None
    model: Optional[str] = None
    firmware: Optional[str] = None
    serial: Optional[str] = None
    hw_id: Optional[str] = None
    profiles: List[OnvifProfile] = []
    features: Optional[Dict[str, bool]] = None
    auth_required: bool = False

# PTZ Controls
class PTZMoveRequest(BaseModel):
    pan: float = 0.0  # -1.0 to 1.0
    tilt: float = 0.0 # -1.0 to 1.0
    zoom: float = 0.0 # -1.0 to 1.0

class PTZGotoPresetRequest(BaseModel):
    preset_token: str

class FederatedNodeBase(BaseModel):
    name: str
    url: str
    
    @field_validator('url')
    @classmethod
    def validate_url(cls, v: str) -> str:
        if v:
            v_lower = v.strip().lower()
            if not v_lower.startswith(('http://', 'https://')):
                raise ValueError('URL must start with http:// or https://')
            if v.endswith('/'):
                v = v[:-1]

            import socket
            from urllib.parse import urlparse
            import ipaddress

            try:
                parsed = urlparse(v)
                hostname = parsed.hostname
                if hostname:
                    if hostname.lower() in ['localhost', 'loopback', '::1', '127.0.0.1']:
                        raise ValueError('URL cannot target localhost')

                    try:
                        addr_info = socket.getaddrinfo(hostname, None)
                        for res in addr_info:
                            ip_str = res[4][0]
                            ip = ipaddress.ip_address(ip_str)
                            if ip.is_loopback or ip.is_unspecified or ip.is_link_local or ip.is_multicast:
                                raise ValueError(f'URL cannot target internal or restricted IP ranges ({ip_str})')
                    except socket.gaierror:
                        pass
            except ValueError as e:
                raise e
        return v

class FederatedNodeCreate(FederatedNodeBase):
    api_token: str

class FederatedNodeUpdate(BaseModel):
    name: Optional[str] = None
    url: Optional[str] = None
    api_token: Optional[str] = None

class FederatedNodeResponse(FederatedNodeBase):
    id: int
    status: Optional[str] = "offline"
    last_seen: Optional[datetime] = None
    created_at: datetime
    
    model_config = ConfigDict(from_attributes=True)
