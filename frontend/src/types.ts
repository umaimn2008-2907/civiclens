export type Language = "en" | "ta" | "hi";
export type Role = "citizen" | "inspector" | "admin";
export type Category = "Road Blockage" | "Drainage" | "Pothole" | "Others";
export type ComplaintStatus = "Unfinished" | "Under Review" | "Finished";
export type Severity = "Critical" | "High" | "Medium" | "Normal";
export type VerificationStatus = "Verified" | "Needs Review" | "Suspicious";

export interface User {
  id: string;
  full_name: string;
  mobile_number: string;
  email?: string | null;
  role: Role;
  preferred_language: Language;
  civil_score: number;
  is_active: boolean;
  is_demo?: boolean;
  badge_code?: string;
  department?: string;
  assigned_zone?: string;
  created_at: string;
}

export interface ComplaintReport {
  id: string;
  complaint_id: string;
  citizen_id: string;
  citizen_name: string;
  citizen_lang: Language;
  photo_url: string;
  description_original: string;
  original_language: Language;
  translations: Record<string, string>;
  latitude: number;
  longitude: number;
  location_accuracy_m?: number | null;
  captured_at?: string | null;
  submitted_at: string;
  is_duplicate_contribution: boolean;
  similarity_score: number;
}

export interface EvidenceRecord {
  id: string;
  complaint_id: string;
  report_id: string;
  photo_url: string;
  perceptual_hash: string;
  sha256_hash: string;
  capture_timestamp?: string | null;
  submission_timestamp: string;
  reported_lat: number;
  reported_lng: number;
  exif_lat?: number | null;
  exif_lng?: number | null;
  exif_metadata: Record<string, unknown>;
  gps_distance_m?: number | null;
  reused_image_detected: boolean;
  verification_status: VerificationStatus;
  verification_notes: string;
  ai_analysis: Record<string, unknown>;
}

export interface Assignment {
  id: string;
  complaint_id: string;
  lead_technician_name: string;
  lead_technician_mobile: string;
  assigned_team: string;
  assigned_at: string;
  notes: string;
}

export interface StatusHistoryItem {
  id: string;
  previous_status?: string | null;
  new_status: string;
  inspector_id: string;
  notes: string;
  changed_at: string;
}

export interface FeedbackItem {
  id: string;
  complaint_id: string;
  citizen_id: string;
  citizen_name: string;
  resolved_confirmed: boolean;
  comment: string;
  photo_url: string;
  latitude: number;
  longitude: number;
  submitted_at: string;
  reference_code?: string;
  category?: string;
  road_class?: string;
}

export interface Complaint {
  id: string;
  reference_code: string;
  category: Category;
  ai_suggested_category?: string | null;
  category_mismatch_flagged: boolean;
  description_original: string;
  original_language: Language;
  translations: Record<string, string>;
  latitude: number;
  longitude: number;
  location_accuracy_m?: number | null;
  road_class: string;
  severity: Severity;
  severity_score: number;
  regional_score: number;
  danger_score: number;
  priority_score: number;
  emergency_override: boolean;
  priority_reasoning: {
    formula?: string;
    severity_score_S?: number;
    regional_score_R?: number;
    danger_score_D?: number;
    weighted_score_P?: number;
    emergency_override?: boolean;
    priority_category?: string;
    road_class?: string;
    safety_risk?: string;
  };
  status: ComplaintStatus;
  citizen_verified: boolean;
  report_count: number;
  sla_review_deadline: string;
  sla_resolution_deadline: string;
  sla_remaining_seconds: number;
  is_overdue: boolean;
  is_approaching_deadline: boolean;
  escalated_at?: string | null;
  resolution_photo_url?: string | null;
  resolution_latitude?: number | null;
  resolution_longitude?: number | null;
  resolution_distance_m?: number | null;
  resolved_at?: string | null;
  is_demo: boolean;
  created_at: string;
  primary_photo_url?: string | null;
  verification_status: VerificationStatus;
  reports: ComplaintReport[];
  evidence: EvidenceRecord[];
  assignment?: Assignment | null;
  status_history: StatusHistoryItem[];
  feedback: FeedbackItem[];
  can_submit_feedback?: boolean;
  has_submitted_feedback?: boolean;
}

export interface NotificationItem {
  id: string;
  recipient_id: string;
  complaint_id?: string | null;
  notification_type: string;
  title_translations: Record<string, string>;
  body_translations: Record<string, string>;
  metadata: Record<string, unknown>;
  is_read: boolean;
  is_demo: boolean;
  created_at: string;
}

export interface RoadRegion {
  id: string;
  name: string;
  road_class: string;
  importance_score: number;
  sla_review_hours: number;
  sla_resolution_hours: number;
  zone_code: string;
  center_lat: number;
  center_lng: number;
  radius_m: number;
}
