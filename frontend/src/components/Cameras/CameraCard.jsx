import React, { memo } from 'react';
import { Camera, MapPin, HardDrive, Download, Edit, Trash2, Activity, Clock } from 'lucide-react';
import { Toggle } from '../ui/FormControls';
import { Button } from '../ui/Button';
import { useAuth } from '../../contexts/AuthContext';
import { useToast } from '../../contexts/ToastContext';
import { useTranslation } from 'react-i18next';

// ⚡ Bolt Optimization:
// Wrapped in React.memo to prevent unnecessary re-renders when parent state
// (like dragged item position) changes, but this specific card's props don't.
// Impact: Significantly reduces React render cycle overhead during drag-and-drop
// operations and bulk selections, resulting in smoother 60fps UI performance.
export const CameraCard = memo(({ camera, onDelete, onEdit, onToggleActive, isSelected, onSelect }) => {
  const { t } = useTranslation();
    const { user, token } = useAuth();
    const { showToast } = useToast();

    const hasOnvif = camera.onvif_host || (camera.rtsp_url && camera.rtsp_url.includes('://'));
    
    return (
        <div
            className={`bg-card border-2 rounded-xl flex flex-col hover:shadow-lg transition-all duration-300 group relative overflow-hidden
                ${!camera.is_active ? 'opacity-70 grayscale-[0.5]' : ''}
                ${isSelected ? 'border-primary ring-1 ring-primary/20' : 'border-border'}
            `}
        >
            {/* Selection Checkbox */}
            {user?.role === 'admin' && (
                <div
                    role="checkbox"
                    aria-checked={isSelected}
                    tabIndex={0}
                    aria-label={t('camera.select_name', { defaultValue: 'Select {{name}}', name: camera.name })}
                    className={`absolute top-4 left-4 z-10 w-5 h-5 rounded border-2 flex items-center justify-center transition-all cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 ${isSelected ? 'bg-primary border-primary' : 'bg-background/80 border-border group-hover:border-primary/50'
                        }`}
                    onClick={(e) => {
                        e.stopPropagation();
                        onSelect?.(camera.id);
                    }}
                    onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault();
                            e.stopPropagation();
                            onSelect?.(camera.id);
                        }
                    }}
                >
                    {isSelected && (
                        <svg className="w-3 h-3 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={4} d="M5 13l4 4L19 7" />
                        </svg>
                    )}
                </div>
            )}

            <div className="p-6 flex-1">
                <div className="flex justify-between items-center mb-4">
                    <div className={`p-2 rounded-lg transition-colors ml-2 ${isSelected ? 'bg-primary text-white' : 'bg-primary/10 text-primary'}`}>
                        <Camera className="w-6 h-6" />
                    </div>
                    {user?.role === 'admin' && (
                        <div className="flex-shrink-0">
                            <Toggle
                                compact={true}
                                label={t('cameras.active', 'Active')}
                                checked={camera.is_active}
                                onChange={() => onToggleActive(camera)}
                            />
                        </div>
                    )}
                </div>

                <div className="mb-4">
                    <h3 className="font-semibold text-lg flex items-center justify-between gap-2 min-h-[32px] w-full">
                        <span className="truncate flex-1" title={camera.name}>{camera.name}</span>
                        
                        {/* Status & ID Badges Row */}
                        <div className="flex items-center gap-2 flex-shrink-0">
                            {/* Status Badge */}
                            <div className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider border
                                ${!camera.is_active ? 'bg-muted text-muted-foreground border-border' :
                                  camera.status === 'CONNECTED' ? 'bg-green-500/10 text-green-600 border-green-500/20' : 
                                  camera.status === 'UNAUTHORIZED' ? 'bg-amber-500/10 text-amber-600 border-amber-500/20' : 
                                  camera.status === 'UNREACHABLE' ? 'bg-red-500/10 text-red-600 border-red-500/20' : 
                                  'bg-muted text-muted-foreground border-border'}
                            `}>
                                <Activity className={`w-3 h-3 ${camera.is_active && camera.status === 'CONNECTED' ? 'animate-pulse' : ''}`} />
                                <span>{!camera.is_active ? t('cameras.disabled', 'DISABLED') : (camera.status || 'OFFLINE')}</span>
                            </div>

                            {camera.detect_engine === 'ONVIF Edge' && (
                                <div className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider border bg-indigo-500/10 text-indigo-600 border-indigo-500/20" title="Camera-side Motion Detection">
                                    <span>{camera.event_provider === 'hikvision_isapi' ? t('cameras.isapi_short', 'ISAPI') : t('cameras.edge', 'EDGE')}</span>
                                </div>
                            )}

                            {/* ID Badge */}
                            <span className="inline-flex items-center text-[10px] font-mono bg-muted/50 px-1.5 py-0.5 rounded text-muted-foreground border border-border whitespace-nowrap h-[18px]">
                                ID: {camera.id}
                            </span>
                        </div>
                    </h3>
                    <div className="flex items-center text-xs text-muted-foreground mt-1">
                        <MapPin className="w-3 h-3 mr-1 flex-shrink-0" />
                        <span className="truncate" title={camera.location}>{camera.location || t('cameras.unknown_location', 'Unknown Location')}</span>
                    </div>

                    {camera.status !== 'CONNECTED' && camera.last_seen && (
                        <div className="flex items-center text-[10px] text-muted-foreground mt-1 italic">
                            <Clock className="w-2.5 h-2.5 mr-1" />
                            <span>{t('cameras.last_seen', 'Last seen:')} {new Date(camera.last_seen).toLocaleString()}</span>
                        </div>
                    )}
                    {camera.storage_profile && (
                        <div className="flex items-center text-[10px] text-primary/70 mt-1 font-medium bg-primary/5 w-fit px-1.5 py-0.5 rounded border border-primary/10">
                            <HardDrive className="w-2.5 h-2.5 mr-1" />
                            <span>{camera.storage_profile.name}</span>
                        </div>
                    )}
                </div>

                {user?.role === 'admin' && (
                    <div className="space-y-2 text-sm text-muted-foreground">
                        <p className="truncate">
                            <span className="font-medium text-foreground">{t('cameras.rtsp', 'RTSP:')}</span> {(() => {
                                try {
                                    if (camera.rtsp_url && camera.rtsp_url.includes('@')) {
                                        const parts = camera.rtsp_url.split('@');
                                        const protocol = parts[0].split('://')[0] + '://';
                                        return protocol + parts[1];
                                    }
                                    return camera.rtsp_url;
                                } catch (e) {
                                    return camera.rtsp_url;
                                }
                            })()}
                        </p>
                    </div>
                )}
            </div>

            <div className="flex justify-end p-4 bg-muted/10 border-t border-border space-x-2">
                {user?.role === 'admin' && (
                    <>
                        <button type="button"
                            aria-label={t('camera.export_name', { defaultValue: 'Export {{name}} settings', name: camera.name })}
                            onClick={async () => {
                                try {
                                    const res = await fetch(`/api/cameras/${camera.id}/export`, {
                                        headers: { Authorization: `Bearer ${token}` }
                                    });
                                    if (res.ok) {
                                        const blob = await res.blob();
                                        const url = window.URL.createObjectURL(blob);
                                        const a = document.createElement('a');
                                        a.href = url;

                                        const disposition = res.headers.get('Content-Disposition');
                                        let filename = `vibenvr_camera_${camera.name.replace(' ', '_')}_${new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19)}.json`;
                                        if (disposition && disposition.includes('filename=')) {
                                            filename = disposition.split('filename=')[1].replace(/"/g, '');
                                        }
                                        a.download = filename;

                                        document.body.appendChild(a);
                                        a.click();
                                        window.URL.revokeObjectURL(url);
                                        document.body.removeChild(a);
                                        showToast("Camera settings exported successfully", "success");
                                    } else {
                                        showToast("Failed to export settings", "error");
                                    }
                                } catch (e) {
                                    showToast("Export error: " + e.message, "error");
                                }
                            }}
                            className="p-2 hover:bg-muted text-muted-foreground hover:text-foreground rounded-lg transition-colors flex items-center justify-center min-h-[44px] min-w-[44px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-card"
                            title={t('camera.export', 'Export camera settings')}
                            aria-label={t('camera.export', 'Export camera settings')}
                        >
                            <Download className="w-5 h-5" />
                        </button>
                        <button type="button"
                            aria-label={t('camera.edit_name', { defaultValue: 'Edit {{name}}', name: camera.name })}
                            onClick={() => onEdit(camera)}
                            className="p-2 hover:bg-muted text-muted-foreground hover:text-foreground rounded-lg transition-colors flex items-center justify-center min-h-[44px] min-w-[44px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-card"
                            title={t('camera.edit', 'Edit camera')}
                        >
                            <Edit className="w-5 h-5" />
                        </button>
                        <button type="button"
                            aria-label={t('camera.delete_name', { defaultValue: 'Delete {{name}}', name: camera.name })}
                            onClick={() => onDelete(camera.id)}
                            className="p-2 hover:bg-red-50 dark:hover:bg-red-900/40 text-muted-foreground hover:text-red-500 rounded-lg transition-colors flex items-center justify-center min-h-[44px] min-w-[44px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:ring-offset-card"
                            title={t('camera.delete', 'Delete camera')}
                        >
                            <Trash2 className="w-5 h-5" />
                        </button>
                    </>
                )}
            </div>
        </div>
    );
});
