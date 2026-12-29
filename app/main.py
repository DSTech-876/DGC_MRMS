from fastapi import FastAPI, Request, Form, Depends, HTTPException, UploadFile, File
from fastapi.responses import RedirectResponse, HTMLResponse, FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from datetime import datetime, date, time
import re
import logging
import io
import csv
from pathlib import Path

from sqlmodel import Session, select
from .db import init_db, get_session
from .seed import (
    seed_if_empty,
    get_lists,
    LIST_CATEGORIES,
    get_list_categories,
    add_list_item,
    remove_list_item,
    email_notifications_enabled,
    set_email_notifications_enabled,
)
from .models import (
    MeetingRequest,
    MessengerRequest,
    MeetingAttendee,
    PropertyIncident,
    Staff,
    IncidentReport,
    MaintenanceReport,
    BlackoutDate,
    PostAssignment,
    SLASetting,
    AuditLog,
)
from .utils import (
    next_meeting_booking_id,
    next_messenger_request_id,
    staff_autofill,
    check_meeting_conflict,
    staff_email,
    staff_emails_for_names,
    staff_emails_for_roles,
    staff_can_submit_requests,
)
from .auth import (
    authenticate_user,
    can_manage_incidents,
    can_view_requests,
    current_role,
    hash_password,
    is_admin,
    is_superadmin,
)
from .config import SECRET_KEY
from .notifications import (
    notify_meeting_submitted,
    notify_meeting_status,
    notify_messenger_submitted,
    notify_messenger_status,
    send_test_email,
)

# Configure logging so email errors are visible in the console
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

app = FastAPI(title="DGC Requests & Approvals")
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY)
templates = Jinja2Templates(directory="app/templates")
app.mount("/static", StaticFiles(directory="app/static"), name="static")
LOGO_PATH = Path("cropped-Logo.png")
SYSTEM_LIST_LABELS = {
    "meeting_locations": "Meeting Locations",
    "branches": "Branches",
    "meeting_types": "Meeting Types",
    "confidential_opts": "Confidentiality Options",
    "urgency_levels": "Urgency Levels",
    "delivery_types": "Delivery Types",
    "item_types": "Item Types",
    "goj_agencies": "GOJ Agencies",
}
STAFF_ROLES = ["superadmin", "admin", "property_officer", "requestor", "messenger"]


@app.get("/logo")
def logo():
    if LOGO_PATH.exists():
        return FileResponse(LOGO_PATH)
    raise HTTPException(status_code=404, detail="Logo not found")


@app.get("/uploads/{filename}")
def uploaded_photo(filename: str, request: Request):
    if not can_view_requests(request):
        return RedirectResponse("/login", status_code=303)
    path = (Path("uploads") / filename).resolve()
    if Path("uploads").resolve() not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Attachment not found")
    return FileResponse(path)

@app.on_event("startup")
def startup():
    init_db()
    seed_if_empty()

def lists(session: Session):
    return get_lists(session)


def split_attendees(raw_text: str) -> list[str]:
    if not raw_text:
        return []
    parts = re.split(r"[\n,;]+", raw_text)
    return [p.strip() for p in parts if p.strip()]


def dedupe_keep_order(values: list[str]) -> list[str]:
    seen = set()
    cleaned: list[str] = []
    for v in values:
        key = v.casefold()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(v)
    return cleaned


def add_audit(session: Session, event_type: str, record_type: str, record_id: str,
              details: str = "", actor: str = "") -> None:
    session.add(AuditLog(
        event_type=event_type,
        record_type=record_type,
        record_id=record_id,
        details=details,
        actor=actor or "Open submission",
    ))


def next_sequential_id(session: Session, model, id_field: str, prefix: str,
                       width: int = 0) -> str:
    last = session.exec(select(model).order_by(model.id.desc())).first()
    n = 1 if not last else last.id + 1
    number = str(n).zfill(width) if width else str(n)
    return f"{prefix}{number}"


def attendees_from_legacy(m: MeetingRequest) -> list[str]:
    values: list[str] = []
    if m.expected_attendee:
        values.append(m.expected_attendee.strip())
    values.extend(split_attendees(m.attendees_details))
    return dedupe_keep_order([v for v in values if v])


def normalize_form_attendees(raw_attendees: str | list[str], other_attendees: str) -> list[str]:
    selected: list[str]
    if isinstance(raw_attendees, list):
        selected = raw_attendees
    elif raw_attendees.strip():
        selected = [raw_attendees]
    else:
        selected = []

    return dedupe_keep_order([a.strip() for a in selected if a and a.strip()] + split_attendees(other_attendees))


def render_admin_settings(request: Request, session: Session, error: str | None = None, success: str | None = None):
    return templates.TemplateResponse("admin_system.html", {
        "request": request,
        "admin": True,
        "superadmin": is_superadmin(request),
        "error": error,
        "success": success,
        "labels": SYSTEM_LIST_LABELS,
        "categories": sorted(LIST_CATEGORIES),
        "lists": get_list_categories(session),
        "email_notifications_enabled": email_notifications_enabled(),
    })

@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse("home.html", {
        "request": request,
        "admin": can_view_requests(request),
        "superadmin": is_superadmin(request),
    })

@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return templates.TemplateResponse("login.html", {
        "request": request,
        "error": None,
        "admin": can_view_requests(request),
        "superadmin": is_superadmin(request),
    })

@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...), session: Session = Depends(get_session)):
    role = authenticate_user(username, password, session)
    if role:
        request.session.clear()
        request.session["role"] = role
        destination = "/incidents" if role == "property_officer" else "/admin" if role in {"admin", "superadmin"} else "/"
        return RedirectResponse(destination, status_code=303)
    return templates.TemplateResponse("login.html", {
        "request": request,
        "error": "Invalid credentials",
        "admin": False,
        "superadmin": False,
    })

@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)

@app.get("/meetings/new", response_class=HTMLResponse)
def meeting_new(request: Request, session: Session = Depends(get_session)):
    l = lists(session)
    requestors = [
        s for s in l["staff"]
        if str(s.get("role", "requestor")).strip().casefold() in {"requestor", "admin", "superadmin"}
    ]
    return templates.TemplateResponse("meeting_new.html", {
        "request": request,
        "admin": can_view_requests(request),
        "superadmin": is_superadmin(request),
        "requestors": requestors,
        "staff": l["staff"],
        "locations": l["meeting_locations"],
        "meeting_types": l["meeting_types"],
        "confidential_opts": l["confidential_opts"],
    })


