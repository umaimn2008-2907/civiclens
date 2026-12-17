import React, { useEffect, useState } from "react";
import { api } from "../api/client";
import { SeverityBadge, StatusBadge, VerificationBadge } from "../components/Badges";
import { CivicMap } from "../components/CivicMap";
import { LiveCameraCapture } from "../components/LiveCameraCapture";
import { LogoHeader } from "../components/LogoHeader";
import { TRANSLATIONS, trCategory, trStatus } from "../i18n/translations";
import { Complaint, FeedbackItem, Language, NotificationItem, RoadRegion, Severity, User } from "../types";
import {
  AlertTriangle,
  BarChart3,
  Bell,
  CheckCircle2,
  Clock,
  Layers,
  Map as MapIcon,
  MessageSquare,
  RotateCcw,
  Settings,
  Split,
  Upload,
  UserPlus,
  Wrench,
} from "lucide-react";

type InspectorTab = "overview" | "unfinished" | "under_review" | "finished" | "map" | "inbox" | "feedback" | "admin";

interface Props {
  user: User;
  language: Language;
  onChangeLanguage: (lang: Language) => void;
  onLogout: () => void;
}

const ROAD_CLASSES = [
  "Main Road / Highway Connector",
  "Major Arterial Road",
  "Collector Road",
  "Residential Street",
  "Internal / Local Street",
];

function formatCountdown(sec: number): string {
  if (sec < 0) {
    const h = Math.floor(Math.abs(sec) / 3600);
    const m = Math.floor((Math.abs(sec) % 3600) / 60);
    return `OVERDUE by ${h}h ${m}m`;
  }
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  return `${h}h ${m}m left`;
}

