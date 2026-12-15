import os
import shutil
import time
import logging
import threading
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from sqlalchemy import func, or_
import models
import database
from routers.settings import get_setting

logger = logging.getLogger(__name__)

DEFAULT_RECORDINGS_PATH = "/var/lib/vibe/recordings"

PRESERVE_MAP = {
    "For One Day": timedelta(days=1),
    "For One Week": timedelta(weeks=1),
    "For One Month": timedelta(days=30),
    "For One Year": timedelta(days=365),
    "Forever": None,
}


def translate_path(p):
    """Translate DB path (container-internal engine path) to backend container path"""
    if not p:
        return None

    # If the path already exists as-is, return it (e.g. if shared mount exists in both containers)
    if os.path.exists(p):
        return p

    # Also translate missing thumbnails when retrying a partially completed deletion.
    for root in (DEFAULT_RECORDINGS_PATH, "/var/lib/motion"):
        if p == root or p.startswith(root + "/"):
            return p.replace(root, "/data", 1)

    return p


def get_dir_size(path):
    """Get size of directory in bytes"""
    total_size = 0
    try:
        if not os.path.exists(path):
            return 0
        for dirpath, dirnames, filenames in os.walk(path):
            for f in filenames:
                fp = os.path.join(dirpath, f)
                if not os.path.islink(fp):
                    total_size += os.path.getsize(fp)
    except Exception as e:
        logger.error(f"Error calculating directory size for {path}: {e}")
    return total_size


def delete_event_media(event, db: Session, reason="Unknown"):
    """Delete media files associated with an event and the event itself from DB"""
    import event_file_service

    try:
        event_file_service.delete_event_files(event, db, strict=True)
        db.delete(event)
    except Exception as e:
        logger.error(f"[{reason}] Could not delete event {event.id}; keeping it for retry: {e}")
        return False

    logger.info(f"[{reason}] Deleted media for event {event.id}")
    return True


def _oldest_event_batches(events):
    """Advance past failed deletions as well as deleted rows, even for equal timestamps."""
    query = events
    while True:
        batch = query.order_by(models.Event.timestamp_start, models.Event.id).limit(100).all()
        if not batch:
            return

        last_time = batch[-1].timestamp_start
        last_id = batch[-1].id
        yield batch

        if len(batch) < 100:
            return

        query = events.filter(
            or_(
                models.Event.timestamp_start > last_time,
                (models.Event.timestamp_start == last_time) & (models.Event.id > last_id),
            )
        )


def _delete_events(db, events, reason, *, bytes_to_free=None, max_batches=None):
    """Process eligible events once per pass. Only successful deletions reduce quota usage."""
    deleted_count = 0
    freed_bytes = 0
    for number, batch in enumerate(_oldest_event_batches(events), start=1):
        for event in batch:
            if not delete_event_media(event, db, reason=reason):
                continue

            deleted_count += 1
            freed_bytes += event.file_size or 0
            if bytes_to_free is not None and freed_bytes >= bytes_to_free:
                break

        db.commit()
        if bytes_to_free is not None and freed_bytes >= bytes_to_free:
            break
        if max_batches is not None and number >= max_batches:
            break

    return deleted_count, freed_bytes