@app.get("/meetings/availability")
def meeting_availability(month: str, session: Session = Depends(get_session)):
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise HTTPException(status_code=422, detail="Month must use YYYY-MM format.")
    try:
        month_start = date.fromisoformat(f"{month}-01")
        if month_start.year == date.max.year and month_start.month == 12:
            raise ValueError("Month is out of range.")
        next_month = date(
            month_start.year + (month_start.month == 12),
            1 if month_start.month == 12 else month_start.month + 1,
            1,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Month is out of range.") from exc
    month_end = date.fromordinal(next_month.toordinal() - 1)
    meetings = session.exec(
        select(MeetingRequest)
        .where(MeetingRequest.status != "Declined")
        .where(MeetingRequest.start_date <= month_end)
        .where(MeetingRequest.end_date >= month_start)
    ).all()
    return JSONResponse([
        {
            "start": max(m.start_date, month_start).isoformat(),
            "end": min(m.end_date, month_end).isoformat(),
            "location": m.location,
        }
        for m in meetings
    ])


@app.post("/meetings/new")
def meeting_create(
    request: Request,
    request_date: date = Form(...),
    requested_by: str = Form(...),
    verification_email: str = Form(...),
    start_date: date = Form(...),
    end_date: date = Form(...),
    start_time: str = Form(...),
    end_time: str = Form(...),
    location: str = Form(...),
    purpose: str = Form(""),
    meeting_type: str = Form(""),
    confidential: str = Form("Open"),
    equipment_checklist: str | list[str] = Form(default=[]),
    attendees: str | list[str] = Form(default=[]),
    other_attendees: str = Form(""),
    session: Session = Depends(get_session),
):
    verification_email = verification_email.strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", verification_email):
        raise HTTPException(status_code=400, detail="A valid DGC email verification address is required.")
    if not staff_can_submit_requests(session, requested_by):
        return templates.TemplateResponse("error.html", {"request": request, "admin": is_admin(request),
            "title":"Invalid Requestor",
            "message":"Selected requester role cannot submit requests. Please choose a user with requestor/admin/superadmin role."})

    st = datetime.strptime(start_time, "%H:%M").time()
    et = datetime.strptime(end_time, "%H:%M").time()
    start_dt = datetime.combine(start_date, st)
    end_dt = datetime.combine(end_date, et)
    if end_dt <= start_dt:
        return templates.TemplateResponse("error.html", {"request": request, "admin": is_admin(request),
            "title":"Invalid Booking Time",
            "message":"The booking end date and time must be after its start date and time."}, status_code=400)
    equipment_checklist = (
        "; ".join(equipment_checklist)
        if isinstance(equipment_checklist, list)
        else equipment_checklist
    )
    conflict = check_meeting_conflict(
        session,
        start_dt,
        end_dt,
        location,
        gap_minutes=20,
        equipment=equipment_checklist,
    )
    if conflict:
        return templates.TemplateResponse("error.html", {"request": request, "admin": is_admin(request),
            "title":"Meeting Conflict",
            "message": f"Conflict with existing booking {conflict.booking_id} at {conflict.location}. 20-minute gap required."})
    blackouts = session.exec(
        select(BlackoutDate).where(BlackoutDate.start_date <= end_date).where(BlackoutDate.end_date >= start_date)
    ).all()
    for blackout in blackouts:
        room_blocked = blackout.service_affected == "All Services / Compound-Wide" or (
            blackout.service_affected == "Specific Meeting Room(s)"
            and location in (blackout.public_message or "")
        )
        if room_blocked:
            return templates.TemplateResponse("error.html", {
                "request": request,
                "admin": is_admin(request),
                "title": "Blackout Date Conflict",
                "message": blackout.public_message,
            }, status_code=409)

    normalized = normalize_form_attendees(attendees, other_attendees)
    if not normalized:
        return templates.TemplateResponse("error.html", {"request": request, "admin": is_admin(request),
            "title":"Missing Attendees",
            "message":"Please choose at least one attendee or provide attendee names."})

    booking_id = next_meeting_booking_id(session)
    auto = staff_autofill(session, requested_by)
    m = MeetingRequest(
        booking_id=booking_id,
        request_date=request_date,
        requested_by=requested_by,
        requester_contact=auto.get("contact",""),
        requester_branch=auto.get("branch",""),
        requester_extension=auto.get("ext",""),
        requester_mobile=auto.get("mobile",""),
        requester_cug=auto.get("cug",""),
        requester_office=auto.get("office",""),
        verification_email=verification_email,
        start_date=start_date, end_date=end_date,
        start_time=st, end_time=et,
        location=location,
        purpose=purpose,
        meeting_type=meeting_type,
        confidential=confidential,
        expected_attendee=normalized[0],
        attendees_details="; ".join(normalized),
        equipment_checklist="; ".join(equipment_checklist) if isinstance(equipment_checklist, list) else equipment_checklist,
        status="Pending",
    )
    session.add(m)
    session.commit()
    session.refresh(m)

    for attendee in normalized:
        session.add(MeetingAttendee(meeting_id=m.id, attendee_name=attendee))
    add_audit(session, "Submitted", "Meeting", m.booking_id,
              f"{requested_by} requested {location} on {start_date} {start_time}-{end_time}",
              requested_by)
    session.commit()

    req_email = staff_email(session, requested_by)
    att_emails = staff_emails_for_names(session, normalized)
    admin_emails = staff_emails_for_roles(session, ["admin", "superadmin"])
    to_emails = list(dict.fromkeys(e for e in [req_email] + att_emails + admin_emails if e))
    notify_meeting_submitted(
        booking_id=m.booking_id,
        requested_by=requested_by,
        start_date=m.start_date,
        start_time=m.start_time,
        end_date=m.end_date,
        end_time=m.end_time,
        location=location,
        purpose=purpose,
        meeting_type=meeting_type,
        attendees=normalized,
        to_emails=to_emails,
    )
    return RedirectResponse("/thanks", status_code=303)

@app.get("/messenger/new", response_class=HTMLResponse)
def messenger_new(request: Request, session: Session = Depends(get_session)):
    l = lists(session)
    requestors = [
        s for s in l["staff"]
        if str(s.get("role", "requestor")).strip().casefold() in {"requestor", "admin", "superadmin"}
    ]
    return templates.TemplateResponse("messenger_new.html", {
        "request": request,
        "admin": can_view_requests(request),
        "superadmin": is_superadmin(request),
        "requestors": requestors,
        "staff": l["staff"],
        "delivery_types": l["delivery_types"],
        "item_types": l["item_types"],
        "urgency_levels": l["urgency_levels"],
        "goj_agencies": l["goj_agencies"],
    })

@app.post("/messenger/new")
def messenger_create(
    request: Request,
    request_date: date = Form(...),
    requested_by: str = Form(...),
    verification_email: str = Form(...),
    pickup_location: str = Form(""),
    delivery_type: str = Form(""),
    destination_name: str = Form(""),
    destination_area: str = Form(""),
    item_type: str = Form(""),
    urgency_level: str = Form("Normal"),
    required_by_date: str = Form(""),
    required_by_time: str = Form(""),
    notes: str = Form(""),
    session: Session = Depends(get_session),
):
    verification_email = verification_email.strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", verification_email):
        raise HTTPException(status_code=400, detail="A valid DGC email verification address is required.")
    if not staff_can_submit_requests(session, requested_by):
        return templates.TemplateResponse("error.html", {"request": request, "admin": is_admin(request),
            "title":"Invalid Requestor",
            "message":"Selected requester role cannot submit requests. Please choose a user with requestor/admin/superadmin role."})

    if urgency_level in ("Urgent","Critical") and (not required_by_date or not required_by_time):
        return templates.TemplateResponse("error.html", {"request": request, "admin": is_admin(request),
            "title":"Missing Required By",
            "message":"Urgent/Critical requests must include Required By Date AND Time."})
    req_id = next_messenger_request_id(session)
    auto = staff_autofill(session, requested_by)
    rbd = datetime.strptime(required_by_date, "%Y-%m-%d").date() if required_by_date else None
    rbt = datetime.strptime(required_by_time, "%H:%M").time() if required_by_time else None
    r = MessengerRequest(
        request_id=req_id,
        request_date=request_date,
        requested_by=requested_by,
        requester_contact=auto.get("contact",""),
        branch=auto.get("branch",""),
        contact_extension=auto.get("ext",""),
        requester_office=auto.get("office",""),
        verification_email=verification_email,
        pickup_location=pickup_location,
        delivery_type=delivery_type,
        destination_name=destination_name,
        destination_area=destination_area,
        item_type=item_type,
        urgency_level=urgency_level,
        required_by_date=rbd,
        required_by_time=rbt,
        notes=notes,
        status="Pending",
    )
    session.add(r)
    add_audit(session, "Submitted", "Bearer", r.request_id,
              f"{requested_by} requested pickup at {pickup_location}", requested_by)
    session.commit()

    req_email = staff_email(session, requested_by)
    ops_emails = staff_emails_for_roles(session, ["messenger", "admin", "superadmin"])
    to_emails = list(dict.fromkeys(e for e in [req_email] + ops_emails if e))
    notify_messenger_submitted(
        request_id=r.request_id,
        requested_by=requested_by,
        pickup_location=pickup_location,
        delivery_type=delivery_type,
        destination_name=destination_name,
        destination_area=destination_area,
        item_type=item_type,
        urgency_level=urgency_level,
        required_by_date=rbd,
        required_by_time=rbt,
        to_email=to_emails,
    )
    return RedirectResponse("/thanks", status_code=303)


@app.get("/calendar", response_class=HTMLResponse)
def public_calendar(request: Request, session: Session = Depends(get_session)):
    meetings = session.exec(select(MeetingRequest).where(MeetingRequest.status != "Declined").order_by(MeetingRequest.start_date)).all()
    messengers = session.exec(select(MessengerRequest).order_by(MessengerRequest.request_date.desc())).all()
    blackouts = session.exec(select(BlackoutDate).order_by(BlackoutDate.start_date)).all()
    events = []
    for m in meetings:
        restricted = m.confidential in {"Confidential", "Restricted"}
        events.append({
            "title": "Booked - Restricted" if restricted else f"{m.location} - {m.purpose or 'Meeting'}",
            "start": datetime.combine(m.start_date, m.start_time).isoformat(),
            "end": datetime.combine(m.end_date, m.end_time).isoformat(),
            "className": "event-approved" if m.status == "Approved" else "event-pending",
        })
    for r in messengers:
        if r.status in {"In Transit", "Delivered", "Completed", "Approved"}:
            events.append({
                "title": f"{r.request_id} - Bearer",
                "start": (datetime.combine(r.request_date, r.required_by_time or time(9, 0))).isoformat(),
                "end": (datetime.combine(r.request_date, r.required_by_time or time(9, 30))).isoformat(),
                "className": "event-bearer",
            })
    for b in blackouts:
        events.append({
            "title": b.public_message or f"Unavailable - {b.reason_category}",
            "start": datetime.combine(b.start_date, b.start_time or time(0, 0)).isoformat(),
            "end": datetime.combine(b.end_date, b.end_time or time(23, 59)).isoformat(),
            "className": "event-blackout",
        })
    return templates.TemplateResponse("calendar.html", {
        "request": request,
        "admin": can_view_requests(request),
        "superadmin": is_superadmin(request),
        "events": events,
        "blackouts": blackouts,
    })


@app.get("/guardhouse", response_class=HTMLResponse)
def guardhouse(request: Request, session: Session = Depends(get_session)):
    today = date.today()
    meetings = session.exec(
        select(MeetingRequest)
        .where(MeetingRequest.status == "Approved")
        .where(MeetingRequest.start_date <= today)
        .where(MeetingRequest.end_date >= today)
        .order_by(MeetingRequest.start_time)
    ).all()
    external = [m for m in meetings if m.meeting_type == "External Visitor Meeting"]
    bearers = session.exec(
        select(MessengerRequest)
        .where(MessengerRequest.request_date == today)
        .where(MessengerRequest.status.in_(["Approved", "In Transit", "Delivered"]))
        .order_by(MessengerRequest.submitted_ts)
    ).all()
    return templates.TemplateResponse("guardhouse.html", {
        "request": request,
        "admin": can_view_requests(request),
        "superadmin": is_superadmin(request),
        "external": external,
        "bearers": bearers,
        "today": today,
    })


@app.get("/incidents/report", response_class=HTMLResponse)
def incident_report_form(request: Request, session: Session = Depends(get_session)):
    l = lists(session)
    return templates.TemplateResponse("incident_report_new.html", {
        "request": request,
        "admin": can_view_requests(request),
        "superadmin": is_superadmin(request),
        "staff": l["staff"],
        "locations": l.get("meeting_locations", []),
    })


@app.post("/incidents/report")
def incident_report_submit(
    request: Request,
    location: str = Form(...),
    incident_type: str = Form(...),
    incident_date: date = Form(...),
    incident_time: str = Form(...),
    reported_by: str = Form(...),
    verification_email: str = Form(...),
    witnessed_by: str = Form(""),
    description: str = Form(...),
    actions_taken: str = Form(""),
    proposal: str = Form(""),
    reported_to: str = Form(""),
    session: Session = Depends(get_session),
):
    verification_email = verification_email.strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", verification_email):
        raise HTTPException(status_code=400, detail="A valid DGC email verification address is required.")
    incident_id = next_sequential_id(session, IncidentReport, "incident_id", "INC-DGC-", 0)
    incident_time_value = datetime.strptime(incident_time, "%H:%M").time()
    confidential = incident_type.casefold() in {"staff conduct", "insubordination", "refusal of duty"}
    record = IncidentReport(
        incident_id=incident_id,
        location=location,
        incident_type=incident_type,
        incident_date=incident_date,
        incident_time=incident_time_value,
        reported_by=reported_by,
        verification_email=verification_email,
        witnessed_by=witnessed_by,
        description=description,
        actions_taken=actions_taken,
        proposal=proposal,
        reported_to=reported_to,
        confidential=confidential,
    )
    session.add(record)
    add_audit(session, "Submitted", "Incident", incident_id,
              f"{reported_by} reported {incident_type} at {location}", reported_by)
    session.commit()
    return RedirectResponse(f"/thanks?id={incident_id}", status_code=303)


@app.get("/maintenance/new", response_class=HTMLResponse)
def maintenance_form(request: Request, session: Session = Depends(get_session)):
    l = lists(session)
    return templates.TemplateResponse("maintenance_new.html", {
        "request": request,
        "admin": can_view_requests(request),
        "superadmin": is_superadmin(request),
        "staff": l["staff"],
        "locations": l.get("meeting_locations", []),
    })


@app.post("/maintenance/new")
async def maintenance_submit(
    request: Request,
    room_code: str = Form(...),
    category: str = Form(...),
    priority: str = Form(...),
    description: str = Form(...),
    reported_by: str = Form(...),
    verification_email: str = Form(...),
    pm_tag: str = Form("0"),
    photo: UploadFile = File(None),
    session: Session = Depends(get_session),
):
    verification_email = verification_email.strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", verification_email):
        raise HTTPException(status_code=400, detail="A valid DGC email verification address is required.")
    photo_name = ""
    if photo and photo.filename:
        safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", Path(photo.filename).name)
        photo_name = safe_name
        upload_dir = Path("uploads")
        upload_dir.mkdir(parents=True, exist_ok=True)
        photo_name = f"{datetime.utcnow().strftime('%Y%m%d%H%M%S')}_{safe_name}"
        with (upload_dir / photo_name).open("wb") as out:
            out.write(await photo.read())
    maintenance_id = next_sequential_id(session, MaintenanceReport, "maintenance_id", "MNT-DGC-", 0)
    record = MaintenanceReport(
        maintenance_id=maintenance_id,
        room_code=room_code,
        category=category,
        priority=priority,
        description=description,
        reported_by=reported_by,
        verification_email=verification_email,
        photo_name=photo_name,
        pm_tag=pm_tag == "1",
    )
    session.add(record)
    add_audit(session, "Submitted", "Maintenance", maintenance_id,
              f"{reported_by} reported {priority} {category} at {room_code}", reported_by)
    session.commit()
    return RedirectResponse(f"/thanks?id={maintenance_id}", status_code=303)

@app.get("/thanks", response_class=HTMLResponse)
def thanks(request: Request, id: str = ""):
    return templates.TemplateResponse("thanks.html", {
        "request": request,
        "admin": can_view_requests(request),
        "superadmin": is_superadmin(request),
        "tracking_id": id,
    })


@app.get("/lookup", response_class=HTMLResponse)
def lookup_form(request: Request, tracking_id: str = "", session: Session = Depends(get_session)):
    record = None
    record_type = ""
    tracking_id = tracking_id.strip()
    if tracking_id:
        if tracking_id.startswith("MEETDGC"):
            record = session.exec(select(MeetingRequest).where(MeetingRequest.booking_id == tracking_id)).first()
            record_type = "Meeting"
        elif tracking_id.startswith("M-NGR-DGC"):
            record = session.exec(select(MessengerRequest).where(MessengerRequest.request_id == tracking_id)).first()
            record_type = "Bearer"
        elif tracking_id.startswith("INC-DGC"):
            record = session.exec(select(IncidentReport).where(IncidentReport.incident_id == tracking_id)).first()
            record_type = "Incident"
        elif tracking_id.startswith("MNT-DGC"):
            record = session.exec(select(MaintenanceReport).where(MaintenanceReport.maintenance_id == tracking_id)).first()
            record_type = "Maintenance"
    return templates.TemplateResponse("lookup.html", {
        "request": request,
        "admin": can_view_requests(request),
        "superadmin": is_superadmin(request),
        "tracking_id": tracking_id,
        "record": record,
        "record_type": record_type,
    })

@app.get("/my-requests", response_class=HTMLResponse)
def my_requests(request: Request, name: str = "", session: Session = Depends(get_session)):
    l = lists(session)
    requestors = [
        s for s in l["staff"]
        if str(s.get("role", "requestor")).strip().casefold() in {"requestor", "admin", "superadmin"}
    ]
    meetings: list = []
    messenger_reqs: list = []
    attendee_lookup: dict[int, list[str]] = {}

    if name.strip():
        meetings = session.exec(
            select(MeetingRequest)
            .where(MeetingRequest.requested_by == name.strip())
            .order_by(MeetingRequest.submitted_ts.desc())
        ).all()
        messenger_reqs = session.exec(
            select(MessengerRequest)
            .where(MessengerRequest.requested_by == name.strip())
            .order_by(MessengerRequest.submitted_ts.desc())
        ).all()
        if meetings:
            meeting_ids = [m.id for m in meetings]
            attendees = session.exec(
                select(MeetingAttendee).where(MeetingAttendee.meeting_id.in_(meeting_ids))
            ).all()
            for a in attendees:
                attendee_lookup.setdefault(a.meeting_id, []).append(a.attendee_name)
            for m in meetings:
                if m.id not in attendee_lookup:
                    attendee_lookup[m.id] = attendees_from_legacy(m)

    return templates.TemplateResponse("my_requests.html", {
        "request": request,
        "admin": can_view_requests(request),
        "superadmin": is_superadmin(request),
        "requestors": requestors,
        "selected_name": name.strip(),
        "meetings": meetings,
        "messenger_reqs": messenger_reqs,
        "attendee_lookup": attendee_lookup,
    })

@app.get("/admin", response_class=HTMLResponse)
def admin_dashboard(request: Request, session: Session = Depends(get_session)):
    if not can_view_requests(request):
        return RedirectResponse("/login", status_code=303)
    pending_meet = session.exec(select(MeetingRequest).where(MeetingRequest.status=="Pending").order_by(MeetingRequest.submitted_ts.desc())).all()
    pending_msg = session.exec(select(MessengerRequest).where(MessengerRequest.status=="Pending").order_by(MessengerRequest.submitted_ts.desc())).all()

    # Meetings in progress: Approved meetings whose time window includes now
    now = datetime.now()
    approved_meetings = session.exec(select(MeetingRequest).where(MeetingRequest.status=="Approved")).all()
    in_progress_meet = []
    for m in approved_meetings:
        start_dt = datetime.combine(m.start_date, m.start_time)
        end_dt = datetime.combine(m.end_date, m.end_time)
        if start_dt <= now <= end_dt:
            in_progress_meet.append(m)

    # Summary counts
    all_meetings = session.exec(select(MeetingRequest)).all()
    all_messenger = session.exec(select(MessengerRequest)).all()
    meeting_counts: dict[str, int] = {}
    for m in all_meetings:
        meeting_counts[m.status] = meeting_counts.get(m.status, 0) + 1
    messenger_counts: dict[str, int] = {}
    for r in all_messenger:
        messenger_counts[r.status] = messenger_counts.get(r.status, 0) + 1

    # Recent approved/declined/completed meetings and messenger requests
    non_pending_meet = session.exec(
        select(MeetingRequest).where(MeetingRequest.status != "Pending")
        .order_by(MeetingRequest.submitted_ts.desc())
    ).all()
    non_pending_msg = session.exec(
        select(MessengerRequest).where(MessengerRequest.status != "Pending")
        .order_by(MessengerRequest.submitted_ts.desc())
    ).all()

    attendees = session.exec(select(MeetingAttendee)).all()
    attendee_lookup: dict[int, list[str]] = {}
    for a in attendees:
        attendee_lookup.setdefault(a.meeting_id, []).append(a.attendee_name)

    all_meet_ids = set(m.id for m in pending_meet) | set(m.id for m in in_progress_meet) | set(m.id for m in non_pending_meet)
    for mid in all_meet_ids:
        if mid not in attendee_lookup:
            match = next((m for m in all_meetings if m.id == mid), None)
            if match:
                attendee_lookup[mid] = attendees_from_legacy(match)

    return templates.TemplateResponse("admin.html", {
        "request": request,
        "admin": True,
        "superadmin": is_superadmin(request),
        "pending_meet": pending_meet,
        "pending_msg": pending_msg,
        "in_progress_meet": in_progress_meet,
        "non_pending_meet": non_pending_meet,
        "non_pending_msg": non_pending_msg,
        "meeting_counts": meeting_counts,
        "messenger_counts": messenger_counts,
        "total_meetings": len(all_meetings),
        "total_messenger": len(all_messenger),
        "attendee_lookup": attendee_lookup,
    })


@app.get("/admin/system", response_class=HTMLResponse)
def admin_system_settings(request: Request, session: Session = Depends(get_session)):
    if not is_superadmin(request):
        return RedirectResponse("/login", status_code=303)
    return render_admin_settings(request, session)


@app.post("/admin/system/add")
def admin_system_add(
    request: Request,
    category: str = Form(...),
    value: str = Form(...),
    session: Session = Depends(get_session),
):
    if not is_superadmin(request):
        return RedirectResponse("/login", status_code=303)

    if category not in LIST_CATEGORIES:
        return render_admin_settings(request, session, error="Invalid settings category.")

    if not add_list_item(category, value):
        return render_admin_settings(
            request,
            session,
            error="Could not add value. It may be blank or already exists.",
        )

    return RedirectResponse("/admin/system", status_code=303)


@app.post("/admin/system/remove")
def admin_system_remove(
    request: Request,
    category: str = Form(...),
    value: str = Form(...),
    session: Session = Depends(get_session),
):
    if not is_superadmin(request):
        return RedirectResponse("/login", status_code=303)

    if category not in LIST_CATEGORIES:
        return render_admin_settings(request, session, error="Invalid settings category.")

    if not remove_list_item(category, value):
        return render_admin_settings(
            request,
            session,
            error="Could not remove value. It may no longer exist.",
        )

    return RedirectResponse("/admin/system", status_code=303)


@app.post("/admin/system/notifications")
def admin_system_notifications_toggle(
    request: Request,
    email_notifications_enabled_value: str = Form("0"),
):
    if not is_superadmin(request):
        return RedirectResponse("/login", status_code=303)
    set_email_notifications_enabled(email_notifications_enabled_value == "1")
    return RedirectResponse("/admin/system", status_code=303)


@app.post("/admin/system/test-email")
def admin_test_email(
    request: Request,
    test_email_address: str = Form(...),
    session: Session = Depends(get_session),
):
    if not is_superadmin(request):
        return RedirectResponse("/login", status_code=303)
    result = send_test_email(test_email_address)
    error = None if result == "ok" else result
    success = "Test email sent successfully!" if result == "ok" else None
    return templates.TemplateResponse("admin_system.html", {
        "request": request,
        "admin": True,
        "superadmin": is_superadmin(request),
        "error": error,
        "success": success,
        "labels": SYSTEM_LIST_LABELS,
        "categories": sorted(LIST_CATEGORIES),
        "lists": get_list_categories(session),
        "email_notifications_enabled": email_notifications_enabled(),
    })


@app.get("/admin/users", response_class=HTMLResponse)
def admin_users(request: Request, session: Session = Depends(get_session)):
    if not can_view_requests(request):
        return RedirectResponse("/login", status_code=303)
    users = session.exec(select(Staff).order_by(Staff.display)).all()
    return templates.TemplateResponse("admin_users.html", {
        "request": request,
        "admin": True,
        "superadmin": is_superadmin(request),
        "roles": STAFF_ROLES,
        "users": users,
        "error": None,
    })


@app.post("/admin/users")
def admin_user_add(
    request: Request,
    display: str = Form(...),
    branch: str = Form(""),
    ext: str = Form(""),
    mobile: str = Form(""),
    cug: str = Form(""),
    office: str = Form(""),
    floor: str = Form(""),
    email: str = Form(""),
    role: str = Form("requestor"),
    session: Session = Depends(get_session),
):
    if not is_superadmin(request):
        return RedirectResponse("/login", status_code=303)

    display_clean = display.strip()
    if not display_clean:
        users = session.exec(select(Staff).order_by(Staff.display)).all()
        return templates.TemplateResponse("admin_users.html", {
            "request": request,
            "admin": True,
            "superadmin": True,
            "roles": STAFF_ROLES,
            "users": users,
            "error": "Display name is required.",
        })

    existing = session.exec(select(Staff)).all()
    if any(u.display.casefold() == display_clean.casefold() for u in existing):
        users = session.exec(select(Staff).order_by(Staff.display)).all()
        return templates.TemplateResponse("admin_users.html", {
            "request": request,
            "admin": True,
            "superadmin": True,
            "roles": STAFF_ROLES,
            "users": users,
            "error": f"A user named '{display_clean}' already exists.",
        })
    email_clean = email.strip()
    if email_clean and any(u.email.casefold() == email_clean.casefold() for u in existing):
        users = session.exec(select(Staff).order_by(Staff.display)).all()
        return templates.TemplateResponse("admin_users.html", {
            "request": request,
            "admin": True,
            "superadmin": True,
            "roles": STAFF_ROLES,
            "users": users,
            "error": "A staff account with that email already exists.",
        })

    role_clean = role.strip().casefold()
    if role_clean not in STAFF_ROLES:
        role_clean = "requestor"

    session.add(Staff(
        display=display_clean,
        role=role_clean,
        branch=branch.strip(),
        ext=ext.strip(),
        mobile=mobile.strip(),
        cug=cug.strip(),
        office=office.strip(),
        floor=floor.strip(),
        email=email_clean,
    ))
    session.commit()
    return RedirectResponse("/admin/users", status_code=303)


@app.post("/admin/users/{uid}/update")
def admin_user_update(
    request: Request,
    uid: int,
    display: str = Form(...),
    branch: str = Form(""),
    ext: str = Form(""),
    mobile: str = Form(""),
    cug: str = Form(""),
    office: str = Form(""),
    floor: str = Form(""),
    email: str = Form(""),
    role: str = Form("requestor"),
    session: Session = Depends(get_session),
):
    if not is_superadmin(request):
        return RedirectResponse("/login", status_code=303)

    user = session.get(Staff, uid)
    if not user:
        return RedirectResponse("/admin/users", status_code=303)

    display_clean = display.strip()
    if not display_clean:
        return RedirectResponse("/admin/users", status_code=303)

    existing = session.exec(select(Staff)).all()
    if any(u.id != uid and u.display.casefold() == display_clean.casefold() for u in existing):
        return RedirectResponse("/admin/users", status_code=303)
    email_clean = email.strip()
    if email_clean and any(u.id != uid and u.email.casefold() == email_clean.casefold() for u in existing):
        return RedirectResponse("/admin/users", status_code=303)

    role_clean = role.strip().casefold()
    if role_clean not in STAFF_ROLES:
        role_clean = "requestor"

    user.display = display_clean
    user.role = role_clean
    user.branch = branch.strip()
    user.ext = ext.strip()
    user.mobile = mobile.strip()
    user.cug = cug.strip()
    user.office = office.strip()
    user.floor = floor.strip()
    user.email = email_clean
    session.add(user)
    session.commit()
    return RedirectResponse("/admin/users", status_code=303)


@app.post("/admin/users/{uid}/delete")
def admin_user_delete(request: Request, uid: int, session: Session = Depends(get_session)):
    if not is_superadmin(request):
        return RedirectResponse("/login", status_code=303)
    user = session.get(Staff, uid)
    if user:
        session.delete(user)
        session.commit()
    return RedirectResponse("/admin/users", status_code=303)


@app.post("/admin/users/{uid}/reset-password")
def admin_user_reset_password(
    request: Request,
    uid: int,
    password: str = Form(...),
    session: Session = Depends(get_session),
):
    if not can_view_requests(request):
        return RedirectResponse("/login", status_code=303)
    user = session.get(Staff, uid)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if len(password) < 12:
        users = session.exec(select(Staff).order_by(Staff.display)).all()
        return templates.TemplateResponse("admin_users.html", {
            "request": request,
            "admin": True,
            "superadmin": is_superadmin(request),
            "roles": STAFF_ROLES,
            "users": users,
            "error": "Password must be at least 12 characters.",
        }, status_code=400)
    user.password_hash = hash_password(password)
    session.add(user)
    session.commit()
    return RedirectResponse("/admin/users", status_code=303)


@app.post("/admin/meetings/{mid}/status")
def admin_meeting_status(
    request: Request,
    mid: int,
    status: str = Form(...),
    new_start_date: str = Form(""),
    new_start_time: str = Form(""),
    new_end_date: str = Form(""),
    new_end_time: str = Form(""),
    new_location: str = Form(""),
    reason: str = Form(""),
    session: Session = Depends(get_session),
):
    if not can_view_requests(request):
        return RedirectResponse("/login", status_code=303)
    m = session.get(MeetingRequest, mid)
    if m:
        if status in {"Postponed", "Rescheduled"}:
            if status == "Rescheduled":
                if not all([new_start_date, new_start_time, new_end_date, new_end_time]):
                    raise HTTPException(status_code=400, detail="Rescheduled bookings require new date and time fields.")
                new_start = datetime.combine(
                    datetime.strptime(new_start_date, "%Y-%m-%d").date(),
                    datetime.strptime(new_start_time, "%H:%M").time(),
                )
                new_end = datetime.combine(
                    datetime.strptime(new_end_date, "%Y-%m-%d").date(),
                    datetime.strptime(new_end_time, "%H:%M").time(),
                )
                if new_end <= new_start:
                    raise HTTPException(status_code=400, detail="New booking end must be after the start.")
                target_location = new_location.strip() or m.location
                conflict = check_meeting_conflict(
                    session, new_start, new_end, target_location,
                    gap_minutes=20, equipment=m.equipment_checklist,
                )
                if conflict and conflict.id != m.id:
                    raise HTTPException(status_code=409, detail=f"Conflict with booking {conflict.booking_id}.")
                m.start_date = new_start.date()
                m.start_time = new_start.time()
                m.end_date = new_end.date()
                m.end_time = new_end.time()
                m.location = target_location
                m.status = "Rescheduled"
            else:
                m.status = "Postponed"
            revision_match = re.search(r"Rev\s*(\d+)", m.booking_id)
            revision = int(revision_match.group(1)) + 1 if revision_match else 1
            m.booking_id = re.sub(r"\s*–\s*Rescheduled.*$", "", m.booking_id)
            m.booking_id = f"{m.booking_id} – Rescheduled – Rev {revision}"
        else:
            m.status = status
        session.add(m)
        actor = str(request.session.get("role") or "Administrator")
        add_audit(session, f"Status changed: {status}", "Meeting", m.booking_id,
                  f"Meeting status changed to {status}. {reason}".strip(), actor)
        session.commit()
        att_rows = session.exec(select(MeetingAttendee).where(MeetingAttendee.meeting_id == m.id)).all()
        att_names = [a.attendee_name for a in att_rows]
        to_emails = list(dict.fromkeys(
            e for e in staff_emails_for_names(session, [m.requested_by] + att_names) if e
        ))
        notify_meeting_status(
            booking_id=m.booking_id,
            requested_by=m.requested_by,
            status=status,
            start_date=m.start_date,
            start_time=m.start_time,
            end_date=m.end_date,
            end_time=m.end_time,
            location=m.location,
            attendees=att_names,
            to_emails=to_emails,
        )
    return RedirectResponse("/admin", status_code=303)


@app.get("/incidents", response_class=HTMLResponse)
def incidents_page(request: Request, session: Session = Depends(get_session)):
    if not can_manage_incidents(request):
        return RedirectResponse("/login", status_code=303)
    incidents = session.exec(
        select(PropertyIncident).order_by(
            PropertyIncident.incident_date.desc(), PropertyIncident.created_ts.desc()
        )
    ).all()
    staff = session.exec(select(Staff).order_by(Staff.display)).all()
    return templates.TemplateResponse("incidents.html", {
        "request": request,
        "admin": can_view_requests(request),
        "superadmin": is_superadmin(request),
        "property_officer": current_role(request) == "property_officer",
        "incidents": incidents,
        "staff": staff,
        "error": None,
    })


@app.post("/incidents")
def incident_create(
    request: Request,
    title: str = Form(...),
    incident_date: date = Form(...),
    location: str = Form(...),
    category: str = Form(""),
    priority: str = Form("Medium"),
    description: str = Form(...),
    reported_by: str = Form(""),
    session: Session = Depends(get_session),
):
    if not can_manage_incidents(request):
        return RedirectResponse("/login", status_code=303)
    title_clean, location_clean, description_clean = title.strip(), location.strip(), description.strip()
    if not title_clean or not location_clean or not description_clean:
        raise HTTPException(status_code=400, detail="Title, location, and description are required.")
    if priority not in {"Low", "Medium", "High", "Critical"}:
        raise HTTPException(status_code=400, detail="Invalid incident priority.")
    session.add(PropertyIncident(
        title=title_clean,
        incident_date=incident_date,
        location=location_clean,
        category=category.strip(),
        priority=priority,
        description=description_clean,
        reported_by=reported_by.strip(),
    ))
    session.commit()
    return RedirectResponse("/incidents", status_code=303)


@app.post("/incidents/{incident_id}/update")
def incident_update(
    request: Request,
    incident_id: int,
    status: str = Form(...),
    assigned_to: str = Form(""),
    resolution_notes: str = Form(""),
    session: Session = Depends(get_session),
):
    if not can_manage_incidents(request):
        return RedirectResponse("/login", status_code=303)
    if status not in {"Open", "In Progress", "Resolved", "Closed"}:
        raise HTTPException(status_code=400, detail="Invalid incident status.")
    incident = session.get(PropertyIncident, incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found.")
    assignee = assigned_to.strip()
    if assignee and not session.exec(select(Staff).where(Staff.display == assignee)).first():
        raise HTTPException(status_code=400, detail="Assigned staff member was not found.")
    incident.status = status
    incident.assigned_to = assignee
    incident.resolution_notes = resolution_notes.strip()
    incident.updated_ts = datetime.utcnow()
    session.add(incident)
    session.commit()
    return RedirectResponse("/incidents", status_code=303)

@app.post("/admin/messenger/{rid}/status")
def admin_messenger_status(request: Request, rid: int, status: str = Form(...), session: Session = Depends(get_session)):
    if not can_view_requests(request):
        return RedirectResponse("/login", status_code=303)
    r = session.get(MessengerRequest, rid)
    if r:
        r.status = status
        session.add(r)
        actor = str(request.session.get("role") or "Administrator")
        add_audit(session, f"Status changed: {status}", "Bearer", r.request_id,
                  f"Bearer request status changed to {status}", actor)
        session.commit()
        req_email = staff_email(session, r.requested_by)
        to_emails = [req_email] if req_email else []
        if status == "Approved":
            ops_emails = staff_emails_for_roles(session, ["messenger", "admin", "superadmin"])
            to_emails = list(dict.fromkeys(e for e in to_emails + ops_emails if e))
        notify_messenger_status(
            request_id=r.request_id,
            requested_by=r.requested_by,
            status=status,
            pickup_location=r.pickup_location,
            delivery_type=r.delivery_type,
            destination_name=r.destination_name,
            destination_area=r.destination_area,
            required_by_date=r.required_by_date,
            required_by_time=r.required_by_time,
            to_email=to_emails,
        )
    return RedirectResponse("/admin", status_code=303)


@app.get("/admin/operations", response_class=HTMLResponse)
def admin_operations(request: Request, session: Session = Depends(get_session)):
    if not can_view_requests(request):
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse("admin_operations.html", {
        "request": request,
        "admin": True,
        "superadmin": is_superadmin(request),
        "maintenance": session.exec(select(MaintenanceReport).order_by(MaintenanceReport.submitted_ts.desc())).all(),
        "incidents": session.exec(select(IncidentReport).order_by(IncidentReport.submitted_ts.desc())).all(),
        "blackouts": session.exec(select(BlackoutDate).order_by(BlackoutDate.start_date.desc())).all(),
        "posts": session.exec(select(PostAssignment).order_by(PostAssignment.post_name)).all(),
        "sla_settings": session.exec(select(SLASetting).order_by(SLASetting.name)).all(),
        "audit": session.exec(select(AuditLog).order_by(AuditLog.event_ts.desc()).limit(500)).all(),
    })


@app.post("/admin/blackouts")
def blackout_create(
    request: Request,
    service_affected: str = Form(...),
    start_date: date = Form(...),
    end_date: date = Form(...),
    all_day: str = Form("1"),
    start_time: str = Form(""),
    end_time: str = Form(""),
    reason_category: str = Form(...),
    public_message: str = Form(...),
    session: Session = Depends(get_session),
):
    if not can_view_requests(request):
        return RedirectResponse("/login", status_code=303)
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="Blackout end date must not precede start date.")
    record = BlackoutDate(
        service_affected=service_affected,
        start_date=start_date,
        end_date=end_date,
        all_day=all_day == "1",
        start_time=datetime.strptime(start_time, "%H:%M").time() if start_time else None,
        end_time=datetime.strptime(end_time, "%H:%M").time() if end_time else None,
        reason_category=reason_category,
        public_message=public_message,
        created_by=str(request.session.get("role") or "Administrator"),
    )
    session.add(record)
    add_audit(session, "Created", "Blackout", str(record.id or ""),
              f"{service_affected}: {start_date} to {end_date}", record.created_by)
    session.commit()
    return RedirectResponse("/admin/operations", status_code=303)


@app.post("/admin/maintenance/{mid}/status")
def maintenance_update(
    request: Request,
    mid: int,
    lifecycle_status: str = Form(...),
    findings: str = Form(""),
    vendor: str = Form(""),
    quote_status: str = Form(""),
    target_completion: str = Form(""),
    closeout_notes: str = Form(""),
    session: Session = Depends(get_session),
):
    if not can_view_requests(request):
        return RedirectResponse("/login", status_code=303)
    record = session.get(MaintenanceReport, mid)
    if not record:
        raise HTTPException(status_code=404, detail="Maintenance report not found.")
    record.lifecycle_status = lifecycle_status
    record.findings = findings
    record.vendor = vendor
    record.quote_status = quote_status
    record.closeout_notes = closeout_notes
    record.target_completion = datetime.strptime(target_completion, "%Y-%m-%d").date() if target_completion else None
    record.updated_ts = datetime.utcnow()
    actor = str(request.session.get("role") or "Administrator")
    session.add(record)
    add_audit(session, f"Lifecycle: {lifecycle_status}", "Maintenance", record.maintenance_id,
              closeout_notes or findings or lifecycle_status, actor)
    session.commit()
    return RedirectResponse("/admin/operations", status_code=303)


@app.post("/admin/sla")
def sla_update(
    request: Request,
    name: str = Form(...),
    target_hours: int = Form(...),
    session: Session = Depends(get_session),
):
    if not is_superadmin(request):
        return RedirectResponse("/login", status_code=303)
    if target_hours < 1:
        raise HTTPException(status_code=400, detail="SLA target must be at least 1 hour.")
    record = session.exec(select(SLASetting).where(SLASetting.name == name.strip())).first()
    if record:
        record.target_hours = target_hours
        record.updated_by = "superadmin"
        record.updated_ts = datetime.utcnow()
    else:
        record = SLASetting(name=name.strip(), target_hours=target_hours, updated_by="superadmin")
    session.add(record)
    add_audit(session, "SLA Adjusted", "SLA", name.strip(),
              f"Target changed to {target_hours} hours", "superadmin")
    session.commit()
    return RedirectResponse("/admin/operations", status_code=303)


@app.post("/admin/posts")
def post_assignment_update(
    request: Request,
    post_name: str = Form(...),
    post_id: str = Form(...),
    extension: str = Form(""),
    room_code: str = Form(""),
    branch: str = Form(""),
    system_role: str = Form(""),
    assigned_individual: str = Form(""),
    assignment_status: str = Form("Substantive"),
    leave_status: str = Form("Active"),
    effective_start: str = Form(""),
    effective_end: str = Form(""),
    session: Session = Depends(get_session),
):
    if not is_superadmin(request):
        return RedirectResponse("/login", status_code=303)
    record = session.exec(select(PostAssignment).where(PostAssignment.post_id == post_id.strip())).first()
    if record:
        record.post_name = post_name.strip()
        record.extension = extension.strip()
        record.room_code = room_code.strip()
        record.branch = branch.strip()
        record.system_role = system_role.strip()
        record.assigned_individual = assigned_individual.strip()
        record.assignment_status = assignment_status
        record.leave_status = leave_status
        record.effective_start = datetime.strptime(effective_start, "%Y-%m-%d").date() if effective_start else None
        record.effective_end = datetime.strptime(effective_end, "%Y-%m-%d").date() if effective_end else None
    else:
        record = PostAssignment(
            post_name=post_name.strip(),
            post_id=post_id.strip(),
            extension=extension.strip(),
            room_code=room_code.strip(),
            branch=branch.strip(),
            system_role=system_role.strip(),
            assigned_individual=assigned_individual.strip(),
            assignment_status=assignment_status,
            leave_status=leave_status,
            effective_start=datetime.strptime(effective_start, "%Y-%m-%d").date() if effective_start else None,
            effective_end=datetime.strptime(effective_end, "%Y-%m-%d").date() if effective_end else None,
        )
    session.add(record)
    add_audit(session, "Post Assignment Changed", "Post", post_id.strip(),
              f"{assigned_individual} assigned {assignment_status}; leave {leave_status}",
              str(request.session.get("role") or "Administrator"))
    session.commit()
    return RedirectResponse("/admin/operations", status_code=303)


@app.get("/admin/exports/audit.csv")
def export_audit_csv(request: Request, session: Session = Depends(get_session)):
    if not can_view_requests(request):
        return RedirectResponse("/login", status_code=303)
    rows = session.exec(select(AuditLog).order_by(AuditLog.event_ts.desc())).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Event Time", "Event", "Record Type", "Record ID", "Actor", "Details"])
    for row in rows:
        writer.writerow([row.event_ts.isoformat(), row.event_type, row.record_type, row.record_id, row.actor, row.details])
    return StreamingResponse(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="dgc-audit-trail.csv"'},
    )


@app.get("/admin/exports/{report_type}.csv")
def export_report_csv(report_type: str, request: Request, session: Session = Depends(get_session)):
    if not can_view_requests(request):
        return RedirectResponse("/login", status_code=303)
    output = io.StringIO()
    writer = csv.writer(output)
    if report_type == "meetings":
        writer.writerow(["Booking ID", "Requester", "Location", "Start", "End", "Status", "Confidentiality"])
        for r in session.exec(select(MeetingRequest).order_by(MeetingRequest.submitted_ts.desc())).all():
            writer.writerow([r.booking_id, r.requested_by, r.location,
                             f"{r.start_date} {r.start_time}", f"{r.end_date} {r.end_time}",
                             r.status, r.confidential])
    elif report_type == "bearers":
        writer.writerow(["Request ID", "Requester", "Pickup", "Destination", "Urgency", "Required By", "Status"])
        for r in session.exec(select(MessengerRequest).order_by(MessengerRequest.submitted_ts.desc())).all():
            writer.writerow([r.request_id, r.requested_by, r.pickup_location, r.destination_name,
                             r.urgency_level,
                             f"{r.required_by_date or ''} {r.required_by_time or ''}".strip(),
                             r.status])
    elif report_type == "maintenance":
        writer.writerow(["Maintenance ID", "Room", "Category", "Priority", "Status", "Reported By", "Submitted"])
        for r in session.exec(select(MaintenanceReport).order_by(MaintenanceReport.submitted_ts.desc())).all():
            writer.writerow([r.maintenance_id, r.room_code, r.category, r.priority,
                             r.lifecycle_status, r.reported_by, r.submitted_ts.isoformat()])
    elif report_type == "incidents":
        writer.writerow(["Incident ID", "Location", "Type", "Date", "Time", "Reported By", "Status"])
        for r in session.exec(select(IncidentReport).order_by(IncidentReport.submitted_ts.desc())).all():
            writer.writerow([r.incident_id, r.location, r.incident_type, r.incident_date,
                             r.incident_time, r.reported_by, r.status])
    else:
        raise HTTPException(status_code=404, detail="Unknown report type.")
    return StreamingResponse(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="dgc-{report_type}.csv"'},
    )
