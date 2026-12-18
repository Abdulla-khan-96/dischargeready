from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_session_local, utc_now
from app.models.entities import (
    Case,
    Hospital,
    Patient,
    RuleSet,
    StatusEvent,
    User,
)
from app.modules.auth.service import hash_password
from app.modules.cases.state_machine import compute_sla_due_at
from app.modules.rules.service import create_checklist_for_case

SYNTHETIC_HOSPITAL_ID = "00000000-0000-0000-0000-000000000001"
SYNTHETIC_RULE_SET_ID = "00000000-0000-0000-0000-000000000101"
SYNTHETIC_DEMO_PASSWORD = "DemoPass!2026"

SYNTHETIC_RULES_JSON = {
    "label": "SYNTHETIC SAMPLE RULE — Not a real insurer policy",
    "confidence_threshold": 0.80,
    "patient_match_fields": {
        "patient_name": "full_name",
        "dob": "dob",
        "insurer_member_id": "insurer_member_id",
    },
    "date_order_rules": [
        ["admission_date", "surgery_date"],
        ["surgery_date", "discharge_date"],
    ],
    "bill_total_rule": {
        "components": ["subtotal_amount", "pharmacy_amount", "implant_amount"],
        "total_field": "final_bill_total",
        "tolerance": "0.01",
    },
    "limits": {
        "final_bill_total_max": "45000.00",
        "compare_against_preauth": True,
    },
    "sla_minutes_by_status": {
        "preauth_preparing": 45,
        "preauth_submitted": 60,
        "discharge_preparing": 90,
        "discharge_submitted": 180,
        "query_open": 120,
    },
    "checklist": [
        {
            "item_key": "admission_note",
            "label": "Admission Note & Clinical Assessment",
            "required_doc_type": "admission_note",
            "stage": "preauth",
            "assigned_role": "desk_executive",
        },
        {
            "item_key": "preauth_form",
            "label": "Signed Cashless Pre-Authorisation Form",
            "required_doc_type": "preauth_form",
            "stage": "preauth",
            "assigned_role": "desk_executive",
        },
        {
            "item_key": "policy_id_card",
            "label": "Insurer Policy / Member ID Card",
            "required_doc_type": "policy_id_card",
            "stage": "preauth",
            "assigned_role": "desk_executive",
        },
        {
            "item_key": "discharge_summary",
            "label": "Final Discharge Summary",
            "required_doc_type": "discharge_summary",
            "stage": "discharge",
            "assigned_role": "staff",
        },
        {
            "item_key": "final_itemized_bill",
            "label": "Final Itemised Hospital Bill",
            "required_doc_type": "final_itemized_bill",
            "stage": "discharge",
            "assigned_role": "staff",
        },
        {
            "item_key": "pharmacy_bill",
            "label": "Pharmacy & Consumables Bill",
            "required_doc_type": "pharmacy_bill",
            "stage": "discharge",
            "assigned_role": "staff",
        },
        {
            "item_key": "implant_invoice",
            "label": "IOL / Implant Sticker & Invoice",
            "required_doc_type": "implant_invoice",
            "stage": "discharge",
            "assigned_role": "staff",
        },
        {
            "item_key": "ward_clearance",
            "label": "Ward Nurse & Bed Clearance Sign-off (Manual)",
            "required_doc_type": None,
            "stage": "discharge",
            "assigned_role": "staff",
        },
    ],
}