def cleanup_camera(
    db: Session,
    camera: models.Camera,
    media_type: str = None,
    skip_time_retention: bool = False,
    precalc_movies_size: int = None,
    precalc_pics_size: int = None,
) -> dict:
    deleted_count = 0
    freed_bytes = 0
    """
    Enforce storage limits and retention for a specific camera.
    media_type: 'video' | 'snapshot' | None (both)
    skip_time_retention: If True, only enforces size-based quotas
    """
    # 1. Cleanup Movies (max_storage_gb)
    if (
        (not media_type or media_type == "video")
        and camera.max_storage_gb
        and camera.max_storage_gb > 0
    ):
        if precalc_movies_size is not None:
            total_movies_size = precalc_movies_size
        else:
            total_movies_size = (
                db.query(func.sum(models.Event.file_size))
                .filter(models.Event.camera_id == camera.id, models.Event.type == "video")
                .scalar()
                or 0
            )

        movies_used_gb = total_movies_size / (1024**3)
        if movies_used_gb > camera.max_storage_gb:
            logger.info(
                f"Camera {camera.name} MOVIE limit exceeded: {movies_used_gb:.2f}GB > {camera.max_storage_gb:.2f}GB"
            )
            movies = db.query(models.Event).filter(
                models.Event.camera_id == camera.id,
                models.Event.type == "video",
            )
            count, size = _delete_events(
                db,
                movies,
                "Camera Quota (Video)",
                bytes_to_free=total_movies_size - camera.max_storage_gb * 0.95 * (1024**3),
            )
            deleted_count += count
            freed_bytes += size

    # 2. Cleanup Pictures (max_pictures_storage_gb)
    if (
        (not media_type or media_type == "snapshot")
        and camera.max_pictures_storage_gb
        and camera.max_pictures_storage_gb > 0
    ):
        if precalc_pics_size is not None:
            total_pics_size = precalc_pics_size
        else:
            total_pics_size = (
                db.query(func.sum(models.Event.file_size))
                .filter(
                    models.Event.camera_id == camera.id, models.Event.type == "snapshot"
                )
                .scalar()
                or 0
            )

        pics_used_gb = total_pics_size / (1024**3)
        if pics_used_gb > camera.max_pictures_storage_gb:
            logger.info(
                f"Camera {camera.name} PICTURE limit exceeded: {pics_used_gb:.2f}GB > {camera.max_pictures_storage_gb:.2f}GB"
            )
            pictures = db.query(models.Event).filter(
                models.Event.camera_id == camera.id,
                models.Event.type == "snapshot",
            )
            count, size = _delete_events(
                db,
                pictures,
                "Camera Quota (Snapshot)",
                bytes_to_free=total_pics_size - camera.max_pictures_storage_gb * 0.95 * (1024**3),
            )
            deleted_count += count
            freed_bytes += size

    # 3. Time-based cleanup
    if skip_time_retention:
        return {'deleted_count': deleted_count, 'freed_bytes': freed_bytes}

    # Use timezone-aware cutoff to match DB timestamps
    now_aware = datetime.now().astimezone()

    if not media_type or media_type == "video":
        movie_delta = PRESERVE_MAP.get(camera.preserve_movies)
        if (
            movie_delta is None
            and camera.preserve_movies
            and camera.preserve_movies != "Forever"
        ):
            try:
                days = int(camera.preserve_movies)
                if days > 0:
                    movie_delta = timedelta(days=days)
            except (ValueError, TypeError):
                pass

        if movie_delta:
            cutoff = now_aware - movie_delta
            expired = db.query(models.Event).filter(
                models.Event.camera_id == camera.id,
                models.Event.type == "video",
                models.Event.timestamp_start < cutoff,
            )
            count, size = _delete_events(db, expired, "Retention Time (Video)")
            deleted_count += count
            freed_bytes += size

    if not media_type or media_type == "snapshot":
        pic_delta = PRESERVE_MAP.get(camera.preserve_pictures)
        if (
            pic_delta is None
            and camera.preserve_pictures
            and camera.preserve_pictures != "Forever"
        ):
            try:
                days = int(camera.preserve_pictures)
                if days > 0:
                    pic_delta = timedelta(days=days)
            except (ValueError, TypeError):
                pass

        if pic_delta:
            cutoff = now_aware - pic_delta
            expired = db.query(models.Event).filter(
                models.Event.camera_id == camera.id,
                models.Event.type == "snapshot",
                models.Event.timestamp_start < cutoff,
            )
            count, size = _delete_events(db, expired, "Retention Time (Snapshot)")
            deleted_count += count
            freed_bytes += size

    return {'deleted_count': deleted_count, 'freed_bytes': freed_bytes}


def event_path_filter(root):
    """Match a literal directory boundary, including paths containing SQL wildcard characters."""
    prefix = root.rstrip("/") + "/"
    return func.substr(models.Event.file_path, 1, len(prefix)) == prefix


def profile_event_filter(profile):
    """An event's current path determines its profile, including after archival or rerouting."""
    if profile.storage_type == "sftp":
        return event_path_filter(f"sftp://{profile.id}")

    root = os.path.normpath(profile.path or "")
    if not os.path.isabs(root) or not root.strip("/"):
        return False

    return event_path_filter(root)


