import React from 'react';
import { Copy, Plus, Trash2 } from 'lucide-react';
import { Toggle, SelectField, Slider, InputField, SectionHeader } from '../../../ui/FormControls';
import { Button } from '../../../ui/Button';
import { useToast } from '../../../../contexts/ToastContext';
import { useTranslation } from 'react-i18next';

export const MotionTab = ({ newCamera, setNewCamera, globalSettings }) => {
  const { t } = useTranslation();
    const { showToast } = useToast();
    const isAiEnabledGlobally = globalSettings?.ai_enabled?.value === 'true' || globalSettings?.ai_enabled === true || globalSettings?.ai_enabled === "true";
    const isAiDisabledGlobally = !isAiEnabledGlobally;

    const getParsedScheduleWindows = () => {
        if (!newCamera.schedule_windows) return {};
        try {
            const parsed = typeof newCamera.schedule_windows === 'string'
                ? JSON.parse(newCamera.schedule_windows)
                : newCamera.schedule_windows;
            return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
        } catch {
            return {};
        }
    };

    const getDayWindows = (dayLower) => {
        const parsed = getParsedScheduleWindows();
        if (Array.isArray(parsed[dayLower]) && parsed[dayLower].length > 0) {
            return parsed[dayLower];
        }
        return [{
            start: newCamera[`schedule_${dayLower}_start`] || '00:00',
            end: newCamera[`schedule_${dayLower}_end`] || '23:59'
        }];
    };

    const updateDayWindows = (dayLower, windows) => {
        const parsed = getParsedScheduleWindows();
        const nextParsed = { ...parsed, [dayLower]: windows };
        const first = windows[0] || { start: '00:00', end: '23:59' };
        setNewCamera(prev => ({
            ...prev,
            schedule_windows: JSON.stringify(nextParsed),
            [`schedule_${dayLower}_start`]: first.start,
            [`schedule_${dayLower}_end`]: first.end
        }));
    };

    const toMinutes = (tStr) => {
        if (!tStr || !tStr.includes(':')) return 0;
        const [h, m] = tStr.split(':').map(Number);
        return (h || 0) * 60 + (m || 0);
    };

    const hasScheduleOverlap = () => {
        const dayOrder = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'];
        const intervals = [];
        dayOrder.forEach((dayLower, dayIdx) => {
            if (newCamera[`schedule_${dayLower}`] === false) return;
            const base = dayIdx * 1440;
            getDayWindows(dayLower).forEach((win) => {
                const s = toMinutes(win.start || '00:00');
                const e = toMinutes(win.end || '23:59');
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

    const scheduleHasOverlap = hasScheduleOverlap();

    const fixScheduleOverlaps = () => {
        const dayOrder = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'];
        const fmt = (m) => {
            const clamped = Math.max(0, Math.min(1439, m));
            const hh = String(Math.floor(clamped / 60)).padStart(2, '0');
            const mm = String(clamped % 60).padStart(2, '0');
            return `${hh}:${mm}`;
        };
        const parsed = getParsedScheduleWindows();
        const nextParsed = { ...parsed };
        const updates = {};
        const carryOver = {};
        let prevEndSameDay = 0;

        dayOrder.forEach((dayLower, dayIdx) => {
            if (newCamera[`schedule_${dayLower}`] === false) return;
            const fixed = [];
            prevEndSameDay = 0;

            if (carryOver[dayLower]) {
                fixed.push(carryOver[dayLower]);
                prevEndSameDay = toMinutes(carryOver[dayLower].end);
            }

            getDayWindows(dayLower).forEach((win) => {
                const s = toMinutes(win.start || '00:00');
                const e = toMinutes(win.end || '23:59');
                if (s <= e) {
                    const adjS = Math.max(s, prevEndSameDay);
                    if (adjS < e) {
                        fixed.push({ start: fmt(adjS), end: fmt(e) });
                        prevEndSameDay = e;
                    }
                } else {
                    // Split overnight window: current day ends at 23:59, next day gets 00:00 -> e
                    const adjS = Math.max(s, prevEndSameDay);
                    if (adjS < 1439) {
                        fixed.push({ start: fmt(adjS), end: '23:59' });
                        prevEndSameDay = 1439;
                    }
                    const nextDayLower = dayOrder[(dayIdx + 1) % 7];
                    if (newCamera[`schedule_${nextDayLower}`] !== false) {
                        carryOver[nextDayLower] = { start: '00:00', end: fmt(e) };
                    }
                }
            });

            const finalWins = fixed.length > 0 ? fixed : [{ start: '00:00', end: '00:00' }];
            nextParsed[dayLower] = finalWins;
            updates[`schedule_${dayLower}_start`] = finalWins[0].start;
            updates[`schedule_${dayLower}_end`] = finalWins[0].end;
        });

        updates.schedule_windows = JSON.stringify(nextParsed);
        setNewCamera(prev => ({ ...prev, ...updates }));
        showToast(t('cameras.schedule_overlap_fixed', 'Overlapping windows adjusted'), 'success');
    };

    return (
        <div className="space-y-6">
            <SectionHeader title={t('cameras.detection_schedule', 'Detection Schedule')} description={t('cameras.when_should_motion_dete', 'When should motion detection be active?')} />
            <SelectField
                label={t('cameras.motion_schedule_mode', 'Motion Schedule Mode')}
                value={newCamera.detect_motion_mode}
                onChange={(val) => setNewCamera({ ...newCamera, detect_motion_mode: val })}
                options={[
                    { value: 'Always', label: t('cameras.always', 'Always') },
                    { value: 'Working Schedule', label: t('cameras.working_schedule', 'Working Schedule') },
                    { value: 'Manual Toggle', label: t('cameras.manual_toggle', 'Manual Toggle') }
                ]}
            />

            {newCamera.detect_motion_mode === 'Working Schedule' && (
                <div className="bg-muted/30 p-4 rounded-lg border border-border">
                    <div className="flex justify-between items-center mb-4">
                        <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">{t('cameras.weekly_schedule', 'Weekly Schedule')}</p>
                        <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() => {
                                const monActive = newCamera.schedule_monday !== false;
                                const monWindows = getDayWindows('monday');
                                const monStart = monWindows[0]?.start || "00:00";
                                const monEnd = monWindows[0]?.end || "23:59";

                                const parsed = getParsedScheduleWindows();
                                const nextParsed = { ...parsed, monday: monWindows };
                                const updates = {};
                                ['tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'].forEach(day => {
                                    updates[`schedule_${day}`] = monActive;
                                    updates[`schedule_${day}_start`] = monStart;
                                    updates[`schedule_${day}_end`] = monEnd;
                                    nextParsed[day] = monWindows.map(w => ({ ...w }));
                                });
                                updates.schedule_windows = JSON.stringify(nextParsed);
                                setNewCamera(prev => ({ ...prev, ...updates }));
                                showToast(t('cameras.copied_monday_settings', 'Copied Monday settings to all days'), 'success');
                            }}
                            className="h-7 text-[10px] px-2 bg-primary/5 hover:bg-primary/10 text-primary border-primary/20"
                        >
                            <Copy className="w-3 h-3 mr-1" />
                            {t('cameras.copy_mon_to_all', 'Copy Mon to All')}
                        </Button>
                    </div>

                    <div className="space-y-3">
                        {['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'].map((day) => {
                            const dayLower = day.toLowerCase();
                            const key = `schedule_${dayLower}`;
                            const isActive = newCamera[key] !== false;
                            const windows = getDayWindows(dayLower);

                            return (
                                <div key={day} className={`grid grid-cols-12 gap-2 items-start text-sm ${!isActive ? 'opacity-50' : ''}`}>
                                    <div className="col-span-4 flex items-center space-x-2 pt-1">
                                        <input
                                            id={key}
                                            type="checkbox"
                                            className="h-4 w-4 rounded border-gray-300 text-primary focus:ring-primary"
                                            checked={isActive}
                                            onChange={(e) => setNewCamera({ ...newCamera, [key]: e.target.checked })}
                                        />
                                        <label htmlFor={key} className="font-medium w-20 cursor-pointer select-none">
                                            {t(`cameras.day_${dayLower}`, day)}
                                        </label>
                                    </div>
                                    <div className="col-span-8 space-y-1.5">
                                        {windows.map((win, idx) => {
                                            const isOvernight = win.start && win.end && win.start > win.end;
                                            return (
                                                <div key={idx} className="flex items-center space-x-2">
                                                    <input
                                                        type="time"
                                                        className="flex-1 rounded-lg border border-input bg-background px-2 py-1 text-xs focus:ring-2 focus:ring-primary focus:border-transparent outline-none"
                                                        value={win.start || "00:00"}
                                                        onChange={(e) => {
                                                            const next = windows.map((w, i) => i === idx ? { ...w, start: e.target.value } : w);
                                                            updateDayWindows(dayLower, next);
                                                        }}
                                                        disabled={!isActive}
                                                    />
                                                    <span className="text-muted-foreground">-</span>
                                                    <input
                                                        type="time"
                                                        className="flex-1 rounded-lg border border-input bg-background px-2 py-1 text-xs focus:ring-2 focus:ring-primary focus:border-transparent outline-none"
                                                        value={win.end || "23:59"}
                                                        onChange={(e) => {
                                                            const next = windows.map((w, i) => i === idx ? { ...w, end: e.target.value } : w);
                                                            updateDayWindows(dayLower, next);
                                                        }}
                                                        disabled={!isActive}
                                                    />
                                                    {isOvernight && (
                                                        <span className="text-[10px] px-1.5 py-0.5 rounded bg-primary/10 text-primary font-medium whitespace-nowrap">
                                                            {t('cameras.overnight_badge', 'Overnight (+1d)')}
                                                        </span>
                                                    )}
                                                    {idx === 0 ? (
                                                        <button
                                                            type="button"
                                                            disabled={!isActive}
                                                            onClick={() => {
                                                                if (windows.length === 1 && windows[0].start === '00:00' && windows[0].end === '23:59') {
                                                                    updateDayWindows(dayLower, [
                                                                        { start: '00:00', end: '08:00' },
                                                                        { start: '17:00', end: '23:59' }
                                                                    ]);
                                                                } else {
                                                                    updateDayWindows(dayLower, [...windows, { start: '17:00', end: '23:59' }]);
                                                                }
                                                            }}
                                                            title={t('cameras.add_window', 'Add time window')}
                                                            className="p-1 rounded hover:bg-muted text-muted-foreground hover:text-foreground disabled:opacity-40"
                                                        >
                                                            <Plus className="w-3.5 h-3.5" />
                                                        </button>
                                                    ) : (
                                                        <button
                                                            type="button"
                                                            disabled={!isActive}
                                                            onClick={() => updateDayWindows(dayLower, windows.filter((_, i) => i !== idx))}
                                                            title={t('cameras.remove_window', 'Remove time window')}
                                                            className="p-1 rounded hover:bg-destructive/10 text-muted-foreground hover:text-destructive disabled:opacity-40"
                                                        >
                                                            <Trash2 className="w-3.5 h-3.5" />
                                                        </button>
                                                    )}
                                                </div>
                                            );
                                        })}
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                    {scheduleHasOverlap && (
                        <div className="mt-3 p-2.5 rounded-lg bg-destructive/10 border border-destructive/30 text-destructive text-xs flex items-center justify-between gap-3">
                            <span>{t('cameras.schedule_overlap_warning', 'Overlapping schedule windows detected (including overnight carry-over). Please adjust the times before saving.')}</span>
                            <Button
                                type="button"
                                size="sm"
                                variant="outline"
                                onClick={fixScheduleOverlaps}
                                className="h-7 px-2.5 text-[11px] border-destructive/40 text-destructive hover:bg-destructive/15 shrink-0"
                            >
                                {t('cameras.fix_overlap', 'Fix')}
                            </Button>
                        </div>
                    )}
                </div>
            )}

            {(newCamera.detect_engine === 'OpenCV' || (newCamera.detect_engine === 'AI' && isAiDisabledGlobally)) && (
                <>
                    <SectionHeader title={t('cameras.automatic_detection', 'Automatic Detection')} description={t('cameras.motion_detection_tuning', 'Motion detection tuning options')} />
                    <div className="space-y-1">
                        <Slider
                            label={t('cameras.motion_sensitivity_thre', 'Motion Sensitivity (Threshold)')}
                            value={newCamera.threshold || 1500}
                            onChange={(val) => setNewCamera({ ...newCamera, threshold: val })}
                            min={100}
                            max={10000}
                            step={100}
                        />
                        <div className="flex justify-between text-[10px] text-muted-foreground px-1 -mt-2">
                            <span>{t('cameras.high_sensitivity', 'High Sensitivity')}</span>
                            <span>{t('cameras.low_sensitivity', 'Low Sensitivity')}</span>
                        </div>
                        <p className="text-[11px] text-muted-foreground pt-1">
                            Controls how many pixels must change to trigger motion. <br />
                            <span className="font-semibold">{t('cameras.lower_value_left', 'Lower value (left)')}</span> {t('cameras.detects_small_movements', '= Detects small movements (falling leaves, bugs).')} <br />
                            <span className="font-semibold">{t('cameras.higher_value_right', 'Higher value (right)')}</span> {t('cameras.detects_only_big_objects', '= Detects only big objects (people, cars).')}
                        </p>
                    </div>
                    <Toggle
                        label={t('cameras.despeckle_filter', 'Despeckle Filter')}
                        checked={newCamera.despeckle_filter}
                        onChange={(val) => setNewCamera({ ...newCamera, despeckle_filter: val })}
                    />
                </>
            )}

            <SectionHeader title={t('cameras.capture_settings', 'Capture Settings')} description={t('cameras.pre_post_motion_capture', 'Pre/post motion capture options')} />
            <InputField
                label={t('cameras.motion_gap', 'Motion Gap')}
                type="number"
                value={newCamera.motion_gap}
                onChange={(val) => setNewCamera({ ...newCamera, motion_gap: val })}
                unit="seconds"
            />
            <div className="grid grid-cols-2 gap-4">
                <InputField
                    label={t('cameras.captured_before', 'Captured Before')}
                    type="number"
                    value={newCamera.captured_before}
                    onChange={(val) => {
                        // Enforce max 5s limit
                        if (val > 5) val = 5;
                        setNewCamera({ ...newCamera, captured_before: val })
                    }}
                    unit="seconds"
                    max={5}
                    min={0}
                />
                <InputField
                    label={t('cameras.captured_after', 'Captured After')}
                    type="number"
                    value={newCamera.captured_after}
                    onChange={(val) => setNewCamera({ ...newCamera, captured_after: val })}
                    unit="seconds"
                />
            </div>
            {(newCamera.detect_engine === 'OpenCV' || (newCamera.detect_engine === 'AI' && isAiDisabledGlobally)) && (
                <InputField
                    label={t('cameras.minimum_motion_frames', 'Minimum Motion Frames')}
                    type="number"
                    value={newCamera.min_motion_frames}
                    onChange={(val) => setNewCamera({ ...newCamera, min_motion_frames: val })}
                    unit="frames"
                />
            )}
        </div>
    );
};