export const InspectorPortal: React.FC<Props> = ({ user, language, onChangeLanguage, onLogout }) => {
  const t = TRANSLATIONS[language];
  const [tab, setTab] = useState<InspectorTab>("overview");
  const [stats, setStats] = useState<any>({});
  const [byCategory, setByCategory] = useState<Record<string, number>>({});
  const [byRegion, setByRegion] = useState<Record<string, number>>({});
  const [complaints, setComplaints] = useState<Complaint[]>([]);
  const [roadRegions, setRoadRegions] = useState<RoadRegion[]>([]);
  const [feedbackList, setFeedbackList] = useState<FeedbackItem[]>([]);
  const [inbox, setInbox] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [selected, setSelected] = useState<Complaint | null>(null);

  // Technician assignment modal
  const [assignTarget, setAssignTarget] = useState<Complaint | null>(null);
  const [techName, setTechName] = useState("");
  const [techMobile, setTechMobile] = useState("");
  const [techTeam, setTechTeam] = useState("Rapid Road & Drainage Team");
  const [assignNotes, setAssignNotes] = useState("");
  const [assignError, setAssignError] = useState<string | null>(null);
  const [assignSubmitting, setAssignSubmitting] = useState(false);

  // Resolution modal
  const [resolveTarget, setResolveTarget] = useState<Complaint | null>(null);
  const [resPhoto, setResPhoto] = useState<File | null>(null);
  const [resNotes, setResNotes] = useState("Infrastructure repaired and site cleared.");
  const [resolveError, setResolveError] = useState<string | null>(null);
  const [resolveSubmitting, setResolveSubmitting] = useState(false);
  const [drawerError, setDrawerError] = useState<string | null>(null);
  const [ephemeralWarning, setEphemeralWarning] = useState(false);

  // Admin state
  const [inspectors, setInspectors] = useState<any[]>([]);
  const [slaConfigs, setSlaConfigs] = useState<any[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [newInsp, setNewInsp] = useState({
    full_name: "",
    mobile_number: "",
    email: "",
    password: "",
    badge_code: "",
    department: "Public Works & Roads",
    assigned_zone: "South Zone",
  });
  const [demoJson, setDemoJson] = useState(
    JSON.stringify(
      [
        {
          category: "Pothole",
          description: "Judge sample pothole on Arterial Road",
          latitude: 13.0652,
          longitude: 80.2591,
          status: "Unfinished",
          severity: "High",
          report_count: 3,
        },
      ],
      null,
      2
    )
  );
  const [demoMode, setDemoMode] = useState<"json" | "csv">("json");
  const [demoCsv, setDemoCsv] = useState(
    "category,description,latitude,longitude,status,severity,report_count\n" +
      "Pothole,Judge CSV pothole on Arterial Road,13.0652,80.2591,Unfinished,High,3\n" +
      "Drainage,Judge CSV stormwater blockage near school,13.0674,80.2545,Under Review,Medium,2"
  );
  const [newRegion, setNewRegion] = useState({
    name: "",
    road_class: "Major Arterial Road",
    importance_score: 85,
    sla_review_hours: 4,
    sla_resolution_hours: 24,
    zone_code: "ZONE-NEW",
    center_lat: 13.065,
    center_lng: 80.26,
    radius_m: 900,
  });
  const [adminMsg, setAdminMsg] = useState<string | null>(null);

  const loadOverview = async () => {
    try {
      const [ov, inb] = await Promise.all([api.getInspectorOverview(), api.getInbox()]);
      setStats(ov.stats || {});
      setByCategory(ov.by_category || {});
      setByRegion(ov.by_region || {});
      setComplaints(ov.complaints || []);
      setRoadRegions(ov.road_regions || []);
      setFeedbackList(ov.feedback || []);
      setInbox(inb.items || []);
      setUnreadCount(inb.unread_count || 0);
      if (selected) {
        const refreshed = (ov.complaints || []).find((c: Complaint) => c.id === selected.id);
        if (refreshed) setSelected(refreshed);
      }
      if (user.role === "admin") {
        const [ins, cfg, aud] = await Promise.all([
          api.listInspectors(),
          api.getConfigs(),
          api.getAuditLogs(),
        ]);
        setInspectors(ins.items || []);
        setSlaConfigs(cfg.sla_configs || []);
        setAuditLogs(aud.items || []);
      }
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    loadOverview();
    if (typeof window !== "undefined" && !["localhost", "127.0.0.1"].includes(window.location.hostname)) {
      api.getHealth()
        .then((h) => {
          if (h.db_backend === "sqlite-local") setEphemeralWarning(true);
        })
        .catch(() => {});
    }
  }, []);

  const handleAssignSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignTarget) return;
    setAssignError(null);
    setAssignSubmitting(true);
    try {
      await api.assignTechnician(assignTarget.id, {
        lead_technician_name: techName.trim(),
        lead_technician_mobile: techMobile.trim(),
        assigned_team: techTeam.trim() || "Municipal Field Response Unit",
        notes: assignNotes.trim(),
      });
      setAssignTarget(null);
      setTechName("");
      setTechMobile("");
      setAssignNotes("");
      await loadOverview();
    } catch (err: any) {
      setAssignError(err.message || "Failed to assign technician.");
    } finally {
      setAssignSubmitting(false);
    }
  };

  const handleResolveSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!resolveTarget || !resPhoto) {
      setResolveError("Please capture a live resolution photograph first.");
      return;
    }
    setResolveError(null);
    setResolveSubmitting(true);
    try {
      const fd = new FormData();
      fd.append("latitude", String(resolveTarget.latitude));
      fd.append("longitude", String(resolveTarget.longitude));
      fd.append("notes", resNotes);
      fd.append("capture_source", "live_camera");
      fd.append("photo", resPhoto);
      await api.resolveComplaint(resolveTarget.id, fd);
      setResolveTarget(null);
      setResPhoto(null);
      await loadOverview();
    } catch (err: any) {
      setResolveError(err.message || "Failed to mark complaint as finished.");
    } finally {
      setResolveSubmitting(false);
    }
  };

  const handleReclassify = async (c: Complaint, severity: Severity, road_class: string) => {
    setDrawerError(null);
    try {
      await api.updateClassification(c.id, { severity, road_class });
      await loadOverview();
    } catch (err: any) {
      setDrawerError(err.message || "Failed to update classification.");
    }
  };

  const handleSplitReport = async (complaintId: string, reportId: string) => {
    setDrawerError(null);
    try {
      await api.splitDuplicate(complaintId, reportId);
      await loadOverview();
    } catch (err: any) {
      setDrawerError(err.message || "Failed to split grouped report.");
    }
  };

  const filteredList = (statusFilter?: string) =>
    statusFilter ? complaints.filter((c) => c.status === statusFilter) : complaints;

  const navItems: { id: InspectorTab; label: string; icon: React.ReactNode; badge?: number }[] = [
    { id: "overview", label: t.navOverview, icon: <BarChart3 className="w-4 h-4" /> },
    { id: "unfinished", label: `${t.navUnfinished} (${stats.unfinished ?? 0})`, icon: <Clock className="w-4 h-4" /> },
    { id: "under_review", label: `${t.navUnderReview} (${stats.under_review ?? 0})`, icon: <Wrench className="w-4 h-4" /> },
    { id: "finished", label: `${t.navFinished} (${stats.finished ?? 0})`, icon: <CheckCircle2 className="w-4 h-4" /> },
    { id: "map", label: t.navMapView, icon: <MapIcon className="w-4 h-4" /> },
    { id: "inbox", label: t.navInbox, icon: <Bell className="w-4 h-4" />, badge: unreadCount },
    { id: "feedback", label: `${t.navFeedback} (${feedbackList.length})`, icon: <MessageSquare className="w-4 h-4" /> },
    ...(user.role === "admin"
      ? [{ id: "admin" as InspectorTab, label: t.navAdmin, icon: <Settings className="w-4 h-4" /> }]
      : []),
  ];

  const renderQueue = (items: Complaint[]) => (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
      <div className="xl:col-span-7 space-y-3">
        {items.length === 0 ? (
          <div className="rounded-xl bg-white border border-slate-200 p-8 text-center text-sm text-slate-500">
            No production complaints in this queue. (Demo records remain isolated in Demo Mode.)
          </div>
        ) : (
          items.map((c) => (
            <div
              key={c.id}
              onClick={() => setSelected(c)}
              className={`rounded-xl border p-4 cursor-pointer transition space-y-2.5 ${
                selected?.id === c.id
                  ? "bg-white border-slate-900 ring-2 ring-slate-900/10"
                  : c.is_overdue
                  ? "bg-red-50/40 border-red-300 hover:border-red-400"
                  : "bg-white border-slate-200 hover:border-slate-400"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs font-bold px-2 py-0.5 rounded bg-slate-900 text-white">
                    {c.reference_code}
                  </span>
                  <span className="text-xs font-bold text-slate-700">P = {c.priority_score}</span>
                  <SeverityBadge severity={c.severity} emergency={c.emergency_override} />
                </div>
                <div className="flex items-center gap-1.5">
                  <StatusBadge status={c.status} label={trStatus(c.status, language)} />
                  <VerificationBadge status={c.verification_status} />
                </div>
              </div>

              <div className="flex gap-3">
                {c.primary_photo_url && (
                  <img
                    src={c.primary_photo_url}
                    alt={c.reference_code}
                    className="w-20 h-20 rounded-lg object-cover border border-slate-200 shrink-0"
                  />
                )}
                <div className="space-y-1 text-xs flex-1">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-sm text-slate-900">{trCategory(c.category, language)}</span>
                    <span className="font-semibold text-slate-600">{c.report_count} Citizen(s)</span>
                  </div>
                  <p className="text-slate-700 line-clamp-2">
                    {c.translations?.[language] || c.description_original || "—"}
                  </p>
                  {c.category_mismatch_flagged && (
                    <div className="text-[11px] font-semibold text-amber-800 bg-amber-100 inline-block px-2 py-0.5 rounded">
                      AI Review Flag: Image suggests {c.ai_suggested_category}
                    </div>
                  )}
                  <div className="flex flex-wrap items-center gap-3 text-slate-500 pt-1">
                    <span>{c.road_class}</span>
                    <span>· {c.latitude.toFixed(4)}, {c.longitude.toFixed(4)}</span>
                    {c.status !== "Finished" && (
                      <span className={c.is_overdue ? "text-red-700 font-bold" : "text-slate-600 font-semibold"}>
                        · SLA: {formatCountdown(c.sla_remaining_seconds)}
                      </span>
                    )}
                  </div>
                </div>
              </div>
            </div>
          ))
        )}
      </div>

      {/* Right Inspection Drawer */}
      <div className="xl:col-span-5">
        {selected ? (
          <div className="rounded-xl bg-white border border-slate-200 p-5 space-y-4 sticky top-4">
            <div className="flex items-center justify-between">
              <div>
                <div className="font-mono text-xs font-bold text-slate-500">{selected.reference_code}</div>
                <h3 className="text-lg font-bold text-slate-900">{trCategory(selected.category, language)}</h3>
              </div>
              <StatusBadge status={selected.status} />
            </div>

            {selected.primary_photo_url && (
              <img
                src={selected.primary_photo_url}
                alt="Primary evidence"
                className="w-full h-44 object-cover rounded-lg border border-slate-200"
              />
            )}

            {/* Priority Reasoning */}
            <div className="rounded-lg bg-slate-900 text-slate-100 p-3.5 text-xs space-y-1.5">
              <div className="font-bold text-amber-400">
                Priority Engine: P = {selected.priority_score} ({selected.priority_reasoning?.priority_category})
              </div>
              <div>
                0.40×S({selected.severity_score}) + 0.35×R({selected.regional_score}) + 0.25×D({selected.danger_score})
              </div>
              <div className="text-slate-300">{selected.priority_reasoning?.safety_risk}</div>
            </div>

            {/* Multilingual Original + Translations */}
            <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 text-xs space-y-1">
              <div className="font-bold text-slate-800">
                Original ({selected.original_language.toUpperCase()}):
              </div>
              <div className="text-slate-700">{selected.description_original || "—"}</div>
              {selected.original_language !== language && (
                <div className="pt-1 border-t border-slate-200 text-slate-600">
                  <b>Translated ({language.toUpperCase()}):</b> {selected.translations?.[language] || "—"}
                </div>
              )}
            </div>

            {/* Evidence Verification */}
            {selected.evidence?.[0] && (
              <div className="rounded-lg border border-slate-200 p-3 text-xs space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-800">Evidence Integrity</span>
                  <VerificationBadge status={selected.verification_status} />
                </div>
                <div className="text-slate-600">{selected.evidence[0].verification_notes}</div>
                <div className="font-mono text-[11px] text-slate-500">
                  pHash: {selected.evidence[0].perceptual_hash}
                </div>
              </div>
            )}

            {/* Inspector Road & Severity Reclassification */}
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div>
                <label className="block font-semibold text-slate-600 mb-1">Verify Severity</label>
                <select
                  value={selected.severity}
                  onChange={(e) => handleReclassify(selected, e.target.value as Severity, selected.road_class)}
                  className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 bg-white"
                >
                  {(["Critical", "High", "Medium", "Normal"] as Severity[]).map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block font-semibold text-slate-600 mb-1">Verify Road Class</label>
                <select
                  value={selected.road_class}
                  onChange={(e) => handleReclassify(selected, selected.severity, e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 bg-white"
                >
                  {ROAD_CLASSES.map((rc) => (
                    <option key={rc} value={rc}>{rc}</option>
                  ))}
                </select>
              </div>
            </div>

            {/* Grouped Citizen Reports & Split Duplicate */}
            {selected.reports.length > 1 && (
              <div className="rounded-lg border border-slate-200 p-3 space-y-2 text-xs">
                <div className="font-bold text-slate-800">
                  Grouped Citizen Reports ({selected.reports.length})
                </div>
                {selected.reports.map((r, idx) => (
                  <div key={r.id} className="flex items-center justify-between gap-2 bg-slate-50 p-2 rounded">
                    <div>
                      <div className="font-semibold">{r.citizen_name}</div>
                      <div className="text-slate-500">{r.latitude.toFixed(4)}, {r.longitude.toFixed(4)}</div>
                    </div>
                    {idx > 0 && (
                      <button
                        type="button"
                        onClick={() => handleSplitReport(selected.id, r.id)}
                        className="inline-flex items-center gap-1 px-2 py-1 rounded bg-white border border-slate-300 hover:bg-slate-100 font-semibold"
                      >
                        <Split className="w-3 h-3" /> Split
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}

            {/* Status & Technician Actions */}
            {drawerError && (
              <div className="rounded-lg bg-red-50 border border-red-200 p-2.5 text-xs text-red-700 font-medium">
                {drawerError}
              </div>
            )}
            <div className="space-y-2 pt-2">
              <div className="flex flex-wrap gap-2">
                {selected.status !== "Unfinished" && (
                  <button
                    type="button"
                    onClick={async () => {
                      setDrawerError(null);
                      try {
                        await api.changeStatus(
                          selected.id,
                          "Unfinished",
                          "Returned to Unfinished queue by inspector"
                        );
                        await loadOverview();
                      } catch (err: any) {
                        setDrawerError(err.message || "Failed to update status.");
                      }
                    }}
                    className="py-2 px-3 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 text-xs font-semibold"
                  >
                    Move to Unfinished
                  </button>
                )}
                {selected.status !== "Under Review" && (
                  <button
                    type="button"
                    onClick={async () => {
                      setDrawerError(null);
                      try {
                        await api.changeStatus(
                          selected.id,
                          "Under Review",
                          "Marked Under Review for active field assessment"
                        );
                        await loadOverview();
                      } catch (err: any) {
                        setDrawerError(err.message || "Failed to update status.");
                      }
                    }}
                    className="py-2 px-3 rounded-lg border border-amber-300 bg-amber-50 hover:bg-amber-100 text-amber-900 text-xs font-semibold"
                  >
                    Move to Under Review
                  </button>
                )}
              </div>

              {selected.status !== "Finished" && (
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setAssignError(null);
                      setAssignTarget(selected);
                    }}
                    className="flex-1 py-2 px-3 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold"
                  >
                    Assign Technician (Under Review)
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setResolveError(null);
                      setResolveTarget(selected);
                    }}
                    className="flex-1 py-2 px-3 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold"
                  >
                    Resolve & Mark Finished
                  </button>
                </div>
              )}
            </div>

            {selected.status_history && selected.status_history.length > 0 && (
              <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 text-xs space-y-1.5">
                <div className="font-bold text-slate-800 uppercase tracking-wide text-[11px]">
                  Status Transition History
                </div>
                <div className="space-y-1 max-h-32 overflow-y-auto">
                  {selected.status_history.map((h) => (
                    <div key={h.id} className="flex items-start justify-between gap-2 text-[11px] text-slate-600">
                      <div>
                        <span className="font-semibold text-slate-800">
                          {h.previous_status || "New"} → {h.new_status}
                        </span>
                        {h.notes ? ` · ${h.notes}` : ""}
                      </div>
                      <span className="font-mono text-[10px] text-slate-400 shrink-0">
                        {new Date(h.changed_at).toLocaleString()}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {selected.status === "Finished" && (
              <div className="rounded-lg bg-emerald-50 border border-emerald-200 p-3 text-xs space-y-1.5">
                <div className="font-bold text-emerald-900">
                  {t.inspectorMarkedFinished} ·{" "}
                  {selected.citizen_verified ? t.citizenVerified : t.awaitingCitizenVerification}
                </div>
                {selected.resolution_photo_url && (
                  <img
                    src={selected.resolution_photo_url}
                    alt="Resolution"
                    className="w-full h-32 object-cover rounded border border-emerald-200"
                  />
                )}
              </div>
            )}
          </div>
        ) : (
          <div className="rounded-xl bg-white border border-slate-200 p-8 text-center text-sm text-slate-500">
            Select a complaint from the priority queue to inspect evidence, priority reasoning, and assign technicians.
          </div>
        )}
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex flex-col bg-slate-100">
      <LogoHeader
        language={language}
        onChangeLanguage={onChangeLanguage}
        portalLabel={user.role === "admin" ? "Admin & Inspector" : t.inspectorPortal}
        userName={`${user.full_name}${user.badge_code ? ` (${user.badge_code})` : ""}`}
        onLogout={onLogout}
      />

      <div className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-6 grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Sidebar Navigation */}
        <aside className="lg:col-span-3">
          <div className="rounded-xl bg-slate-900 text-slate-100 p-3 space-y-1 sticky top-4">
            {navItems.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-lg text-xs sm:text-sm font-semibold transition ${
                  tab === item.id
                    ? "bg-slate-800 text-amber-400"
                    : "text-slate-300 hover:bg-slate-800/60 hover:text-white"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  {item.icon}
                  <span>{item.label}</span>
                </span>
                {typeof item.badge === "number" && item.badge > 0 && (
                  <span className="px-1.5 py-0.5 rounded-full text-[10px] bg-amber-500 text-slate-950 font-bold">
                    {item.badge}
                  </span>
                )}
              </button>
            ))}
          </div>
        </aside>

        {/* Main Workspace */}
        <section className="lg:col-span-9 space-y-6">
          {ephemeralWarning && (
            <div className="rounded-xl bg-amber-50 border border-amber-300 p-3.5 text-xs text-amber-950 flex items-start gap-2.5">
              <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
              <div>
                <b>Vercel Ephemeral Storage Mode:</b> Production complaints and new accounts will not persist across serverless instances until <code>DATABASE_URL</code> and <code>SUPABASE_SERVICE_ROLE_KEY</code> are set in Vercel Environment Variables.
              </div>
            </div>
          )}
          {tab === "overview" && (
            <div className="space-y-6">
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                {[
                  ["Total Complaints", stats.total_complaints ?? 0, "text-slate-900"],
                  ["New (24h)", stats.new_complaints ?? 0, "text-slate-900"],
                  ["Unfinished", stats.unfinished ?? 0, "text-slate-900"],
                  ["Under Review", stats.under_review ?? 0, "text-amber-700"],
                  ["Finished", stats.finished ?? 0, "text-emerald-700"],
                  ["Critical", stats.critical ?? 0, "text-red-700"],
                  ["Total Citizen Reports", stats.total_citizen_reports ?? 0, "text-slate-900"],
                  ["Overdue SLA", stats.overdue ?? 0, "text-red-700"],
                ].map(([label, val, cls]) => (
                  <div key={String(label)} className="rounded-xl bg-white border border-slate-200 p-4">
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">{label}</div>
                    <div className={`text-2xl font-bold mt-1 ${cls}`}>{val}</div>
                  </div>
                ))}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="rounded-xl bg-white border border-slate-200 p-4 space-y-2">
                  <h3 className="text-sm font-bold text-slate-900">Category-Wise Statistics</h3>
                  {Object.entries(byCategory).map(([cat, count]) => (
                    <div key={cat} className="flex justify-between text-xs py-1 border-b border-slate-100">
                      <span className="font-medium text-slate-700">{cat}</span>
                      <span className="font-bold text-slate-900">{count}</span>
                    </div>
                  ))}
                  {Object.keys(byCategory).length === 0 && (
                    <p className="text-xs text-slate-500">No production complaints recorded yet.</p>
                  )}
                </div>

                <div className="rounded-xl bg-white border border-slate-200 p-4 space-y-2">
                  <h3 className="text-sm font-bold text-slate-900">Road Classification Breakdown</h3>
                  {Object.entries(byRegion).map(([rc, count]) => (
                    <div key={rc} className="flex justify-between text-xs py-1 border-b border-slate-100">
                      <span className="font-medium text-slate-700">{rc}</span>
                      <span className="font-bold text-slate-900">{count}</span>
                    </div>
                  ))}
                  {Object.keys(byRegion).length === 0 && (
                    <p className="text-xs text-slate-500">No regional data recorded yet.</p>
                  )}
                </div>
              </div>

              <div className="space-y-2">
                <h2 className="text-base font-bold text-slate-900">Priority Queue</h2>
                {renderQueue(complaints)}
              </div>
            </div>
          )}

          {tab === "unfinished" && renderQueue(filteredList("Unfinished"))}
          {tab === "under_review" && renderQueue(filteredList("Under Review"))}
          {tab === "finished" && renderQueue(filteredList("Finished"))}

          {tab === "map" && (
            <div className="space-y-4">
              <h2 className="text-lg font-bold text-slate-900">Interactive Road Intelligence Map</h2>
              <CivicMap
                complaints={complaints}
                roadRegions={roadRegions}
                onSelectComplaint={(c) => setSelected(c)}
                heightClass="h-[520px]"
              />
              {selected && (
                <div className="rounded-xl bg-white border border-slate-200 p-4 text-xs">
                  Selected: <b>{selected.reference_code}</b> — {selected.category} ({selected.status}, P={selected.priority_score})
                </div>
              )}
            </div>
          )}

          {tab === "inbox" && (
            <div className="space-y-3">
              <h2 className="text-lg font-bold text-slate-900">{t.navInbox}</h2>
              {inbox.map((n) => (
                <div
                  key={n.id}
                  className={`rounded-xl border p-4 space-y-2 ${
                    n.is_read ? "bg-white border-slate-200" : "bg-amber-50/40 border-amber-300"
                  }`}
                >
                  <div className="flex justify-between items-start">
                    <div>
                      <div className="text-sm font-bold text-slate-900">
                        {n.title_translations?.[language] || n.title_translations?.en}
                      </div>
                      <p className="text-xs text-slate-700 mt-1">
                        {n.body_translations?.[language] || n.body_translations?.en}
                      </p>
                    </div>
                    {!n.is_read && (
                      <button
                        type="button"
                        onClick={async () => {
                          await api.markRead(n.id);
                          loadOverview();
                        }}
                        className="text-xs font-semibold text-amber-800 hover:underline"
                      >
                        {t.markRead}
                      </button>
                    )}
                  </div>
                  {typeof n.metadata?.feedback_photo_url === "string" && (
                    <img
                      src={n.metadata.feedback_photo_url}
                      alt="Feedback evidence"
                      className="h-28 rounded border border-slate-200 object-cover"
                    />
                  )}
                </div>
              ))}
              {inbox.length === 0 && (
                <div className="rounded-xl bg-white border border-slate-200 p-8 text-center text-sm text-slate-500">
                  No notifications in Inspector Inbox.
                </div>
              )}
            </div>
          )}

          {tab === "feedback" && (
            <div className="space-y-3">
              <h2 className="text-lg font-bold text-slate-900">Citizen Feedback & Evidence</h2>
              {feedbackList.map((fb) => (
                <div key={fb.id} className="rounded-xl bg-white border border-slate-200 p-4 flex gap-4">
                  <img src={fb.photo_url} alt="Feedback" className="w-24 h-24 rounded-lg object-cover border shrink-0" />
                  <div className="text-xs space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-bold text-slate-900">{fb.reference_code}</span>
                      <span
                        className={`px-2 py-0.5 rounded-full font-semibold ${
                          fb.resolved_confirmed ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800"
                        }`}
                      >
                        {fb.resolved_confirmed ? "Citizen Confirmed Resolved" : "Citizen Reported Unresolved"}
                      </span>
                    </div>
                    <div className="font-semibold text-slate-800">{fb.citizen_name}</div>
                    <p className="text-slate-700">{fb.comment || "No written comment."}</p>
                    <div className="text-slate-500">
                      GPS: {fb.latitude.toFixed(5)}, {fb.longitude.toFixed(5)} · {new Date(fb.submitted_at).toLocaleString()}
                    </div>
                  </div>
                </div>
              ))}
              {feedbackList.length === 0 && (
                <div className="rounded-xl bg-white border border-slate-200 p-8 text-center text-sm text-slate-500">
                  No citizen feedback submitted yet.
                </div>
              )}
            </div>
          )}

          {tab === "admin" && user.role === "admin" && (
            <div className="space-y-6">
              {adminMsg && (
                <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-3 text-xs font-semibold text-emerald-900">
                  {adminMsg}
                </div>
              )}

              {/* Inspector Account Management */}
              <div className="rounded-xl bg-white border border-slate-200 p-5 space-y-4">
                <h3 className="text-base font-bold text-slate-900 flex items-center gap-2">
                  <UserPlus className="w-4 h-4" /> Inspector Account Management
                </h3>
                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    await api.createInspector(newInsp);
                    setAdminMsg(`Created inspector ${newInsp.badge_code}`);
                    setNewInsp({
                      full_name: "",
                      mobile_number: "",
                      email: "",
                      password: "",
                      badge_code: "",
                      department: "Public Works & Roads",
                      assigned_zone: "South Zone",
                    });
                    loadOverview();
                  }}
                  className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs"
                >
                  <input
                    required
                    placeholder="Full Name"
                    value={newInsp.full_name}
                    onChange={(e) => setNewInsp({ ...newInsp, full_name: e.target.value })}
                    className="rounded-lg border border-slate-300 px-3 py-2"
                  />
                  <input
                    required
                    placeholder="Mobile (+91...)"
                    value={newInsp.mobile_number}
                    onChange={(e) => setNewInsp({ ...newInsp, mobile_number: e.target.value })}
                    className="rounded-lg border border-slate-300 px-3 py-2"
                  />
                  <input
                    required
                    placeholder="Badge Code (e.g. INSP-202)"
                    value={newInsp.badge_code}
                    onChange={(e) => setNewInsp({ ...newInsp, badge_code: e.target.value })}
                    className="rounded-lg border border-slate-300 px-3 py-2"
                  />
                  <input
                    placeholder="Email"
                    value={newInsp.email}
                    onChange={(e) => setNewInsp({ ...newInsp, email: e.target.value })}
                    className="rounded-lg border border-slate-300 px-3 py-2"
                  />
                  <input
                    required
                    type="password"
                    placeholder="Initial Password"
                    value={newInsp.password}
                    onChange={(e) => setNewInsp({ ...newInsp, password: e.target.value })}
                    className="rounded-lg border border-slate-300 px-3 py-2"
                  />
                  <button
                    type="submit"
                    className="rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-semibold px-4 py-2"
                  >
                    Create Inspector
                  </button>
                </form>

                <div className="divide-y divide-slate-200 text-xs">
                  {inspectors.map((ins) => (
                    <div key={ins.id} className="py-2.5 flex items-center justify-between">
                      <div>
                        <span className="font-bold text-slate-900">{ins.full_name}</span>{" "}
                        <span className="font-mono text-slate-500">({ins.badge_code})</span>
                        <div className="text-slate-500">{ins.mobile_number} · {ins.assigned_zone}</div>
                      </div>
                      <button
                        type="button"
                        onClick={async () => {
                          await api.toggleInspector(ins.id, !ins.is_active);
                          loadOverview();
                        }}
                        className={`px-3 py-1 rounded-full font-semibold ${
                          ins.is_active ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800"
                        }`}
                      >
                        {ins.is_active ? "Active (Deactivate)" : "Inactive (Activate)"}
                      </button>
                    </div>
                  ))}
                </div>
              </div>

              {/* Configurable SLA & Road Regions */}
              <div className="rounded-xl bg-white border border-slate-200 p-5 space-y-3">
                <h3 className="text-base font-bold text-slate-900 flex items-center gap-2">
                  <Layers className="w-4 h-4" /> Configurable SLA Policies
                </h3>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                  {slaConfigs.map((cfg) => (
                    <div key={cfg.severity} className="rounded-lg border border-slate-200 p-3 space-y-1.5">
                      <div className="font-bold text-slate-900">{cfg.severity}</div>
                      <div>Review: {cfg.review_hours}h · Resolve: {cfg.resolution_hours}h</div>
                      <button
                        type="button"
                        onClick={async () => {
                          await api.updateSlaConfig({
                            severity: cfg.severity,
                            review_hours: cfg.review_hours,
                            resolution_hours: Math.max(2, cfg.resolution_hours - 2),
                          });
                          setAdminMsg(`Updated SLA for ${cfg.severity}`);
                          loadOverview();
                        }}
                        className="text-[11px] text-amber-700 font-semibold hover:underline"
                      >
                        Tighten Resolution (-2h)
                      </button>
                    </div>
                  ))}
                </div>
              </div>

              {/* Configurable Road & Regional Classifications */}
              <div className="rounded-xl bg-white border border-slate-200 p-5 space-y-4">
                <h3 className="text-base font-bold text-slate-900 flex items-center gap-2">
                  <MapIcon className="w-4 h-4" /> Road & Regional Importance Classification Config
                </h3>
                <div className="divide-y divide-slate-200 text-xs">
                  {roadRegions.map((rr) => (
                    <div key={rr.id} className="py-2.5 flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="font-bold text-slate-900">
                          {rr.name} <span className="font-mono text-slate-500">({rr.zone_code})</span>
                        </div>
                        <div className="text-slate-600">
                          {rr.road_class} · Importance {rr.importance_score}/100 · Radius {rr.radius_m}m
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={async () => {
                            await api.updateRoadRegion(rr.id, {
                              ...rr,
                              importance_score: Math.max(10, rr.importance_score - 5),
                            });
                            setAdminMsg(`Lowered regional importance for ${rr.name}`);
                            loadOverview();
                          }}
                          className="px-2.5 py-1 rounded border border-slate-300 text-slate-700 hover:bg-slate-50 font-semibold"
                        >
                          -5
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            await api.updateRoadRegion(rr.id, {
                              ...rr,
                              importance_score: Math.min(100, rr.importance_score + 5),
                            });
                            setAdminMsg(`Raised regional importance for ${rr.name}`);
                            loadOverview();
                          }}
                          className="px-2.5 py-1 rounded border border-amber-300 bg-amber-50 text-amber-800 hover:bg-amber-100 font-semibold"
                        >
                          +5
                        </button>
                      </div>
                    </div>
                  ))}
                </div>

                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    await api.createRoadRegion({
                      ...newRegion,
                      importance_score: Number(newRegion.importance_score),
                      sla_review_hours: Number(newRegion.sla_review_hours),
                      sla_resolution_hours: Number(newRegion.sla_resolution_hours),
                      center_lat: Number(newRegion.center_lat),
                      center_lng: Number(newRegion.center_lng),
                      radius_m: Number(newRegion.radius_m),
                    });
                    setAdminMsg(`Added road region ${newRegion.name}`);
                    setNewRegion({ ...newRegion, name: "" });
                    loadOverview();
                  }}
                  className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-2 border-t border-slate-100 text-xs"
                >
                  <input
                    required
                    placeholder="Corridor / Zone Name"
                    value={newRegion.name}
                    onChange={(e) => setNewRegion({ ...newRegion, name: e.target.value })}
                    className="rounded-lg border border-slate-300 px-3 py-2"
                  />
                  <select
                    value={newRegion.road_class}
                    onChange={(e) => setNewRegion({ ...newRegion, road_class: e.target.value })}
                    className="rounded-lg border border-slate-300 px-3 py-2"
                  >
                    {ROAD_CLASSES.map((rc) => (
                      <option key={rc} value={rc}>{rc}</option>
                    ))}
                  </select>
                  <input
                    type="number"
                    min={0}
                    max={100}
                    placeholder="Importance (0-100)"
                    value={newRegion.importance_score}
                    onChange={(e) => setNewRegion({ ...newRegion, importance_score: Number(e.target.value) })}
                    className="rounded-lg border border-slate-300 px-3 py-2"
                  />
                  <input
                    type="number"
                    step="0.0001"
                    placeholder="Center Latitude"
                    value={newRegion.center_lat}
                    onChange={(e) => setNewRegion({ ...newRegion, center_lat: Number(e.target.value) })}
                    className="rounded-lg border border-slate-300 px-3 py-2"
                  />
                  <input
                    type="number"
                    step="0.0001"
                    placeholder="Center Longitude"
                    value={newRegion.center_lng}
                    onChange={(e) => setNewRegion({ ...newRegion, center_lng: Number(e.target.value) })}
                    className="rounded-lg border border-slate-300 px-3 py-2"
                  />
                  <button
                    type="submit"
                    className="rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-semibold px-4 py-2"
                  >
                    Add Road Classification Zone
                  </button>
                </form>
              </div>

              {/* Demo Data Import (CSV / JSON) & Reset */}
              <div className="rounded-xl bg-white border border-slate-200 p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-base font-bold text-slate-900 flex items-center gap-2">
                    <Upload className="w-4 h-4" /> Isolated Demo Sandbox Import (CSV / JSON) & Reset
                  </h3>
                  <div className="flex items-center gap-2">
                    <div className="inline-flex rounded-lg border border-slate-300 p-0.5 text-xs">
                      <button
                        type="button"
                        onClick={() => setDemoMode("json")}
                        className={`px-2.5 py-1 rounded-md font-semibold ${
                          demoMode === "json" ? "bg-slate-900 text-white" : "text-slate-600"
                        }`}
                      >
                        JSON
                      </button>
                      <button
                        type="button"
                        onClick={() => setDemoMode("csv")}
                        className={`px-2.5 py-1 rounded-md font-semibold ${
                          demoMode === "csv" ? "bg-slate-900 text-white" : "text-slate-600"
                        }`}
                      >
                        CSV
                      </button>
                    </div>
                    <button
                      type="button"
                      onClick={async () => {
                        await api.resetDemo();
                        setAdminMsg("Demo environment reset cleanly to baseline.");
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-semibold"
                    >
                      <RotateCcw className="w-3.5 h-3.5" /> Reset Demo Environment
                    </button>
                  </div>
                </div>
                <div className="flex items-center gap-3 text-xs text-slate-600">
                  <label className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border border-slate-300 bg-slate-50 hover:bg-slate-100 cursor-pointer font-semibold">
                    Load .{demoMode.toUpperCase()} File
                    <input
                      type="file"
                      accept={demoMode === "csv" ? ".csv,text/csv" : ".json,application/json"}
                      className="hidden"
                      onChange={async (e) => {
                        const file = e.target.files?.[0];
                        if (!file) return;
                        const text = await file.text();
                        if (demoMode === "csv") setDemoCsv(text);
                        else setDemoJson(text);
                      }}
                    />
                  </label>
                  <span>Strict isolation: imported records stay tagged DEMO and never touch production workloads.</span>
                </div>
                <textarea
                  rows={5}
                  value={demoMode === "csv" ? demoCsv : demoJson}
                  onChange={(e) => (demoMode === "csv" ? setDemoCsv(e.target.value) : setDemoJson(e.target.value))}
                  className="w-full rounded-lg border border-slate-300 p-3 font-mono text-xs"
                />
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      if (demoMode === "csv") {
                        const res = await api.importDemoCsv({ batch_label: "Admin CSV Batch", csv_text: demoCsv });
                        setAdminMsg(`Imported ${res.imported_count} isolated CSV DEMO records: ${res.references.join(", ")}`);
                      } else {
                        const items = JSON.parse(demoJson);
                        const res = await api.importDemoData({ batch_label: "Admin JSON Batch", items });
                        setAdminMsg(`Imported ${res.imported_count} isolated JSON DEMO records: ${res.references.join(", ")}`);
                      }
                    } catch (err: any) {
                      setAdminMsg(err?.message || "Failed to parse demo import payload.");
                    }
                  }}
                  className="px-4 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold"
                >
                  Import {demoMode.toUpperCase()} into Isolated Demo Sandbox
                </button>
              </div>

              {/* Audit Logs */}
              <div className="rounded-xl bg-white border border-slate-200 p-5 space-y-2">
                <h3 className="text-base font-bold text-slate-900">Administrative Audit Trail</h3>
                <div className="max-h-48 overflow-y-auto divide-y divide-slate-100 text-xs">
                  {auditLogs.map((a) => (
                    <div key={a.id} className="py-2 flex justify-between">
                      <span>
                        <b>{a.action}</b> on {a.entity_type} ({a.entity_id.slice(0, 8)})
                      </span>
                      <span className="text-slate-400">{new Date(a.created_at).toLocaleString()}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </section>
      </div>

      {/* Assign Technician Modal */}
      {assignTarget && (
        <div className="fixed inset-0 z-50 bg-slate-950/70 flex items-center justify-center p-4">
          <form onSubmit={handleAssignSubmit} className="bg-white rounded-2xl max-w-md w-full p-6 space-y-4">
            <h3 className="font-bold text-slate-900">
              Assign Lead Technician · {assignTarget.reference_code}
            </h3>
            {assignError && (
              <div className="rounded-lg bg-red-50 border border-red-200 p-2.5 text-xs text-red-700 font-medium">
                {assignError}
              </div>
            )}
            <input
              required
              minLength={2}
              placeholder="Lead Technician Name (e.g. R. Karthikeyan)"
              value={techName}
              onChange={(e) => setTechName(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              required
              minLength={7}
              placeholder="Technician Mobile Number (min 7 chars, e.g. +919840011223)"
              value={techMobile}
              onChange={(e) => setTechMobile(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              placeholder="Assigned Team"
              value={techTeam}
              onChange={(e) => setTechTeam(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <textarea
              rows={2}
              placeholder="Dispatch instructions..."
              value={assignNotes}
              onChange={(e) => setAssignNotes(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setAssignTarget(null)}
                className="flex-1 py-2 rounded-lg border border-slate-300 text-xs font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={assignSubmitting}
                className="flex-1 py-2 rounded-lg bg-slate-900 text-white text-xs font-bold disabled:opacity-60"
              >
                {assignSubmitting ? "Assigning..." : "Assign & Notify Citizens"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Resolve Modal (In-App Camera Required) */}
      {resolveTarget && (
        <div className="fixed inset-0 z-50 bg-slate-950/70 flex items-center justify-center p-4">
          <form onSubmit={handleResolveSubmit} className="bg-white rounded-2xl max-w-lg w-full p-6 space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">
                Resolution Evidence · {resolveTarget.reference_code}
              </h3>
              <button
                type="button"
                onClick={() => setResolveTarget(null)}
                className="text-xs text-slate-500 font-semibold"
              >
                Close
              </button>
            </div>
            {resolveError && (
              <div className="rounded-lg bg-red-50 border border-red-200 p-2.5 text-xs text-red-700 font-medium">
                {resolveError}
              </div>
            )}
            <LiveCameraCapture
              onCapture={(file) => setResPhoto(file)}
              restrictedNote="Resolution closure requires live camera capture."
            />
            <textarea
              rows={2}
              value={resNotes}
              onChange={(e) => setResNotes(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              disabled={!resPhoto || resolveSubmitting}
              className="w-full py-2.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-sm font-bold disabled:opacity-50"
            >
              {resolveSubmitting ? "Saving Resolution..." : "Confirm Resolution & Mark Finished"}
            </button>
          </form>
        </div>
      )}
    </div>
  );
};