def get_profile_usage(db: Session, profiles, allowed_ids=None):
    """Count all matching files and bytes per profile without loading individual file paths."""
    filters = {"default": event_path_filter(DEFAULT_RECORDINGS_PATH)}
    for profile in profiles:
        filters[str(profile.id)] = profile_event_filter(profile)

    columns = []
    for condition in filters.values():
        columns.append(func.count(models.Event.id).filter(condition))
        columns.append(func.sum(models.Event.file_size).filter(condition))

    query = db.query(*columns)
    if allowed_ids is not None:
        query = query.filter(models.Event.camera_id.in_(allowed_ids))

    totals = query.one()
    return {
        key: (totals[2 * index], totals[2 * index + 1] or 0)
        for index, key in enumerate(filters)
    }


def cleanup_profile(db: Session, profile: models.StorageProfile):
    """
    Enforce storage limits for a specific storage profile (shared across multiple cameras).
    """
    if not profile.max_size_gb or profile.max_size_gb <= 0:
        return

    events_query = db.query(models.Event).filter(profile_event_filter(profile))
    total_size_bytes = events_query.with_entities(func.sum(models.Event.file_size)).scalar() or 0
    current_used_gb = total_size_bytes / (1024**3)

    if current_used_gb > profile.max_size_gb:
        logger.info(
            f"Storage Profile '{profile.name}' limit exceeded: {current_used_gb:.2f}GB > {profile.max_size_gb:.2f}GB"
        )
        _delete_events(
            db,
            events_query,
            f"Profile Quota ({profile.name})",
            bytes_to_free=total_size_bytes - profile.max_size_gb * 0.95 * (1024**3),
        )


def cleanup_temp_files():
    """Delete usage-dependent temporary files (e.g. notification snapshots) older than 1 hour"""
    try:
        temp_root = "/data/temp_snaps"
        if not os.path.exists(temp_root):
            return

        cutoff = time.time() - 3600  # 1 hour ago

        for dirpath, _, filenames in os.walk(temp_root):
            for f in filenames:
                fp = os.path.join(dirpath, f)
                try:
                    if os.path.getmtime(fp) < cutoff:
                        os.remove(fp)
                        # Try removing empty dir? Maybe later.
                except OSError:
                    pass
        logger.info("Cleaned up temporary snapshots.")
    except Exception as e:
        logger.error(f"Error cleaning temp files: {e}")

def _is_archival_enabled(db: Session):
    value = get_setting(db, "archival_enabled")
    return value is None or str(value).lower() == "true"


def _iter_archival_events(db: Session, camera_id: int, cutoff: datetime):
    """Page eligible events so per-event commits do not invalidate a DB cursor."""
    last_event_id = 0
    while True:
        batch = db.query(models.Event).filter(
            models.Event.camera_id == camera_id,
            models.Event.timestamp_start < cutoff,
            models.Event.id > last_event_id
        ).order_by(models.Event.id.asc()).limit(100).all()
        if not batch:
            return
        for event in batch:
            last_event_id = event.id
            yield event


