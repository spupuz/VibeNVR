import time
import threading
import os
import logging
from datetime import datetime
from collections import deque
import cv2
import numpy as np

from utils import mask_url
from stream_reader import StreamReader
from motion_detector import MotionDetector
from recording_manager import RecordingManager
from mask_handler import parse_polygons, apply_masks
from overlay_handler import draw_overlay
from ai_detector import AIDetector
from schedule_utils import is_schedule_active

logger = logging.getLogger(__name__)


def encoded_prebuffer_seconds(config):
    """Convert Captured Before frame count to seconds within the existing packet cap."""
    framerate = max(1, config.get('framerate') or 15)
    return min(10.0, max(0, (config.get('pre_capture') or 0) / framerate))


class CameraThread(threading.Thread):
    def __init__(self, camera_id, config, manager=None, event_callback=None):
        super().__init__(name=f"CameraThread-{camera_id}")
        self.camera_id = camera_id
        self.config = config
        self.manager = manager
        self.event_callback = event_callback
        self.running = False
        
        # Modular Components
        sub_url = self.config.get('sub_rtsp_url')
        main_url = self.config['rtsp_url']
        is_passthrough = self.config.get('movie_passthrough', False)
        
        # CPU Optimization: If Passthrough is enabled, we don't need to decode the High-Res stream in Python.
        # We can route the Sub-Stream to the engine for AI/Motion, but KEEP the main stream as the primary reader
        # for RecordingManager and WebSockets (with decode_video=False to save CPU).
        if sub_url and isinstance(sub_url, str) and sub_url.strip() and is_passthrough:
            primary_url = main_url
            primary_transport = self.config.get('rtsp_transport', 'tcp')
            secondary_url = sub_url
            self._decode_primary = False
            logger.info(f"Camera {self.config.get('name', str(camera_id))} (ID: {self.camera_id}): Using Sub-Stream for Engine Processing (Passthrough active, skipping Main Stream decode)")
        else:
            primary_url = main_url
            primary_transport = self.config.get('rtsp_transport', 'tcp')
            secondary_url = sub_url
            self._decode_primary = True

        self.stream_reader = StreamReader(
            self.camera_id, 
            primary_url, 
            self.config.get('name', str(camera_id)), 
            event_callback=self.event_callback,
            rtsp_transport=primary_transport,
            decode_video=self._decode_primary
        )
        self.stream_reader.pre_buffer_duration = encoded_prebuffer_seconds(self.config)

        self.sub_stream_reader = None
        if secondary_url and isinstance(secondary_url, str) and secondary_url.strip():
            logger.info(f"Camera {self.camera_id}: Initializing Sub-Stream Reader")
            self.sub_stream_reader = StreamReader(
                f"{self.camera_id}_sub", 
                secondary_url, 
                f"{self.config.get('name', str(camera_id))} (Sub)", 
                event_callback=self.event_callback,
                rtsp_transport=self.config.get('sub_rtsp_transport', 'tcp')
            )
        self.motion_detector = MotionDetector(self.camera_id, self.config.get('name', str(camera_id)), self.config)
        self.continuous_recorder = RecordingManager(self.camera_id, self.config.get('name', str(camera_id)), self.config, stream_reader=self.stream_reader)
        self.motion_recorder = RecordingManager(self.camera_id, self.config.get('name', str(camera_id)), self.config, stream_reader=self.stream_reader)
        self.ai_detector = AIDetector(self.camera_id, self.config)
        
        # Buffered results for UI
        self.latest_frame_jpeg = None
        self.latest_raw_frame_jpeg = None
        self.last_frame_update_time = 0.0
        self.last_external_motion_time = 0.0
        self.last_external_motion_source = "none"
        self.external_motion_active = False
        self.external_motion_seen = 0.0
        self.external_motion_labels = set()
        self.external_event_metadata = {}
        self.last_reported_external_labels = set()
        self.latest_ai_results = []
        self.last_ai_update_time = 0.0
        self._sw_recording_started_at = 0.0  # Tracks SW encode start for libx264 startup skip
        self.lock = threading.Lock()
        self.last_motion_on_webhook_time = 0.0  # Track last motion_on webhook to refresh UI badge
        
        # Shared processing state
        self.pre_buffer_counter = 0
        self.recording_start_time = 0.0
        self.fps = 0
        self.frame_count = 0
        self.last_fps_time = time.time()
        self.live_view_counter = 0
        self.last_processed_read_time = 0
        
        self.height = 0
        self.width = 0
        self.pre_buffer = deque(maxlen=self.config.get('pre_capture', 0) or 1)
        self.last_health_report_status = "STARTING"
        self.last_health_check_time = 0.0
        
        # Privacy & Motion Masks
        self.privacy_polygons = []
        self.motion_polygons = []
        self._update_masks()

    def _update_masks(self):
        self.privacy_polygons = parse_polygons(self.config.get('privacy_masks'), self.config.get('name'))
        self.motion_polygons = parse_polygons(self.config.get('motion_masks'), self.config.get('name'))
        if self.privacy_polygons and self.config.get('movie_passthrough'):
            logger.warning(f"Camera {self.config.get('name')}: Disabling passthrough (Privacy Masks Active)")
            self.config['movie_passthrough'] = False

    def _mask_url(self, text):
        """Compatibility wrapper for mask_url utility"""
        return mask_url(text)

    @property
    def motion_detected(self):
        return self.motion_detector.motion_detected

    @property
    def is_recording(self):
        return self.continuous_recorder.is_recording or self.motion_recorder.is_recording

    @property
    def passthrough_active(self):
        return self.continuous_recorder.passthrough_active or self.motion_recorder.passthrough_active

    def get_health(self):
        return self.stream_reader.get_health()

    def _stream_health_watchdog(self):
        """Detect + recover silently-stalled stream readers.

        A reader only self-reconnects on a decode *exception*. A valid-but-
        undecodable stream (e.g. an SPS/PPS mismatch from a flaky proxy or a
        lossy VPN link) keeps connected=True while decode yields no frames and
        no exception fires — latest_frame freezes forever, the camera silently
        stops feeding AI/motion, and only a full engine restart clears it. We
        catch that here: a connected reader whose last decoded frame is older
        than STALL_SECS is forced to reconnect. Each check also logs a state
        snapshot so a stall vs a reconnect-loop can be told apart from logs.
        """
        STALL_SECS = 30.0
        now = time.time()
        for tag, r in (("primary", self.stream_reader), ("sub", self.sub_stream_reader)):
            if r is None:
                continue
            lrt = getattr(r, 'last_read_time', 0) or 0
            ct = getattr(r, 'connection_time', 0) or 0
            age = now - lrt if lrt else -1
            conn_age = now - ct if ct else -1
            if r.connected and lrt and age > 10:
                logger.warning(
                    f"[STREAM-WD] Cam {self.camera_id} {tag}: health={r.health_status} "
                    f"connected={r.connected} frame_age={age:.1f}s conn_age={conn_age:.1f}s "
                    f"fails={getattr(r, 'consecutive_failures', '?')}"
                )
            if r.connected and lrt and age > STALL_SECS:
                logger.error(
                    f"[STREAM-WD] Cam {self.camera_id} {tag}: STALLED {age:.1f}s with no decoded "
                    f"frame while connected — forcing reconnect"
                )
                try:
                    r.force_reconnect()
                except Exception as e:
                    logger.error(f"[STREAM-WD] Cam {self.camera_id} {tag}: force_reconnect failed: {e}")

    def run(self):
        self.running = True
        logger.info(f"Camera {self.config.get('name')} (ID: {self.camera_id}): Starting loop")
        self.stream_reader.start()
        if self.sub_stream_reader:
            self.sub_stream_reader.start()
        
        last_heartbeat_time = 0.0
        while self.running:
            loop_start_time = time.time()
            try:
                # Diagnostic heartbeat every 5 seconds
                if time.time() - last_heartbeat_time > 5.0:
                    last_heartbeat_time = time.time()
                    age = time.time() - self.stream_reader.last_read_time if self.stream_reader.last_read_time else -1
                    logger.debug(f"[HB] Cam {self.camera_id}: health={self.stream_reader.health_status}, recording={self.is_recording}, frame_age={age:.1f}s")
                    self._stream_health_watchdog()  # recover + diagnose silently-stalled readers

                # Segment Rotation Check (Decoupled from frame decode)
                if self.continuous_recorder.check_segment_rotation(lambda: self.continuous_recorder.stop_recording(self.event_callback, self.width, self.height)):
                    mode = self.config.get('recording_mode', 'Off')
                    if mode in ['Always', 'Continuous']:
                        self.continuous_recorder.start_recording(self.width, self.height, None, self.event_callback, reason="Continuous")
                        
                if self.motion_recorder.check_segment_rotation(lambda: self.motion_recorder.stop_recording(self.event_callback, self.width, self.height)):
                    mode = self.config.get('recording_mode', 'Off')
                    post_cap = self.config.get('post_capture', 5)
                    motion_active = (time.time() - self.motion_detector.last_motion_time) < post_cap
                    if mode in ['Always', 'Continuous', 'Motion Triggered'] and motion_active:
                        trigger_source = self.last_external_motion_source if motion_active else None
                        self.motion_recorder.start_recording(self.width, self.height, None, self.event_callback, reason="Motion", trigger_source=trigger_source)

                if not self._decode_primary and self.sub_stream_reader:
                    frame, read_time = self.sub_stream_reader.get_latest()
                else:
                    frame, read_time = self.stream_reader.get_latest()
                    
                if frame is None or read_time == self.last_processed_read_time:
                    time.sleep(0.01)
                    continue
                
                self.last_processed_read_time = read_time
                frame = frame.copy()
                
                # Pre-processing (Resize/Rotate)
                target_w, target_h = self.config.get('width'), self.config.get('height')
                if target_w and target_h and (frame.shape[1] != target_w or frame.shape[0] != target_h):
                    frame = cv2.resize(frame, (target_w, target_h))

                rotation = self.config.get('rotation', 0)
                if rotation == 90: frame = cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
                elif rotation == 180: frame = cv2.rotate(frame, cv2.ROTATE_180)
                elif rotation == 270: frame = cv2.rotate(frame, cv2.ROTATE_90_COUNTERCLOCKWISE)

                self.height, self.width = frame.shape[:2]
                self.live_view_counter += 1
                lv_throttle = max(1, self.config.get('opt_live_view_fps_throttle', 2))
                
                # Update Raw frames for UI Mask Editor
                if self.live_view_counter % lv_throttle == 0:
                    self._update_ui_frame(frame, is_raw=True)

                # Masking -> Motion -> Overlay
                apply_masks(frame, self.privacy_polygons, alpha=1.0, color=(0, 0, 0), camera_name=self.config.get('name'))
                
                detect_engine = self.config.get('detect_engine', 'OpenCV')
                
                # Fallback to OpenCV if AI is disabled globally but camera is set to AI.
                # Gate on the AIDetector singleton's own enabled flag, NOT
                # manager.global_config['ai_enabled']. The latter silently drifts to False
                # (a manager reinit resets global_config to {}, or a config sync lands
                # before the ai_enabled key is set) while the detector stays loaded and
                # enabled — which makes EVERY camera fall back to OpenCV motion and
                # silently kills AI detection system-wide until an engine restart. The
                # detector flag is the single source of truth and survives those resets.
                ai_on = getattr(self.ai_detector, 'enabled', False) or self.manager.global_config.get('ai_enabled', False)
                if detect_engine == 'AI' and not ai_on:
                    detect_engine = 'OpenCV'
                    
                # AI Inference Logic
                ai_results = []
                external_results = []
                motion_active = False

                if not is_schedule_active(self.config):
                    if self.motion_detector.motion_detected:
                        self.motion_detector.motion_detected = False
                        self.latest_ai_results = []
                        logger.info(f"Camera {self.config.get('name')} (ID: {self.camera_id}): Motion END (outside working schedule)")
                        if self.event_callback:
                            self.event_callback(self.camera_id, 'motion_end')
                elif detect_engine == 'AI':
                    ai_throttle = max(1, self.config.get('opt_motion_fps_throttle', 3))
                    
                    if self.live_view_counter % ai_throttle == 0:
                        ai_detect_frame = frame
                        if self.sub_stream_reader:
                            sf, _ = self.sub_stream_reader.get_latest()
                            if sf is not None:
                                ai_detect_frame = sf

                        # Delay first AI detection after stream connection (PyAV I-frame burst)
                        conn_time = getattr(self.stream_reader, 'connection_time', 0)
                        
                        # Skip AI during libx264 startup burst (first 20s after non-passthrough recording begins).
                        # The first recording also runs the VAAPI probe (subprocess.run, up to 3s) before
                        # FFmpeg even starts, so the effective libx264 startup window is 3s + ~2s burst = 5s.
                        # A 20s skip gives a safe margin regardless of probe delay or system load.
                        sw_recording_skip = (
                            ( (self.continuous_recorder.is_recording and not self.continuous_recorder.passthrough_active) or 
                              (self.motion_recorder.is_recording and not self.motion_recorder.passthrough_active) ) and
                            (time.time() - self._sw_recording_started_at) < 20.0
                        )
                        
                        if self.stream_reader.connected and (time.time() - conn_time) < 5.0:
                            raw_ai_results = []
                        elif sw_recording_skip:
                            raw_ai_results = getattr(self, 'latest_ai_results', [])  # Freeze AI results to keep UI active
                        else:
                            raw_ai_results = self.ai_detector.detect(ai_detect_frame, camera_id=self.camera_id, config=self.config)
                            
                        # Filter results by motion zones (Exclusion zones)
                        ai_results = self._filter_ai_results_by_zones(raw_ai_results)
                        
                        if ai_results:
                            self.latest_ai_results = ai_results
                            self.last_ai_update_time = time.time()
                            self.last_external_motion_time = self.last_ai_update_time
                            self.motion_detector.last_motion_time = self.last_ai_update_time  # Ensure motion state persists
                            hw_label = f"{self.ai_detector.hardware.upper()} - {self.ai_detector.model_type}"
                            self.last_external_motion_source = f"AI Engine [{hw_label}]"
                            # Sync with motion detector so handle_recording knows it's active
                            if not self.motion_detector.motion_detected:
                                self.motion_detector.motion_detected = True
                                
                                # Log specifically what the AI found
                                detected_items = ", ".join([f"{r.get('label')} ({r.get('confidence', 0)*100:.0f}%)" for r in ai_results])
                                logger.info(f"[AI DETECT] Camera {self.config.get('name')} (ID: {self.camera_id}): Motion START. Found: {detected_items}")
                                
                                # Honor "Motion Triggered" picture mode the same way the
                                # OpenCV path does (motion_detector.py): save a permanent
                                # snapshot with the AI boxes drawn on it. Otherwise keep
                                # the temporary snapshot used only for notifications.
                                if self.config.get('picture_recording_mode', 'Manual') == 'Motion Triggered':
                                    snap_frame = frame.copy()
                                    self._draw_ai_boxes(snap_frame, ai_results)
                                    snap_path = self.save_snapshot(snap_frame, is_temp=False, reason="Motion")
                                else:
                                    snap_path = self.save_snapshot(frame, is_temp=True)
                                if self.event_callback:
                                    self.event_callback(self.camera_id, 'motion_start', {
                                        'source': f'AI Engine [{hw_label}]', 
                                        'file_path': snap_path,
                                        'ai_metadata': ai_results
                                    })
                                self.last_motion_on_webhook_time = time.time()
                            else:
                                # Motion was already detected: re-send motion_on webhook every 20s
                                # to keep the live motion badge alive in the UI (LIVE_MOTION TTL is 60s)
                                if time.time() - self.last_motion_on_webhook_time > 20:
                                    if self.event_callback:
                                        self.event_callback(self.camera_id, 'motion_on', {
                                            'source': f'AI Engine [{hw_label}]',
                                            'ai_metadata': ai_results
                                        })
                                    self.last_motion_on_webhook_time = time.time()
                            
                            self.motion_detector.last_motion_time = self.last_external_motion_time
                            
                            # Broadcast AI metadata to WebCodecs clients
                            self.stream_reader.broadcast_metadata(ai_results)
                        elif raw_ai_results:
                            logger.debug(f"Camera {self.config.get('name')} (ID: {self.camera_id}): AI inference ignored (object inside mask/exclusion zone)")
                            self.latest_ai_results = []
                    
                    # Persistence: reuse latest AI results while motion is still considered active.
                    # - If motion_detected=True: keep the box visible for up to motion_gap seconds
                    #   (capped at 10s) so the tracking box doesn't flicker between AI inference frames.
                    # - Otherwise (motion already ended or never started): only persist for 1s to
                    #   avoid showing stale ghost boxes on a still scene.
                    if not ai_results and self.latest_ai_results:
                        motion_gap = self.config.get('motion_gap', 10)
                        persist_window = min(motion_gap, 10.0) if self.motion_detector.motion_detected else 1.0
                        if (time.time() - self.last_ai_update_time) < persist_window:
                            ai_results = self.latest_ai_results
                            # FIX: Ensure motion state persists during the AI persistence window
                            self.motion_detector.last_motion_time = time.time()
                    
                    # Handle Motion End for AI
                    motion_gap = self.config.get('motion_gap', 10)
                    if self.motion_detector.motion_detected and (time.time() - self.motion_detector.last_motion_time > motion_gap):
                        self.motion_detector.motion_detected = False
                        hw_label = f"{self.ai_detector.hardware.upper()} - {self.ai_detector.model_type}"
                        logger.info(f"Camera {self.config.get('name')} (ID: {self.camera_id}): Motion END (AI Engine [{hw_label}])")
                        if self.event_callback:
                            self.event_callback(self.camera_id, 'motion_end')

                    # Persist motion state based on last_motion_time
                    post_motion_delay = self.config.get('post_capture', 5)
                    motion_active = (time.time() - self.motion_detector.last_motion_time) < post_motion_delay
                else:
                    # OpenCV or ONVIF Mode: Run motion detector first
                    with self.lock:
                        event_timeout = 30
                        if self.config.get('event_provider') == 'hikvision_isapi':
                            event_timeout = max(1, self.config.get('motion_gap', 10))
                        if self.external_motion_active and time.monotonic() - self.external_motion_seen > event_timeout:
                            self.external_motion_active = False
                        external_active = self.external_motion_active
                        external_labels = list(self.external_motion_labels) if external_active else []
                    external_results = [{'label': label} for label in external_labels]
                    if external_active:
                        self._report_external_labels(external_labels)
                    motion_active = self.motion_detector.detect(
                        frame, self.event_callback, self.save_snapshot, 
                        self.privacy_polygons, self.motion_polygons, apply_masks,
                        external_motion_time=self.last_external_motion_time,
                        source=self.last_external_motion_source,
                        external_active=external_active,
                        external_labels=external_results
                    )
                    
                    # AI as a filter is no longer supported per user request.
                    # AI only runs if detect_engine == 'AI'.
                    pass
                
                # Draw specific AI boxes ONLY if AI is the primary engine or explicitly active
                if detect_engine == 'AI' and ai_results:
                    self._draw_ai_boxes(frame, ai_results)
                
                draw_overlay(frame, self.config)
                
                # Recording Management
                mode = self.config.get('recording_mode', 'Off')
                trigger_source = self.last_external_motion_source if motion_active else None
                
                # Continuous Recorder
                should_record_cont = mode in ['Always', 'Continuous']
                self.continuous_recorder.handle_recording(
                    frame, motion_active, self.motion_detector.last_motion_time, 
                    lambda: self.continuous_recorder.stop_recording(self.event_callback, self.width, self.height),
                    trigger_source=trigger_source, ai_results=ai_results, pre_buffer_frames=None,
                    override_should_record=should_record_cont, override_reason="Continuous"
                )
                
                # Motion Recorder
                should_record_motion = motion_active and mode in ['Always', 'Continuous', 'Motion Triggered']
                pre_buf = list(self.pre_buffer) if not self.config.get('movie_passthrough', False) else None
                res = self.motion_recorder.handle_recording(
                    frame, motion_active, self.motion_detector.last_motion_time, 
                    lambda: self.motion_recorder.stop_recording(self.event_callback, self.width, self.height),
                    trigger_source=trigger_source, ai_results=external_results if detect_engine == 'ONVIF Edge' else ai_results,
                    provider_metadata=self.external_event_metadata if detect_engine == 'ONVIF Edge' else None, pre_buffer_frames=pre_buf,
                    override_should_record=should_record_motion, override_reason="Motion"
                )
                if res == "STARTED":
                    self.pre_buffer.clear()
                
                # Detect transition into a NEW SW recording (even during back-to-back file splits)
                new_recording_start_cont = getattr(self.continuous_recorder, 'recording_start_time', 0)
                new_recording_start_mot = getattr(self.motion_recorder, 'recording_start_time', 0)
                
                if (new_recording_start_cont != getattr(self, '_last_recording_start_cont', 0) and self.continuous_recorder.is_recording and not self.continuous_recorder.passthrough_active) or \
                   (new_recording_start_mot != getattr(self, '_last_recording_start_mot', 0) and self.motion_recorder.is_recording and not self.motion_recorder.passthrough_active):
                    self._sw_recording_started_at = time.time()
                    self._last_recording_start_cont = new_recording_start_cont
                    self._last_recording_start_mot = new_recording_start_mot
                    logger.info("[RECORD] SW encoding started — pausing TPU invoke() for 20s to allow libx264 startup burst to settle")
                
                # Pre-capture buffer (Only if passthrough is disabled, as passthrough doesn't support pre-capture)
                if not self.config.get('movie_passthrough', False):
                    self._update_pre_buffer(frame)
                else:
                    if len(self.pre_buffer) > 0:
                        self.pre_buffer.clear()

                # Update Processed frames for UI Live View
                if self.live_view_counter % lv_throttle == 0:
                    self._update_ui_frame(frame, ai_results=ai_results if detect_engine == 'AI' else None)
                    # Sync health
                    if self.stream_reader.health_status != "CONNECTED":
                        with self.stream_reader.lock: self.stream_reader.health_status = "CONNECTED"
                
                # Metrics & Health
                self._update_metrics(loop_start_time)
                self._check_health()

            except Exception as e:
                logger.error(f"Loop error for {self.camera_id}: {e}")
                time.sleep(1)
                
        self.stream_reader.stop()
        self.stream_reader.join(timeout=1.0)
        if self.sub_stream_reader:
            self.sub_stream_reader.stop()
            self.sub_stream_reader.join(timeout=1.0)
        self.stop_recording()
        logger.info(f"Camera {self.config.get('name')} (ID: {self.camera_id}): Stopped")

    def _update_ui_frame(self, frame, is_raw=False, ai_results=None):
        try:
            target_frame = frame
            is_sub_stream = False
            # Use Sub-Stream frame for the non-raw UI grid if available
            if not is_raw and self.sub_stream_reader:
                sub_frame, _ = self.sub_stream_reader.get_latest()
                if sub_frame is not None:
                    target_frame = sub_frame.copy()
                    is_sub_stream = True

            lv_max_h = self.config.get('opt_live_view_height_limit', 720)
            if target_frame.shape[0] > lv_max_h:
                scale = lv_max_h / target_frame.shape[0]
                target_frame = cv2.resize(target_frame, (int(target_frame.shape[1] * scale), lv_max_h), interpolation=cv2.INTER_NEAREST)
                
            # Draw AI boxes on the final UI frame ONLY if we used a fresh sub-stream frame
            # (If we used 'frame', the boxes are already drawn on it in the main loop)
            if ai_results and is_sub_stream:
                self._draw_ai_boxes(target_frame, ai_results)

            lv_qual = self.config.get('opt_live_view_quality', 60)
            ret, jpeg = cv2.imencode('.jpg', target_frame, [int(cv2.IMWRITE_JPEG_QUALITY), lv_qual])
            if ret:
                with self.lock:
                    if is_raw: self.latest_raw_frame_jpeg = jpeg.tobytes()
                    else:
                        self.latest_frame_jpeg = jpeg.tobytes()
                        self.last_frame_update_time = time.time()
        except Exception as e:
            logger.error(f"UI Frame error: {e}")

    def _update_pre_buffer(self, frame):
        pre_cap_count = self.config.get('pre_capture', 0)
        throttle = max(1, int(self.config.get('opt_pre_capture_fps_throttle', 1)))
        
        effective_maxlen = pre_cap_count // throttle if pre_cap_count > 0 else 0
        if effective_maxlen > 0:
            if self.pre_buffer.maxlen != effective_maxlen:
                self.pre_buffer = deque(self.pre_buffer, maxlen=effective_maxlen)
            
            self.pre_buffer_counter += 1
            if self.pre_buffer_counter % throttle == 0:
                # Store a copy to avoid issues if the original is modified in-place by overlays
                self.pre_buffer.append(frame.copy())

    def _update_metrics(self, loop_start_time):
        self.frame_count += 1
        if time.time() - self.last_fps_time >= 1.0:
            self.fps = self.frame_count
            self.frame_count = 0
            self.last_fps_time = time.time()
        
        target_fps = self.config.get('framerate', 30)
        if target_fps > 0:
            elapsed = time.time() - loop_start_time
            target_time = 1.0 / target_fps
            if elapsed < target_time: time.sleep(target_time - elapsed)

    def _check_health(self):
        if time.time() - self.last_health_check_time > 60.0:
            self.last_health_check_time = time.time()
            current_health = self.stream_reader.get_health()
            if current_health != self.last_health_report_status:
                self.last_health_report_status = current_health
                logger.info(f"Camera {self.config.get('name')}: Health -> {current_health}")
                # Health event logic could be moved to its own service, but keeping here for now as it's thin
                event_map = {
                    "UNAUTHORIZED": ("🚫 Camera Auth Failure", "Wrong Password"),
                    "UNREACHABLE": ("📡 Camera Offline", "Unreachable"),
                    "CONNECTED": ("✅ Camera Online", "Connection restored")
                }
                if current_health in event_map:
                    title, msg = event_map[current_health]
                    if self.event_callback:
                        self.event_callback(self.camera_id, 'health_status_changed', {
                            "title": title,
                            "message": msg,
                            "status": current_health,
                            "new_status": current_health
                        })

    def stop_recording(self):
        self.continuous_recorder.stop_recording(self.event_callback, self.width, self.height)
        self.motion_recorder.stop_recording(self.event_callback, self.width, self.height)

    def _report_external_labels(self, labels):
        current = set(labels)
        if current == self.last_reported_external_labels:
            return
        self.last_reported_external_labels = current
        if self.motion_detector.motion_detected and current and self.event_callback:
            self.event_callback(self.camera_id, 'motion_on', {
                'source': self.last_external_motion_source,
                'ai_metadata': [{'label': label} for label in sorted(current)]
            })

    def trigger_external_event(self, event_type: str, source: str = "onvif", state: str = "active", labels=None, metadata=None):
        """Inject an event from outside (e.g., local sensor, ONVIF PullPoint)"""
        if event_type != 'motion' or self.config.get('event_provider') != source:
            return False
        with self.lock:
            if state == 'inactive':
                self.external_motion_active = False
                self.external_motion_labels.clear()
            else:
                if not self.external_motion_active:
                    self.external_motion_labels.clear()
                    if not self.motion_detector.motion_detected:
                        self.last_reported_external_labels.clear()
                    self.external_event_metadata = {}
                self.external_motion_active = True
                self.external_motion_seen = time.monotonic()
                self.last_external_motion_time = time.time()
                self.last_external_motion_source = source
                self.external_motion_labels.update(labels or [])
                self.external_event_metadata.update(metadata or {})
        return True
            
    def _draw_single_box(self, frame, res):
        """Helper to draw a single AI detection box and label"""
        try:
            label = res.get('label', 'unknown')
            conf = res.get('confidence', 0.0)
            box = res.get('box', [0, 0, 0, 0]) # [x1, y1, x2, y2]

            # Colors for different classes (BGR)
            color = (0, 255, 0) # Default Green
            if label in ['person']: color = (0, 255, 0) # Green for people
            elif label in ['vehicle', 'car', 'bus', 'truck']: color = (255, 0, 0) # Blue for vehicles
            elif label in ['dog', 'cat', 'bird']: color = (0, 165, 255) # Orange for animals

            # Draw Box
            ymin, xmin, ymax, xmax = box
            h, w = frame.shape[:2]
            x1 = int(xmin * w)
            y1 = int(ymin * h)
            x2 = int(xmax * w)
            y2 = int(ymax * h)

            # Dynamically scale font and thickness strictly based on frame width
            # so that boxes look identical across different camera resolutions in the UI
            font_scale = max(0.4, w / 1000.0)
            thickness = max(1, int(w / 600))

            cv2.rectangle(frame, (x1, y1), (x2, y2), color, thickness)

            # Draw Label
            text = f"{label.capitalize()} {int(conf * 100)}%"

            (tw, th), baseline = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thickness)

            # Background rectangle for the text (with padding)
            padding = 5
            rect_x1 = x1
            rect_y1 = y1 - th - (padding * 2)
            rect_x2 = x1 + tw + (padding * 2)
            rect_y2 = y1

            # Ensure label box doesn't go off-screen at the top
            if rect_y1 < 0:
                rect_y1 = y1
                rect_y2 = y1 + th + (padding * 2)

            cv2.rectangle(frame, (rect_x1, rect_y1), (rect_x2, rect_y2), color, -1)

            # Text Color: Black (0,0,0) for better contrast on bright colors
            text_color = (0, 0, 0)

            # Draw text
            text_x = rect_x1 + padding
            text_y = rect_y1 + th + padding if rect_y1 == y1 else y1 - padding

            cv2.putText(frame, text, (text_x, text_y), cv2.FONT_HERSHEY_SIMPLEX, font_scale, text_color, thickness)
        except Exception as e:
            logger.error(f"Error drawing AI box: {e}")

    def _draw_ai_boxes(self, frame, results):
        """Draw AI detection boxes and labels on the frame"""
        for res in results:
            self._draw_single_box(frame, res)

    def _filter_ai_results_by_zones(self, results):
        """
        Filters AI results based on motion zones (exclusion polygons).
        An object is ignored if its center point falls inside an exclusion zone.
        """
        if not results:
            return []
        if not self.motion_polygons:
            return results
            
        filtered = []
        for res in results:
            ymin, xmin, ymax, xmax = res.get('box', [0, 0, 0, 0])
            # Center point of the box (normalized)
            cx = (xmin + xmax) / 2
            cy = (ymin + ymax) / 2
            
            # Convert to absolute pixel coordinates relative to the original stream resolution
            abs_cx = int(cx * self.width)
            abs_cy = int(cy * self.height)
            
            # ⚡ Bolt: Pre-calculate scalar for scaling normalized numpy arrays
            wh_scalar = np.array([self.width, self.height], dtype=np.float32)

            is_excluded = False
            for poly in self.motion_polygons:
                # ⚡ Bolt: Use vectorized array multiplication instead of reshaping repeatedly
                poly_np = (poly * wh_scalar).astype(np.int32).reshape((-1, 1, 2))
                
                if cv2.pointPolygonTest(poly_np, (abs_cx, abs_cy), False) >= 0:
                    is_excluded = True
                    break
            
            if not is_excluded:
                filtered.append(res)
            else:
                logger.debug(f"[AI-ZONE] Filtered out {res.get('label')} at ({abs_cx}, {abs_cy}) - Inside exclusion zone")
                
        return filtered

    def _reconfigure_routing(self, old_passthrough, old_rtsp_url, old_sub_rtsp_url):
        # Check if routing needs reconfiguration
        new_passthrough = self.config.get('movie_passthrough', False)
        new_rtsp_url = self.config.get('rtsp_url')
        new_sub_rtsp_url = self.config.get('sub_rtsp_url')
        
        needs_reader_reconfig = (old_passthrough != new_passthrough) or (old_rtsp_url != new_rtsp_url) or (old_sub_rtsp_url != new_sub_rtsp_url)
        
        if needs_reader_reconfig:
            logger.info(f"Camera {self.camera_id}: Routing changed, reconfiguring stream readers")
            
            primary_url = new_rtsp_url
            secondary_url = new_sub_rtsp_url
            
            if new_sub_rtsp_url and isinstance(new_sub_rtsp_url, str) and new_sub_rtsp_url.strip() and new_passthrough:
                self._decode_primary = False
                logger.info(f"Camera {self.config.get('name', str(self.camera_id))} (ID: {self.camera_id}): Using Sub-Stream for Engine Processing (Passthrough active, skipping Main Stream decode)")
            else:
                self._decode_primary = True
                
            self.stream_reader.decode_video = self._decode_primary
            self.stream_reader.update_url(primary_url)
            
            if secondary_url and isinstance(secondary_url, str) and secondary_url.strip():
                if self.sub_stream_reader:
                    self.sub_stream_reader.update_url(secondary_url)
                else:
                    self.sub_stream_reader = StreamReader(
                        f"{self.camera_id}_sub", 
                        secondary_url, 
                        f"{self.config.get('name', str(self.camera_id))} (Sub)", 
                        event_callback=self.event_callback,
                        rtsp_transport=self.config.get('sub_rtsp_transport', 'tcp')
                    )
                    self.sub_stream_reader.start()
            else:
                if self.sub_stream_reader:
                    self.sub_stream_reader.stop()
                    self.sub_stream_reader = None

    def update_config(self, new_config):
        old_passthrough = self.config.get('movie_passthrough', False)
        old_masks = (self.config.get('privacy_masks', '[]'), self.config.get('motion_masks', '[]'))
        old_engine = self.config.get('detect_engine', 'OpenCV')
        old_rtsp_url = self.config.get('rtsp_url')
        old_sub_rtsp_url = self.config.get('sub_rtsp_url')

        self.config.update(new_config)
        self.stream_reader.pre_buffer_duration = encoded_prebuffer_seconds(self.config)
        self.motion_detector.config = self.config
        self.continuous_recorder.config = self.config
        self.motion_recorder.config = self.config
        self.ai_detector.config = self.config

        new_engine = self.config.get('detect_engine', 'OpenCV')
        if old_engine != new_engine:
            if self.motion_detector.motion_detected:
                logger.info(f"Camera {self.config.get('name')} (ID: {self.camera_id}): Engine changed {old_engine}->{new_engine}, resetting motion state")
                self.motion_detector.motion_detected = False
                if self.event_callback:
                    self.event_callback(self.camera_id, 'motion_end')

        if old_masks != (self.config.get('privacy_masks', '[]'), self.config.get('motion_masks', '[]')):
            self._update_masks()


        if 'movie_passthrough' in new_config and old_passthrough != new_config['movie_passthrough']:
            if self.continuous_recorder.is_recording and self.continuous_recorder.passthrough_active:
                self.continuous_recorder.stop_recording(self.event_callback, self.width, self.height)
            self.continuous_recorder.passthrough_active = new_config['movie_passthrough']
            
            if self.motion_recorder.is_recording and self.motion_recorder.passthrough_active:
                self.motion_recorder.stop_recording(self.event_callback, self.width, self.height)
            self.motion_recorder.passthrough_active = new_config['movie_passthrough']
            self.stream_reader.force_reconnect()

        self._reconfigure_routing(old_passthrough, old_rtsp_url, old_sub_rtsp_url)

        pre_cap = self.config.get('pre_capture', 0)
        if pre_cap > 0 and self.pre_buffer.maxlen != pre_cap:
            self.pre_buffer = deque(self.pre_buffer, maxlen=pre_cap)
        logger.info(f"Camera {self.config.get('name')} (ID: {self.camera_id}): Config updated")

    def stop(self):
        self.running = False
        self.join(timeout=2.0)

    def get_frame_bytes(self):
        with self.lock:
            if self.latest_frame_jpeg is None or time.time() - self.last_frame_update_time > 10:
                return None
            return self.latest_frame_jpeg

    def get_raw_frame_bytes(self):
        with self.lock: return self.latest_raw_frame_jpeg

    def save_snapshot(self, frame=None, is_temp=False, reason=None):
        try:
            if frame is not None:
                snap_qual = self.config.get('opt_snapshot_quality', 90)
                ret, jpeg = cv2.imencode('.jpg', frame, [int(cv2.IMWRITE_JPEG_QUALITY), snap_qual])
                if not ret: return False
                jpeg_bytes = jpeg.tobytes()
            else:
                with self.lock:
                    if self.latest_frame_jpeg is None: return False
                    jpeg_bytes = self.latest_frame_jpeg

            format_str = self.config.get('picture_file_name', '%Y-%m-%d/%H-%M-%S-%q').replace('%q', '00')
            timestamp_path = datetime.now().strftime(format_str)
            
            base_dir = self.config.get('snapshot_storage_path') or self.config.get('storage_path', '/var/lib/vibe/recordings')
            output_dir = os.path.join(base_dir, "temp_snaps" if is_temp else str(self.camera_id))
            filepath = os.path.join(output_dir, f"{timestamp_path}.jpg")
            os.makedirs(os.path.dirname(filepath), exist_ok=True)
            
            with open(filepath, "wb") as f: f.write(jpeg_bytes)
            
            if not is_temp:
                logger.info(f"Camera {self.config.get('name')}: Snapshot saved to {filepath}")
                if self.event_callback:
                    payload = {"file_path": filepath, "width": self.width, "height": self.height}
                    if reason:
                        payload["reason"] = reason
                    self.event_callback(self.camera_id, "snapshot_save", payload)
            return filepath
        except Exception as e:
            logger.error(f"Snapshot error for {self.camera_id}: {e}")
            return False
