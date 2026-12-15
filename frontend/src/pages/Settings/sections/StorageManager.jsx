import React from 'react';
import { HardDrive, Trash2 } from 'lucide-react';
import { Button } from '../../../components/ui/Button';
import { CollapsibleSection } from '../../../components/ui/CollapsibleSection';
import { InputField, Toggle } from '../../../components/ui/FormControls';
import { StorageProfileManager } from '../../../components/StorageProfileManager';
import { useTranslation } from 'react-i18next';

export const StorageManager = ({
    globalSettings,
    setGlobalSettings,
    storageStats,
    occupationPercent,
    orphanSyncStatus,
    setOrphanSyncStatus,
    setConfirmConfig,
    showToast,
    fetchStats,
    token,
    currentUser,
    cameras = [],
    isOpen,
    onToggle
}) => {
    const { t } = useTranslation();
    return (
        <CollapsibleSection
            id="storage"
            title={t('settings_storage.title', 'Storage Management')}
            description={t('settings_storage.subtitle', 'Configure global quotas, cleanup policies, and custom storage profiles.')}
            icon={<HardDrive className="w-6 h-6" />}
            isOpen={isOpen}
            onToggle={onToggle}
        >
            <div className="space-y-4">
                <div className="bg-muted/30 rounded-lg p-4 border border-border/50 space-y-2">
                    <div className="flex flex-wrap justify-between gap-2">
                        <h4 className="text-sm font-semibold">{t('storage_ui.filesystem_usage', 'Recording filesystem usage')}</h4>
                        <span className="text-sm font-medium">{storageStats.storage?.used_gb ?? 0} GB / {storageStats.storage?.total_gb ?? 0} GB ({storageStats.storage?.percent ?? 0}%)</span>
                    </div>
                    <div className="w-full h-3 bg-background rounded-full border border-border overflow-hidden">
                        <div
                            className={`h-full rounded-full transition-all duration-500 ${(storageStats.storage?.percent || 0) > 90 ? 'bg-red-500' : (storageStats.storage?.percent || 0) > 70 ? 'bg-amber-500' : 'bg-green-500'}`}
                            style={{ width: Math.min(storageStats.storage?.percent || 0, 100) + '%' }}
                        />
                    </div>
                    <p className="text-xs text-muted-foreground">{t('storage_ui.filesystem_help', 'Usage of the entire filesystem containing the default recording folder, including other applications and untracked files. This is not the size of VibeNVR recordings or the archive filesystem.')}</p>
                </div>

                {/* Database-tracked recording usage and optional global quota */}
                <div className="bg-muted/30 rounded-lg p-4 mb-4 border border-border/50">
                    <div className="flex flex-wrap justify-between items-end gap-2 mb-2">
                        <span className="text-sm font-medium">{t('storage_ui.tracked_recordings', 'VibeNVR tracked recordings')}</span>
                        <span className="text-xs text-muted-foreground">
                            {storageStats.storage?.vibe_used_gb || 0} GB
                            {globalSettings.max_global_storage_gb > 0 && <> / {globalSettings.max_global_storage_gb} GB ({Math.round(occupationPercent)}%)</>}
                        </span>
                    </div>
                    {globalSettings.max_global_storage_gb > 0 && (
                        <div className="w-full h-3 bg-background rounded-full border border-border overflow-hidden">
                            <div
                                className={'h-full transition-all duration-500 rounded-full ' +
                                    (occupationPercent > 90 ? 'bg-red-500' : occupationPercent > 70 ? 'bg-amber-500' : 'bg-green-500')
                                }
                                style={{ width: Math.min(occupationPercent, 100) + '%' }}
                            />
                        </div>
                    )}
                    <p className="text-xs text-muted-foreground mt-2 italic opacity-70">
                        {globalSettings.max_global_storage_gb > 0
                            ? t('settings_forms.storage_using', 'Currently using {{used}} GB of your {{max}} GB limit.', {used: storageStats.storage?.vibe_used_gb || 0, max: globalSettings.max_global_storage_gb})
                            : t('storage_ui.no_quota', 'No global recording quota set.')}
                    </p>
                    <p className="text-xs text-muted-foreground">{t('storage_ui.tracked_help', 'Database-recorded sizes of videos and snapshots across local and archive profiles. Breakdowns below use the same records, not a filesystem scan.')}</p>
                    <div className="mt-3 p-2 bg-blue-500/10 border border-blue-500/20 rounded text-[10px] text-blue-600 dark:text-blue-400">
                        <strong>{t('settings_forms.note', 'Note:')}</strong> {t('settings_forms.storage_note_desc', 'Camera-specific quotas are secondary to this global limit. If the global limit is reached, the oldest files across ALL cameras will be cleaned up regardless of individual camera settings.')}
                    </div>
                </div>

                <div className="rounded-lg border border-border p-4 space-y-4">
                    <h4 className="text-sm font-semibold">{t('storage_ui.archive_title', 'Archive — move recordings')}</h4>
                    <p className="text-xs text-muted-foreground">{t('storage_ui.global_archive_help', 'Choose an archive destination and recording age for each camera. This schedule controls when eligible recordings are checked; it does not set their retention.')}</p>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                        <div>
                            <label htmlFor="storage-archival-interval" className="block text-sm font-medium mb-2">{t('storage_ui.archival_check', 'Check for archival every')}</label>
                            <select
                                id="storage-archival-interval"
                                value={globalSettings.archival_interval_hours || 24}
                                onChange={(e) => setGlobalSettings({ ...globalSettings, archival_interval_hours: parseFloat(e.target.value) })}
                                className="w-full max-w-full sm:max-w-xs bg-background border border-input rounded-lg px-3 py-2"
                            >
                                <option value="0.5">{t('settings_forms.every_30m', 'Every 30 Minutes')}</option>
                                <option value="1">{t('settings_forms.every_1h', 'Every Hour')}</option>
                                <option value="6">{t('settings_forms.every_6h', 'Every 6 Hours')}</option>
                                <option value="12">{t('settings_forms.every_12h', 'Every 12 Hours')}</option>
                                <option value="24">{t('settings_forms.every_24h', 'Every 24 Hours')}</option>
                                <option value="48">{t('settings_forms.every_2d', 'Every 2 Days')}</option>
                                <option value="168">{t('settings_forms.every_1w', 'Every Week')}</option>
                            </select>
                            <p className="text-xs text-muted-foreground mt-2">
                                {t('settings.archival_interval_desc', 'How often to check for archiving recordings to secondary storage')}
                            </p>
                        </div>

                        <div className="space-y-1.5">
                            <Toggle
                                label={t('settings_forms.storage_enable_archival', 'Enable Automatic Archival')}
                                checked={globalSettings.archival_enabled !== false}
                                onChange={(val) => setGlobalSettings({ ...globalSettings, archival_enabled: val })}
                            />
                            <span className={`text-xs font-medium ${globalSettings.archival_enabled !== false ? 'text-green-500' : 'text-amber-500'}`}>
                                {globalSettings.archival_enabled !== false ? t('settings_forms.enabled', 'ENABLED') : t('settings_forms.disabled', 'DISABLED')}
                            </span>
                            <p className="text-xs text-muted-foreground">
                                {t('settings_forms.archival_enable_desc', 'When enabled, the system will automatically move old recordings to their assigned Storage Profiles (Tier 2).')}
                            </p>
                        </div>

                        <div className="space-y-1.5">
                            <Toggle
                                label={t('settings_forms.storage_enable_orphan_sync', 'Enable Scheduled Orphan Recovery')}
                                checked={globalSettings.orphan_sync_enabled !== false}
                                onChange={(val) => setGlobalSettings({ ...globalSettings, orphan_sync_enabled: val })}
                            />
                            <span className={`text-xs font-medium ${globalSettings.orphan_sync_enabled !== false ? 'text-green-500' : 'text-amber-500'}`}>
                                {globalSettings.orphan_sync_enabled !== false ? t('settings_forms.enabled', 'ENABLED') : t('settings_forms.disabled', 'DISABLED')}
                            </span>
                            <p className="text-xs text-muted-foreground">
                                {t('settings_forms.orphan_sync_enable_desc', 'When enabled, the system automatically scans storage profiles at startup and every 24 hours to re-import orphaned recordings.')}
                            </p>
                        </div>
                    </div>
                </div>

                <div className="rounded-lg border border-border p-4 space-y-4">
                    <h4 className="text-sm font-semibold">{t('storage_ui.cleanup_title', 'Cleanup — delete recordings')}</h4>
                    <p className="text-xs text-muted-foreground">{t('storage_ui.retention_warning', 'Retention and camera quotas apply to local and archived files. Moving files to an archive does not extend retention or protect them from cleanup.')}</p>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-6 items-start">
                        <InputField
                            label={t('settings_forms.storage_quota', 'Storage Quota (GB)')}
                            type="number"
                            help={t('settings_forms.storage_quota_help', 'Total space allowed for recordings. The system will start deleting old recordings when this limit is reached.')}
                            unit="GB"
                            value={globalSettings.max_global_storage_gb}
                            onChange={(val) => setGlobalSettings({ ...globalSettings, max_global_storage_gb: val })}
                        />
                        <div className="space-y-2">
                            <h5 className="text-sm font-medium">{t('settings_forms.storage_policy', 'Auto-Cleanup Policy')}</h5>
                            <p className="p-3 bg-muted/50 rounded-lg border border-border/50 text-xs text-muted-foreground">
                                {t('storage_ui.cleanup_policy', 'Cleanup deletes the oldest recordings first when quotas are exceeded. Emergency cleanup can run when free disk space falls below 5%.')}
                            </p>
                        </div>
                    </div>
                    <h5 className="text-sm font-medium">{t('storage_ui.cleanup_schedule', 'Automatic cleanup schedule')}</h5>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                        <div>
                            <label htmlFor="storage-cleanup-interval" className="block text-sm font-medium mb-2">{t('storage_ui.cleanup_check', 'Check retention every')}</label>
                            <select
                                id="storage-cleanup-interval"
                                value={globalSettings.cleanup_interval_hours || 24}
                                onChange={(e) => setGlobalSettings({ ...globalSettings, cleanup_interval_hours: parseFloat(e.target.value) })}
                                className="w-full max-w-full sm:max-w-xs bg-background border border-input rounded-lg px-3 py-2"
                            >
                                <option value="0.5">{t('settings_forms.every_30m', 'Every 30 Minutes')}</option>
                                <option value="1">{t('settings_forms.every_1h', 'Every Hour')}</option>
                                <option value="6">{t('settings_forms.every_6h', 'Every 6 Hours')}</option>
                                <option value="12">{t('settings_forms.every_12h', 'Every 12 Hours')}</option>
                                <option value="24">{t('settings_forms.every_24h', 'Every 24 Hours')}</option>
                                <option value="48">{t('settings_forms.every_2d', 'Every 2 Days')}</option>
                                <option value="168">{t('settings_forms.every_1w', 'Every Week')}</option>
                            </select>
                            <p className="text-xs text-muted-foreground mt-2">
                                {t('settings.storage_interval_desc', 'How often to check for cleaning up old recordings')}
                            </p>
                        </div>

                        <div className="space-y-1.5">
                            <Toggle
                                label={t('settings_forms.storage_enable_clean', 'Enable Automatic Cleanup')}
                                checked={globalSettings.cleanup_enabled !== false}
                                onChange={(val) => setGlobalSettings({ ...globalSettings, cleanup_enabled: val })}
                            />
                            <span className={`text-xs font-medium ${globalSettings.cleanup_enabled !== false ? 'text-green-500' : 'text-amber-500'}`}>
                                {globalSettings.cleanup_enabled !== false ? t('settings_forms.enabled', 'ENABLED') : t('settings_forms.disabled', 'DISABLED')}
                            </span>
                            <p className="text-xs text-muted-foreground">
                                {t('settings_forms.storage_enable_desc', 'When enabled, the system will automatically delete old recordings to respect quotas.')}
                            </p>
                        </div>
                    </div>
                </div>

                <div className="pt-4 border-t border-border mt-4">
                    <StorageProfileManager />
                </div>

                
                {/* Per-Profile Storage Breakdown */}
                <div className="pt-4 border-t border-border mt-4">
                    <h4 className="text-sm font-semibold mb-3">{t("settings.storage_breakdown_by_profile", "Storage Breakdown by Profile")}</h4>
                    <p className="text-xs text-muted-foreground mb-3">{t('storage_ui.tracked_help', 'Database-recorded sizes of videos and snapshots across local and archive profiles. Breakdowns below use the same records, not a filesystem scan.')}</p>
                    <div className="overflow-x-auto">
                        <table className="w-full text-sm text-left border-collapse">
                            <thead>
                                <tr className="border-b border-border text-xs text-muted-foreground uppercase tracking-wider">
                                    <th className="py-2 px-1 font-semibold">{t("settings.profile", "Profile")}</th>
                                    <th className="py-2 px-1 font-semibold text-right">{t("settings.path", "Path")}</th>
                                    <th className="py-2 px-1 font-semibold text-right">{t("settings.used_space", "Used Space")}</th>
                                    <th className="py-2 px-1 font-semibold text-right">{t("settings.files", "Files")}</th>
                                </tr>
                            </thead>
                            <tbody>
                                {storageStats.details?.profiles && Object.entries(storageStats.details.profiles).map(([key, profile]) => (
                                    <tr key={key} className="border-b border-border/50 hover:bg-muted/30 transition-colors">
                                        <td className="py-3 px-1 font-medium">{profile.name}</td>
                                        <td className="py-3 px-1 text-right text-muted-foreground font-mono text-xs">{profile.path}</td>
                                        <td className="py-3 px-1 text-right font-semibold">{profile.size_gb} GB</td>
                                        <td className="py-3 px-1 text-right text-muted-foreground">{profile.count} {t("settings.files", "files").toLowerCase()}</td>
                                    </tr>
                                ))}
                                {(!storageStats.details?.profiles || Object.keys(storageStats.details.profiles).length === 0) && (
                                    <tr>
                                        <td colSpan="4" className="py-8 text-center text-muted-foreground italic">
                                            {t("settings_forms.no_data", "No data available.")}
                                        </td>
                                    </tr>
                                )}
                            </tbody>
                        </table>
                    </div>
                </div>

                {/* Per-Camera Storage Breakdown */}
                <div className="pt-4 border-t border-border mt-4">
                    <h4 className="text-sm font-semibold mb-3">{t('settings_forms.storage_breakdown', 'Storage Breakdown by Camera')}</h4>
                    <div className="overflow-x-auto">
                        <table className="w-full text-sm text-left border-collapse">
                            <thead>
                                <tr className="border-b border-border text-xs text-muted-foreground uppercase tracking-wider">
                                    <th className="py-2 px-1 font-semibold">{t('settings_forms.camera', 'Camera')}</th>
                                    <th className="py-2 px-1 font-semibold text-right">{t('settings_forms.movies', 'Movies')}</th>
                                    <th className="py-2 px-1 font-semibold text-right">{t('settings_forms.snapshots', 'Snapshots')}</th>
                                    <th className="py-2 px-1 font-semibold text-right">{t('settings_forms.actions', 'Actions')}</th>
                                </tr>
                            </thead>
                            <tbody>
                                {cameras.length === 0 ? (
                                    <tr>
                                        <td colSpan="4" className="py-8 text-center text-muted-foreground italic">
                                            {t('settings_forms.no_cameras', 'No cameras configured yet.')}
                                        </td>
                                    </tr>
                                ) : cameras.map(cam => {
                                    // Ultra-robust lookup: check all keys in cameras object
                                    const camIdStr = String(cam.id);
                                    const camStatsEntry = storageStats.details?.cameras ? 
                                        Object.entries(storageStats.details.cameras).find(([key]) => String(key) === camIdStr) : null;
                                    
                                    const camStats = camStatsEntry ? camStatsEntry[1] : null;

                                    if (!camStats) return (
                                        <tr key={cam.id} className="border-b border-border/50 opacity-50">
                                            <td className="py-3 px-1 font-medium">{cam.name} (ID: {cam.id})</td>
                                            <td colSpan="3" className="py-3 px-1 text-center text-[10px] italic">
                                                Stats not found in: {Object.keys(storageStats.details?.cameras || {}).join(', ') || 'none'}
                                            </td>
                                        </tr>
                                    );
                                    return (
                                        <tr key={cam.id} className="border-b border-border/50 hover:bg-muted/30 transition-colors">
                                            <td className="py-3 px-1 font-medium">{cam.name}</td>
                                            <td className="py-3 px-1 text-right">
                                                <div className="flex flex-col items-end">
                                                    <span>{camStats.movies.size_gb} GB</span>
                                                    <span className="text-[10px] text-muted-foreground">{camStats.movies.count} files</span>
                                                </div>
                                            </td>
                                            <td className="py-3 px-1 text-right">
                                                <div className="flex flex-col items-end">
                                                    <span>{camStats.images.size_gb} GB</span>
                                                    <span className="text-[10px] text-muted-foreground">{camStats.images.count} files</span>
                                                </div>
                                            </td>
                                            <td className="py-3 px-1 text-right">
                                                <div className="flex justify-end gap-1">
                                                    <button
                                                        type="button"
                                                        title={t('settings_storagemanager.title', 'Clean Up Movies')}
                                                        aria-label={t('settings_storagemanager.title', 'Clean Up Movies')}
                                                        className="p-2 hover:bg-blue-500/10 text-blue-500 hover:text-blue-600 rounded-lg transition-colors flex items-center justify-center min-h-[44px] min-w-[44px]"
                                                        onClick={() => {
                                                            setConfirmConfig({
                                                                isOpen: true,
                                                                title: 'Cleanup Movies: ' + cam.name,
                                                                message: 'Delete movies for this camera that exceed its specific retention or quota?',
                                                                onConfirm: async () => {
                                                                    try {
                                                                        await fetch(`/api/cameras/${cam.id}/cleanup?type=video`, {
                                                                            method: 'POST',
                                                                            headers: { Authorization: `Bearer ${token}` }
                                                                        });
                                                                        showToast('Cleanup triggered for ' + cam.name, 'success');
                                                                        fetchStats();
                                                                    } catch (e) {
                                                                        showToast('Failed to cleanup', 'error');
                                                                    }
                                                                    setConfirmConfig({ isOpen: false });
                                                                },
                                                                onCancel: () => setConfirmConfig({ isOpen: false })
                                                            });
                                                        }}
                                                    >
                                                        <Trash2 className="w-5 h-5" />
                                                    </button>
                                                    <button
                                                        type="button"
                                                        title={t('settings_storagemanager.title', 'Clean Up Snapshots')}
                                                        aria-label={t('settings_storagemanager.title', 'Clean Up Snapshots')}
                                                        className="p-2 hover:bg-green-500/10 text-green-500 hover:text-green-600 rounded-lg transition-colors flex items-center justify-center min-h-[44px] min-w-[44px]"
                                                        onClick={() => {
                                                            setConfirmConfig({
                                                                isOpen: true,
                                                                title: 'Cleanup Snapshots: ' + cam.name,
                                                                message: 'Delete snapshots for this camera that exceed its specific retention or quota?',
                                                                onConfirm: async () => {
                                                                    try {
                                                                        await fetch(`/api/cameras/${cam.id}/cleanup?type=snapshot`, {
                                                                            method: 'POST',
                                                                            headers: { Authorization: `Bearer ${token}` }
                                                                        });
                                                                        showToast('Cleanup triggered for ' + cam.name, 'success');
                                                                        fetchStats();
                                                                    } catch (e) {
                                                                        showToast('Failed to cleanup', 'error');
                                                                    }
                                                                    setConfirmConfig({ isOpen: false });
                                                                },
                                                                onCancel: () => setConfirmConfig({ isOpen: false })
                                                            });
                                                        }}
                                                    >
                                                        <Trash2 className="w-5 h-5" />
                                                    </button>
                                                </div>
                                            </td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                    </div>
                </div>

                {/* Maintenance Tools */}
                <div className="pt-4 border-t border-border mt-4 space-y-6">
                    <div>
                        <h4 className="text-sm font-semibold mb-3">{t('settings_forms.maintenance', 'Maintenance')}</h4>
                        <div className="flex flex-col sm:flex-row flex-wrap gap-3">
                            <div className="flex-1 min-w-0">
                                <Button type="button"
                                    onClick={async () => {
                                        setConfirmConfig({
                                            isOpen: true,
                                            title: 'Manual Cleanup',
                                            message: 'Are you sure you want to trigger storage cleanup now? This will scan all camera folders and delete recordings that exceed set limits.',
                                            onConfirm: async () => {
                                                try {
                                                    await fetch('/api/settings/cleanup', {
                                                        method: 'POST',
                                                        headers: { Authorization: `Bearer ${token}` }
                                                    });
                                                    showToast('Cleanup triggered successfully!', 'success');
                                                    fetchStats();
                                                } catch (err) {
                                                    showToast('Failed to trigger cleanup: ' + err.message, 'error');
                                                }
                                                setConfirmConfig({ isOpen: false });
                                            },
                                            onCancel: () => setConfirmConfig({ isOpen: false })
                                        });
                                    }}
                                    variant="destructive"
                                    className="w-full sm:w-auto px-6 py-3 font-bold shadow-sm"
                                >
                                    <Trash2 className="w-4 h-4 mr-2" />
                                    <span>{t('settings_forms.clean_now', 'Clean Up Storage Now')}</span>
                                </Button>
                                <p className="text-xs text-muted-foreground mt-2">
                                    {t('settings_forms.clean_now_desc', 'This will force an immediate check and deletion of recordings that exceed your storage limits or retention periods.')}
                                </p>
                            </div>

                            <div className="flex-1 min-w-0">
                                <Button type="button"
                                    onClick={async () => {
                                        setConfirmConfig({
                                            isOpen: true,
                                            title: 'Recover Orphaned Recordings',
                                            message: 'This will scan all camera folders for recordings that exist on disk but are missing from the database, and import them into the timeline. This is useful after system updates or migration.',
                                            onConfirm: async () => {
                                                try {
                                                    const res = await fetch('/api/settings/sync-orphans', {
                                                        method: 'POST',
                                                        headers: { Authorization: `Bearer ${token}` }
                                                    });
                                                    if (res.status === 429) {
                                                        const data = await res.json();
                                                        showToast(data.detail, 'error');
                                                    } else if (res.ok) {
                                                        showToast('Recovery started in background. Please wait...', 'success');
                                                        setOrphanSyncStatus({ isSyncing: true, status: 'running' });
                                                    } else {
                                                        const data = await res.json();
                                                        showToast('Recovery failed: ' + data.detail, 'error');
                                                    }
                                                } catch (err) {
                                                    showToast('Failed to trigger recovery: ' + err.message, 'error');
                                                }
                                                setConfirmConfig({ isOpen: false });
                                            },
                                            onCancel: () => setConfirmConfig({ isOpen: false })
                                        });
                                    }}
                                    disabled={orphanSyncStatus.isSyncing}
                                    variant="outline"
                                    className={`w-full sm:w-auto px-6 py-3 font-bold shadow-sm ${orphanSyncStatus.isSyncing ? "opacity-75 cursor-not-allowed" : ""}`}
                                >
                                    <HardDrive className={`w-4 h-4 mr-2 ${orphanSyncStatus.isSyncing ? "animate-pulse" : ""}`} />
                                    <span>{orphanSyncStatus.isSyncing ? t('settings_forms.scanning', 'Scanning...') : t('settings_forms.recover_orphans', 'Recover Orphaned Recordings')}</span>
                                </Button>
                                <p className="text-xs text-muted-foreground mt-2">
                                    {t('settings_forms.recover_desc', 'Scans for video files on disk that aren\'t in the database and imports them into the timeline.')}
                                </p>
                            </div>
                        </div>
                    </div>
                </div>

                {/* Bulk Delete Section */}
                {currentUser?.role === 'admin' && (
                    <div className="p-4 border border-red-500/30 rounded-lg mt-4 bg-red-500/5">
                        <h4 className="text-sm font-semibold mb-3">{t('settings_forms.bulk_del', 'Bulk Deletion')}</h4>
                        <p className="text-xs text-muted-foreground mb-3">{t('storage_ui.bulk_warning', 'These actions delete recordings, including archived files. They do not move files to an archive and cannot be undone.')}</p>
                        <div className="flex flex-col sm:flex-row flex-wrap gap-2 sm:gap-3">
                            <Button type="button"
                                variant="outline"
                                className="w-full sm:w-auto border-red-500/50 text-red-500 hover:bg-red-500/10 py-3 h-auto min-h-[44px]"
                                onClick={() => setConfirmConfig({
                                    isOpen: true,
                                    title: 'Delete All Videos',
                                    message: 'Are you sure you want to delete ALL video recordings? This action cannot be undone and will free up disk space.',
                                    onConfirm: async () => {
                                        try {
                                            const res = await fetch('/api/events/bulk/all?event_type=video', {
                                                method: 'DELETE',
                                                headers: { Authorization: 'Bearer ' + token }
                                            });
                                            const data = await res.json();
                                            showToast(`Deleted ${data.deleted_count} videos (${data.deleted_size_mb} MB)`, 'success');
                                            fetchStats();
                                        } catch (e) {
                                            showToast('Failed to delete videos', 'error');
                                        }
                                        setConfirmConfig({ isOpen: false });
                                    }
                                })}
                            >
                                <Trash2 className="w-4 h-4 mr-2 shrink-0" />
                                <span className="truncate sm:whitespace-normal">{t('settings_forms.del_all_vid', 'Delete All Videos')}</span>
                            </Button>

                            <Button type="button"
                                variant="outline"
                                className="w-full sm:w-auto border-red-500/50 text-red-500 hover:bg-red-500/10 py-3 h-auto min-h-[44px]"
                                onClick={() => setConfirmConfig({
                                    isOpen: true,
                                    title: 'Delete All Pictures',
                                    message: 'Are you sure you want to delete ALL picture snapshots? This action cannot be undone.',
                                    onConfirm: async () => {
                                        try {
                                            const res = await fetch('/api/events/bulk/all?event_type=picture', {
                                                method: 'DELETE',
                                                headers: { Authorization: 'Bearer ' + token }
                                            });
                                            const data = await res.json();
                                            showToast(`Deleted ${data.deleted_count} pictures (${data.deleted_size_mb} MB)`, 'success');
                                            fetchStats();
                                        } catch (e) {
                                            showToast('Failed to delete pictures', 'error');
                                        }
                                        setConfirmConfig({ isOpen: false });
                                    }
                                })}
                            >
                                <Trash2 className="w-4 h-4 mr-2 shrink-0" />
                                <span className="truncate sm:whitespace-normal">{t('settings_forms.del_all_pic', 'Delete All Pictures')}</span>
                            </Button>
                        </div>
                    </div>
                )}
            </div>
        </CollapsibleSection>
    );
};