def run_archival(db: Session):
    """Move old recordings; return False if any archival work failed."""
    completed = True
    archived_count = 0
    try:
        import sftp_client
        import event_file_service
        cameras = db.query(models.Camera).filter(
            models.Camera.archive_storage_profile_id.isnot(None),
            models.Camera.archive_after_hours > 0
        ).all()
        for camera in cameras:
            profile = camera.archive_storage_profile
            if not profile:
                completed = False
                logger.error(f"Archival camera {camera.id}: archive profile is unavailable.")
                continue
            
            is_sftp = getattr(profile, "storage_type", "local") == "sftp"
            if not is_sftp and not profile.path:
                completed = False
                logger.error(f"Archival profile {profile.id}: destination path is missing.")
                continue

            archive_root = os.path.abspath(profile.path) if not is_sftp else None
            archive_dir = os.path.abspath(translate_path(archive_root)) if not is_sftp else None
            if not is_sftp and not os.path.isdir(archive_dir):
                completed = False
                logger.error(f"Archival profile {profile.id}: destination root is not accessible; check its mount.")
                continue
            cutoff = datetime.now(timezone.utc) - timedelta(hours=camera.archive_after_hours)

            for event in _iter_archival_events(db, camera.id, cutoff):
                try:
                    if not event.file_path:
                        continue
                    if is_sftp and event.file_path.startswith(f"sftp://{profile.id}/"):
                        continue
                    if not is_sftp and os.path.isabs(event.file_path) and any(
                        os.path.commonpath([os.path.abspath(event.file_path), root]) == root
                        for root in (archive_root, archive_dir)
                    ):
                        continue
                        
                    src = translate_path(event.file_path)
                    if not src or not os.path.exists(src):
                        completed = False
                        logger.warning(f"Archival event {event.id}: source file is not accessible.")
                        continue
                    if not event_file_service.is_path_safe(src, db):
                        raise ValueError("Archival source is outside allowed storage directories")
                    if not is_sftp and os.path.commonpath([os.path.abspath(src), archive_dir]) == archive_dir:
                        continue
                        
                    filename = os.path.basename(src)
                    date_folder = os.path.basename(os.path.dirname(src))
                    src_thumb = None
                    dest_thumb = None
                    
                    if is_sftp:
                        dest_suffix = f"{camera.id}/{date_folder}/{filename}"
                        remote_dest = sftp_client.upload_file(profile, src, dest_suffix)
                        if not remote_dest:
                            completed = False
                            logger.error(f"Archival event {event.id}: SFTP upload failed.")
                            continue
                        
                        # Handle thumbnail
                        if event.thumbnail_path:
                            src_thumb = translate_path(event.thumbnail_path)
                            if src_thumb and os.path.exists(src_thumb):
                                if not event_file_service.is_path_safe(src_thumb, db):
                                    raise ValueError("Archival thumbnail is outside allowed storage directories")
                                thumb_suffix = f"{camera.id}/{date_folder}/{os.path.basename(src_thumb)}"
                                if not sftp_client.upload_file(profile, src_thumb, thumb_suffix):
                                    raise RuntimeError("Archival thumbnail upload failed")
                                dest_thumb = f"sftp://{profile.id}/{thumb_suffix}"

                        event.file_path = f"sftp://{profile.id}/{dest_suffix}"
                        if dest_thumb:
                            event.thumbnail_path = dest_thumb
                        db.commit()
                        os.remove(src)
                        if dest_thumb and src_thumb and os.path.exists(src_thumb):
                            try:
                                os.remove(src_thumb)
                            except OSError:
                                completed = False
                                logger.warning(f"Archival event {event.id}: could not remove the original thumbnail.")
                    else:
                        dest_dir = os.path.join(archive_dir, str(camera.id), date_folder)
                        dest = os.path.join(dest_dir, filename)
                        if not event_file_service.is_path_safe(dest, db):
                            raise ValueError("Archival destination is outside allowed storage directories")
                        os.makedirs(dest_dir, exist_ok=True)
                        
                        if src != dest:
                            shutil.copy2(src, dest)
                            if getattr(event, 'thumbnail_path', None):
                                src_thumb = translate_path(event.thumbnail_path)
                                if src_thumb and os.path.exists(src_thumb):
                                    if not event_file_service.is_path_safe(src_thumb, db):
                                        raise ValueError("Archival thumbnail is outside allowed storage directories")
                                    dest_thumb = os.path.join(dest_dir, os.path.basename(src_thumb))
                                    if not event_file_service.is_path_safe(dest_thumb, db):
                                        raise ValueError("Archival thumbnail destination is outside allowed storage directories")
                                    shutil.copy2(src_thumb, dest_thumb)

                            event.file_path = os.path.join(archive_root, str(camera.id), date_folder, filename)
                            if dest_thumb:
                                event.thumbnail_path = os.path.join(archive_root, str(camera.id), date_folder, os.path.basename(src_thumb))
                            db.commit()
                            
                            os.remove(src)
                            if dest_thumb and src_thumb and os.path.exists(src_thumb):
                                try:
                                    os.remove(src_thumb)
                                except OSError:
                                    completed = False
                                    logger.warning(f"Archival event {event.id}: could not remove the original thumbnail.")

                    archived_count += 1
                    logger.info(f"Archived event {event.id} to storage profile {profile.id}")
                except Exception as e:
                    completed = False
                    logger.error(f"Error archiving event {event.id}: {e}")
                    db.rollback()
    except Exception as e:
        completed = False
        logger.error(f"Error in archival job: {e}")
        db.rollback()
    logger.info(f"Archival finished: moved {archived_count} event(s); success={completed}")
    return completed