def seed_synthetic_data(db: Session) -> None:
    """Idempotently populate synthetic hospital, staff, rules, patients, and cataract cases."""
    existing = db.scalar(select(Hospital).where(Hospital.id == SYNTHETIC_HOSPITAL_ID))
    if existing is not None:
        # Upgrade legacy Milestone 1 placeholder hashes safely to scrypt hashes.
        legacy_users = list(
            db.scalars(select(User).where(User.password_hash == "synthetic-dev-only")).all()
        )
        if legacy_users:
            demo_hash = hash_password(SYNTHETIC_DEMO_PASSWORD)
            for user in legacy_users:
                user.password_hash = demo_hash
            db.commit()
        return

    now = utc_now()
    demo_hash = hash_password(SYNTHETIC_DEMO_PASSWORD)

    hospital = Hospital(
        id=SYNTHETIC_HOSPITAL_ID,
        name="Synthetic Eye & Surgical Centre (Demo)",
        code="SYN-HOSP-01",
        config_json={"synthetic": True},
    )
    db.add(hospital)
    db.flush()

    users = [
        User(
            id="00000000-0000-0000-0000-000000000011",
            hospital_id=hospital.id,
            name="Riya Kapoor",
            email="riya.kapoor@synthetic-hospital.local",
            role="desk_executive",
            password_hash=demo_hash,
        ),
        User(
            id="00000000-0000-0000-0000-000000000012",
            hospital_id=hospital.id,
            name="Arjun Menon",
            email="arjun.menon@synthetic-hospital.local",
            role="supervisor",
            password_hash=demo_hash,
        ),
        User(
            id="00000000-0000-0000-0000-000000000013",
            hospital_id=hospital.id,
            name="Priya Nair",
            email="priya.nair@synthetic-hospital.local",
            role="staff",
            password_hash=demo_hash,
        ),
        User(
            id="00000000-0000-0000-0000-000000000014",
            hospital_id=hospital.id,
            name="Vikram Joshi",
            email="vikram.joshi@synthetic-hospital.local",
            role="admin",
            password_hash=demo_hash,
        ),
    ]
    db.add_all(users)
    db.flush()

    rule_set = RuleSet(
        id=SYNTHETIC_RULE_SET_ID,
        hospital_id=hospital.id,
        insurer_name="Synthetic Insurer A",
        procedure_code="SYN-CAT-01",
        procedure_name="Cataract Surgery (Phaco + IOL)",
        version="v1-synthetic",
        is_synthetic=True,
        rules_json=SYNTHETIC_RULES_JSON,
    )
    db.add(rule_set)
    db.flush()

    sample_cases = [
        {
            "case_number": "CASE-SYN-1001",
            "mrn": "SYN-MRN-1001",
            "patient_name": "Aarav Sharma (Synthetic)",
            "dob": "1958-04-12",
            "member_id": "SYN-POL-7781",
            "owner_id": users[0].id,
            "status": "discharge_preparing",
            "admitted_offset_min": 420,
            "discharge_offset_min": 115,
            "stage_offset_min": 105,
        },
        {
            "case_number": "CASE-SYN-1002",
            "mrn": "SYN-MRN-1002",
            "patient_name": "Lakshmi Iyer (Synthetic)",
            "dob": "1962-09-25",
            "member_id": "SYN-POL-7782",
            "owner_id": users[0].id,
            "status": "discharge_ordered",
            "admitted_offset_min": 300,
            "discharge_offset_min": 25,
            "stage_offset_min": 25,
        },
        {
            "case_number": "CASE-SYN-1003",
            "mrn": "SYN-MRN-1003",
            "patient_name": "Rohan Deshmukh (Synthetic)",
            "dob": "1955-11-03",
            "member_id": "SYN-POL-7783",
            "owner_id": users[1].id,
            "status": "query_open",
            "admitted_offset_min": 510,
            "discharge_offset_min": 200,
            "stage_offset_min": 135,
        },
        {
            "case_number": "CASE-SYN-1004",
            "mrn": "SYN-MRN-1004",
            "patient_name": "Neha Verma (Synthetic)",
            "dob": "1966-01-19",
            "member_id": "SYN-POL-7784",
            "owner_id": users[0].id,
            "status": "preauth_preparing",
            "admitted_offset_min": 35,
            "discharge_offset_min": None,
            "stage_offset_min": 20,
        },
        {
            "case_number": "CASE-SYN-1005",
            "mrn": "SYN-MRN-1005",
            "patient_name": "Suresh Pillai (Synthetic)",
            "dob": "1952-07-08",
            "member_id": "SYN-POL-7785",
            "owner_id": users[2].id,
            "status": "preauth_submitted",
            "admitted_offset_min": 180,
            "discharge_offset_min": None,
            "stage_offset_min": 40,
        },
        {
            "case_number": "CASE-SYN-1006",
            "mrn": "SYN-MRN-1006",
            "patient_name": "Kavita Rao (Synthetic)",
            "dob": "1960-03-30",
            "member_id": "SYN-POL-7786",
            "owner_id": users[1].id,
            "status": "authorised",
            "admitted_offset_min": 600,
            "discharge_offset_min": 240,
            "stage_offset_min": 12,
        },
    ]

    for spec in sample_cases:
        patient = Patient(
            hospital_id=hospital.id,
            synthetic_mrn=str(spec["mrn"]),
            full_name=str(spec["patient_name"]),
            dob=str(spec["dob"]),
            insurer_member_id=str(spec["member_id"]),
        )
        db.add(patient)
        db.flush()

        admitted_at = now - timedelta(minutes=int(spec["admitted_offset_min"]))
        discharge_ordered_at = (
            now - timedelta(minutes=int(spec["discharge_offset_min"]))
            if spec["discharge_offset_min"] is not None
            else None
        )
        status_changed_at = now - timedelta(minutes=int(spec["stage_offset_min"]))
        status = str(spec["status"])
        sla_due_at = compute_sla_due_at(status, status_changed_at, rule_set.rules_json)

        case = Case(
            hospital_id=hospital.id,
            patient_id=patient.id,
            owner_id=str(spec["owner_id"]),
            rule_set_id=rule_set.id,
            case_number=str(spec["case_number"]),
            procedure_name=rule_set.procedure_name,
            insurer_name=rule_set.insurer_name,
            status=status,
            admitted_at=admitted_at,
            discharge_ordered_at=discharge_ordered_at,
            status_changed_at=status_changed_at,
            sla_due_at=sla_due_at,
        )
        db.add(case)
        db.flush()

        create_checklist_for_case(db, case, rule_set)

        db.add(
            StatusEvent(
                hospital_id=hospital.id,
                case_id=case.id,
                from_status=None,
                to_status=status,
                actor_id=str(spec["owner_id"]),
                note="Synthetic seed case initialized",
                changed_at=status_changed_at,
            )
        )

    db.commit()


def main() -> None:
    session_factory = get_session_local()
    with session_factory() as db:
        seed_synthetic_data(db)
    print("Synthetic seed data ready.")


if __name__ == "__main__":
    main()
