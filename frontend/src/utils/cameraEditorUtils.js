import { DEFAULT_CAMERA_STATE } from '../constants/cameraDefaults';
import { parseRtspUrl } from './cameraUtils';

export const createCameraDraft = () => ({
    ...DEFAULT_CAMERA_STATE,
    rtsp_username: '',
    rtsp_password: '',
    rtsp_host: '',
    max_storage_gb: 0,
    notify_attach_image_email: true,
    notify_attach_image_telegram: true
});

export const cameraToDraft = (camera) => {
    const { user, pass, host } = parseRtspUrl(camera.rtsp_url);
    return { ...camera, rtsp_username: user, rtsp_password: pass, rtsp_host: host };
};

// Used only in memory. Never persist or log draft snapshots: they contain credentials.
export const cameraDraftSnapshot = (camera) => JSON.stringify(
    Object.fromEntries(Object.entries(camera)
        .filter(([key]) => key !== 'show_password')
        .sort(([left], [right]) => left.localeCompare(right)))
);

const _toMinutes = (tStr) => {
    if (!tStr || !tStr.includes(':')) return 0;
    const [h, m] = tStr.split(':').map(Number);
    return (h || 0) * 60 + (m || 0);
};

export const hasScheduleOverlap = (camera) => {
    if (!camera || camera.detect_motion_mode !== 'Working Schedule') return false;
    let parsed = {};
    if (camera.schedule_windows) {
        try {
            const p = typeof camera.schedule_windows === 'string'
                ? JSON.parse(camera.schedule_windows)
                : camera.schedule_windows;
            if (p && typeof p === 'object' && !Array.isArray(p)) parsed = p;
        } catch {
            parsed = {};
        }
    }
    const dayOrder = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'];
    const intervals = [];
    dayOrder.forEach((dayLower, dayIdx) => {
        if (camera[`schedule_${dayLower}`] === false) return;
        const base = dayIdx * 1440;
        const windows = Array.isArray(parsed[dayLower]) && parsed[dayLower].length > 0
            ? parsed[dayLower]
            : [{ start: camera[`schedule_${dayLower}_start`] || '00:00', end: camera[`schedule_${dayLower}_end`] || '23:59' }];
        windows.forEach((win) => {
            const s = _toMinutes(win.start || '00:00');
            const e = _toMinutes(win.end || '23:59');
            if (s <= e) {
                intervals.push([base + s, base + e]);
            } else {
                intervals.push([base + s, base + 1440]);
                const nextBase = ((dayIdx + 1) % 7) * 1440;
                intervals.push([nextBase, nextBase + e]);
            }
        });
    });
    intervals.sort((a, b) => a[0] - b[0]);
    for (let i = 1; i < intervals.length; i++) {
        if (intervals[i][0] < intervals[i - 1][1]) return true;
    }
    return false;
};