def run_cleanup(quota_only=False):
    """Main cleanup task to be run periodically. If quota_only=True, skips time-based retention."""
    logger.info(f"Starting storage cleanup task (Quota Only: {quota_only})...")
    with database.get_db_ctx() as db:
        try:
            # 0. Emergency: Check absolute disk space (< 5% free)
            try:
                usage = shutil.disk_usage("/data")
                percent_free = (usage.free / usage.total) * 100
                if percent_free < 5.0:
                    logger.warning(
                        f"CRITICAL: Disk space is low ({percent_free:.2f}% free). Forcing emergency archival and cleanup."
                    )
                    # Try to archive first to save files
                    if _is_archival_enabled(db):
                        run_archival(db)
                    
                    # Refresh usage after archival
                    usage = shutil.disk_usage("/data")

                    # Deleting an archive on another filesystem cannot free space on /data.
                    target_free_bytes = usage.total * 0.10
                    primary_events = db.query(models.Event).filter(
                        or_(
                            event_path_filter("/data"),
                            event_path_filter(DEFAULT_RECORDINGS_PATH),
                            event_path_filter("/var/lib/motion"),
                        )
                    )
                    for batch in _oldest_event_batches(primary_events):
                        for oldest in batch:
                            if usage.free >= target_free_bytes:
                                break

                            path = translate_path(oldest.file_path)
                            try:
                                if os.stat(path).st_dev != os.stat("/data").st_dev:
                                    continue
                            except OSError:
                                continue

                            if delete_event_media(oldest, db, reason="Emergency Disk Space"):
                                usage = shutil.disk_usage("/data")

                        db.commit()
                        if usage.free >= target_free_bytes:
                            break
            except Exception as disk_e:
                logger.error(f"Error checking disk usage: {disk_e}")

            # Priority 1: Enforce Per-Camera Quotas
            cameras = db.query(models.Camera).all()

            # Pre-calculate sizes for all cameras in an O(1) query to avoid N+1 issues
            sizes_query = db.query(
                models.Event.camera_id,
                models.Event.type,
                func.sum(models.Event.file_size)
            ).group_by(models.Event.camera_id, models.Event.type).all()

            movies_sizes = {}
            pics_sizes = {}
            for cam_id, event_type, total_size in sizes_query:
                if event_type == "video":
                    movies_sizes[cam_id] = total_size or 0
                elif event_type == "snapshot":
                    pics_sizes[cam_id] = total_size or 0

            for camera in cameras:
                # Quota enforcement (always runs)
                cleanup_camera(
                    db,
                    camera,
                    media_type=None,
                    skip_time_retention=quota_only,
                    precalc_movies_size=movies_sizes.get(camera.id, 0),
                    precalc_pics_size=pics_sizes.get(camera.id, 0)
                )

            # Priority 2: Enforce Profile-level Limits
            profiles = db.query(models.StorageProfile).all()
            for profile in profiles:
                cleanup_profile(db, profile)

            # Priority 3: Enforce Global Storage Limit
            max_global_str = get_setting(db, "max_global_storage_gb")
            max_global_gb = float(max_global_str) if max_global_str else 0

            if max_global_gb > 0:
                # Use DB-based metric to match UI "App Quota"
                vibe_used_bytes = (
                    db.query(func.sum(models.Event.file_size)).scalar() or 0
                )
                current_used_gb = vibe_used_bytes / (1024**3)

                if current_used_gb > max_global_gb:
                    logger.info(
                        f"Global storage limit exceeded (App Quota): {current_used_gb:.2f}GB > {max_global_gb:.2f}GB. Cleaning up..."
                    )
                    _delete_events(
                        db,
                        db.query(models.Event),
                        "Global Quota",
                        bytes_to_free=vibe_used_bytes - max_global_gb * 0.95 * (1024**3),
                        max_batches=500,
                    )
            # Priority 4: Cleanup Temp Files (Only on full run)
            if not quota_only:
                cleanup_temp_files()

        except Exception as e:
            logger.error(f"Error during cleanup: {e}")


