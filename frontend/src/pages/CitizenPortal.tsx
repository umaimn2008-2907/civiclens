import React, { useEffect, useState } from "react";
import { api } from "../api/client";
import { SeverityBadge, StatusBadge, VerificationBadge } from "../components/Badges";
import { CivicMap } from "../components/CivicMap";
import { LiveCameraCapture } from "../components/LiveCameraCapture";
import { LogoHeader } from "../components/LogoHeader";
import { TRANSLATIONS, trCategory, trStatus } from "../i18n/translations";
import { Category, Complaint, Language, NotificationItem, RoadRegion, User } from "../types";
import {
  Award,
  Bell,
  Camera,
  CheckCircle2,
  FileText,
  Home,
  MapPin,
  Phone,
  PlusCircle,
  User as UserIcon,
  Users,
} from "lucide-react";

type CitizenSection = "home" | "report" | "complaints" | "inbox" | "profile" | "score";

interface Props {
  user: User;
  isDemo: boolean;
  language: Language;
  onChangeLanguage: (lang: Language) => void;
  onLogout: () => void;
  onUserRefresh: (u: User) => void;
}

export const CitizenPortal: React.FC<Props> = ({
  user,
  isDemo,
  language,
  onChangeLanguage,
  onLogout,
  onUserRefresh,
}) => {
  const t = TRANSLATIONS[language];
  const [section, setSection] = useState<CitizenSection>("home");
  const [complaints, setComplaints] = useState<Complaint[]>([]);
  const [mapItems, setMapItems] = useState<Complaint[]>([]);
  const [roadRegions, setRoadRegions] = useState<RoadRegion[]>([]);
  const [inbox, setInbox] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [scoreData, setScoreData] = useState<{ civil_score: number; transactions: any[] }>({
    civil_score: user.civil_score,
    transactions: [],
  });

  // Report workflow state
  const [photoFile, setPhotoFile] = useState<File | null>(null);
  const [photoPreview, setPhotoPreview] = useState<string | null>(null);
  const [capturedAt, setCapturedAt] = useState<string>("");
  const [category, setCategory] = useState<Category>("Pothole");
  const [description, setDescription] = useState("");
  const [coords, setCoords] = useState<{ lat: number; lng: number; acc: number } | null>(null);
  const [locationConfirmed, setLocationConfirmed] = useState(false);
  const [gpsLoading, setGpsLoading] = useState(false);
  const [gpsNote, setGpsNote] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitResult, setSubmitResult] = useState<any | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);

  // Feedback modal state
  const [feedbackTarget, setFeedbackTarget] = useState<Complaint | null>(null);
  const [fbPhoto, setFbPhoto] = useState<File | null>(null);
  const [fbResolved, setFbResolved] = useState(true);
  const [fbComment, setFbComment] = useState("");
  const [fbCoords, setFbCoords] = useState<{ lat: number; lng: number } | null>(null);
  const [fbSubmitting, setFbSubmitting] = useState(false);
  const [fbError, setFbError] = useState<string | null>(null);

  const loadAll = async () => {
    try {
      const [myRes, mapRes, inboxRes, scRes] = await Promise.all([
        api.getMyComplaints(),
        api.getPublicMap(),
        api.getInbox(),
        api.getCivilScore(),
      ]);
      setComplaints(myRes.items || []);
      setMapItems(mapRes.items || []);
      setRoadRegions(mapRes.road_regions || []);
      setInbox(inboxRes.items || []);
      setUnreadCount(inboxRes.unread_count || 0);
      setScoreData({ civil_score: scRes.civil_score, transactions: scRes.transactions || [] });
    } catch {
      // silent refresh error
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleCaptureGps = (target: "report" | "feedback") => {
    setGpsLoading(true);
    setGpsNote(null);
    if (!navigator.geolocation) {
      const fallback = { lat: 13.0635, lng: 80.258, acc: 15 };
      if (target === "report") {
        setCoords(fallback);
        setLocationConfirmed(false);
      } else {
        setFbCoords({ lat: fallback.lat, lng: fallback.lng });
      }
      setGpsNote("Browser Geolocation unavailable; using municipal zone coordinates (verify before submitting).");
      setGpsLoading(false);
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const reading = {
          lat: Number(pos.coords.latitude.toFixed(6)),
          lng: Number(pos.coords.longitude.toFixed(6)),
          acc: Math.round(pos.coords.accuracy || 10),
        };
        if (target === "report") {
          setCoords(reading);
          setLocationConfirmed(false);
        } else {
          setFbCoords({ lat: reading.lat, lng: reading.lng });
        }
        setGpsLoading(false);
      },
      () => {
        // Transparently fall back if user/headless browser denies location
        const fallback = { lat: 13.0638, lng: 80.2584, acc: 12 };
        if (target === "report") {
          setCoords(fallback);
          setLocationConfirmed(false);
        } else {
          setFbCoords({ lat: fallback.lat, lng: fallback.lng });
        }
        setGpsNote("Location permission denied; populated fallback municipal coordinates for confirmation.");
        setGpsLoading(false);
      },
      { enableHighAccuracy: true, timeout: 7000 }
    );
  };

  const handleSubmitComplaint = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitError(null);
    if (!photoFile) {
      setSubmitError("Please capture a live camera photograph first.");
      return;
    }
    if (!coords || !locationConfirmed) {
      setSubmitError("Please capture and confirm your GPS coordinates.");
      return;
    }
    if (category === "Others" && !description.trim()) {
      setSubmitError("Please describe the problem when selecting 'Others'.");
      return;
    }

    setSubmitting(true);
    try {
      const fd = new FormData();
      fd.append("category", category);
      fd.append("description", description);
      fd.append("language", language);
      fd.append("latitude", String(coords.lat));
      fd.append("longitude", String(coords.lng));
      fd.append("accuracy_m", String(coords.acc));
      fd.append("captured_at", capturedAt || new Date().toISOString());
      fd.append("capture_source", "live_camera");
      fd.append("photo", photoFile);

      const res = await api.submitComplaint(fd);
      setSubmitResult(res);
      setPhotoFile(null);
      setPhotoPreview(null);
      setDescription("");
      setLocationConfirmed(false);
      await loadAll();
      try {
        const me = await api.getMe();
        onUserRefresh(me);
      } catch {
        // scoreData was already updated by loadAll()
      }
    } catch (err: any) {
      setSubmitError(err.message || "Submission failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmitFeedback = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!feedbackTarget || !fbPhoto) {
      setFbError("Please capture a live verification photograph first.");
      return;
    }
    const loc = fbCoords || { lat: feedbackTarget.latitude, lng: feedbackTarget.longitude };
    setFbError(null);
    setFbSubmitting(true);
    try {
      const fd = new FormData();
      fd.append("resolved_confirmed", String(fbResolved));
      fd.append("comment", fbComment);
      fd.append("latitude", String(loc.lat));
      fd.append("longitude", String(loc.lng));
      fd.append("capture_source", "live_camera");
      fd.append("photo", fbPhoto);
      await api.submitFeedback(feedbackTarget.id, fd);
      setFeedbackTarget(null);
      setFbPhoto(null);
      setFbComment("");
      setFbCoords(null);
      await loadAll();
      try {
        const me = await api.getMe();
        onUserRefresh(me);
      } catch {
        // scoreData updated via loadAll()
      }
    } catch (err: any) {
      setFbError(err.message || "Failed to submit feedback.");
    } finally {
      setFbSubmitting(false);
    }
  };

  const handleLangChange = async (newLang: Language) => {
    onChangeLanguage(newLang);
    try {
      const updated = await api.updateLanguage(newLang);
      onUserRefresh(updated);
    } catch {
      // ignore
    }
  };

  const navItems: { id: CitizenSection; label: string; icon: React.ReactNode; badge?: number }[] = [
    { id: "home", label: t.navHome, icon: <Home className="w-4 h-4" /> },
    { id: "report", label: t.navReport, icon: <PlusCircle className="w-4 h-4" /> },
    { id: "complaints", label: t.navMyComplaints, icon: <FileText className="w-4 h-4" />, badge: complaints.length },
    { id: "inbox", label: t.navInbox, icon: <Bell className="w-4 h-4" />, badge: unreadCount },
    { id: "score", label: t.navCivilScore, icon: <Award className="w-4 h-4" /> },
    { id: "profile", label: t.navProfile, icon: <UserIcon className="w-4 h-4" /> },
  ];

  return (
    <div className="min-h-screen flex flex-col bg-slate-100">
      <LogoHeader
        language={language}
        onChangeLanguage={handleLangChange}
        portalLabel={t.citizenPortal}
        userName={user.full_name}
        isDemo={isDemo}
        onLogout={onLogout}
      />

      {/* Horizontal Sub-Navigation */}
      <nav className="bg-white border-b border-slate-200 sticky top-0 z-20">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 flex items-center gap-1 overflow-x-auto">
          {navItems.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setSection(item.id)}
              className={`flex items-center gap-2 px-3.5 py-3 text-xs sm:text-sm font-semibold border-b-2 whitespace-nowrap transition ${
                section === item.id
                  ? "border-slate-900 text-slate-900"
                  : "border-transparent text-slate-500 hover:text-slate-800"
              }`}
            >
              {item.icon}
              <span>{item.label}</span>
              {typeof item.badge === "number" && item.badge > 0 && (
                <span className="px-1.5 py-0.5 text-[10px] rounded-full bg-amber-500 text-slate-950 font-bold">
                  {item.badge}
                </span>
              )}
            </button>
          ))}
        </div>
      </nav>

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-6 space-y-6">
        {section === "home" && (
          <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div className="rounded-xl bg-slate-900 text-white p-5 flex items-center justify-between shadow-sm">
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-amber-400">
                    {t.navCivilScore}
                  </div>
                  <div className="text-3xl font-bold mt-1">{scoreData.civil_score} pts</div>
                  <div className="text-xs text-slate-400 mt-1">
                    {isDemo ? "Isolated Demo Score" : "+3 per report · +2 per feedback"}
                  </div>
                </div>
                <Award className="w-10 h-10 text-amber-400" />
              </div>

              <div className="rounded-xl bg-white border border-slate-200 p-5 flex items-center justify-between">
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    {t.navMyComplaints}
                  </div>
                  <div className="text-3xl font-bold text-slate-900 mt-1">{complaints.length}</div>
                  <div className="text-xs text-slate-500 mt-1">
                    {complaints.filter((c) => c.status === "Finished").length} {t.statusFinished}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setSection("report")}
                  className="px-3.5 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-xs"
                >
                  + {t.navReport}
                </button>
              </div>

              <div className="rounded-xl bg-white border border-slate-200 p-5 flex items-center justify-between">
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    {t.navInbox}
                  </div>
                  <div className="text-3xl font-bold text-slate-900 mt-1">{unreadCount}</div>
                  <div className="text-xs text-slate-500 mt-1">Unread updates</div>
                </div>
                <button
                  type="button"
                  onClick={() => setSection("inbox")}
                  className="px-3.5 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-semibold text-xs"
                >
                  Open Inbox
                </button>
              </div>
            </div>

            <div className="rounded-xl bg-white border border-slate-200 p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-bold text-slate-900">Active Road & Civic Issue Map</h2>
                <span className="text-xs text-slate-500">{mapItems.length} active pins</span>
              </div>
              <CivicMap complaints={mapItems} roadRegions={roadRegions} heightClass="h-80" />
            </div>
          </div>
        )}

        {section === "report" && (
          <div className="max-w-3xl mx-auto space-y-5">
            <h1 className="text-xl font-bold text-slate-900">{t.reportTitle}</h1>

            {submitResult && (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 space-y-2 text-sm text-emerald-900">
                <div className="font-bold flex items-center gap-2">
                  <CheckCircle2 className="w-5 h-5 text-emerald-600" />
                  {submitResult.is_duplicate
                    ? submitResult.duplicate_message
                    : `Submitted: ${submitResult.complaint.reference_code}`}
                </div>
                <div className="text-xs text-emerald-800 flex flex-wrap gap-3">
                  <span>Civil Score +{submitResult.points_awarded} (Total: {submitResult.civil_score})</span>
                  <span>Evidence: {submitResult.verification_status}</span>
                  <span>Priority Score: {submitResult.complaint.priority_score} ({submitResult.complaint.severity})</span>
                  {submitResult.ai_analysis?.category_mismatch_flagged && (
                    <span className="text-amber-800 font-semibold">
                      AI Flag: Photo suggests {submitResult.ai_analysis.suggested_category} (flagged for inspector review)
                    </span>
                  )}
                </div>
                {isDemo && (
                  <div className="text-[11px] font-semibold text-amber-800 bg-amber-100 rounded px-2.5 py-1">
                    Demo Sandbox Mode: This ticket is isolated from the live Inspector Portal. Sign in with a genuine Citizen account to test Inspector technician assignment.
                  </div>
                )}
              </div>
            )}

            {submitError && (
              <div className="rounded-xl border border-red-200 bg-red-50 p-3.5 text-sm text-red-700 font-medium">
                {submitError}
              </div>
            )}

            <form onSubmit={handleSubmitComplaint} className="space-y-5">
              {/* Step A: Live Camera */}
              <div className="rounded-xl bg-white border border-slate-200 p-5 space-y-3">
                <h2 className="text-sm font-bold text-slate-900">{t.stepCamera}</h2>
                <LiveCameraCapture
                  captureLabel={t.capturePhoto}
                  retakeLabel={t.retakePhoto}
                  restrictedNote={t.cameraRestricted}
                  onCapture={(file, url, ts) => {
                    setPhotoFile(file);
                    setPhotoPreview(url);
                    setCapturedAt(ts);
                  }}
                />
              </div>

              {/* Step B: Category & Multilingual Description */}
              <div className="rounded-xl bg-white border border-slate-200 p-5 space-y-3">
                <h2 className="text-sm font-bold text-slate-900">{t.stepCategory}</h2>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                  {(["Road Blockage", "Drainage", "Pothole", "Others"] as Category[]).map((cat) => (
                    <button
                      key={cat}
                      type="button"
                      onClick={() => setCategory(cat)}
                      className={`py-2.5 px-3 rounded-lg text-xs sm:text-sm font-semibold border transition ${
                        category === cat
                          ? "bg-slate-900 text-white border-slate-900"
                          : "bg-slate-50 text-slate-700 border-slate-300 hover:bg-slate-100"
                      }`}
                    >
                      {trCategory(cat, language)}
                    </button>
                  ))}
                </div>
                <textarea
                  rows={3}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  required={category === "Others"}
                  placeholder={category === "Others" ? t.othersPlaceholder : t.optionalDescPlaceholder}
                  className="w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-slate-800"
                />
              </div>

              {/* Step C: Location Capture */}
              <div className="rounded-xl bg-white border border-slate-200 p-5 space-y-3">
                <h2 className="text-sm font-bold text-slate-900">{t.stepLocation}</h2>
                <div className="flex flex-wrap items-center gap-3">
                  <button
                    type="button"
                    onClick={() => handleCaptureGps("report")}
                    disabled={gpsLoading}
                    className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-white text-xs sm:text-sm font-semibold"
                  >
                    <MapPin className="w-4 h-4 text-amber-400" />
                    {gpsLoading ? "Locating..." : t.addLocation}
                  </button>
                  {coords && (
                    <span className="text-xs font-mono bg-slate-100 border border-slate-300 px-3 py-1.5 rounded-lg text-slate-800">
                      {coords.lat}, {coords.lng} (±{coords.acc}m)
                    </span>
                  )}
                </div>
                {gpsNote && <p className="text-xs text-amber-700">{gpsNote}</p>}
                {coords && (
                  <label className="flex items-center gap-2 text-xs sm:text-sm text-slate-800 font-medium cursor-pointer">
                    <input
                      type="checkbox"
                      checked={locationConfirmed}
                      onChange={(e) => setLocationConfirmed(e.target.checked)}
                      className="rounded border-slate-400"
                    />
                    <span>{t.confirmLocation}</span>
                  </label>
                )}
              </div>

              {/* Step D: Summary */}
              <div className="rounded-xl bg-slate-900 text-slate-100 p-5 space-y-3">
                <h2 className="text-sm font-bold text-amber-400">{t.stepSummary}</h2>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div>
                    <div className="text-slate-400">Category</div>
                    <div className="font-semibold text-white">{trCategory(category, language)}</div>
                  </div>
                  <div>
                    <div className="text-slate-400">Coordinates</div>
                    <div className="font-semibold text-white">
                      {coords ? `${coords.lat}, ${coords.lng}` : "Not captured yet"}
                    </div>
                  </div>
                  <div className="sm:col-span-2">
                    <div className="text-slate-400">Description</div>
                    <div className="text-slate-200">{description || "—"}</div>
                  </div>
                </div>
                {photoPreview && (
                  <img src={photoPreview} alt="Summary preview" className="h-24 rounded-lg border border-slate-700 object-cover" />
                )}
                <div className="flex flex-wrap gap-2 text-[11px]">
                  <span className={`px-2 py-0.5 rounded-full font-semibold ${photoFile ? "bg-emerald-500/20 text-emerald-300" : "bg-red-500/20 text-red-300"}`}>
                    1. Live Photo: {photoFile ? "Ready" : "Required"}
                  </span>
                  <span className={`px-2 py-0.5 rounded-full font-semibold ${coords ? "bg-emerald-500/20 text-emerald-300" : "bg-red-500/20 text-red-300"}`}>
                    2. GPS Coordinates: {coords ? "Captured" : "Required"}
                  </span>
                  <span className={`px-2 py-0.5 rounded-full font-semibold ${locationConfirmed ? "bg-emerald-500/20 text-emerald-300" : "bg-amber-500/20 text-amber-300"}`}>
                    3. Location Confirm: {locationConfirmed ? "Confirmed" : "Check box above"}
                  </span>
                </div>
                {submitError && (
                  <div className="rounded-lg border border-red-400 bg-red-950/70 p-2.5 text-xs text-red-200 font-medium">
                    {submitError}
                  </div>
                )}
                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full py-3 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-sm transition disabled:opacity-60"
                >
                  {submitting ? "Verifying Evidence & Submitting..." : t.submitReport}
                </button>
              </div>
            </form>
          </div>
        )}

        {section === "complaints" && (
          <div className="space-y-4">
            <h1 className="text-xl font-bold text-slate-900">{t.navMyComplaints}</h1>
            {complaints.length === 0 ? (
              <div className="rounded-xl bg-white border border-slate-200 p-8 text-center text-sm text-slate-500">
                No civic complaints submitted yet.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {complaints.map((c) => (
                  <div key={c.id} className="rounded-xl bg-white border border-slate-200 overflow-hidden flex flex-col">
                    <div className="p-4 space-y-3 flex-1">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono text-xs font-bold text-slate-900 bg-slate-100 px-2 py-1 rounded">
                          {c.reference_code}
                        </span>
                        <div className="flex items-center gap-1.5">
                          <StatusBadge status={c.status} label={trStatus(c.status, language)} />
                          <SeverityBadge severity={c.severity} emergency={c.emergency_override} />
                        </div>
                      </div>

                      <div className="flex gap-3">
                        {c.primary_photo_url && (
                          <img
                            src={c.primary_photo_url}
                            alt={c.reference_code}
                            className="w-24 h-24 rounded-lg object-cover border border-slate-200 shrink-0"
                          />
                        )}
                        <div className="space-y-1 text-xs">
                          <div className="font-bold text-slate-900 text-sm">{trCategory(c.category, language)}</div>
                          <p className="text-slate-700">{c.translations?.[language] || c.description_original || "—"}</p>
                          <div className="text-slate-500 flex flex-wrap gap-2 pt-1">
                            <span className="inline-flex items-center gap-1">
                              <Users className="w-3.5 h-3.5" /> {c.report_count} Citizen(s)
                            </span>
                            <span>· {c.road_class}</span>
                          </div>
                          <VerificationBadge status={c.verification_status} />
                        </div>
                      </div>

                      {c.assignment && (
                        <div className="rounded-lg bg-slate-900 text-slate-100 p-3 flex items-center justify-between gap-2 text-xs">
                          <div>
                            <div className="text-amber-400 font-semibold">Lead Technician</div>
                            <div className="font-bold">{c.assignment.lead_technician_name}</div>
                            <div className="text-slate-400">{c.assignment.assigned_team} · {c.assignment.lead_technician_mobile}</div>
                          </div>
                          <a
                            href={`tel:${c.assignment.lead_technician_mobile}`}
                            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold"
                          >
                            <Phone className="w-3.5 h-3.5" />
                            <span>{t.callTechnician}</span>
                          </a>
                        </div>
                      )}

                      {c.status === "Finished" && (
                        <div className="rounded-lg bg-emerald-50 border border-emerald-200 p-3 space-y-2 text-xs">
                          <div className="flex items-center justify-between">
                            <span className="font-bold text-emerald-900">{t.inspectorMarkedFinished}</span>
                            <span
                              className={`px-2 py-0.5 rounded-full font-semibold ${
                                c.citizen_verified
                                  ? "bg-emerald-600 text-white"
                                  : "bg-amber-200 text-amber-950"
                              }`}
                            >
                              {c.citizen_verified ? t.citizenVerified : t.awaitingCitizenVerification}
                            </span>
                          </div>
                          {c.resolution_photo_url && (
                            <img
                              src={c.resolution_photo_url}
                              alt="Resolution evidence"
                              className="w-full h-32 object-cover rounded-md border border-emerald-200"
                            />
                          )}
                          {c.can_submit_feedback && (
                            <button
                              type="button"
                              onClick={() => {
                                setFeedbackTarget(c);
                                setFbPhoto(null);
                                setFbResolved(true);
                                setFbComment("");
                              }}
                              className="w-full py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-semibold"
                            >
                              {t.submitFeedback}
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {section === "inbox" && (
          <div className="space-y-4 max-w-3xl">
            <h1 className="text-xl font-bold text-slate-900">{t.navInbox}</h1>
            {inbox.length === 0 ? (
              <div className="rounded-xl bg-white border border-slate-200 p-8 text-center text-sm text-slate-500">
                Inbox is empty.
              </div>
            ) : (
              inbox.map((n) => {
                const techMobile = n.metadata?.technician_mobile as string | undefined;
                const resPhoto = n.metadata?.resolution_photo_url as string | undefined;
                return (
                  <div
                    key={n.id}
                    className={`rounded-xl border p-4 space-y-2 ${
                      n.is_read ? "bg-white border-slate-200" : "bg-amber-50/40 border-amber-300"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-3">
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
                            loadAll();
                          }}
                          className="text-xs font-semibold text-amber-800 hover:underline shrink-0"
                        >
                          {t.markRead}
                        </button>
                      )}
                    </div>
                    {techMobile && (
                      <a
                        href={`tel:${techMobile}`}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-semibold"
                      >
                        <Phone className="w-3.5 h-3.5 text-amber-400" />
                        <span>{t.callTechnician}: {techMobile}</span>
                      </a>
                    )}
                    {resPhoto && (
                      <img src={resPhoto} alt="Resolution" className="h-28 rounded-lg border border-slate-200 object-cover" />
                    )}
                    <div className="text-[11px] text-slate-400">{new Date(n.created_at).toLocaleString()}</div>
                  </div>
                );
              })
            )}
          </div>
        )}

        {section === "score" && (
          <div className="space-y-4 max-w-3xl">
            <div className="rounded-xl bg-slate-900 text-white p-6 flex items-center justify-between">
              <div>
                <div className="text-xs font-semibold uppercase tracking-wider text-amber-400">
                  {t.civilScoreTitle}
                </div>
                <div className="text-4xl font-bold mt-1">{scoreData.civil_score} pts</div>
                <p className="text-xs text-slate-400 mt-1">
                  +3 points per civic report contribution · +2 points per finished complaint feedback
                </p>
              </div>
              <Award className="w-12 h-12 text-amber-400" />
            </div>

            <div className="rounded-xl bg-white border border-slate-200 divide-y divide-slate-200">
              {scoreData.transactions.map((tx) => (
                <div key={tx.id} className="p-4 flex items-center justify-between text-sm">
                  <div>
                    <div className="font-semibold text-slate-900">{tx.description}</div>
                    <div className="text-xs text-slate-500">
                      {tx.reference_code} · {tx.category} · {new Date(tx.created_at).toLocaleString()}
                    </div>
                  </div>
                  <span className="px-2.5 py-1 rounded-full bg-emerald-100 text-emerald-800 font-bold text-xs">
                    +{tx.points} pts
                  </span>
                </div>
              ))}
              {scoreData.transactions.length === 0 && (
                <div className="p-6 text-center text-sm text-slate-500">No score transactions yet.</div>
              )}
            </div>
          </div>
        )}

        {section === "profile" && (
          <div className="max-w-xl rounded-xl bg-white border border-slate-200 p-6 space-y-4">
            <h1 className="text-lg font-bold text-slate-900">{t.navProfile}</h1>
            <div className="grid grid-cols-2 gap-3 text-sm">
              <div>
                <div className="text-xs text-slate-500">{t.fullName}</div>
                <div className="font-semibold">{user.full_name}</div>
              </div>
              <div>
                <div className="text-xs text-slate-500">{t.mobileNumber}</div>
                <div className="font-semibold">{user.mobile_number}</div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Email</div>
                <div className="font-semibold">{user.email || "—"}</div>
              </div>
              <div>
                <div className="text-xs text-slate-500">{t.navCivilScore}</div>
                <div className="font-bold text-amber-600">{scoreData.civil_score} pts</div>
              </div>
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">{t.preferredLanguage}</label>
              <select
                value={language}
                onChange={(e) => handleLangChange(e.target.value as Language)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
              >
                <option value="en">English</option>
                <option value="ta">தமிழ் (Tamil)</option>
                <option value="hi">हिन्दी (Hindi)</option>
              </select>
            </div>
          </div>
        )}
      </main>

      {/* Feedback Modal with Live Camera */}
      {feedbackTarget && (
        <div className="fixed inset-0 z-50 bg-slate-950/70 flex items-center justify-center p-4">
          <form
            onSubmit={handleSubmitFeedback}
            className="bg-white rounded-2xl max-w-lg w-full p-6 space-y-4 shadow-xl max-h-[90vh] overflow-y-auto"
          >
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900">
                Feedback for {feedbackTarget.reference_code}
              </h3>
              <button
                type="button"
                onClick={() => setFeedbackTarget(null)}
                className="text-xs text-slate-500 hover:text-slate-800 font-semibold"
              >
                Close
              </button>
            </div>

            <LiveCameraCapture
              onCapture={(file) => setFbPhoto(file)}
              restrictedNote="Feedback requires live in-app camera capture."
            />

            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => handleCaptureGps("feedback")}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 text-white text-xs font-semibold"
              >
                <MapPin className="w-3.5 h-3.5 text-amber-400" />
                Capture Feedback GPS
              </button>
              <span className="text-xs font-mono text-slate-600">
                {fbCoords ? `${fbCoords.lat}, ${fbCoords.lng}` : `${feedbackTarget.latitude}, ${feedbackTarget.longitude}`}
              </span>
            </div>

            <div className="space-y-2 text-sm">
              <div className="font-semibold text-slate-800">Does the issue appear resolved?</div>
              <div className="flex gap-3">
                <button
                  type="button"
                  onClick={() => setFbResolved(true)}
                  className={`flex-1 py-2 rounded-lg border text-xs font-bold ${
                    fbResolved ? "bg-emerald-600 text-white border-emerald-600" : "bg-slate-50 text-slate-700"
                  }`}
                >
                  Yes, Verified Resolved
                </button>
                <button
                  type="button"
                  onClick={() => setFbResolved(false)}
                  className={`flex-1 py-2 rounded-lg border text-xs font-bold ${
                    !fbResolved ? "bg-red-600 text-white border-red-600" : "bg-slate-50 text-slate-700"
                  }`}
                >
                  No, Still Unresolved
                </button>
              </div>
            </div>

            <textarea
              rows={3}
              value={fbComment}
              onChange={(e) => setFbComment(e.target.value)}
              placeholder="Write your inspection feedback..."
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />

            {fbError && (
              <div className="rounded-lg bg-red-50 border border-red-200 p-2.5 text-xs text-red-700 font-medium">
                {fbError}
              </div>
            )}

            <button
              type="submit"
              disabled={!fbPhoto || fbSubmitting}
              className="w-full py-2.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-sm disabled:opacity-50"
            >
              {fbSubmitting ? "Submitting..." : t.submitFeedback}
            </button>
          </form>
        </div>
      )}
    </div>
  );
};
