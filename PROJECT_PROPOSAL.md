# DGC Internal Staff Portal
# Seven-Day Completion Proposal

**Prepared:** December 30, 2026
**Based on:** DGC Internal Staff Portal Master FSD/SOP v2
**Repository:** DSTech-876/DGC_MRMS
**Target completion:** January 5, 2027
**Delivery objective:** Production-ready MVP, deployed and accepted within one week
**Estimated effort:** 56 person-hours (7 calendar days x 8 hours per day)

---

## 1. Proposal Summary

The repository already contains the core DGC Internal Staff Portal MVP. The proposed one-week effort is to close the remaining FSD/SOP gaps, stabilize the system, deploy it to `http://dgcsms:8082`, and complete administrator and staff handover.

The system will remain scoped to the internal DGC network and will include public, no-login submission and tracking; protected administrative approval; meeting, bearer, incident, and maintenance workflows; calendar and blackout views; configurable operations; CSV reporting; and audit-trail export.

---

## 2. Work Completed to Date

| Area | Current implementation |
|---|---|
| Access and staff accounts | Login, role-based access, staff directory, password reset, and roles for superadmin, admin, property officer, requestor, and messenger |
| Meeting requests | Public submission, sequential `MEETDGC#` IDs, meeting type, confidentiality, equipment, attendees, 20-minute conflict check, and approval status |
| Meeting rescheduling | Administrator postpone/reschedule workflow that updates the slot and retains a revised booking ID |
| Bearer requests | Public submission, sequential `M-NGR-DGC-##` IDs, urgency, destination, required-by fields, and approval workflow |
| Incident reports | Public 10-field incident submission, sequential `INC-DGC-##` IDs, confidentiality flag, status lookup, and restricted administration |
| Maintenance reports | Public fault submission, `MNT-DGC-##` IDs, photo upload support, categories, priorities, and lifecycle updates |
| Calendar and guardhouse | Public calendar event view and Guardhouse view for today's approved external meetings |
| Status lookup | Tracking-ID lookup for submitted records |
| Operations | Blackout-date creation, maintenance lifecycle, incident review, SLA settings, dynamic post assignments, and CSV exports |
| Audit | Append-style audit events and CSV audit-trail export |
| Deployment | Linux deployment script, systemd service configuration, environment example, and safe update script |

---

## 3. Remaining Work for One-Week Delivery

### 3.1 High Priority - Core FSD Compliance

| Work item | Required outcome |
|---|---|
| Finalize open-submission validation | Use the Master Staff Directory and valid DGC email verification consistently across every public form |
| Complete meeting approval rules | Verify approved rooms and equipment, preserve 20-minute buffers, and prevent booking or rescheduling conflicts |
| Complete blackout behavior | Apply specific-room and compound-wide blocks to form availability and pre-existing approved/pending bookings |
| Complete bearer lifecycle | Add all required status transitions, relief/fallback bearer, acknowledgement, handover, proof of delivery, and pickup/delivery/return timestamps |
| Complete maintenance administration | Verify lifecycle fields, PM/reactive tagging, inspection, vendor/quote status, target completion, and closeout information |
| Complete incident administration | Ensure confidential incident types are restricted to authorized executive/admin users and cannot be exposed by public lookup |
| Complete change and cancellation | Allow requestors to submit a cancellation or change request using a tracking ID |
| Formalize dynamic-post routing | Route operational alerts through active post assignments, acting/relief assignments, leave status, and end-date revert logic |
| Implement approval absence coverage | Add Out-of-Office behavior and backup approvers for the Office/Property Officer, HRM&A Director, Government Chemist, and Deputy Government Chemist |
| Implement escalation | Escalate urgent/same-day bearer or meeting requests left unapproved for more than 60 minutes |

### 3.2 Notifications and Public Views

- Complete the FSD email matrix for submissions, approvals, postponements/reschedules, incident escalation, bearer dispatch, maintenance reports, and blackouts.
- Include tracking IDs, booking/request details, 20-minute buffer information, direct status links, and the appropriate approver or post role.
- Suppress routine messages for leave status and route them as FYI/CC where required.
- Add privacy masking so public calendar entries show only permitted meeting, room, and time information.
- Improve public calendar filtering and clearly display approved, pending, bearer, and blackout events.

### 3.3 Reporting and Audit

- Add report filters for date range, branch/unit, room code, and status.
- Complete exports for meeting utilization, bearer performance, maintenance/faults, incidents, and the audit trail.
- Provide Word `.docx`, Excel `.xlsx`, PDF, and CSV exports for final production.
- Verify audit entries are append-only and preserve original data when a record is corrected or reversed.
- Ensure exported audit records include actor, timestamp, record ID, event, and original details.