def cleanup_sftp_cache():
    cache_dir = "/data/cache/sftp"
    if not os.path.exists(cache_dir):
        return
    now = time.time()
    count = 0
    size = 0
    try:
        for f in os.listdir(cache_dir):
            fp = os.path.join(cache_dir, f)
            if os.path.isfile(fp):
                # 1 hour expiration (3600 seconds)
                if now - os.path.getatime(fp) > 3600:
                    size += os.path.getsize(fp)
                    os.remove(fp)
                    count += 1
        if count > 0:
            logger.info(f"Cleaned up {count} expired SFTP cache files ({size / 1024 / 1024:.1f} MB)")
    except Exception as e:
        logger.error(f"Error cleaning SFTP cache: {e}")

def storage_monitor_loop():
    """Background loop to run cleanup and archival periodically"""
    last_full_cleanup_run = 0
    last_archival_run = 0

    while True:
        try:
            cleanup_sftp_cache()
            
            now = time.time()
            with database.get_db_ctx() as db:
                cleanup_enabled = get_setting(db, "cleanup_enabled") == "true"
                interval_str = get_setting(db, "cleanup_interval_hours")
                cleanup_interval_hours = float(interval_str) if interval_str else 24.0
                
                archival_enabled = _is_archival_enabled(db)
                archival_interval_str = get_setting(db, "archival_interval_hours")
                archival_interval_hours = float(archival_interval_str) if archival_interval_str else 24.0

            # 1. Handle Archival
            if archival_enabled:
                if now - last_archival_run > (archival_interval_hours * 3600):
                    logger.info(
                        f"Triggering scheduled storage ARCHIVAL (Interval: {archival_interval_hours}h)"
                    )
                    with database.get_db_ctx() as db:
                        archival_completed = run_archival(db)
                    if archival_completed:
                        last_archival_run = now
                    else:
                        logger.warning("Archival incomplete; retrying on the next storage monitor check.")
            else:
                logger.debug("Automatic storage archival is DISABLED.")

            # 2. Handle Cleanup
            if cleanup_enabled:
                if now - last_full_cleanup_run > (cleanup_interval_hours * 3600):
                    logger.info(
                        f"Triggering scheduled FULL storage cleanup (Interval: {cleanup_interval_hours}h)"
                    )
                    run_cleanup(quota_only=False)
                    last_full_cleanup_run = now
                else:
                    # Quick quota check every 10 minutes
                    run_cleanup(quota_only=True)
            else:
                logger.debug("Automatic storage cleanup is DISABLED.")

            # Wait 10 minutes between checks
            time.sleep(600)
        except Exception as e:
            logger.error(f"Error in storage monitor loop: {e}")
            time.sleep(300)  # Wait 5 mins on error


def delete_camera_media(camera_id: int):
    """Delete all media files on disk for a specific camera"""
    try:
        with database.get_db_ctx() as db:
            camera = (
                db.query(models.Camera).filter(models.Camera.id == camera_id).first()
            )
            if not camera:
                # If camera already deleted from DB, we try the default path as fallback
                camera_dir = f"/data/Camera{camera_id}"
                if not os.path.exists(camera_dir):
                    camera_dir = f"/data/{camera_id}"
            else:
                storage_prefix = (
                    camera.storage_profile.path
                    if camera.storage_profile
                    else "/var/lib/vibe/recordings"
                )
                camera_dir = translate_path(
                    os.path.join(storage_prefix, str(camera_id))
                )

        if os.path.exists(camera_dir):
            shutil.rmtree(camera_dir, ignore_errors=True)
            logger.info(f"Deleted media directory for camera {camera_id}: {camera_dir}")
        else:
            logger.warning(
                f"Media directory for camera {camera_id} not found: {camera_dir}"
            )
        return True
    except Exception as e:
        logger.error(f"Error deleting media for camera {camera_id}: {e}")
        return False


def start_scheduler():
    t = threading.Thread(
        target=storage_monitor_loop, daemon=True, name="StorageCleanupThread"
    )
    t.start()
