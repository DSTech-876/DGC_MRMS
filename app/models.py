from typing import Optional
from datetime import datetime, date, time
from sqlmodel import SQLModel, Field

class Staff(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    display: str = Field(index=True)
    role: str = "requestor"
    branch: str
    ext: str = ""
    mobile: str = ""
    cug: str = ""
    office: str = ""
    floor: str = ""
    email: str = ""
    password_hash: str = ""

class MeetingRequest(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    booking_id: str = Field(index=True, unique=True)
    request_date: date
    requested_by: str = Field(index=True)
    requester_contact: str = ""
    requester_branch: str = ""
    requester_extension: str = ""
    requester_mobile: str = ""
    requester_cug: str = ""
    requester_office: str = ""
    verification_email: str = ""
    start_date: date
    end_date: date
    start_time: time
    end_time: time
    location: str
    purpose: str = ""
    meeting_type: str = ""
    confidential: str = "Open"
    expected_attendee: str = ""
    attendees_details: str = ""
    equipment_checklist: str = ""
    status: str = "Pending"
    submitted_ts: datetime = Field(default_factory=datetime.utcnow)


class MeetingAttendee(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    meeting_id: int = Field(index=True, foreign_key="meetingrequest.id")
    attendee_name: str = Field(index=True)


class PropertyIncident(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str = Field(index=True)
    incident_date: date = Field(index=True)
    location: str = Field(index=True)
    category: str = ""
    priority: str = "Medium"
    description: str
    reported_by: str = ""
    assigned_to: str = ""
    status: str = "Open"
    resolution_notes: str = ""
    created_ts: datetime = Field(default_factory=datetime.utcnow)
    updated_ts: datetime = Field(default_factory=datetime.utcnow)


class MessengerRequest(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    request_id: str = Field(index=True, unique=True)
    request_date: date
    requested_by: str = Field(index=True)
    requester_contact: str = ""
    branch: str = ""
    contact_extension: str = ""
    requester_office: str = ""
    verification_email: str = ""
    pickup_location: str = ""
    delivery_type: str = ""
    destination_name: str = ""
    destination_area: str = ""
    item_type: str = ""
    urgency_level: str = "Normal"
    required_by_date: Optional[date] = None
    required_by_time: Optional[time] = None
    notes: str = ""
    status: str = "Pending"
    submitted_ts: datetime = Field(default_factory=datetime.utcnow)


class IncidentReport(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    incident_id: str = Field(index=True, unique=True)
    location: str = Field(index=True)
    incident_type: str = ""
    incident_date: date
    incident_time: time
    reported_by: str = ""
    verification_email: str = ""
    witnessed_by: str = ""
    description: str
    actions_taken: str = ""
    proposal: str = ""
    reported_to: str = ""
    confidential: bool = True
    status: str = "Reported"
    submitted_ts: datetime = Field(default_factory=datetime.utcnow)


class MaintenanceReport(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    maintenance_id: str = Field(index=True, unique=True)
    room_code: str = Field(index=True)
    category: str
    priority: str = "Medium"
    description: str
    reported_by: str = ""
    verification_email: str = ""
    photo_name: str = ""
    lifecycle_status: str = "Reported"
    inspection_date: Optional[date] = None
    findings: str = ""
    vendor: str = ""
    quote_status: str = ""
    target_completion: Optional[date] = None
    closeout_notes: str = ""
    pm_tag: bool = False
    submitted_ts: datetime = Field(default_factory=datetime.utcnow)
    updated_ts: datetime = Field(default_factory=datetime.utcnow)


class BlackoutDate(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    service_affected: str
    start_date: date
    end_date: date
    all_day: bool = True
    start_time: Optional[time] = None
    end_time: Optional[time] = None
    reason_category: str
    public_message: str
    created_by: str = ""
    created_ts: datetime = Field(default_factory=datetime.utcnow)


class PostAssignment(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    post_name: str = Field(index=True)
    post_id: str = Field(index=True)
    extension: str = ""
    room_code: str = ""
    branch: str = ""
    system_role: str = ""
    assigned_individual: str = ""
    assignment_status: str = "Substantive"
    leave_status: str = "Active"
    effective_start: Optional[date] = None
    effective_end: Optional[date] = None


class SLASetting(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True)
    target_hours: int
    updated_by: str = ""
    updated_ts: datetime = Field(default_factory=datetime.utcnow)


class AuditLog(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    event_type: str = Field(index=True)
    record_type: str = ""
    record_id: str = ""
    details: str = ""
    actor: str = ""
    event_ts: datetime = Field(default_factory=datetime.utcnow)