### 3.4 Production Readiness

- Set unique production secrets and replace default passwords.
- Configure SMTP and test all notification routing.
- Validate the Master Staff Directory and approved room/register seed data.
- Run database backup and restore testing.
- Verify systemd startup, health, logs, firewall, and update process.
- Configure HTTPS or internal reverse proxy if required by DGC infrastructure.
- Correct any data migration or SQLite concurrency issues uncovered in acceptance testing.

---

## 4. One-Week Delivery Plan

| Day | Date | Effort | Deliverables |
|---|---|---:|---|
| Day 1 | Wed, December 30 | 8 hours | Requirements freeze, FSD gap review, production-secrets plan, staff/room seed-data validation, and test case baseline |
| Day 2 | Thu, December 31 | 8 hours | Complete public-form validation, change/cancellation workflow, blackout rules, and confidential incident restrictions |
| Day 3 | Fri, January 1 | 8 hours | Complete meeting and bearer lifecycle, rescheduling, proof of delivery, relief bearer, and 20-minute/equipment conflict verification |
| Day 4 | Sat, January 2 | 8 hours | Complete dynamic post routing, Out-of-Office/backup approval, leave behavior, 60-minute escalation, and email matrix |
| Day 5 | Sun, January 3 | 8 hours | Complete maintenance/incident administration, report filters, Word/Excel/PDF/CSV exports, and audit verification |
| Day 6 | Mon, January 4 | 8 hours | End-to-end user acceptance testing, security review, backup/restore test, and defect correction |
| Day 7 | Tue, January 5 | 8 hours | Production deployment, SMTP and service verification, administrator/staff handover, and operational acceptance |
| **Total** | | **56 hours** | |

This is a one-week implementation sprint. The schedule assumes DGC provides timely access to the server, the Master Staff Directory, approved approver names/contacts, SMTP credentials, and review availability.

---

## 5. Acceptance Criteria

The delivery is complete when all of the following are verified:

1. The portal is available at `http://dgcsms:8082` on the DGC internal network.
2. Public users can submit, receive receipts, and track meeting, bearer, incident, and maintenance requests without a login.
3. Meeting and equipment conflicts are rejected with the required 20-minute transition interval.
4. Administrative users can approve, decline, postpone, reschedule, and cancel records according to their role.
5. Bearer and maintenance lifecycle statuses operate correctly and retain timestamps and administrative details.
6. Confidential incident reports are visible only to authorized users.
7. Blackouts block or flag the appropriate service, room, or compound availability.
8. Dynamic posts, backup approvers, leave status, and the 60-minute escalation route alerts correctly.
9. Required email notifications are sent or logged as failures, and notification settings operate as configured.
10. Reports and audit-trail exports are available in the approved formats and include required filters.
11. Default credentials are replaced, secrets are protected, and backup/restore is demonstrated.
12. Administrator and staff training is completed and the handover notes are accepted.

---

## 6. Roles and Responsibilities

| Party | Responsibility |
|---|---|
| Development team | Complete the implementation, testing, deployment script, configuration, and technical handover |
| Mr. Alfred Bryan, Property Management Officer | Confirm operational rules, approved rooms, maintenance lifecycle, and final business acceptance |
| Mr. Demario Ewan, Technical and User Support Officer | Coordinate server access, infrastructure, SMTP, DNS/network setup, and technical support |
| DGC administration/backup approvers | Validate approval authority, acting/relief assignments, notifications, and workflows |
| Staff representatives | Perform user acceptance testing for submissions, lookup, and public calendar behavior |

---

## 7. Proposed Scope Boundary

### Included

- One-week closeout of the MVP gaps listed in this proposal
- Internal-network deployment
- UAT and defect correction
- Basic administrator and staff handover
- Technical documentation and runbook updates
- Required CSV reporting and FSD-format export work

### Deferred Unless Time Remains

- Mobile application
- Major redesign of the interface
- PostgreSQL migration
- Advanced dashboards or external analytics
- Third-party calendar integration
- SMS or multi-channel notifications
- External-internet hosting
- Broad non-DGC integrations

---

## 8. Success Measures

- One-week completion of the documented closeout scope
- Production system accessible and operational at the agreed DGC URL
- Zero approved meeting or equipment conflicts
- Correct role and confidentiality behavior
- Complete audit trails for all administrative and operational changes
- Successful deployment, backup/restore, SMTP, and smoke testing
- Signed operational handover or documented acceptance findings

---

## 9. Recommendation

Approve the seven-day completion sprint from December 30, 2026 to January 5, 2027, with Day 1 as the final requirements and data freeze and Day 7 as production acceptance.
